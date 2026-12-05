# 任务卡：Prompt-v3-tuning（三引擎 Prompt v3 调优 · 卡 C）

- 任务卡 ID／名称：Prompt-v3-tuning（卡 C）
- 起草日期／状态：2026-12-04 起草；**2026-12-04 用户审核通过——设计留白四项全部按默认取值**；**2026-12-04 批 1 部分完成并经用户审核提交（见验证结果）：枚举码 / 规则型引用 / Knowledge 覆盖与 supported 三条已达标；「三段零重试」未达标——模型执意填 `rule_refs`，三轮文本迭代不可收敛，结构性修法另卡；批 2（迁移种子）按卡文前置未满足不开，本卡暂停**
- 背景：卡 A 批 8 dev 真实验证（task #11，`knowledge_only` + 真实 DeepSeek，52 秒三段 `succeeded`）暴露两条只有真实链路才看得到的问题——①**三段首投全部被校验墙驳回、重试一次后通过**：State 首投两次（系统名写成中文「代谢系统」→ 枚举报错；改对枚举后把依据塞进 `rule_refs`（`"ref:1 代谢系统：…"`）且 `citation_ids` 为空 → 编排层墙驳回）、Decision 首投同类（`rule_refs: ["ref 2: …"]`）、Knowledge 首投只覆盖有结论系统（漏 18 个组合）；②**三篇规则型文档四段均未被引用**（74 条引用全为 `literature`）：模型首投其实想引规则块，被墙纠正后改引文献编号。根因在 Prompt / 工具说明 / 墙纠正文案三处措辞（见下盘点），不在墙与契约本身——墙按设计工作，结论接地且 ⊆ 可见集
- 业务场景与目标：让真实链路**首投即过墙**并**优先引用规则型材料**。三段 system 模板升 v3（模式无关：回切 `rule_corpus` 无需换 Prompt）；`search_knowledge` 工具说明列枚举码；墙纠正文案在知识模式下指明 `rule_refs` 须为空、依据走 `citation_ids`。**不改**契约 / 墙规则 / 护栏值 / 枚举 / 校验逻辑
- 对应登记：D13（Prompt 纳入「管理员上传即正式」：新建版本一律正式，迁移种 v3 `is_demo=false`）；D05 未决项（阈值表类规则型文档的医学口径仍待医学团队——Prompt 只引导「优先引用规则型材料」，**不替医学口径背书**）
- 前置：卡 A 全部关闭（批 8 提交 4a45d1f）；dev 库已在 0014；dev `.env` 已回到 `rule_corpus`（批 8 验证后改回）
- 已有代码（盘点 2026-12-04；路径省略 `backend/`）：
  - **Prompt** `app/ai/prompts.py`（173 行）：`FULL_STATE_SYSTEM` L21–40——JSON 形 `"system": str` **未列枚举码**；条款 2「rule_refs 只能引用上下文实际提供的规则码」**未说无规则码时必须为空数组**；条款 4「优先引用 kind=rule_state」为软倾向。`FULL_DECISION_SYSTEM` L46–74（JSON 形 `risk_code` 与契约一致；条款 4 同为软倾向）；`FULL_KNOWLEDGE_SYSTEM` L80–93——「只为待解释组合生成解释，每组合一条」**未强调条数等于组合数、不得省略无结论系统**。`FULL_PROMPTS` L98（六 key 代码默认）；`FULL_SYSTEM_PROMPTS` L108（迁移 0014 种子源）；`FULL_PROMPTS_V1` L166（v1 冻结，供 0012）
  - **Runner** `app/ai/pydantic_agent.py`：`search_knowledge(system: str)` L183——说明只写「读取指定系统的知识检索片段」，**未列枚举码**；未知系统名直接返回 `[]`（模型用中文名连查 8 次全空，浪费轮次）；Agent `retries=1` L125（框架内重试，与编排墙重试分层）
  - **墙** `app/ai/contracts.py`：`_issues_for_rule_refs` L178——知识模式下 `rule_codes` 为空集，文案「引用了装载规则码闭集之外的规则」（rule 模式概念）使模型把规则块编号一并回避；`validate_state` L187「有结论必有引用（citation_ids）」L214；`validate_knowledge`「恰好覆盖 supported 组合」。编排 `_run_stage_with_wall` L537：`feedback = "；".join(last_issues)` 作为重试纠正文案
  - **迁移**：`0014_knowledge_evidence` 种 v2 引 `FULL_SYSTEM_PROMPTS`（代码默认）；批 3 先例——改代码默认前先冻结旧文本（0012 改引 `FULL_PROMPTS_V1`），否则全新库会把新文本当旧版本种入
  - **受影响测试**：`test_ai_evidence_contracts.py` L198–218（v2 文本约束 / v1 冻结逐 key 不同 / `FULL_SYSTEM_PROMPTS` 键集）；`test_migration_0014.py` L159–173（v2 种子内容 = 代码默认 `FULL_SYSTEM_PROMPTS`）、L200–205（降级 v1 复活）；`test_admin_console.py` L65–99（种子：active 为 v2 且 = 代码默认）、L361 `test_ai_task_records_prompt_versions`（system key 2）；`test_deepseek_provider.py`（mock LLM，不依赖文本）
  - **dev 验证工具**：admin Prompt API（`POST /admin/prompts/{key}/versions` 新建草稿 / `/{version}/activate` 激活——新建即正式，无需迁移即可在 dev 验证文本）；批 8 只读核对脚本 `/tmp/hssm-dev/verify-e2e*.py`（临时）；`/tmp/hssm-pw/verify-dev-knowledge.mjs`
