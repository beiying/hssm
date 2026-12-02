# 知识库依据模式（knowledge-evidence-mode）+ 真实 embedding 设计定稿

- 日期：2026-11-29
- 状态：设计定稿（brainstorming 多轮拍板，经用户逐项确认；同日追加「规则型文档按三类细分」并采纳）；工程未开工，待用户审核本文档
- 前置设计：`2026-11-22-ai-triple-engine-design.md`（三引擎架构，本设计只改「依据如何进入 AI」）、`2026-11-14-admin-console-design.md`（知识导入 / 转正机制）
- 关联登记：blockers **D13**（依据通路切换 + 「上传即正式」注记）、**D05**（来源白名单职责调整）、**D11**（embedding 外发）、**D09**（报告模板演示版标注）；AGENTS.md 第三条注记（沿 D13/D16 先例）
- 关联任务卡：`docs/tasks/Knowledge-embedding.md`（卡 B，已起草）、`docs/tasks/Knowledge-evidence-mode.md`（卡 A，2026-11-30 已起草、待用户审核）；发版并入既有挂起的 ECS 发版项

## 一、背景与拍板

**目标（用户确认）**：① 真实医学依据只有文档形态（指南 / 手册），三张规则表只是演示夹具；② 不想同时维护规则表与知识库两套资产，统一走知识库导入 / 下线。

**拍板清单（2026-11-29，用户逐项确认）**：

1. **方案 A：规则语料「关闸不拆」**——规则表 / 引擎 / admin 规则页代码全部保留，只是不再装载；配置开关可逆（「暂时」语义）。
2. **A2 双通路 + 规则型三子类**：知识库文档按 `doc_kind` 分四类——**规则型三子类**（`rule_state` 系统状态规则 / `rule_risk` 疾病风险规则 / `rule_intervention` 干预规则）每次任务**全量装载**（确定性、必被看到）并按契约段精准投喂；**文献**（`literature`）按系统**向量检索** top-k。全部片段进同一编号空间，带 `kind` 标签。（纯向量方案被否：放弃可见性保证。规则型按三类细分为同日追加拍板。）子类只用于装载分组与展示，**不做引用类型硬校验**（跨类引用医学上合法），Prompt 给倾向性引导。
3. **风险白名单**继续取自 `risk_definitions`（它只是「必须表态的类别目录」，不含阈值依据）。
4. **干预类别级引用**：`InterventionCategory` 新增 `citation_ids`，`recommended` 必须至少引 1 条。
5. **Prompt v2 写成模式无关**（依据只能引用上下文实际提供的规则码或知识片段编号），回切 rule 模式无需再换 Prompt。**（2026-12-01 拍板：Prompt 纳入「上传即正式」——v2 种子 `is_demo=false`、新建版本一律正式、Prompt 转正端点 410；表空回退代码默认保留）**
6. **真实 embedding**：国内 OpenAI 兼容 embeddings 接口，选可输出 1024 维的模型（向量列免迁移）；`embedding_provider` 列 + 混嵌过滤 + 全量重嵌入入口。
7. **演示环境全部真实 AI**：`AI_PROVIDER=deepseek`，脚本 runner 降为纯测试工具；失败如实 failed，**不静默降级**到脚本。
8. **演示规则不导入知识库**：规则型集合初始为空，业务方后续上传阈值表 / 分级标准时标为规则型并选子类（状态 / 风险 / 干预）。
9. **admin 上传即正式（`is_demo=false`），文档转正流程退役**——政策变更，显式登记（见第七、十一节）。**2026-12-01 扩展：Prompt 模板同政策**（新建版本即正式、v2 种子正式、Prompt 转正退役；落地形态 A）。
10. **报告层**：结论级 `is_demo` 跟随数据真实传播；报告级保留「模板与免责声明为演示版」标注直到 D09 交付。
11. **拆卡顺序**：卡 B（真实 embedding）→ 卡 A（知识依据模式）→ 发版。

**不变的红线**：校验墙（结构 / 拒答 / 禁词 / 重试失败）、工具全只读、引用接地（LLM 只见编号）、医生报告级审核、已发布版本不可覆盖、agent 护栏（轮次 16 / token 400k）。

**规则子类与契约段的对应**：

