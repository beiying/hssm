# 能力任务卡：G6 AI 异步解读 / 三维解释 / 结论级引用

- 任务卡 ID／名称：G6-ai-explanation（AI 异步解读任务 / 三维解释 / conclusion-level citation / 医生审核 / P08 前端）
- 业务场景与目标：医生对已有 State 结果的案例手动启动 AI 异步分析任务 → 组装案例上下文（G4 八系统状态与追溯）→ 按系统检索 G5 知识证据（进程内调用检索 service）→ LLMProvider（**本地确定性演示实现，离线零外发**）生成三维解释（临床医学/功能医学/长寿医学）+ 客户话术草稿 → 每条解释绑定**结论级引用**（chunk 快照，含 document/version/page/section/quote/evidence_level）→ 医生编辑/采纳/存疑（新增版本层，原始生成不可覆盖）→ 全程审计。**LLM 只做检索后的解释与表达：不生成 State/风险等级/疾病概率/禁忌等结构化结论（输出 schema 不含这些字段）**。
- 对应 PRD V1.1 章节：9.1 三维解释（三维度定义表）、9.2 AI 与规则的边界（LLM 职责=解释/整合/个性化表达/客户话术，客户话术属 V1 P0 且必须医生审核后才可给客户）、9.3 引用与证据（结论级绑定；无合格依据输出「证据不足」；知识白名单/证据等级/冲突规则待 D05）、9.4 AI 任务机制（异步状态：待启动/分析中/成功/失败/已过期；记录触发人与模型版本；支持重新分析/失败重试/取消；结果版本化）、6 业务流程（步骤 5 AI 辅助分析、步骤 6 医生审核）、12 医生端界面（AI 解读说明模块：State 结果、三维解释、依据来源、生成客户话术；医生可编辑/采纳/存疑）
- 对应 Master Prompt 章节：五（Knowledge Engine 可用 RAG+LLM；LLM 职责清单与「不负责」清单——未验证疾病概率/高风险结构化结论禁止自由生成）、七（AIAnalysisTask/AIAnalysisVersion/AIExplanation/KnowledgeCitation 数据模型；KnowledgeDocument/Chunk 已在 G5 落地）、十（conclusion-level citation：一结论→多 Citation，至少保存 source_id/document_id/chunk_id/title/source_type/page/section/quote_or_summary/evidence_level）、二（技术边界：不引入复杂 Agent Framework）、十一（AI 辅助分析导航分组）、十九（测试项 12 Evidence Insufficient、13 AI Structured Output、14 Citation Binding）、隐私条款（演示 Provider 本地实现，零客户数据外发）
- 当前关卡与前置能力：G6；前置 G4（已关闭 2026-10-21）+ G5（已关闭 2026-10-21），两者输出本卡直接消费
- 已有代码（AI 盘点后填写）：
  - 后端可复用：G4 `state_service`（读取案例八系统结果/门禁/404 语义）与 `system_state_results`/`state_rule_executions`；G5 `search_service`（进程内余弦 top-k + 阈值 + system 过滤）与 `knowledge_documents/chunks`（is_demo 全标）；可插拔抽象先例三处（G2 `StorageBackend`、G5 `EmbeddingProvider`，本卡 LLMProvider 参照）；G2 Dramatiq+Redis worker 与 `OCR_WORKER_MODE=queue|inline` 模式、`ocr_tasks` 状态机/重试先例；审计框架与统一错误体；迁移 0001~0005
  - 前端可复用：P07 `StateOverviewView` 先例（案例选择器/客户名联动/query.caseId/追溯抽屉/演示横幅三重标注/空态模式）、设计原型 P08「AI 分析解读」三栏页（状态上下文/任务+三维+医生操作/证据侧栏）、`types/api.ts` 手工类型模式
  - 不存在：任何 LLM/AI 分析代码、ai_* 表、AI worker、P08 页面（侧栏「AI 分析解读」当前为待实现提示）
