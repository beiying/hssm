# 非能力任务卡：Admin-console 最小管理台（管理员账号：规则/知识库/LLM Prompt 管理 + 转正流程）

- 任务卡 ID／名称：Admin-console（非能力关卡；服务 D01~D09 转正流程的运营能力）
- 业务场景与目标：当前规则（状态/风险/干预）、知识库文档、LLM Prompt 三类资产全部由代码夹具/硬编码经迁移灌入，变更必须改代码发版；D 系列医学审批交付后的「演示态→正式态」转正也缺少操作入口。本卡增加**单管理员账号 + 最小管理台**：三类资产的查看、界面编辑（版本化/回滚/审计）、知识库导入（含 PDF 文本层抽取）、Prompt 模板管理（含试运行）、挂审批凭证的转正动作。
- 对应设计文档：`docs/plans/2026-11-14-admin-console-design.md`（2026-11-14 与用户逐段确认定稿，技术方案以设计文档为准，本卡不复述）。
- 对应 PRD V1.1 章节：3.2「明确不在V1范围」、4 节角色表。**有意最小突破登记**：PRD 排除「完整可配置 RBAC 后台、规则/知识运营后台」（3.2:97）与「机构管理者」（4:110）——本卡经用户 2026-11-14 拍板定位为**最小管理台**（单管理员角色、无 RBAC 矩阵、无多级审批流），是对排除项的有意最小突破，不构成完整运营后台；正式依据以同目录 DOCX 为准。
- 对应 Master Prompt 章节：技术边界（模块化单体，不引入新服务/微服务）；三（LLM 只负责解释与表达，禁词与输出完整性校验在代码层不放松）。
- 当前关卡与前置能力：G1~G11 全部关闭 + OCR-real-engine 工程完成；规则/知识/Prompt 表结构与引擎检索链路均已就绪，本卡为纯增量。
- 已有代码（AI 盘点后填写，2026-11-14 探索核实）：
  - 可复用：`users.role` 字段与 CLI `create_user --role`（`app/cli.py`）；`get_current_user` 依赖（`app/api/deps.py`）——`require_admin` 在其上加校验；三类规则表与 `(code, version)` 唯一约束、引擎读 active 行逻辑（`app/rules/engine.py` 纯函数可做试算）；`knowledge_chunks` pgvector 表与 `search_service`；`deepseek_provider` 现有模板文本（迁移灌 v1）；pypdfium2（PDF 文本层抽取，OCR-real-engine 已引入）；`audit_logs` 审计机制；前端路由守卫/`stores/auth.ts`/AppSidebar 分组渲染先例。
  - 不存在：`require_admin` 依赖；任何规则 CRUD/知识导入/Prompt 管理 API；`prompt_templates`/`approval_records` 表；`knowledge_documents.content` 列；规则表 `created_by` 列；前端 `/admin` 路由组与管理页面。
- 技术方案（十节概要，详见设计文档 4.1~4.6）：①`require_admin` 依赖 + `/api/v1/admin/*` 前缀 ②规则版本化（新版本行 draft→active→retired，同 code 单 active，原子激活；表单+JSON 双模式；纯函数试算）③知识导入（粘贴/txt/md/PDF 文本层→全文存 content→段落分块 300~500 字→当前 Provider 嵌入；扫描件 422；软下线不硬删）④Prompt 入库（两 key 模板、`{{context_json}}` 占位符校验、代码模板兜底回退、试运行不落任务表）⑤转正台账 `approval_records`（凭证必填、单向不可逆、同事务翻 is_demo+台账+审计）⑥迁移 0011（两新表+三列+prompt v1 灌入，零破坏性）⑦Provider 改造（任务时读 DB active 模板，无缓存）⑧前端四页（总览/规则/知识/Prompt）+路由守卫+侧栏分组 ⑨TDD 40~50 项 ⑩文档同步。
- 允许修改的范围：backend 新增 `require_admin` 依赖、admin API 路由文件、admin 三个 service、迁移 0011、`ai/service.py` 模板加载改造、config（如需）；三张规则表/knowledge_documents 加列（见方案⑥）；前端新增 `/admin` 路由组四页面 + 守卫与侧栏小改；测试新增；`docs/manual/doctor-workbench-guide.md` 管理员段、current-status、本卡。
- 明确不做／禁止改动：
  - 不做 RBAC 矩阵/多角色/多级审批流（最小管理台定性，用户拍板）；
  - 不改任何既有业务 API 行为、引擎逻辑、发布门禁、is_demo OR 规则；不动测试基线（conftest 钉死的 provider 不变）；
  - 不做规则硬删（版本行只流转不物理删）；不做知识文档/chunks 硬删（引用追溯红线）；不做正式→演示的逆向转正；
  - 不做 API key 界面管理（继续 `.env`，接口只读掩码展示）；不做 D05 正式 embedding 接入与全量重嵌入（遗留登记）；
  - 不解锁任何 D 系列医学 blockers——转正入口存在≠凭证已交付，无凭证不得转正（evidence_ref 必填即此机制）。