- 允许修改的范围：`app/ai/prompts.py`（三 `*_system` 文本、冻结 `FULL_PROMPTS_V2`、`FULL_SYSTEM_PROMPTS` 指向 v3）；`app/ai/pydantic_agent.py`（仅 `search_knowledge` 说明与未知系统提示）；`app/ai/contracts.py`（仅 `_issues_for_rule_refs` 文案分支，规则不动）；`migrations/versions/0014_*.py`（导入来源改引 `FULL_PROMPTS_V2`）与新 `0015_prompt_v3.py`；`tests/`；dev 临时脚本不入库；文档：本卡、`current-status.md`、`blockers-and-dependencies.md` D13 注记
- 明确不做／禁止改动：不改契约字段 / 枚举 / 墙规则 / 重试次数 / `ALLOWED_TOOLS` / 轮次与 token 护栏 / `temperature`；不做引用类型硬校验（卡 A 已否：子类间跨类引用医学上合法，墙只认编号闭集）；不改三个 `*_user` 模板（v1 继续用，不发新版本）；不在 Prompt 里宣称规则型文档「权威」或替医学口径背书（D05）；不动 `ScriptedDemoRunner`（测试基线与 Prompt 文本无关）；v3 文本未在 dev 达标前**不写迁移种子**
- 设计留白的默认取值（审核可逐条否决）：
  1. **交付形态 A：迁移种子**——`0015_prompt_v3`（revision id 14 字符）种三 `*_system` key **v3 active `is_demo=false` / v2 retired**（降级：删 v3、v2 复活 active）；`0014` 改引冻结的 `FULL_PROMPTS_V2`（导入来源变更、种子内容逐字不变，沿 0012→V1 先例，可否决）；代码默认 = v3。否决 B（仅 admin 手工建 v3、无迁移）：全新库会把 v2 种为 active，「DB 唯一事实源」口径退回。**升级假设如实**：dev / ECS 三 key 仅有种子行——dev 验证产生的 v3 行在批 2 升级前硬删（与种子同文本，审计留痕保留），ECS 升级时核对
  2. **范围 = 文本 + 工具说明 + 墙纠正文案**（推荐）：三处同根因、改动均为措辞级；否决「只改 Prompt」——墙纠正文案是规则块被回避的直接机制，不改则首投被驳回后仍会丢规则块
  3. **验收口径**：dev 真实 DeepSeek **连续两次运行**——(a) 三段**零重试**（`ai_agent_steps` 各段 turn 单调递增，无回退）；(b) 有结论的 State 条目各 ≥1 条 `rule_state` 引用、assessed 风险 ≥1 条 `rule_risk`、recommended 干预类别 ≥1 条 `rule_intervention`（Knowledge 可含 `rule_*`）；(c) 既有墙不变量全对（批 8 核对脚本口径）；(d) token < 400k。未达标如实记录，文本再迭代（dev 上 v3 未激活前可反复建草稿；激活后改文本 = 新版本号，不计入本卡种子版本）
  4. **合成验证文档措辞**：标题仍标「验证用·合成」，**正文不再自述「不含真实医学口径」**（批 8 的自述很可能被模型当作非权威材料）；验证后软下线
