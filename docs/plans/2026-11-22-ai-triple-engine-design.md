# 三引擎 AI 分析（AI-triple-engine）设计定稿

- 日期：2026-11-22
- 状态：设计定稿（brainstorming 十项拍板完成，经用户逐项确认）；工程未开工
- 关联登记：blockers D13（方向二·凭证待补）、D15（评分突破）、D16（Agent 框架）、D11（外发范围更新）；AGENTS.md 二条款修订
- 关联任务卡：`docs/tasks/AI-triple-engine.md`（卡 1 后端，本设计覆盖）；前端卡 2「AI-analysis-page」另起
- 原型：hssm-v1.pen P16「AI 分析结果」帧（x=10710/y=1980），导出 `docs/design/exports/P16-ai-analysis.png`

## 一、背景与十项拍板

业务方沟通结论：State Engine / Knowledge Engine / Decision Engine 全部通过 AI 实现，一次 AI 分析同时产出三类内容。此为 D13（2026-10-25 登记「系统总览 AI 参与判定」）待业务方回答的方向性答复，范围比 D13 原始设想（仅系统总览双通道）更大，波及 G4/G5/G6/G7/G8 全链路。

Brainstorming 十项拍板（2026-11-22，用户逐项确认）：

1. **方向二：LLM 自主推导三类结论**。D13 红线冲突路径正式选定；转正前置 = **业务方新版 PRD 交付**（2026-11-22 追加拍板：取消三凭证复合门槛，由新版 PRD 单一前置吸收；必含条款清单见 `docs/workflow/prd-revision-checklist.md`），交付前全链路 is_demo 演示态，开发不受阻。
2. **AI 替换规则引擎**：一次 AI 分析成为唯一分析入口；旧三步计算端点退役。
3. **规则资产转为 AI 参考语料**：三张规则表序列化进 RAG 上下文，AI 引用规则码，服务端校验码在装载集内（防编造）；admin 规则管理页继续维护（版本化机制不变）。
4. **Knowledge Engine 输出 = 结论依据与解释**：现 G5 知识检索 + G6 AI 解释的角色合并进一次分析，解释对象从「规则引擎的结论」变为「同次 AI 产出的 State/Decision 结论」。
5. **输入范围**：已确认标准化指标 + OCR 留痕文字描述 + 客户基本信息（性别/年龄，不含姓名手机号）。叙述性内容首次参与分析；D11 外发范围登记同步更新。
6. **医生流沿用**：AI 三类结论直接落库为有效结论（等位原规则引擎产出，写 algorithm 侧），医生在报告审核环节覆盖（doctor_final_* 分存机制不动）；「分块确认门禁」方案被否。
7. **健康评分 = 代码公式确定性推导，LLM 不打分**：分数属结构化医学结论数值形态，LLM 给分不可复算不可测试锁定；公式版本化常量（演示公式 v1），同结论必同分，随任务 is_demo 传播。PRD V1 排除项「健康 0～100 分数」有意最小突破，登记 D15。
8. **风险等级两级扩四级**：`no_elevation / low / moderate / high`；拒答四态不变；等级阈值未经医学确认前演示态口径（登记 D13 更新）。旧值 `elevated` 迁移映射 `high`。
9. **编排 = 阶段化 agent（方案二）+ Pydantic AI 框架**：用户拍板放开 Agent 框架（AGENTS.md 二修订 + 登记 D16）、医学红线全维持不降（校验墙/拒答/追溯/医生审核四层逐项确认）。一次任务、三段顺序调用（State → Decision → Knowledge），阶段内 agent 自主使用只读工具；「全 agentic 单循环」因单次输出体量截断风险被否。
10. **前端单页五 Tab**：指标 / 八大系统 / 疾病风险 / 专业解读 / 结构化干预。「AI 分析解读」更名「专业分析解读」（Tab 名「专业解读」），为 AI 最终输出**只读**——采纳/存疑/编辑处置操作移除，`ai_analysis_versions` 医生编辑层退役，G10 发布门禁相应简化（「AI 解读须处置」项消失；报告级审核发布流程原样保留，硬红线「报告发布必经医生审核」不动）。

## 二、总体架构