| `doc_kind` | 对应契约段 | 全量装载给哪些阶段 | admin 导入 |
|---|---|---|---|
| `rule_state` 系统状态规则 | State 段 `StateItem` | State；Knowledge（解释可引） | 文档类型 = 规则型 → 子类 = 系统状态规则；`system` 标签表示针对哪个系统 |
| `rule_risk` 疾病风险规则 | Decision 段 `RiskItem` | Decision；Knowledge | 子类 = 疾病风险规则 |
| `rule_intervention` 干预规则 | Decision 段 `InterventionCategory` | Decision；Knowledge | 子类 = 干预规则 |
| `literature` 文献 | 三段均可引用（向量检索） | 三段（按系统 top-k） | 文档类型 = 文献；`system` 标签必打才会被按系统检索到 |

## 二、总体架构

```
AI_EVIDENCE_MODE = rule_corpus（默认，现状零变化） | knowledge_only
                                   │ knowledge_only
POST /cases/{id}/ai-analysis → Dramatiq → orchestrator.run_full_analysis
  ① 输入快照（指标 + 文字描述 + 性别年龄，去标识）        不变
  ② 依据装载
     规则型文档：active ∧ doc_kind ∈ {rule_state, rule_risk, rule_intervention}
                 → 按子类分组全量块（确定性），按段投喂：
                   State ← rule_state；Decision ← rule_risk + rule_intervention；Knowledge ← 三类
     文献：      按系统向量检索 top-k（query = 系统名 + 指标名:值，kind=literature）
     干预文献：  State 段之后无系统过滤检索 top-k 6（query = 五类名 + State 段非 stable 系统；
                 2026-11-30 拍板调整，原「前两段关键结论」见第三节注记）
     编号：      规则型（状态→风险→干预）→ 各系统文献 → 干预文献，同一编号空间，chunk_id 去重
  ③ State → Decision → Knowledge：每段拿到本段依据材料；runner → 解析 → 契约墙
     （闭集 + 有结论必有引用 + 禁词）→ 违规带纠正重试一次 → 仍败 failed
  ④ 评分 compute_score（纯函数）                          不变
  ⑤ 落库：四张结果表 + 三张引用表/列 + 轨迹 + 任务快照（evidence_mode 留痕）
```

规则表 / 引擎 / 规则页代码原样保留；开关拨回 `rule_corpus` 即恢复现状。

## 三、依据装载与检索（`orchestrator.py` / `corpus.py` / `search_service.py`）

- **规则语料关闸**：`knowledge_only` 下不调 `load_rule_corpus`，`rule_codes` / `demo_rule_codes` 为空集，`rule_refs` 恒空（闭集自动满足），`rule_set_version="none"` 如实记录；`load_risk_whitelist` 保留。
- **规则型文档全量装载（按三子类分组）**：新增 `load_rule_documents(db)`——`status=active ∧ doc_kind ∈ {rule_state, rule_risk, rule_intervention}` 的文档及其全部块，按子类分组序列化为 `{ref, kind, title, system, section, content, version, is_demo}`（`kind` 取子类值；每块内容截断 400 字，与文献片段同口径）。**按契约段投喂**：State 段只装 `rule_state`；Decision 段装 `rule_risk` + `rule_intervention`；Knowledge 段三类都给（解释可引，体量小）。升级条件沿原设计：约 100 组或 token 成本显著时改按系统 / 子类定向选取。子类**不做引用类型硬校验**（StateItem 引用风险规则、干预引用文献均合法），Prompt 给「优先引用本段对应子类」的倾向性引导。
- **文献向量检索**：`search_chunks` 新增 `include_rule_kinds: bool = True` 参数，知识模式传 `False`（`doc_kind != literature` 的文档已全量，避免重复编号）；query = 系统名 + 本案例指标「标准名:值 单位」（不再依赖规则推导「系统→指标」映射；**2026-12-02 拍板：不截断**——起草时「截断 300 字」被否，上限只由 embedding 接口单条输入决定、超限如实失败不回落）；top-k 由 `AI_KNOWLEDGE_TOP_K` 控制（知识模式建议 8）。
- **干预文献检索**：`search_chunks(db, query, 6, system=None, include_rule_kinds=False)`，query = 五类中文名 + State 段非 stable 系统名 + Decision 风险 assessed 码；结果按 `chunk_id` 与已编号块去重后并入编号空间，挂在 `StageContext.intervention_refs`。**（2026-11-30 任务卡起草时拍板调整——偏离本段原文**：原 query 依赖 Decision 段输出，而 Decision 段干预建议须引用 ≥1 条，互为前置；且规则型集合初始为空时 Decision 段只剩讲「系统」的文献，干预建议大概率只能拒答。调整为**State 段之后检索、query 去掉风险码**，Decision 与 Knowledge 段均可引用、State 段不可见；见 `docs/tasks/Knowledge-evidence-mode.md` 默认取值第 2 项）
- **每段接收本段依据**：`knowledge_view` 不再只给 Knowledge 段；`StageContext` 新增 `rule_blocks_by_stage`（本段可见的规则型块）、`intervention_refs`、`ref_kind`；payload 在知识模式下移除 `参考规则语料` key，改为 `依据材料（citation_ids 只能引用其中的 ref；kind 标注状态规则 / 风险规则 / 干预规则 / 文献）`。
- **is_demo OR 链自然退化**：「引用规则演示」恒为假，链 = Provider ∨ 知识引用演示（代码不动，登记说明）。
- **脚本 runner（仅测试）**：三段脚本输出 `citation_ids`（取本段可见的规则型块与本段文献前 N 个）；「系统→指标」判定改用演示专用内置映射常量（仅 `local_demo`，不进正式链路）；`load_rules` 轨迹动作在知识模式换为 `search_knowledge`。
- **PydanticAIRunner**：知识模式下不注册 `load_rules` 工具；`search_knowledge(system)` 回读快照不变；白名单 `ALLOWED_TOOLS` 不变。