- 建议实施顺序（一批一验收，批间停下给摘要待审核）：
  1. **文本与接线 + dev 验收**：`prompts.py`——v3 三段 system（State：列八枚举码且「不得用中文名」、无规则码时 `rule_refs` 须为空数组、有结论优先引 `rule_state`；Decision：同上 + 风险 / 干预类别级引用说明 + 优先引对应子类；Knowledge：条数等于待解释组合数、含未评估系统、可引规则型材料）；冻结 `FULL_PROMPTS_V2`（当前 v2 原文逐字），`FULL_SYSTEM_PROMPTS` 指向 v3；`pydantic_agent.search_knowledge` 说明列枚举码 + 未知系统返回提示串（合法值行为不变）；`contracts._issues_for_rule_refs` 知识模式分支文案（`rule_codes` 为空时：「本段未提供规则码，rule_refs 须为空数组；依据编号请填入 citation_ids（依据材料编号，含规则型材料与文献）」，rule 模式文案逐字不变）。TDD：v3 文本约束（枚举码 / 空数组条款 / 覆盖条款 / 倾向条款 / 模式无关）、V2 冻结逐 key 不同、工具说明、墙文案分支。dev：`.env` 切 `knowledge_only` / top_k 8 → admin API 为三 key 新建 v3 并激活 → 上传三子类合成文档（新措辞）→ 真实运行 ×2 → 按验收口径核对 → 记录 → 文档软下线；`.env` 改回。v3 在 dev 保持 active 至批 2
  2. **迁移 + 文档**：硬删 dev 验证用 v3 行 → `0015_prompt_v3`（种子 = 定稿文本）+ `0014` 改引 `FULL_PROMPTS_V2` → 迁移测试（独立 schema：升级 v3 active 正式且内容 = 代码默认 / v2 retired；降级 v2 复活）→ 更新 `test_migration_0014`（v2 种子 = `FULL_PROMPTS_V2`、head 后 v2 retired）、`test_admin_console`（active 为 v3）、`test_ai_task_records_prompt_versions`（system key 3）、`test_ai_evidence_contracts`（v3 约束 + V2 冻结）→ dev `alembic upgrade head` 核对 → blockers D13 注记 + `current-status.md` + 本卡
- 输入与输出（示例合成）：输入 = 三子类合成规则型文档（正文无自述）+ 案例 13 指标；输出 = `ai_agent_steps` 三段 turn 单调（零重试）、`state_citations` / `risk_citations` / `intervention_results.citations` 各含对应子类 `rule_*` 引用、`prompt_versions` 记 3
- API／数据表／迁移影响：无新端点；`prompt_templates` 三 `*_system` key 增 v3 行（active `is_demo=false`）、v2 置 retired；迁移 `0015_prompt_v3`（down_revision=`0014_knowledge_evidence`）；`0014` 导入来源变更（种子内容不变）
- 医学规则、引用和审核门禁：Prompt 为指令文本不含医学结论，禁词 / 契约墙 / 引用接地在代码层不随模板可改（D13 政策依据不变）；本卡只改引导措辞，墙规则、重试次数、工具只读、医生审核全部不动；规则型文档的医学口径仍待医学团队（D05），Prompt 倾向性引导不构成背书

## 可复现验收用例

1. 文本约束（离线 TDD）：v3 三段 system 含八枚举码、「rule_refs 须为空数组」条款、「条数等于待解释组合数」条款、对应子类倾向条款，且不含禁词；`FULL_PROMPTS_V2` 与 v3 逐 key 不同、与 0014 种子逐字相同；`search_knowledge` 说明含枚举码；`_issues_for_rule_refs` 在 `rule_codes` 为空时返回指明 `citation_ids` 通路的文案、非空时文案逐字不变
2. dev 真实链路（DeepSeek）：连续两次运行三段零重试；State 有结论条目 / assessed 风险 / recommended 干预类别各 ≥1 条对应子类 `rule_*` 引用；墙不变量（引用 ⊆ 可见集、`hit_rule_codes` 恒空、supported 必引）全对；token < 400k；`prompt_versions` 三 system key = 3
3. 迁移：0015 升级 / 降级于独立 schema 真实 alembic 通过；升级后 v3 active 正式且内容 = 代码默认、v2 retired；降级后 v2 复活 active（仍正式）、v3 行消失；0014 在全新库种 v2 = `FULL_PROMPTS_V2`
4. 回归：默认 `rule_corpus` 下全量 pytest 基线 584 + 新增全绿；既有墙文案测试在 rule 模式逐字不变