- 允许修改的范围：backend 新增 `app/ai/`（`LLMProvider` 抽象 + `local_demo` 演示实现 + 解释组装 service）、`app/workers/ai_analysis.py`、models/schemas/api + 迁移 0006、audit 事件、config 设置（`AI_WORKER_MODE`、`ai_provider`）；pyproject 预计**零新增依赖**（演示实现为纯 Python 模板组装）；前端新增 P08 `views/AiAnalysisView.vue` + `api/aiAnalysis.ts` + types + 路由 + 侧栏「AI 分析解读」转正 + P07/客户详情入口跳转（query.caseId）；README、`docs/workflow/current-status.md`、`authenticity-register.md`
- 明确不做／禁止改动：
  - 真实 LLM API 接入（需密钥/费用/文本外发评估；本卡仅本地演示实现，正式 Provider 经 `AI_PROVIDER` 配置切换，业务代码不动）
  - LLM 输出任何结构化医学结论：输出 schema **不设计** State/风险等级/疾病概率/时间窗预测/禁忌判断字段（这些归 G4/G7 规则引擎）；演示解释文案不含医学阈值与确定性断言
  - 「最终发布」版本层与任何客户可见路径（归 G10 报告发布门禁；客户话术草稿仅医生端可见，正式给客户必须经 G10 医生审核发布）
  - 知识源白名单/证据等级正式定值/冲突规则（D05 未交付：引用 evidence_level 透传 demo-a/demo-b 占位；知识全 is_demo）
  - 疾病风险分析（G7）、五类干预与复查（G8）、健康问卷输入（D03 未交付）
  - AI 任务「已过期（expired）」的触发规则：PRD 9.4 枚举含已过期但业务未定义超期策略——本卡枚举与字段落地、不实现自动转换（登记遗留）
  - 修改 G1～G5 既有 API 行为与表结构（只增不改）；不引入 LlamaIndex/LangChain 等框架（Master Prompt 二）
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：已有 State 计算结果的案例（dev 库 case 3 可直接用；测试内自建链路沿 G4 测试模式）+ G5 演示知识库 12 篇 / 48 chunk
  - 输出：任务状态机流转（pending→running→succeeded/failed；手动 cancelled；expired 枚举预留）+ 按已评估系统逐条的三维解释（每条：system/dimension(content clinical|functional|longevity)/evidence_status supported|insufficient）+ 客户话术草稿（模板化、医生端专用）+ 每条 supported 解释的引用快照列表（全字段）+ 版本链（generated 原始层 / doctor_edited 医生层）
- API／数据表／迁移影响：
  - 迁移 0006 四张表（均含 is_demo 与时间戳）：
    - `ai_analysis_tasks`：case 外键、status（pending/running/succeeded/failed/cancelled/expired）、model_version（如 `local-demo-1`）、triggered_by 外键、started_at/finished_at、error、rule_set_version 与知识版本快照（追溯）
    - `ai_analysis_versions`：task 外键、layer（generated/doctor_edited）、前置版本指针（编辑链）、edited_by/edited_at/edit_reason（医生层必填）、doctor_status（adopted/queried/pending）
    - `ai_explanations`：version 外键、system、dimension、content、evidence_status（supported/insufficient）——一条解释=一个结论单元，引用绑到这里
    - `knowledge_citations`：explanation 外键 + **快照字段**（source_id/document_id/chunk_id/title/source_type/version/page/section/quote/evidence_level/is_demo；chunk 后续替换不影响已生成引用）
  - API：`POST /cases/{id}/ai-analysis/start`（门禁：案例无可见 State 计算结果 409；同案例进行中任务 409；重新分析=对已完成案例再 start，历史任务全保留）、`GET /cases/{id}/ai-analysis`（最新任务+当前生效版本+解释+引用；未分析显式空态）、`POST /ai-analysis/tasks/{id}/retry`（仅 failed）、`POST /ai-analysis/tasks/{id}/cancel`（仅 pending/running）、`POST /ai-analysis/tasks/{id}/doctor-review`（action=adopt|query|edit；reason 必填；edit 携带解释内容修改 → 生成 doctor_edited 新版本层快照，原始层逐字不变）
  - `LLMProvider` 纯接口（`name/model_version/generate(context)->structured output`）+ `LocalDemoLLM`（确定性模板组装：状态结果+检索命中 chunk+固定句式；**对 nerve 系统固定演示「证据不足」空态**——沿 G4 故意留空系统先例，端到端可复现 insufficient 路径）；正式 Provider 留接口
  - Worker：Dramatiq actor + `AI_WORKER_MODE=queue|inline`（沿 OCR 模式；测试 inline 不依赖 Redis）
  - 审计：ai_analysis_started / ai_analysis_succeeded / ai_analysis_failed / ai_analysis_cancelled / ai_analysis_retried / ai_doctor_reviewed