```
前端「AI 分析」按钮（一个动作，P16 单页）
        │
        ▼
POST /api/v1/cases/{id}/ai-analysis   ← 新统一入口（Dramatiq 异步）
        ▼
┌─ full_analysis 任务（worker 内，阶段化 agent 编排）─────────────┐
│ ① 输入组装：指标+文字描述+性别/年龄 → input_snapshot 全量快照     │
│ ② 语料装载：规则全量序列化（确定性）+ 知识向量检索（自适应多次）   │
│ ③ 阶段 1 State → 阶段 2 Decision → 阶段 3 Knowledge            │
│    （每阶段 agent 循环：think → 只读工具 → submit_xxx 分段提交）  │
│ ④ 逐段契约校验（枚举/条数/引用闭集/必填互斥/禁词/拒答红线）      │
│ ⑤ 评分：compute_score 从已提交结论确定性推导（参数服务端钉死）   │
│ ⑥ 落库：四张结果表 + 解释引用 + 轨迹 + 任务快照（校验全过后）    │
└────────────────────────────────────────────────────────────┘
```

关键原则：**AI 结论复用既有四张结果表**（加 `source='ai'` + `ai_task_id` 列），报告生成（G10）、医生覆盖、前端视图取数链路零改动——改动收敛在「谁写表」。规则引擎代码保留（admin 试算依赖纯函数引擎），主链路不再调用。

## 三、语料装载与输入

- **规则语料：全量装载**。不向量化——active 规则共 40 组量级可控，每条序列化为文本块（规则码/名称/条件原文 JSON/结论/版本/is_demo）进上下文。引用规则码经服务端闭集校验，医生可按码回查 admin 规则原文。升级条件：规则库约 100 组或 token 成本显著时改按输入系统/指标定向选取。
- **知识语料：既有向量 RAG 原样复用**（pgvector 检索 + citation_snapshot 服务端构造，LLM 只见编号）。
- **is_demo OR 链扩展第三项**：任务 is_demo = Provider 演示 OR 引用知识演示 OR **引用规则演示**。
- **调用形态**：一次任务三段顺序调用（非字面单次调用）——三段全部内容估计 8k~15k 输出 token，单次调用截断风险真实存在；三段各有界输出、独立校验、失败可单段重试。「一次 AI 分析」任务级成立。
- **Prompt 模板**：三组 template key（沿 admin console 版本化/试运行/代码默认兜底机制）；禁词与完整性校验留代码层不随模板可改。

## 四、三段输出契约（真实枚举）

**段 1 State**（恰好 8 条，八系统不重不漏；系统枚举 liver/vascular/gut/metabolic/immune/endocrine/nerve/musculoskeletal）：

| 字段 | 含义 | 约束 |
|---|---|---|
| `system` | 系统码 | 八枚举 |
| `state` | 四级状态 | stable/subhealth/risk/imbalance，或 null=无法评估 |
| `rule_refs` | 依据规则码 | ⊆ 本次装载 active 规则码闭集 |
| `unassessed_reason` | 无法评估原因码 | state=null 时必填，非空时必须为空 |

**段 2 Decision**：

risks（白名单每类恰好一条）：`risk_code` ⊆ risk_definitions 白名单；`status` ∈ assessed / evidence_insufficient / unable_to_determine / need_further_examination / need_doctor_review（后四为拒答态，无依据必须拒答）；`level` ∈ **no_elevation / low / moderate / high**（本次扩展）；`explanation` 自由文本过禁词；`rule_refs` 闭集校验。

interventions（五类恰好各一条）：`category` ∈ clinical/lifestyle/nutrition/physical_recovery/precision_antiaging；`status` ∈ recommended / no_recommendation；`empty_reason` ∈ no_match / contraindicated_all / conflict_filtered_all / whitelist_not_delivered；`items[]` 含 title/content/reason/priority（priority ∈ priority优先/recommended建议/optional可选）。

**段 3 Knowledge**（恰好 24 条 = 8 系统 × 3 维；dimension ∈ clinical/functional/longevity）：

| 字段 | 含义 | 约束 |
|---|---|---|
| `evidence_status` | 证据状态 | supported / insufficient |
| `content` | 解释正文（面向医生） | 过禁词校验 |
| `citation_ids` | 知识片段编号 | ⊆ 引用快照编号闭集，服务端还原完整引用 |