## 完成定义
[x] 读过现有源码且沿 0012→V1 冻结先例，避免双真相源（v2 原文冻结、0014 种子源名称与文本不变）
[ ] v3 文本 / 工具说明 / 墙纠正文案实际可用（dev 真实链路两次达标）——**部分**：规则型引用 / 枚举码 / Knowledge 达标，零重试未达标（见批 1）
[ ] 迁移 0015 测试库通过（升级 + 回滚；revision id ≤32 字符；v3 / v2 状态往返）——未开（前置未满足）
[ ] 相关 pytest 实际运行并有结果（TDD 先 RED 后 GREEN + 全量基线 584 + 新增）——TDD 与定向回归已跑；全量基线随批 2 一次跑
[ ] dev 库：admin 建 v3 验证 → 硬删验证行 → `alembic upgrade head` → v3 active 且任务 `prompt_versions` 记 3——验证行 v3 / v4 待批 2 硬删；升级未做
[x] 安全和医学边界复核（墙规则 / 重试 / 工具只读不动；Prompt 不替医学口径背书——文本不宣称「权威」，测试锁定）
[ ] 文档：`current-status.md`、本卡验证结果、blockers D13 实施注记——前两项已做，D13 注记随批 2
[x] 本轮停止，发版（迁移 0012～0015 + env + redis AOF）不自动开工

## 验证结果

### 批 1 · 文本与接线 + dev 验收（2026-12-04；部分完成——规则型引用已达标、零重试未达标；已审核提交）

- **实现（后端 3 改 + 测试 1 新 1 改）**：`prompts.py`——三段 system 升 v3 为代码默认：State 列八枚举码且「不得用中文名」、引用接地条款前置、「未提供规则码时 rule_refs 必须为空数组」、有结论优先引 `rule_state`；Decision 同上 + 类别级引用说明 + 优先引 `rule_risk` / `rule_intervention`；Knowledge 条数等于待解释组合数、含未评估系统、`evidence_status` 一律 supported、可引规则型材料；两段 JSON 示例 `rule_refs` 改 `[]`。**冻结 v2 原文为 `_V2_*`**：`FULL_SYSTEM_PROMPTS`（0014 种子源）名称与文本均不变——**偏离卡文（更保守，可否决）**：卡文原定「0014 改引 `FULL_PROMPTS_V2`」，实际 0014 无需任何改动；新 `FULL_PROMPTS_V2`（六 key）与 `FULL_SYSTEM_PROMPTS_V3`（0015 种子源，待批 2）。`pydantic_agent.search_knowledge`：说明列枚举码、未知系统返回提示串（合法值行为不变）。`contracts._issues_for_rule_refs`：`rule_codes` 为空时文案改「本段未提供规则码，rule_refs 须为空数组；依据编号请填入 citation_ids」（rule 模式文案逐字不变，规则不动）。测试：新 `test_prompt_v3.py` 10 条，`test_ai_evidence_contracts` 两条 v2 命名改 current。
- **离线验证**：TDD RED 7 / 10（3 过为 v2 已满足的特征化：子类倾向 / 模式无关 / rule 模式文案）→ GREEN 25 / 25；定向回归 14 文件 152 / 152（迭代前）、文本迭代后 8 文件 94 / 94（迁移种子 / admin / 契约 / 编排 / Provider）。全量基线随批 2。
- **dev 真实验收（4 轮；`.env` 切 `knowledge_only` / 8；Prompt 经 admin API 新建并激活，走「新建即正式」真实路径；合成文档正文不自述非医学口径）**：
  - task #12（v3 首版文本，现 dev v3 行）succeeded 107s / 33.2k token：枚举码 ✓、State 引 `rule_state` ✓（`knowledge_version` 含 `verify-rules-2`）；三段首投仍被拒——State `rule_refs: ["rule_state:代谢系统-…"]`、Decision `["ref 2:高尿酸血症风险（HUA）"]`、Knowledge 按首版「未评估系统应说明无数据」填了 `evidence_status: insufficient`（墙：LLM 段只允许 supported）。
  - 文本迭代（引用条款前置 + JSON 示例 `[]` + Knowledge「一律 supported」）→ dev 建 v4 激活（现 dev v4 行 active）。
  - task #13：**failed `Request timed out`——State 段首请求，DeepSeek 侧不稳（worker 日志多次 `Retrying request`），墙未介入**。
  - task #14（v4）succeeded 124s / 51.6k：规则型引用达标（State 有结论条目各含 `rule_state`、Risk assessed 各含 `rule_risk`）、Knowledge 全 supported；**State / Decision 首投仍被拒**——`rule_refs` 分别填 `["1"]`（引用编号当字符串）与 `["血脂异常风险（DLP）"]`；Knowledge 首投亦一轮被拒、**原因不可还原**（`ai_agent_steps.action` 2000 字符截断、墙不记日志）。
