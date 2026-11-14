# 管理台设计（管理员账号：规则 / 知识库 / LLM Prompt 管理）

- 定稿日期：2026-11-14（与用户逐段确认，四项决策均经用户拍板）
- 性质：**最小管理台**——对 PRD V1.1 排除项的有意最小突破（见「拍板记录」），非完整 RBAC/规则知识运营后台
- 配套任务卡：`docs/tasks/Admin-console.md`

## 一、背景与目标

当前规则（状态/风险/干预）、知识库文档、LLM Prompt 三类资产全部由代码夹具/硬编码经迁移灌入，任何变更都要改代码发版。D01~D09 医学审批交付后的「转正」流程（演示态→正式态）也缺少操作入口。本设计增加一个管理员账号与最小管理台，解决「三类资产只能改代码才能变」的问题，并承载转正流程。

## 二、拍板记录（2026-11-14 用户确认）

| 决策点 | 结论 |
|---|---|
| 范围定性 | **最小管理台**：单管理员角色（非 RBAC 体系），只服务 D01~D09 转正流程与三类资产的查看/版本管理/演示→正式流转，全程留痕。登记为对 V1 排除项（PRD 3.2「规则/知识运营后台」、4 节「机构管理者/完整 RBAC」）的**有意最小突破** |
| 规则管理深度 | **界面全编辑**：三类规则在界面增删改，新版本落库、旧版本留痕、可回滚；is_demo 与审批凭证绑定 |
| 知识库导入 | **含 PDF 文本层抽取**：粘贴文本 + txt/md + PDF（pypdfium2 文本层直抽，扫描件如实 422 拒绝），自动分块+嵌入 |
| Prompt 管理 | **整段入库可编辑**：整个提示词模板入 DB、带版本与回滚，靠审计+试运行预览做风控（用户明确选择不做「固定合规段+可编辑段」拆分） |

## 三、现状盘点（2026-11-14 探索核实）

- 认证：`users.role` 已有（doctor/health_manager，仅展示不门禁）；唯一依赖 `get_current_user`（`app/api/deps.py`）；用户仅 CLI 创建（`app/cli.py` 支持 `--role`）；前端路由守卫只看 token，无角色逻辑。
- 规则：`state_rules`/`risk_rules`/`intervention_rules` 均为 DB 表（`(code, version)` 唯一、status、is_demo），引擎运行时读 active 行（如 `state_service.py`）；数据源头为代码夹具（`app/rules/fixtures/`）经迁移 0004/0007/0008 灌入；无任何 CRUD API。`state_rules.condition` 为 `{indicator, operator, threshold}` 三字段结构。
- 知识库：`knowledge_documents`（**无正文列**，正文都在 `knowledge_chunks`，pgvector 256 维）+ `search_service`（余弦 top-k）；无导入接口，12 篇演示文档为夹具灌入；embedding 仅 `local_hash`（演示态，D05 待转正）。
- Prompt：全部写死在 `app/ai/deepseek_provider.py`（`_SYSTEM_PROMPT` 系统提示词、`_user_prompt` 动态拼装、禁词表、固定「证据不足」文案）；Provider 配置在 `.env`（key 不入库不入日志）。禁词后置校验与输出完整性校验在代码层。

## 四、设计

### 4.1 总体架构与账号权限

- **账号**：不新建表。`users.role` 增加 `admin` 取值，经既有 CLI `create_user --role admin` 创建（无注册接口现状保持）。admin 仍可看业务工作台，但操作手册注明不建议用 admin 做日常医生操作（审计 actor 会混角色）。
- **后端门禁**：新增 `require_admin` 依赖（`get_current_user` 之后校验 `role == "admin"`，否则 403）。所有管理 API 挂 `/api/v1/admin/*` 前缀统一挂此依赖。**不改任何既有业务端点**，医生/健康管理师权限现状零变化（维持 D13 第 5 问「权限相同」口径）。
- **前端**：同一 SPA 内加 `/admin` 路由组（不新建前端工程）。路由守卫增加 `meta.requiresAdmin` + `role === 'admin'` 判断，非 admin 重定向工作台。侧栏对 admin 多渲染「系统管理」分组。
- **部署面**：零新增基础设施/服务。

