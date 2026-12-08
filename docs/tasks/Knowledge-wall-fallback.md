# 任务卡：Knowledge-wall-fallback（专业解读段「证据不足」回落 + 校验墙驳回日志）

- 任务卡 ID／名称：Knowledge-wall-fallback
- 起草日期／状态：2026-12-05 起草；**2026-12-06 用户审核通过——设计留白三项全部按默认取值**；工程开工，批 1（墙驳回日志）进行中
- 背景：2026-12-05 线上（ECS 内测环境）首次跑三引擎 AI 分析（任务 #10，案例 11，`rule_corpus` + DeepSeek），在 knowledge 段两投均被校验墙驳回、任务失败：模型对 gut / immune / musculoskeletal / nerve × longevity 四格填 `insufficient` 且无引用，而墙要求「有检索依据的组合必须 `supported` 且带引用」。根因三层——线上激活的是 v2 提示词（缺「一律填 supported」条款）、线上知识库只有 12 篇演示合成文档且无长寿医学角度内容、词面嵌入 + 阈值 0.1 让弱相关文献都算「有依据」。**当日处置**：线上三段 `*_system` 提示词手工切 v3（代码默认原文）并激活，重试成功（24 格全部 `supported` 带引用；state 首投即过、decision 与 knowledge 各重试一次后过）。该处置是靠提示词让模型对弱依据也写「有依据」，本卡处理其背后的结构性问题。
- 业务场景与目标：①**专业解读段「证据不足」回落**——模型对「有检索依据」的格子明确判定证据不足（`evidence_status ≠ supported` 且无引用）或整格缺失时，不判整个任务失败，改由服务端填充既有的固定「证据不足」文案（其余格子照常产出）；②**校验墙驳回日志**——每次驳回的完整问题清单落库，失败可从数据直接还原原因（现状：轨迹 `action` 截断 2000 字、墙本身不记日志，每次都要翻库推测）；③（登记不改）规则模式检索阈值 `KNOWLEDGE_MIN_SCORE=0.1` + `local_hash` 让弱相关文献都进入「有依据」集合——留给知识库依据模式 / 正式知识源（D05）到位后另议。
- 当前关卡与前置能力：后端纯逻辑改动，无迁移、无接口变更；前置 = 卡 C 批 1 已提交（v3 为代码默认）。dev 四件套可用；dev 提示词三 key 为 v4 active（admin 新建）。
- 已有代码（盘点 2026-12-05；`backend/app/ai/`）：
  - 校验墙 `contracts.py` `validate_knowledge` L306–345：重复组合 / 越权组合 / 缺失组合 / `evidence_status != supported` / 引用闭集之外 / 无引用 / 空 content 七类问题，任一即 `ContractError`
  - 段执行 `orchestrator.py` `_run_stage_with_wall` L525–585：两投，首投问题清单拼成 `feedback` 传给第二投，仍败抛 `OrchestratorError`；每投步骤经 `_persist_steps` 落 `ai_agent_steps`（`action` 截断 2000 字）
  - 「有检索依据的组合」= `supported_pairs`（L396：某系统检索到 ≥1 条文献 → 其三个维度全算）
  - 服务端固定「证据不足」文案：无检索依据的组合现由编排层在 LLM 输出之外补齐（专业解读页显示「证据不足」）
