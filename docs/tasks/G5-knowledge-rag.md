# 能力任务卡：G5 知识库 / RAG 检索底座

- 任务卡 ID／名称：G5-knowledge-rag（知识文档-分块-向量化-检索技术框架 / G6 三维解释与结论级引用的证据底座）
- 业务场景与目标：为 G6 AI 三维解释提供可追溯的知识检索层：知识文档（D05 白名单未交付，先 `is_demo` 合成文档）→ 分块 → 向量化（可插拔 EmbeddingProvider，默认本地确定性演示实现）→ pgvector 相似度检索 → 返回携带来源元数据（document/version/section/page/evidence_level/is_demo）的证据 chunk，G6 据此生成 conclusion-level citation。**本卡只做证据素材检索：不产生任何医学结论、不调用 LLM、无数据外发**。
- 对应 PRD V1.1 章节：9.3 引用与证据（结论级引用的素材底座；知识源白名单/证据等级/冲突规则由医学团队后续提供＝D05）、9.2 AI 与规则的边界（LLM 仅做检索后解释——本卡连解释都不做）、6 业务流程（步骤 5 AI 分析的上游依赖）
- 对应 Master Prompt 章节：五（Knowledge Engine 可用 RAG+LLM；本卡仅 RAG 素材层）、七（KnowledgeDocument/KnowledgeChunk/KnowledgeCitation 数据模型；Citation 表归 G6）、十（医学引用至少字段——chunk 须携带 document_id/chunk_id/title/source_type/page/section/quote/evidence_level 素材）、二（技术边界：pgvector/OpenAI SDK、仅必要时引入 LlamaIndex——本卡不引入）、隐私条款（AI 最小化数据传输：本卡无 LLM 调用、零外发，天然满足）、十九（测试项 14 Citation Binding 属 G6）
- 当前关卡与前置能力：G5；前置 G1（已关闭）；与 G4 无依赖（独立底座，G6 同时消费两者）
- 已有代码（AI 盘点后填写）：
  - 后端：G1～G4 全套；夹具模式先例两处（indicator_dictionary 22 条 / state_rules 20 条：迁移 bulk_insert + is_demo + 生产不可启用）；可插拔抽象先例（G2 `StorageBackend` → Provider 接口参照）；审计框架；无任何 knowledge/embedding/LLM 代码与依赖
  - 基础设施：RDS PostgreSQL 16 **pgvector 0.8.0.1 已安装可用**（2026-10-21 实测：available + installed；扩展属共享库其他租户，属主不影响本 schema 使用 vector 类型）
  - 前端：无对应原型页（P08 证据侧栏属 G6）；侧栏无知识库入口（V1 排除知识/规则运营后台）
- 允许修改的范围：backend（新增 `app/knowledge/`（provider 抽象 + 本地演示嵌入 + 分块摄入 + 检索 service）、`app/rules/fixtures/` 同级的知识演示夹具、models/schemas/services/api + 迁移 0005、audit 事件；pyproject 如需依赖仅允许 numpy 级本地库或零新增）、README、`docs/workflow/current-status.md`、`docs/workflow/authenticity-register.md`。前端：无改动
- 明确不做／禁止改动：
  - LLM 调用、三维解释、客户话术、AI 任务状态机（全部 G6）；conclusion-level citation 表与结论绑定（G6 随 AIAnalysisVersion/AIExplanation 建）
  - 知识库管理页面、文档上传 UI、运营后台（V1 排除项）；知识文档文件摄入管道（正式导入方式待 D05，本卡夹具由迁移版本化插入）
  - 正式知识源白名单与证据等级的医学定值、冲突处理规则（D05 未交付；字段结构预留、值域为演示占位）
  - 正式 embedding API 接入（需密钥/费用/文本外发评估；留 Provider 接口，D05 或部署阶段再切）
  - 修改 G1～G4 既有 API 行为与表结构（只增不改）
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：自写合成中文医学常识说明文本（**非真实文献摘录**），8～12 篇文档 / 约 30～60 chunk，覆盖八系统与常见指标话题（如「总胆固醇与血管健康」「尿酸代谢途径」「肝功能指标的意义」），含 section/page 元数据与演示证据等级
  - 输出：`knowledge_documents` + `knowledge_chunks`（含 embedding 向量列）两表；检索 API 返回 top-k chunk（相似度分数 + 文档元数据 + 原文片段 + evidence_level + is_demo）；审计 knowledge_searched / knowledge_documents_listed