### 4.2 数据模型与版本化

**规则版本化（复用现有三表，不新建规则表）**

- 编辑 = 新增一行新版本（status=`draft`）；「激活」= 事务内旧 active 行改 `retired`、新行改 `active`（同 code 永远单 active，引擎读 active 逻辑零改动）；「回滚」= 激活某旧版本行。
- 每表仅加一列 `created_by`（可空 int，夹具行回填 NULL），其余字段不动。
- 新版本继承该 code 当前 active 行的 `is_demo`。

**新表 `prompt_templates`**：key（`ai_explanation_system` 纯文本 / `ai_explanation_user` 带 `{{context_json}}` 占位符模板）、content TEXT（≤20000 字符）、version int、status（draft/active/retired，`(key, version)` 唯一，同 key 单 active）、is_demo、created_by、created_at。迁移 0011 将当前代码模板灌为 v1 active；代码保留原模板作**兜底回退**（无 active 行时用代码默认，管道不中断）。`local_demo` Provider 不入库（确定性演示实现维持代码固定）。

**新表 `approval_records`（转正台账）**：entity_type（五类实体）/entity_code/entity_version/evidence_ref（**必填** 1~200 字符，对应 D04/D05/D06 等审批凭证号）/note/created_by/created_at。转正 = 同一事务内翻 `is_demo=false` + 写台账 + 审计事件；**单向不可逆**（界面不提供正式→演示）。规则转正作用于该 code 当前 active 版本。

**知识库加列**：`knowledge_documents` 加 `content` TEXT（文档全文；存量 12 篇按 chunks 拼接回填）。

### 4.3 API 与服务层（全部 `/api/v1/admin/*` + `require_admin`，变更操作全写审计）

**规则（`{family}` = state/risk/intervention 参数化）**

- `GET /admin/rules/{family}`（按 code 分组显示 active 版本，status/is_demo/system/关键词筛选）；`GET /admin/rules/{family}/{code}/versions`
- `POST /admin/rules/{family}` 新建（新 code 或既有 code 新版本，落 draft）
- `POST /admin/rules/{family}/{id}/activate`（激活+旧版 retired，原子）；`.../retire`（整 code 下线）
- `POST /admin/rules/{family}/{code}/approve` 转正（evidence_ref 必填）
- `POST /admin/rules/{family}/{id}/dry-run?case_id=` **试算**：指定案例指标对草稿规则跑纯函数引擎（复用 `app/rules/engine.py`），返回命中与否+输入快照；零 LLM 零落库。
- 校验：Pydantic 按 family 的 condition 实际结构建模，operator/system/action 枚举与引擎口径对齐。

**知识库**

- `POST /admin/knowledge/documents` 导入：multipart（txt/md/pdf）或粘贴文本 + 元数据（title/source_type/source_name/version/system 可空/evidence_level）→ 抽文本（PDF 文本层；**字符数过低判扫描件 422 如实拒绝**）→ 全文存 `content` → 段落聚合分块（目标 300~500 字/块）→ 当前 embedding Provider 嵌入 → chunks 落库。默认 `status=active, is_demo=true`。
- `GET .../documents` 列表 / `GET .../documents/{id}` 详情（chunks 预览）
- `POST .../documents/{id}/retire` 软下线（检索排除，**不硬删**——引用追溯红线）；`.../approve` 转正
- 文档更新 = 停用旧版 + 重新导入（版本号管理员自管，本期不做自动版本链）

**Prompt**

- `GET /admin/prompts`（key + active 版本）；`GET /admin/prompts/{key}/versions`
- `POST /admin/prompts/{key}/versions` 新版本（draft；user 模板缺 `{{context_json}}` → 422）
- `POST /admin/prompts/{key}/{version}/activate`
- `POST /admin/prompts/{key}/{version}/dry-run` **试运行**：body 带 case_id，草稿模板对真实案例组装上下文（状态结果+知识检索）调一次 Provider，返回原始输出+禁词校验+完整性校验结果；**不落任务表**只写审计（真实 Provider 时为一次真实 API 调用，界面提示成本）。
- `POST .../approve` 转正