- UI 操作路径：侧栏「AI 分析解读」→ P08 三栏页：左=案例选择器+八系统状态摘要（消费 G4）；中=任务区（启动/状态徽标/重试/取消）+ 三维解释列表（按系统分组：临床/功能/长寿三段+话术草稿折叠区）+ 医生操作（采纳/存疑/编辑对话框，reason 必填）；右=证据侧栏（点解释条目显示引用列表→展开 chunk 原文与文档元数据）。演示横幅+页脚（本地演示 LLM + is_demo 知识库，输出不构成医学依据）；空态：未选案例 / 案例未计算 State（引导跳 P07）/ 已选未启动分析；Vue 3 Composition API + 严格类型
- 异步或外部系统依赖：Redis + Dramatiq（已有基础设施与先例）；**无外部网络调用**（演示 LLM 本地实现；零客户数据外发，隐私最小化前置满足）
- 医学规则、引用和审核门禁：LLM 输出 schema 白名单（无结论字段，测试断言锁定）；每条解释要么绑定 ≥1 引用（supported）要么 evidence_status=insufficient（文案「证据不足/需医生结合临床判断」，不生成确定性医学结论）；引用快照不可变；医生编辑产生新版本层不覆盖原始（人/时间/原因留痕）；演示链路三重标注（任务 is_demo、知识 is_demo、provider=local_demo 且响应携带 model_version）；任何 AI 内容不得进入客户可见路径（发布门禁归 G10）；D05 交付后仅替换知识数据与正式 Provider，解释组装结构不变

## 开工前置条件（已确认：2026-10-21 用户拍板，四项均按推荐执行）

| 事项 | 决定 |
|---|---|
| LLM 接入 | 可插拔 LLMProvider + 本地确定性演示实现（离线/零外发/免费；正式 API 留接口经 AI_PROVIDER 配置切换，业务代码不动） |
| 客户话术 | G6 生成「客户话术草稿」字段（模板化），仅医生端可见可编辑；正式提供给客户随 G10 发布门禁 |
| 版本层次 | 本卡实装「原始生成 + 医生编辑」两层（编辑新增版本层、原始不可覆盖、留痕含原因/人/时间）；「最终发布」层随 G10 |
| 前端范围 | 纳入本卡：P08 三栏页 + 侧栏「AI 分析解读」转正 + P07/客户详情入口跳转 |

## 可复现验收用例
1. 正常路径：对已有 State 结果的案例 start →（inline）succeeded → 三维解释按已评估系统生成，每条 supported 解释携带 ≥1 引用且可追溯 document/version/page/section/quote/evidence_level/is_demo；model_version=local-demo-1 落库；时间戳齐全；审计 started/succeeded 落库；queue 模式真实 worker 消费一次
2. 边界与异常：未计算 State 409（含提示语）；未登录 401；他人案例 404；进行中重复 start 409；failed 任务 retry 成功；succeeded 任务 retry 409；对 succeeded 任务 cancel 409；doctor-review 缺 reason/非法 action 422；前端空态三型正确
3. 追溯与版本：重新分析 → 新任务+新 generated 版本，历史任务与版本全保留可查；医生 edit → 生成 doctor_edited 层，generated 层内容逐字不变（测试断言），edited_by/at/reason 落库；引用快照含 chunk 原文（即使知识后续更新不受影响）
4. 诚实性与医学边界：nerve 系统演示「证据不足」→ 解释为固定文案、0 引用、无结论性内容；AI 响应字段白名单断言（无 state/level/probability/risk/diagnosis 字段）；话术草稿标注「演示生成、须医生审核」；全程零外部网络调用（代码审无 HTTP 客户端路径）

## 完成定义
[x] 读过现有源码且复用 Provider 抽象/worker/状态机/门禁/审计模式（不重复造轮子）
[x] 迁移 0006 干净库可执行（hssm_test schema 同样通过；无新表外键破坏 G1~G5）
[x] LLMProvider 与解释组装可独立单测；任务状态机/引用绑定/版本链集成测试（TDD：先 RED 后 GREEN）
[x] API 实测（pytest + curl）：start/查询/retry/cancel/doctor-review/401/404/409/422/审计
[x] 前端 P08 构建通过 + 页面实测（截图/浏览器复核：三栏布局、证据侧栏、医生操作、演示标注、空态）——headless 截图 4 张核对通过 + **用户真实浏览器复核通过（2026-10-21）**
[x] 安全与医学边界复核（零外发、输出 schema 无结论字段、引用快照不可变、原始版本不可覆盖、is_demo 全链路）
[x] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[x] 本轮停止，不自动开始 G7