## 四、契约与校验墙（`contracts.py`）

- `StateItem` / `RiskItem` 新增 `citation_ids: list[int] = []`；`InterventionCategory` 新增类别级 `citation_ids`；`rule_refs` 保留（知识模式恒空，可逆）。
- 校验墙新增规则，**仅在 `knowledge_only` 下生效**（rule 模式基线不动）：
  1. `citation_ids ⊆` **本段可见**依据材料编号闭集（引用接地；State 段不可引用风险 / 干预规则块，Decision 段不可引用状态规则块——这是投喂范围的自然结果，不是类型硬校验）；
  2. **有结论必有引用**：`state≠null ⇒ ≥1`；`status=assessed ⇒ ≥1`；`status=recommended ⇒ ≥1`（类别级）。拒答 / 空态不强制；
  3. 推论：**无依据材料的系统不可下结论**——某系统既无规则型块也无过阈值文献时，只能 `state=null`（`no_input` = 无相关指标；`no_rule_hit` = 有指标但知识库无依据，UI 标签改「知识库无依据」）。
- 枚举 / 条数 / 互斥 / 禁词 / 重试一次→failed 语义全部不变。

## 五、落库与迁移（alembic 0013 = 卡 B，0014 = 卡 A；两卡独立执行、各自可回滚）

- **迁移 0013（卡 B）**：`knowledge_documents.embedding_provider` `String(30) NOT NULL DEFAULT 'local_hash'`（存量回填，见第六节）。以下其余项归 **迁移 0014（卡 A）**。
- 新表 `state_citations`：与 `knowledge_citations` 同构（`state_result_id` 外键 + source_id / document_id / chunk_id / title / source_type / version / page / section / quote / evidence_level / is_demo）；引用快照增加 `kind` 字段（三张引用表 / 列同口径），前端据此标依据类型。
- `risk_citations` 复用：AI 路径从「清除防陈旧」改为「清除后写入本次引用」。
- `intervention_results.citations` JSON 列（类别级快照列表，nullable，含 `kind`）。
- `ai_analysis_tasks.evidence_mode` `String(20) NOT NULL DEFAULT 'rule_corpus'`（存量回填）——追溯本次由哪种依据模式产出。
- `knowledge_documents.doc_kind` `String(20) NOT NULL DEFAULT 'literature'`（存量全部为文献，零行为变化；规则型三子类 `rule_state` / `rule_risk` / `rule_intervention`）。`source_type` 不再承载规则型约定，回归「来源」本义。
- Prompt 种子：三组 `full_analysis_*_system` key 灌 v2 active、v1 retired；三组 `*_user` 不变。
- `hit_rule_codes` 列保留（AI 行恒空 `[]`）；`knowledge_version` 照记。
- GET schema：`SystemStateOut` / `RiskOut` / `InterventionOut` 增加 `citations`（含 `kind`）。
- 降级：0013 删 `embedding_provider` 列；0014 删新表 / 新列（含 `doc_kind` / `evidence_mode`），Prompt v2 retired、v1 复活 active。