**Provider 改造**：`ai/service.py` 每次分析任务从 DB 读 active 模板传入 provider（无缓存——调用频率低，简单正确优先），读不到回退代码默认。**配置不动**：`GET /admin/ai-config` 只读展示 provider/model/超时（key 掩码），API key 继续走 `.env`。

### 4.4 前端管理台

| 路由 | 页面 |
|---|---|
| `/admin` | 总览：三类规则数（演示/正式分计）、知识文档数、Prompt 状态、AI Provider 信息卡、最近管理审计流水 |
| `/admin/rules` | 三 tab（状态/风险/干预）；表按 code 分组（code/名称/系统/当前版本/状态/演示 tag/更新时间/操作）；编辑抽屉 = 结构化表单 + JSON 模式切换（状态规则表单：指标下拉取 `indicator_dictionary`、运算符、阈值）；草稿行带「试算」 |
| `/admin/knowledge` | 文档表 + 导入向导对话框（元数据→文件/粘贴→提交后显示抽取与分块结果）+ 详情抽屉（全文+chunks 预览）+ 转正/停用 |
| `/admin/prompts` | 模板卡列表 → 编辑器（等宽 textarea+变量说明+字符计数）；版本历史；**试运行面板**（选案例→输出与校验结果）；激活/转正 |

`AppSidebar` 对 admin 渲染「系统管理」分组；顶栏角色显示「管理员」；转正统一弹「审批凭证号必填」对话框；is_demo 项一律显演示 tag（与全站口径一致）。

### 4.5 医学红线与安全机制

1. **is_demo 链条不破**：转正前一切改动落库仍 `is_demo=true`；AI 任务「Provider 演示 OR 知识演示」OR 规则、发布门禁、页面标注全部自动维持——管理台没有绕过演示态的路径，唯一出口是挂凭证的转正。
2. **LLM 边界机制兜底**（整段可编辑的补偿控制）：禁词后置校验、输出完整性校验留在代码层不随模板可改——prompt 改坏，输出仍须过代码层校验才能入库；试运行让管理员激活前先看真实输出。
3. **规则改动不回溯**：激活新版只影响下一次计算；已算案例 execution 快照与已发布报告逐字不变（沿 G10 快照固化原则）。
4. **管理台不碰客户数据**：除 dry-run/试运行只读取案例上下文外，`/admin/*` 无任何客户/案例/报告读写端点。
5. **全程留痕**：每个变更动作 = 审计事件（actor/时间/before/after/凭证号）+ 转正台账双记录。
6. **敏感信息边界不变**：API key 不入库不入接口；上传 PDF 只抽文本不落对象存储；知识全文存 DB（与 chunks 同域）。

### 4.6 迁移、测试与工程顺序

- **迁移 0011（单次）**：新建 `prompt_templates`、`approval_records`；`knowledge_documents` 加 `content`（存量回填）；三张规则表加 `created_by`；灌入 prompt v1。零破坏性变更。
- **测试（TDD 先 RED 后 GREEN，预计新增 40~50 项）**：门禁（401/403/200）；规则版本流转/回滚/校验 422/转正凭证必填/台账/试算；知识导入全链路/扫描件 422/停用检索排除/转正；Prompt 版本流转/缺占位符 422/激活后 Provider 实读 DB/表空回退/试运行不落任务表；既有 365 项回归零改动。
- **实现顺序（单卡 6 步）**：① `require_admin`+迁移+prompt 入库与 Provider 改造 → ② 规则管理 API+试算 → ③ 知识导入+转正台账 → ④ 前端守卫+四页面 → ⑤ 文档（current-status/操作手册管理员段/任务卡）→ ⑥ 验证（pytest 全量/npm build/dev 库实测/截图晋升 `docs/design/exports/`）。

## 五、风险与遗留登记

- prompt 改坏致任务失败：缓解 = 试运行 + 代码层校验兜底 + 一键回滚。
- local_hash 演示嵌入下正式知识检索质量差：**遗留**——D05 换正式 embedding 时需全量重嵌入入口，本期不做。
- 并发编辑版本冲突：`(code, version)` 唯一约束 + 激活事务兜底。
- 管理台防误操作仅二次确认+凭证必填：单管理员量级下接受。