## 验证结果
- 实际命令：
  - `cd backend && uv run pytest`（DATABASE_URL 直连 172.16.3.179，沿 G3 RDS 双 A 记录方案）
  - `cd backend && uv run alembic upgrade head`（dev 库 0005→0006）
  - `cd frontend && npm run build`
  - queue 模式端到端：redis + `uvicorn app.main:app --port 8000` + `dramatiq app.workers` + curl 全链路
  - Chrome headless 1440×900 / 1440×2600 截图 4 张（主页/全页/证据侧栏点击态/编辑对话框）
- 真实输出摘要：
  - pytest **118/118**（G1～G5 回归 91 + G6 新增 27：Provider 单测 13 + API/版本链 14；hssm_test 重建真实迁移 0001→0006；RED 阶段确认 `ModuleNotFoundError: app.ai` 后实现）
  - dev 库迁移成功：4 表落 hssm schema；`knowledge_citations` 外键数=1（仅指向 ai_explanations，快照语义 DB 层确认）
  - queue 端到端：start 返回 pending（task 1）→worker 3s 内消费→succeeded；9 条解释（血管/代谢 3×supported 各 3 引用、神经 3×insufficient 0 引用）；引用快照 11 字段齐全（title/version/page/section/quote 原文/evidence_level=demo-b/is_demo=true）
  - 医生审核链：adopt→doctor_status=adopted；edit→新版本 2（layer=doctor_edited、parent=1、edited_by/at/reason 落库、新层内容为医生改写、**generated 层模板文案逐字不变**、18 条引用快照两层数量一致）
  - 重新分析：task 2 成功、历史 2 任务全保留、当前版本指向新任务；succeeded 任务 retry/cancel 均 409；缺 reason 422；未登录 401
  - 审计 6 条带完整 meta（ai_analysis_started×2 / ai_analysis_succeeded×2 / ai_doctor_reviewed×2 含 action+version_id）
  - 前端 build 通过；截图核对：三栏布局、八系统徽标、演示横幅、神经「证据不足」、话术草稿折叠区、医生三按钮、证据侧栏引用卡全字段、编辑对话框（reason 必填+逐条 textarea）、全页无溢出
- 未运行项与原因：
  - 真实浏览器完整点击链路（截图为 headless + 程序化点击，对话框交互/轮询体感待用户复核）
  - G7 起的疾病风险路径（本卡边界外）
- 修改文件／API／数据表：
  - 后端新增：`app/ai/{__init__,provider,local_demo,service}.py`、`app/workers/ai_analysis.py`、`app/models/{ai_analysis_task,ai_analysis_version,ai_explanation,knowledge_citation}.py`、`app/schemas/ai.py`、`app/api/v1/ai_analysis.py`、`migrations/versions/0006_g6_ai_explanation.py`、`tests/{test_ai_provider,test_ai_analysis_api}.py`
  - 后端修改：config（AI_WORKER_MODE/AI_PROVIDER）、audit 6 事件、router 注册、workers/__init__ 导入 AI actor、models/__init__、conftest（AI_WORKER_MODE=inline）；**零新增依赖**
  - 前端新增：`views/AiAnalysisView.vue`、`api/aiAnalysis.ts`；修改：types/api.ts（AI 类型）、router、AppSidebar（转正）、StateOverviewView（页脚入口）、CustomerDetailView（「AI 解读」入口）
  - API 5 个：POST /cases/{id}/ai-analysis/start、GET /cases/{id}/ai-analysis、POST /ai-analysis/tasks/{id}/retry|cancel|doctor-review
  - 表 4 张：ai_analysis_tasks / ai_analysis_versions / ai_explanations / knowledge_citations（引用对知识表不设外键）
  - 文档：README、current-status.md、authenticity-register.md、本任务卡
- 新阻塞、下一建议：
  - 无新阻塞；遗留登记：`expired` 超期策略待业务定义（枚举已预留）；正式 LLM/知识/规则转正依赖 D05/D04；「最终发布」层归 G10
  - 复核入口：dev 库 case 3（侧栏「AI 分析解读」或客户详情「AI 解读」），已有 2 任务/3 版本演示数据；复核通过后关闭 G6，下一关卡 G7 需 D06