无检索依据的系统-维度固定输出 insufficient 文案**不经 LLM**（沿 G6 先例）。

**共性**：结构字段全机器校验；违规带校验错误重试一次 → 仍败任务 failed（诚实失败不静默降级）。

## 五、落库与迁移（alembic 0012）

- `ai_analysis_tasks` 加列：`analysis_type`（explanation/full_analysis）、`input_snapshot`、`raw_state`/`raw_decision`/`raw_knowledge`、`score`、token 用量。
- 新表 `ai_agent_steps`：轨迹逐轮留痕（task_id, stage, turn, thought, action, observation），独立表防任务行膨胀。
- 三张结果表（system_state_results / risk_results / intervention_results）各加 `source`（rule/ai）+ `ai_task_id`；`system_state_results` 补 `is_demo` 列（另两张已有）。
- `risk_results.level` 旧值 `elevated` → `high` 一次性数据映射。
- `prompt_templates` 灌三组新 key v1 种子（沿 deepseek 模板先例）。

**新追溯四要素**（替代规则码级追溯）：输入快照 + 完整轨迹 + 三段原始输出 + 模型/Prompt 版本——**可回放、不可复算**（D13 如实登记）。

## 六、校验与红线（全部维持不降）

**A. Agent 护栏（过程层）**：
- 工具白名单全只读/纯函数：`search_knowledge` / `load_rules` / `get_case_context` / `compute_score` / `submit_state` / `submit_decision` / `submit_knowledge`——agent 无写库能力，落库统一在全部校验后由流水线执行。
- 资源上限：每阶段轮次上限（暂定 16）、单任务 token 预算、wall-clock 超时；超限 failed 如实记录。
- 轨迹留痕：每轮 thought/action/observation 落 `ai_agent_steps`。
- `compute_score` 参数钉死：服务端从已提交结论构造，不采信 agent 传参。
- 注入面：知识/规则文本可能夹带诱导指令——工具全只读 + 校验墙兜底，最大伤害=任务失败。

**B. 输出校验墙（红线层，编排无关）**：
1. 结构校验：枚举值 / 恰好条数（8 状态、24 解释、白名单风险数、5 干预）/ 引用闭集 / 必填互斥。
2. 拒答红线：无依据必须 unassessed/insufficient/拒答态；无白名单必须 no_recommendation——宁可空态不出野结论。
3. 禁词校验（确诊/概率/治愈/疗效保证/必然）：代码层，不随 Prompt 模板可改。
4. 违规处理：重试一次 → 仍败 failed。

**C. is_demo 与报告门禁传播**：结论行与评分随任务 is_demo；报告维持现有行为——演示态不拦发布但如实带演示标注。G10 门禁判据更新：指标校验完成 + full_analysis 成功（原「分步计算完成 + AI 解读已处置」退役）；报告级审核发布流程（审核意见必填、发布人留痕）原样保留。

## 七、框架选型与工程边界

- **Pydantic AI**（D16 白名单）：技术栈 FastAPI + Pydantic v2 原生；工具定义类型标注、结构化输出 Pydantic 模型直连三段契约、循环控制干净。否 LangGraph（重、多 agent 图、单人维护负担）。
- AGENTS.md 二修订：「模块化单体，不引入微服务、Kubernetes；允许经登记引入最小 Agent 框架用于分析编排层（白名单：Pydantic AI，登记 D16）」。
- 升级条件：多 agent 协作/复杂图编排时重新评估白名单。

## 八、前端设计（P16 原型，归卡 2）