## 六、真实 embedding Provider（卡 B）

- **Provider**：`app/knowledge/openai_compatible_embedding.py`——`POST {base_url}/embeddings`，`{model, input[], dimensions}`；**批 32 条**（现有导入是单次全量调用，大文档会超接口上限）；429 / 5xx 退避重试 2 次；校验返回维度 == `EMBEDDING_DIMENSION`；失败抛错，**不静默回落 hash**。`get_embedding_provider()` 工厂扩展。
- **配置**：`EMBEDDING_PROVIDER=openai_compatible`、`EMBEDDING_BASE_URL`、`EMBEDDING_MODEL`、`EMBEDDING_API_KEY`（仅 `.env`，admin 掩码）、`EMBEDDING_DIMENSION=1024`。选可输出 1024 维的国内模型（百炼 / 智谱等以其当前文档为准），pgvector 不能原地改维度，非 1024 需重建向量列。
- **混嵌防护**：`search_chunks` 只检索 `embedding_provider == 当前 Provider` 的文档——旧向量不参与召回；admin 知识列表对不一致文档显示「需重嵌入」徽标与计数。规则型文档虽不走向量召回，同样纳入重嵌入（保持全库一致，便于日后切换为检索）。
- **全量重嵌入**：`POST /api/v1/admin/knowledge/re-embed`（require_admin）——遍历 `embedding_provider != 当前` 的文档（不限 status，避免下线再上线时陈旧），分批嵌入、逐文档事务、更新列、审计 `knowledge_reembedded`；返回 `{documents, chunks}`。同步执行（千级块数十秒）。
- **导入即嵌入**：事务内完成，失败整篇回滚不留半成品；前端提示可重试。
- **阈值标定**：`MIN_SCORE` 由常量改为配置 `KNOWLEDGE_MIN_SCORE`（默认 0.1）。现值按 hash 嵌入标定（相关 ≥0.19 / 无关 ≤0.05），真实模型分布不同（无关文本常 0.3～0.5），沿用 0.1 会让「无依据」几乎不触发。重嵌入后用真实文档标定：相关 / 无关查询各 3～5 条看相似度分布取分隔点，结果记入状态文档与 `.env` 注释。
- **D11 登记**：知识文本分块外发至 embedding 服务商（国内）。

## 七、admin 与资产治理（含政策登记）

- **规则页**：侧栏隐藏「规则管理」入口；路由与页面代码保留；`evidence_mode=knowledge_only` 时页内横幅「当前依据模式为知识库，规则表未参与分析」。
- **总览页**：Provider 卡增加 `evidence_mode`、embedding 模型 / 维度、「N 篇文档需重嵌入」+ 重嵌入按钮、「规则型 N 篇（状态 / 风险 / 干预）」计数；告警横幅：`knowledge_only` 且 embedding 为 `local_hash`。
- **知识导入**：新增「文档类型」两级选择——文献 / 规则型 → 子类（系统状态规则 / 疾病风险规则 / 干预规则），写入 `doc_kind`；`source_type` 保持自由文本（manual / guideline / textbook）。说明文案：规则型每次分析全量提供、按子类投喂到对应阶段、适合阈值表 / 分级标准；文献需打系统标签才会被按系统检索到。`is_demo` 由硬编码 `True` 改 `False`；嵌入分批；提示文案去掉「D05 转正后可全量重嵌入」。列表与详情按 `doc_kind` 显示徽标（文献 / 状态规则 / 风险规则 / 干预规则）。
- **文档转正退役**：知识页「转正」按钮与对话框接线删除（`AdminApproveDialog` 组件仍供规则 / Prompt 页使用）；`POST /admin/knowledge/documents/{id}/approve` 返回 410（沿 calculate 端点退役先例）；`approval_service` 规则 / Prompt 路径不动。**（2026-12-01 更新——Prompt 同政策：`POST /admin/prompts/{key}/approve` 同法 410、Prompt 页转正按钮与对话框接线删除、`prompt_service.create_version` 不再继承 is_demo 一律 False；`AdminApproveDialog` 组件仅剩规则页使用；`approval_service` Prompt 分支代码仍不动；表空回退代码默认保留）**
- **is_demo 列**保留：代码种子演示文档（现有 12 篇）仍 `is_demo=true`，由用户软下线；测试夹具不变。
- **政策登记**（本节为规范要求的显式登记，详见第十一节）：D13 / D05 注记、AGENTS.md 第三条注记、PRD 必含清单同步。