- API／数据表／迁移影响：
  - 迁移 0005：`CREATE EXTENSION IF NOT EXISTS vector`（已装则 no-op）+ 两张表：`knowledge_documents`（title、source_type、source_name、version、evidence_level（演示枚举）、status、is_demo、created_at）；`knowledge_chunks`（document_id 外键、seq、content、page、section、embedding `vector(N)`（维度随 Provider 固定）、created_at）+ 夹具 bulk_insert（文档与分块文本随迁移版本化）
  - API：`POST /api/v1/knowledge/search`（body：query 必填、top_k 默认 5 上限 20、可选 system 过滤；登录即可——知识库为全局医学知识不做 owner 隔离，但写审计）；`GET /api/v1/knowledge/documents`（文档列表，is_demo 全标）
  - `EmbeddingProvider` 纯接口（`embed_texts(list[str]) -> list[vector]`，维度常量）+ `LocalHashEmbedding` 演示实现（确定性、离线、零依赖；用于打通链路与测试，**不承诺语义检索质量**）；正式 Provider（OpenAI 兼容）留接口待密钥与 D05
  - 检索 service：查询文本 → Provider 向量化 → pgvector 余弦距离 top-k → 组装文档元数据与引用素材字段
- UI 操作路径：无前端页面（医生端知识证据展示属 G6 P08 证据侧栏；V1 无知识库管理页）。验证经 pytest + curl
- 异步或外部系统依赖：无新增（摄入由迁移同步完成、检索同步执行、不占 Dramatiq、无外部网络调用）
- 医学规则、引用和审核门禁：演示文档全部 `is_demo=true`（合成说明文本，禁止作为正式医学依据或进入正式报告）；evidence_level 值域为演示占位（如 demo-a/demo-b），D05 交付正式等级后仅替换数据；检索结果仅证据素材（无结论字段、无建议字段）；无 LLM、无客户数据外发（隐私最小化前置满足）；正式文档导入、白名单与冲突规则待 D05

## 开工前置条件（已确认：2026-10-21 用户拍板，四项均按推荐执行）

| 事项 | 决定 |
|---|---|
| 嵌入方案 | A：可插拔 EmbeddingProvider + 本地确定性演示嵌入（离线/免费/零外发，检索质量为演示级）；正式 Provider（OpenAI 兼容）留接口，切换不改业务代码 |
| 演示知识内容 | 自写合成中文说明 8～12 篇（约 30～60 chunk，覆盖八系统与常见指标话题；非真实文献摘录，`is_demo=true`） |
| 检索 API 暴露 | 暴露 search + documents 两个最小端点（登录 + 审计；G6 与 curl 联调可用） |
| citations 表 | 本卡不建（G6 随 AI 结果版本建，YAGNI） |

## 可复现验收用例
1. 正常检索：`POST /knowledge/search`「总胆固醇升高的机制」→ 返回相关演示 chunk 按相似度排序，每条含 document_id/version/title/section/page/content/evidence_level/`is_demo=true`/分数；同一查询两次结果一致（本地嵌入确定性）
2. 边界：无匹配话题 → 空列表不报错不伪造；top_k 超上限 422；query 空 422；未登录 401
3. 追溯与版本：chunk → document 外键与 version 可查；documents 列表 is_demo 全标；夹具随迁移版本化（干净库 alembic upgrade head 可重建全部演示数据）
4. 诚实性与隔离：检索响应无任何医学结论/建议字段；审计 knowledge_searched 落库；全程无外部网络调用（Provider 为本地实现，抓包/代码审均可证）

## 完成定义
[ ] 读过现有源码且复用夹具与可插拔抽象模式（不重复造轮子）
[ ] 迁移 0005 干净库可执行（含 extension no-op 与夹具插入；hssm_test schema 同样通过）
[ ] Provider 与分块摄入可独立单测；检索 service 集成测试（TDD：先 RED 后 GREEN）
[ ] API 实测（pytest + curl）：检索/列表/401/422/审计
[ ] 安全与医学边界复核（is_demo 全链路、无 LLM、零外发、无结论输出、全局知识+审计的访问模型）
[ ] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[ ] 本轮停止，不自动开始 G6

## 验证结果
- 实际命令：
- 真实输出摘要：
- 未运行项与原因：
- 修改文件／API／数据表：
- 新阻塞、下一建议：