- **结论（如实）**：卡 A 批 8 三条发现中，**枚举码 / 规则型引用 / Knowledge 覆盖与 supported 已达标**；「三段零重试」**未达标**——模型只要看到输出 schema 里的 `rule_refs` 字段就当作必填（三轮三种填法；v3 / v4 文本两处明文禁止 + 示例 `[]` 均无效），**文本迭代不可收敛**，需结构性修法：知识模式下 LLM 输出 schema 去掉 `rule_refs`（多余字段忽略；契约类与墙不动）；Knowledge 首投被拒原因需墙记一行日志才能诊断。**用户 2026-12-04 拍板：按现状登记提交，批 2 不开，本卡暂停。**
- **dev 现状**：验证文档 17–19 已软下线；`.env` 已改回 `rule_corpus`；三 key 为 **v4 active（admin 新建、正式）**、v3 retired、v2 retired——日后批 2 启动须先硬删 v3 / v4 行再跑迁移（否则种子 v3 与存量撞 active）。案例 13 保留 #12 / #14 结果。
- **顺手观察（未修）**：`pydantic_agent.py:153` `PydanticAIDeprecationWarning: usage`（worker 日志既有告警）。
- **修改文件**：`app/ai/{prompts,pydantic_agent,contracts}.py`；新 `tests/test_prompt_v3.py`，改 `test_ai_evidence_contracts.py`；文档 2。
- **下一建议**：另立小卡「知识模式输出 schema 收窄 + 墙驳回日志」（schema 可离线 TDD；dev 验收两次零重试）；达标后回本卡批 2（0015 种子 = 定稿文本、dev 硬删 v3 / v4 行、既有断言更新）。

## 2026-12-05 更新：线上因 v2 缺条款致专业解读段失败——已手工切 v3（待用户审核登记）

- **现象**：线上（ECS 内测环境，`rule_corpus` + DeepSeek）首次三引擎分析（任务 #10）在 knowledge 段两投均被墙驳回——模型对四格填 `insufficient` 无引用；线上激活的是迁移 0014 种下的 **v2**（数据库有激活行时优先于代码默认 v3），而「evidence_status 一律填 supported」条款只在 v3。dev 能过是因为 dev 库里激活的是 12-04 手工建的 v4。
- **处置（A2，用户 2026-12-05 批准）**：容器内用 `prompt_service.create_version` + `activate` 为三段 `*_system` 新建 **v3（= 代码默认原文，逐字节核对一致）并激活**，v2 / v1 退役；写入前备份 `~/hssm-prompt_templates-pre-v3-20261205.csv`；重试任务 #10 **succeeded**（24 格全部 supported 带引用；state 首投即过、decision 与 knowledge 各重试一次后过——「零重试」仍未达标）。
- **对本卡的影响**：线上现状与 dev 同形——三 key 各有手工激活的 v3 行（线上）/ v3–v4 行（dev）。**日后批 2 迁移种子须先处理存量行**（两环境都要硬删手工行再迁移，否则种子 v3 与存量撞 active / 唯一约束）。
- **结构性后续**：另立卡 `docs/tasks/Knowledge-wall-fallback.md`（专业解读段「证据不足」回落 + 墙驳回日志，待用户审核）。