- 允许修改的范围：`app/ai/contracts.py`（`validate_knowledge` 增加分级返回或新增「可回落问题」判定）、`app/ai/orchestrator.py`（knowledge 段墙后回落 + 驳回日志落库）、`tests/`（契约与编排测试）、`app/schemas`（如结果需标注回落来源则加字段，默认不加）；文档：本卡、`current-status.md`、医生手册第 6 步（专业解读说明「证据不足」的一句，如措辞需同步）
- 明确不做／禁止改动：**State / Decision 两段的墙规则不动**（风险等级、干预结论不得回落）；禁词校验、引用闭集校验、组合越权校验不动——回落只针对「模型自己说没依据」这一类；不改重试次数（仍两投）；不改检索与 Prompt；回落文案沿用服务端既有固定文案，**不新增任何医学结论**；不动 admin、H5、报告模板
- 输入与输出（示例合成）：输入 = 单测用夹具构造 knowledge 段输出（含「insufficient 且无引用」格 / 整格缺失 / 引用闭集之外 / 禁词）+ dev 真实链路一次；输出 = 任务 `succeeded`、该格为固定文案、其余格正常；墙驳回日志行可在 `ai_agent_steps` 查到完整问题清单
- API／数据表／迁移影响：无新端点、无迁移（复用 `ai_agent_steps` 的 `observation` 列存驳回清单；`action` 列 2000 字截断不动）
- 异步或外部系统依赖：无
- 医学规则、引用和审核门禁：回落方向是**更保守**的（模型说没依据 → 页面显示证据不足，不产生任何表述）；仍须整任务失败的只剩「越权 / 闭集外引用 / supported 无引用 / 空内容 / 禁词」——这些是编造或越界迹象。医生审核与发布门禁不变；演示态标注不变。
- 设计留白的默认取值（审核可逐条否决）：
  1. **回落范围**：显式 `evidence_status ≠ supported` 且无引用的格子 **与** 整格缺失都回落固定文案（缺失等于模型没下结论，同样保守）；`supported` 却无引用**仍判失败**（声称有依据却拿不出引用是编造迹象）
  2. **回落时机**：首投即回落，不再为这类问题消耗第二次 LLM 调用；第二投只留给「越权 / 闭集外 / 无引用 / 空内容 / 禁词」
  3. **日志形态**：驳回时在 `ai_agent_steps` 追加一行（`stage` 同段、`action='wall_rejected'`、`observation` 存完整问题清单 JSON、`turn` 取被驳回那投的编号）；三段通用（State / Decision 的驳回也一并落库，只记日志不改行为）
- 建议实施顺序（一批一验收）：
  1. **墙驳回日志**（零行为变化）：三段驳回均落库；TDD；dev 真实链路跑一次确认可从库里读出驳回原因。验证：定向 pytest + dev DeepSeek 一次
  2. **知识段回落**：`validate_knowledge` 区分「可回落」与「必须失败」；编排层对可回落格子填固定文案、首投即过；TDD 先 RED 后 GREEN。验证：pytest 定向 + 全量（约 24 分钟）+ dev 真实链路（用 `local_demo` / 弱依据夹具复现回落形态）+ Playwright 专业解读 Tab（回落格显示「证据不足」）
  3. 文档：本卡、状态文档、手册一句