- 路由 `/ai-analysis`，Tab 走 query 参数（`?tab=`）；侧栏「AI 辅助分析」5 项 → 1 项。
- 页头：案例选择器 + 「AI 分析」主按钮（三阶段进度态）+ 演示标注；信息条：模型/Prompt 版本/时间/「结论由 AI 产生，须经医生审核」。
- 五 Tab：**指标**（G9 异常指标标记原样迁入，指标层规则机制不动）/ **八大系统**（评分卡 + 八系统状态卡，AI 来源标注）/ **疾病风险**（白名单列表，四级标签）/ **专业解读**（24 条解释 + 引用折叠，**只读无医生操作**）/ **结构化干预**（五类建议 + 空态原因）。
- 健康评分卡：分数 + 等级 tag + 四段色带 + 结论分布 + 公式说明（演示公式 v1）。
- 旧五路由退役/重定向；跨页案例保持（caseContext）与报告预览/发布页不受影响。
- 其余四 Tab 内容复用既有页面设计（P13/P12/P08/P09），实现时迁入 Tab 容器。

## 九、API 变更

| 动作 | 端点 | 说明 |
|---|---|---|
| 新增 | `POST /api/v1/cases/{id}/ai-analysis` | 创建 full_analysis 任务 |
| 扩展 | 任务查询端点 | `analysis_type` + 三阶段进度 |
| 退役 | `POST /state/calculate` 等 3 个 | 返回 410；引擎代码保留（admin 试算） |
| 零改动 | 三张结论表与解释的全部 GET | 前端取数链路原样工作 |

## 十、旧资产与测试处置

- 规则引擎代码保留（admin 试算依赖），主链路不再调用。
- 测试四类处置：①引擎纯函数单测保留；②驱动旧 calculate 的集成测试改写为新端点 + 脚本化 mock provider（local_demo 扩展可编排轨迹，conftest 钉 provider 先例）；③新增——agent 护栏（轮次/预算/白名单/轨迹）、三段契约校验（枚举/条数/闭集/禁词/拒答）、评分公式、注入防御；④报告与门禁测试数据来源换 mock full_analysis。

## 十一、验收口径（核心用例）

1. 端到端：mock provider 跑通 full_analysis → 四表落库（source='ai'、is_demo 传播）+ 评分正确。
2. 契约对抗：枚举越界/条数不符/引用编造/必填缺失 → 重试 → failed。
3. 拒答红线：无肝功能输入 → 肝脏 unassessed；无白名单 → 补剂类 no_recommendation。
4. 禁词：违规文本 → failed（改 Prompt 模板不可绕过）。
5. 护栏：轮次/token 超限 → failed 如实记录；白名单外调用拒绝；轨迹可回放。
6. 评分：同结论同分；公式版本留痕；随任务演示态。
7. is_demo OR 链：真实 provider + 演示知识/规则 → 任务演示态。
8. 旧端点 410；GET 零改动；报告门禁新判据生效。
9. 迁移 0012 可升级可回滚（含 elevated→high）。
10. dev 库真实 DeepSeek 全链路一次 + 截图晋升 exports。

## 十二、登记与基线关系汇总

| 登记 | 动作 | 要点 |
|---|---|---|
| D13 | 状态重大更新 | 方向已定（十项拍板+门槛调整）；转正前置=业务方新版 PRD 交付（三凭证由其吸收，清单见 `docs/workflow/prd-revision-checklist.md`）；转正风险如实登记（轨迹不可复算/解读处置移除/医生流报告级） |
| D15 | 新增 | 评分 vs PRD 排除项有意最小突破；公式确定性推导；升级条件三项 |
| D16 | 新增 | Agent 框架放开 + AGENTS.md 二修订；白名单 Pydantic AI；边界=编排层 |
| D11 | 范围更新登记 | 外发新增：文字描述/性别年龄/规则全文/轨迹上下文；法域确认按全量清单核对 |
| AGENTS.md 二 | 条款修订 | 允许经登记的最小 Agent 框架（仓库自维护文件，直接改+本设计留决策痕） |

医学红线降低议题（校验墙/追溯/拒答/医生审核四层）经逐层分析后**用户拍板全部维持不降**；B4（医生审核自动化）涉 SaMD 监管定性风险明确不做。

## 十三、任务卡拆分

- **卡 1 `AI-triple-engine`（后端，本设计）**：编排 + 契约 + 校验 + 落库 + 评分 + 迁移 0012 + 旧端点退役 + 测试。完成后系统即刻可端到端——旧五页读同一批表自动显示 AI 结论。
- **卡 2 `AI-analysis-page`（前端）**：单页五 Tab + 入口整合 + 旧路由退役。按需另起，严格一次一张。