## 八、前端与报告

- `SystemsTab` / `RiskTab`：「引用 N 条规则码」→「引用 N 条知识片段」，抽屉复用专业解读 Tab 的引用折叠（标题 / 版本 / 章节 / 原文 + **依据类型**标签：状态规则 / 风险规则 / 干预规则 / 文献）；`RiskTab` 追溯抽屉 AI 行同改；`InterventionsTab` 详情抽屉加类别级引用折叠。
- `types/api.ts` 新增 `CitationSnapshot`（含 `kind`）；三结果项加 `citations`。
- `report_service`：state / risk / intervention 段带 `citations`；PDF 模板对应位置渲染引用标题与依据类型。
- **报告 is_demo 真实传播**：`ReportVersion.is_demo` 由硬编码 `True` 改为「任一段 `is_demo` OR 模板演示」；`template.is_demo` 保持 `True` 并注明「模板与免责声明为演示版（D09 交付后替换）」；空态 `disclaimer` / `is_demo` 同步。D09 交付前报告级仍带演示标注——这是如实表达，不是遗漏。
- AI 分析页信息条：模型 / 任务号 / 生成时间不变；演示标注跟随任务 `is_demo`（管理员上传文档将使其为假）。
- 部署手册：禁止在演示环境使用 `AI_PROVIDER=local_demo`。

## 九、API 变更

| 动作 | 端点 / 配置 | 说明 |
|---|---|---|
| 新增 | `POST /api/v1/admin/knowledge/re-embed` | 全量重嵌入（admin） |
| 退役 | `POST /api/v1/admin/knowledge/documents/{id}/approve` | 410；规则转正不动 |
| 退役 | `POST /api/v1/admin/prompts/{key}/approve` | 410（2026-12-01 拍板：Prompt 同「上传即正式」）；规则转正不动 |
| 扩展 | `POST /admin/knowledge/documents/import*` | 新增 `doc_kind` 表单字段（默认 `literature`） |
| 扩展 | `GET /admin/ai-config` | `evidence_mode`、embedding 模型 / 维度、需重嵌入数、规则型计数 |
| 扩展 | 三结果 GET | `citations` 字段（含 `kind`） |
| 零改动 | `POST /cases/{id}/ai-analysis` 与任务查询 | 入口与门禁不变 |
| 新配置 | `AI_EVIDENCE_MODE` / `AI_KNOWLEDGE_TOP_K` / `KNOWLEDGE_MIN_SCORE` | 默认 `rule_corpus` / 3 / 0.1，现状零变化 |
| 新配置 | `EMBEDDING_PROVIDER` / `_BASE_URL` / `_MODEL` / `_API_KEY` / `_DIMENSION` | 默认 `local_hash`，现状零变化 |

## 十、测试与验证

- **自动化（全部离线，CI 不依赖外部 API）**：契约对抗新增「引用越界」「有结论无引用」「无依据系统下结论」「引用本段不可见的规则块」；编排端到端知识模式——四表 + 三引用 + `evidence_mode` + is_demo 链 + `rule_set_version=none`；**装载按子类分组与各阶段投喂范围**（State 段 payload 不含风险 / 干预规则块，Decision 段不含状态规则块）；向量检索排除 `rule_*`；回切 rule 模式全量基线不变；迁移 0013 / 0014 升降级（分属两卡）；embedding 客户端用 httpx `MockTransport` 测请求形态 / 批处理 / 维度不符 / 重试；混嵌过滤与重嵌入端点用桩 Provider；admin 导入 `is_demo=false` 与 `doc_kind` 两级选择；转正端点 410；报告 `is_demo` 传播。
- **dev 验证（真实运行，记入状态文档）**：真实 embedding 重嵌入 → 阈值标定 → 真实 DeepSeek 端到端（引用闭集、每结论 ≥1 引用、无依据系统拒答、禁词零、token 预算内）→ 上传三子类规则型文档各一篇验证全量可见与各阶段投喂范围 → Playwright 三 Tab 引用显示（含依据类型标签）→ PDF 渲染 → 报告演示标注形态。
- **前端**：`vue-tsc -b` + `npm run build`。