- 验证结果（每批记录真实命令与结果，未跑不得写通过）：
  - **批 1 墙驳回日志（2026-12-06；完成，已审核提交）**
    - 实现（后端 1 改 + 测试 1 新）：`orchestrator.py` `_run_stage_with_wall` 在每次驳回后调用新 `_log_wall_rejection`——紧随被驳回那一投的最后一步落一行 `ai_agent_steps`（`action='wall_rejected'`、`turn` = 该投最大步骤 turn + 1、`observation` = `{"attempt": 投数, "issues": [完整问题清单]}`，不截断）；三段通用，任务成败 / 重试次数 / 落库时序逐字不变。**对卡文默认取值 3 的一处细化**：`turn` 取「该投最后一步 turn + 1」（与卡文「被驳回那投的编号」相比，读轨迹时紧随该投步骤之后、不与第二投的 turn=1 混淆），投数另存 `attempt` 字段。
    - TDD：`tests/test_ai_wall_log.py` 4 条——改造前 **RED 4/4**（均因无 `wall_rejected` 行失败，原因正确）→ GREEN 4/4：①首投驳回重试成功 → 恰一行、投数 1、问题清单逐项等于墙输出（`State 段必须恰好 8 条，实际 7 条` + `缺少系统：musculoskeletal`——测试首版误以为只有 1 条，按墙实际输出修正）、turn = 该投最大步骤 turn + 1；②两投均败 → 两行（投数 1、2），第二行清单与任务错误信息逐项一致；③Knowledge 24 格引用闭集外 → 两行、清单完整（含全部格）且等于错误信息清单；④Decision 禁词 → 两行含「禁词」，State 首投即过零日志。
    - 定向回归：`test_ai_wall_log` + `test_ai_guardrails` + `test_ai_contracts` + `test_ai_evidence_contracts` + `test_ai_full_analysis` + `test_ai_evidence_orchestration` **72 / 72（4 分 05 秒）**——护栏 / 契约 / 编排既有断言逐项不变。**全量 pytest 604 / 604 全绿（22 分 37 秒）**——首跑在等待时被中断未完成，重跑取得；6 条 warning 为既有（SAWarning 等）。
    - dev 真实链路（重启四件套加载新代码；案例 13 真实 DeepSeek，任务 #18 `succeeded` 约 60 秒）：state / decision 首投即过、零日志行；**knowledge 首投被驳回、日志一行（turn=13、attempt=1、15 条问题、635 字）**——肝 / 内分泌等系统的格子被模型判 `insufficient`（与无可用数据的系统对应），重试后通过。这条真实日志直接印证了批 2 的必要性：即便 dev 用 v4 提示词，专业解读段首投仍会被「模型自己判证据不足」驳回。
  - **批 2 专业解读段「证据不足」回落（2026-12-06；完成，已审核提交 e746c05，全卡收官）**
    - 实现（后端 2 改 + 测试 1 新）：`contracts.py` 新增 `split_knowledge_wall`（返回「必须失败的问题」与「可回落的组合」；严格契约 `validate_knowledge` 一字不动，State / Decision 墙与直接调用方不受影响）；`orchestrator.py` knowledge 分支改为：禁词红线先于回落（回落格正文含禁词仍失败）→ 分级 → 有必须失败问题即抛 `ContractError`（走既有重试 + 驳回日志）→ 否则把可回落格子从输出剔除、交给 `_persist` 既有的固定 `INSUFFICIENT_COPY` 通路补齐（首投即过、不消耗第二次 LLM 调用），并落一行 `action='knowledge_fallback'` 留痕（投数 + 回落组合清单）；`_log_wall_rejection` 抽成通用 `_log_stage_note`。
    - **对已审核默认取值 1 的放宽（可否决，有真实证据）**：卡文回落条件为「判证据不足**且无引用**」；dev 真实 DeepSeek 任务 #19 实测模型对无数据系统写的是「`insufficient` **+ 带闭集内引用**」（15 格、每格只有「只允许 supported」一条问题、没有「必须携带引用」），原条件覆盖不到、首投仍被驳回、每次多耗一轮——批 2「首投即过」的目标在真实链路上落空。放宽为「模型自己判证据不足即回落，不论是否带引用」：模型没有声称任何结论、闭集外引用仍单独判失败、正文整体丢弃，方向同样保守。「声称有依据却无引用」仍必须失败。
    - TDD：新 `tests/test_ai_wall_fallback.py` 首版 13 条——改造前 **RED**（ImportError，功能缺失）→ 实现后 **GREEN 13/13**；按 #19 的发现补 2 条（带闭集内引用的不足 → 回落；带闭集外引用的不足 → 仍败）→ **RED 2**（原条件不回落）→ 放宽后 **GREEN 15/15**；期间一处实现不纯（闭集外引用的格子同时进了回落集合，任务仍会失败）按测试修正——有硬性问题的格子不进回落集合。
    - 定向回归 8 文件（回落 / 驳回日志 / 护栏 / 契约 ×2 / 全链路 / 依据编排 / 分析 API）**103 / 103（9 分 47 秒）**。**全量 pytest 620 / 620 全绿（38 分 10 秒；dev 库经 VPN 延迟偏高，比上次 22 分钟慢）**，6 条 warning 为既有。
    - dev 真实链路（重启四件套；案例 13 真实 DeepSeek 两次）：①任务 #19（放宽前）——state / decision 首投即过，knowledge 首投被驳回 15 条（全部「只允许 supported」、无「必须携带引用」= 带引用的不足），重试后过——**这条真实日志直接暴露了卡文条件的缺口**，据此放宽；②任务 #20（放宽后，约 52 秒 `succeeded`）——state / decision 首投即过；knowledge 首投因**禁词「概率」**被驳回（红线照常），第二投通过并**回落 6 格**（endocrine / gut / immune / liver / musculoskeletal 的 longevity 等，带引用的不足），未再因不足被驳；落库 24 格 = 15 格 supported 全部带引用 + 9 格固定文案（6 格回落 + 3 格本就无检索依据），回落格不带任何引用。Playwright 专业解读 Tab **4/4**（9 处固定文案如实显示、有依据格引用标签在、无页面错误；截图晋升 `docs/design/exports/fallback-interpretation.png`）。**如实**：放宽后本次仍是两投——但第二投的触发原因换成了禁词（红线应拦），不再是「证据不足」；「零重试」取决于模型是否触碰禁词，不在本卡范围。
    - 手册：第 6 步第 4 项补「模型判定证据不足或无检索依据的维度显示固定的『证据不足』说明，不作推测」并重渲 PDF（文本核对通过）。
- 完成定义：两批经用户审核提交；回落形态在 dev 真实链路可见；驳回日志可查；State / Decision 墙规则逐字不变（特征化测试钉住）