- 输入与输出：输入 = 合成/公开医学文本用于知识导入验收（不提交真实病历；PHI 沿 OCR 噪音过滤口径不涉）、既有 dev 案例用于试算/试运行；输出 = 管理台功能 + admin 账号创建方式 + 全量留痕。
- API／数据表／迁移影响：新增 `/api/v1/admin/*` 端点约 15 个；新表 2（`prompt_templates`、`approval_records`）；加列 4（三张规则表 `created_by`、`knowledge_documents.content`）；迁移 0011 一次。零既有端点变更。
- 异步或外部系统依赖：无新增（试运行在 API 请求内同步调用一次 Provider；分块嵌入同步执行，文档量级小）。
- 医学规则、引用和审核门禁：本卡**不产生任何新医学结论路径**——管理台仅管理配置资产；规则改动只影响下一次计算（已算快照与已发布报告逐字不变）；转正前一切资产 is_demo=true，AI 任务 OR 规则/发布门禁/页面演示标注自动维持；LLM 禁词与输出完整性校验留代码层不随模板可改；`/admin/*` 无客户/案例/报告读写端点（dry-run/试运行只读取上下文）。

## 开工前置拍板（2026-11-14 brainstorming 确认，开工仅需最终确认）

| 事项 | 决定 |
|---|---|
| 范围定性 | **最小管理台**（单管理员角色，登记 V1 排除项有意最小突破） |
| 规则管理深度 | **界面全编辑**（版本化+回滚+审计+凭证绑定） |
| 知识库导入 | **含 PDF 文本层抽取**（扫描件如实 422 拒绝） |
| Prompt 管理 | **整段入库可编辑**（审计+试运行风控，不做固定合规段拆分） |
| admin 账号创建 | CLI `create_user --role admin`（无注册接口，现状保持） |

## 可复现验收用例

1. **门禁**：未登录访问 `/admin/*` API 401；医生/健康管理师账号 403 + 前端 `/admin` 路由重定向工作台；admin 账号全通过且侧栏见「系统管理」分组。
2. **规则全流程**：新建草稿（表单与 JSON 两模式）→ condition 非法值 422 → 试算（对指定案例返回命中与否+输入快照）→ 激活（旧 active 自动 retired，同 code 单 active）→ 回滚旧版 → 转正（无凭证 422；带凭证成功后 `approval_records`+审计落库、is_demo=false、后续新版本继承正式态）。
3. **知识导入**：粘贴文本/txt/md/PDF 文本层各导入一篇 → 全文入 `content`、分块+嵌入落库且可被 `knowledge/search` 检索命中 → 扫描件 PDF 422 如实拒绝 → 停用后检索不再命中 → 转正流转同上。
4. **Prompt 全流程**：迁移后 v1 active 与代码模板一致（diff 核对）→ 新建版本缺 `{{context_json}}` 422 → 试运行（选案例返回真实输出+禁词/完整性校验结果；任务表无新行、审计有记录）→ 激活后新 AI 分析任务实际使用新模板（落库 prompt 版本可追溯）→ 清空 active 行后任务回退代码默认模板不中断。
5. **回归**：既有 pytest 365 项全绿 + 新增 40~50 项全绿；`npm run build` 通过；`alembic upgrade head` 幂等（重复执行 no-op）。
6. **医学边界复核**：转正前规则/知识/Prompt 任何改动后，AI 任务 is_demo OR 规则实测仍为演示态；已发布报告内容逐字不变；`/admin/*` 无客户数据端点（OpenAPI 核对）。
7. **证据**：管理台四页截图晋升 `docs/design/exports/`（沿截图入库惯例）。

## 完成定义

[x] 已读现有源码并复用 deps/engine/search_service/audit/CLI（不重复造轮子）
[x] `require_admin` 依赖 + `/api/v1/admin/*` 路由骨架（TDD 门禁用例先 RED 后 GREEN）
[x] 迁移 0011（两新表+五加列——含 ai_analysis_tasks.prompt_versions 追溯列+prompt v1 灌入）+ dev 库执行成功（种子 2 行核对）
[x] 规则管理 API + 试算（TDD；三类参数化、版本 admin-{N}、同 code 单 active 原子、纯函数试算）
[x] 知识导入 API（分块 300~600/嵌入/扫描件 422/软下线）+ 转正台账（TDD；凭证必填 422、重复转正 409、同事务翻 is_demo+台账+审计）
[x] Prompt 管理 API + Provider DB 模板加载与兜底回退 + 试运行（TDD；不落任务表只写审计、任务落 prompt_versions）
[x] 前端路由守卫 + 四页面 + 侧栏分组 + `npm run build` 通过（vue-tsc 严格 0 错误）
[x] 全量回归 pytest **400/400 全绿**（365 既有 + 新增 35；带 WeasyPrint DYLD 变量）+ dev 库端到端实测（登录/门禁/四类接口/导入/试算/检索）+ 截图四张晋升 `docs/design/exports/admin*.png`
[x] `docs/workflow/current-status.md`、操作手册管理员段（第八章）、D14 已实现注记更新；遗留登记（正式 embedding 重嵌入入口、ECS 未同步部署、dev 冒烟残留）
[x] **公网同步部署（2026-11-20）**：ECS 迁移 0011 + 新镜像 + 验收 12 项全过（医生 403/掩码/种子/数据完好）；排障修复 pyproject httpx 误在 dev 分组（全量 400/400 复验）；admin/smoke_doctor 账号已建。遗留：smoke_doctor 保留、构建缓存 2.6G 可回收、demo_doctor 原密码不可考（详见 current-status 同日条目）
[x] 本轮停止（不自行推进下一卡）