## 十一、登记与基线关系汇总

| 登记 | 动作 | 要点 |
|---|---|---|
| D13 | 注记 | 依据通路切知识库（规则语料暂停，代码保留）；**「管理员上传即正式」**：知识文档正式化授权由管理员上传承担（`source_name` + `evidence_level` 上传采集），凭证转正对文档退役；「新版 PRD 前全链路演示态」对知识文档不再适用，对代码种子夹具（规则 / 演示文档 / Prompt）与报告模板（D09）继续适用；**2026-12-01 更新：Prompt 移出——Prompt 模板同「上传即正式」（新建版本一律正式、v2 种子 `is_demo=false`、Prompt 转正 410），「继续演示」仅剩规则表种子 / 演示文档与报告模板（D09）** |
| D05 | 注记 | 医学来源白名单职责 → 管理员；证据等级上传必填；冲突规则仍待医学团队 |
| D11 | 范围更新 | 新增：知识文本分块外发至 embedding 服务商（国内）；「规则全文」项改为「规则型文档全文 + 文献片段」 |
| D09 | 关联 | 报告模板与免责声明仍为演示版，报告级 `is_demo` 保持 True 直到 D09 交付 |
| AGENTS.md 三 | 注记 | 指向 D13 注记（沿 D13 / D16 先例，不改红线原文，请审核时可否决） |
| PRD 清单 | 补条款 | 「依据形态 = 知识文献 + 规则型文档（状态 / 风险 / 干预三子类）」「管理员上传即正式的授权口径」 |

## 十二、风险与边界（如实）

1. **阈值标定**不准会导致「到处有依据」或「到处证据不足」——必须用真实文档调参并记录。
2. **规则型文档可见性**靠全量装载保证，文献可见性靠真实 embedding + top-k 召回——文献漏召回仍是向量检索固有风险。
3. **扫描版 PDF** 导入被拒（既有行为，仅文本层），上传真实文献前需知悉。
4. **redis 无 AOF**：真实链路下僵尸任务风险更常见，compose 加 `--appendonly yes`；取消功能仍作兜底出口。
5. **政策风险**：正式态 AI 结论（非演示）在新版 PRD 交付前出现——用户 2026-11-29 显式拍板并登记；H5 / PDF 对客户可见。
6. **规则页隐藏后误操作**：直接访问路由仍可用，页内横幅提示规则表未参与分析。
7. **子类选错**（如把阈值表传成文献）：文档退化为向量检索、失去全量可见——admin 列表按 `doc_kind` 显示徽标，选错可软下线重传。

## 十三、任务卡拆分（严格一次一张）

- **卡 B `Knowledge-embedding`**（建议先做：小而独立，卡 A 的真实验证依赖它；任务卡已起草 `docs/tasks/Knowledge-embedding.md`）：Provider + 批处理 + 迁移 0013（`embedding_provider` 列）+ 混嵌过滤 + 重嵌入端点 + 阈值配置化与标定 + admin 总览 / 知识页徽标 + 测试 + D11。
- **卡 A `Knowledge-evidence-mode`**：开关 + 迁移 0014（`doc_kind` / `evidence_mode` / 引用表列 / Prompt 种子）+ 契约 / 校验墙 + 按子类装载与投喂 / 检索 + 落库 + Prompt v2 + 前端 / 报告（含 is_demo 真实传播、依据类型标签）+ admin（规则页隐藏 / 导入两级选择 / `is_demo=false` / 转正退役 / 横幅 / 子类计数）+ 登记 + 测试 + dev 验证。
- **发版**（并入既有挂起的 ECS 发版项）：迁移 0012 + 0013 + 0014、含 pydantic-ai 的镜像、新 dist、env（`AI_PROVIDER` / `AI_EVIDENCE_MODE` / embedding 四项 / `AI_KNOWLEDGE_TOP_K` / `KNOWLEDGE_MIN_SCORE`）、redis AOF、worker 重启。
