# 任务卡：Knowledge-embedding（真实语义 embedding + 全量重嵌入 · 卡 B）

- 任务卡 ID／名称：Knowledge-embedding（卡 B）
- 设计依据：`docs/plans/2026-11-29-knowledge-evidence-mode-design.md` 第六节（真实 embedding Provider）、第九节 API、第十节测试、第十二节风险；关联登记 D11（embedding 外发范围更新）、D13（知识库依据模式前置）
- 业务场景与目标：知识库检索由演示级 `local_hash`（字符二元组哈希，代码自注「词面重叠近似、不承诺语义检索」）升级为真实语义 embedding（国内 OpenAI 兼容接口），使文献召回具备语义能力——这是卡 A「Knowledge-evidence-mode」真实验证的前置；同时提供混嵌防护与全量重嵌入入口，保证切换 Provider 时不混用向量。本卡独立交付、独立可验证，**建议先于卡 A 执行**。
- 对应 PRD V1.2 章节：知识库与 RAG 检索相关章节（G5 范围）——无基线冲突；外发范围按 D11 登记
- 对应 Master Prompt 章节：数据外发与安全条款（D11）
- 当前关卡与前置能力：G5（pgvector 检索 + citation_snapshot）、Admin-console（知识导入即嵌入、require_admin）已关闭；非能力关卡小卡
- 已有代码（盘点）：
  - `app/knowledge/provider.py`：`EmbeddingProvider` Protocol + `get_embedding_provider()` 工厂（按 `embedding_provider` 设置选择）
  - `app/knowledge/local_hash_embedding.py`：演示嵌入（1024 维，md5 二元组 + L2 归一），默认 Provider，conftest 钉死
  - `app/knowledge/vector_type.py`：`EMBEDDING_DIM` 常量绑定 `LocalHashEmbedding.dimension`（1024）
  - `app/knowledge/search_service.py`：`search_chunks`（余弦 top-k、`MIN_SCORE=0.1` 按 hash 标定、可选 system 过滤）、`list_documents`
  - `app/services/admin_knowledge_service.import_document`：事务内导入，**单次全量 `embed_texts`**（接真实接口后大文档会超请求上限）
  - `app/api/v1/admin.py`：`GET /admin/ai-config`（Provider 只读、密钥掩码）、知识导入 / 列表端点
  - 前端 `AdminHomeView.vue`（Provider 卡）、`AdminKnowledgeView.vue`（导入表单 / 列表 / 提示文案）
  - `deploy/env.prod.example`（AI 配置段）
- 允许修改的范围：`app/knowledge/`（新 Provider 类、工厂、`search_chunks` 过滤与阈值配置化）、`app/core/config.py`（embedding 五项 + `KNOWLEDGE_MIN_SCORE`）、`app/services/admin_knowledge_service.py`（分批嵌入、写入 `embedding_provider`）、`app/api/v1/admin.py`（重嵌入端点、ai-config 扩展）、迁移 **0013**（`knowledge_documents.embedding_provider`）、审计事件、admin 前端两页、部署 env 模板、相关测试
- 明确不做／禁止改动：不改依据模式 / 契约 / 编排 / 检索策略（top-k / query 构造 / `doc_kind` / `include_rule_kinds`）——归卡 A；不删 `local_hash`（默认与测试基线）；不改向量列维度（选 1024 维模型；非 1024 须另立迁移重建列）；`approval_service` 不动；AI 分析前端零改动；**不静默回落**——真实 Provider 失败必须抛错
- 输入与输出（示例合成）：输入=文档块文本列表（批 32 条）；输出=1024 维向量写入 `knowledge_chunks.embedding` + 文档行 `embedding_provider`；重嵌入返回 `{documents, chunks}`；ai-config 返回 embedding 模型 / 维度 / 密钥是否配置（掩码）/ 需重嵌入数
- API／数据表／迁移影响：新增 `POST /api/v1/admin/knowledge/re-embed`（require_admin）；扩展 `GET /admin/ai-config`（`embedding_model` / `embedding_dimension` / `embedding_key_configured` / `embedding_key_masked` / `knowledge_min_score` / `pending_reembed_count`）；迁移 0013：`knowledge_documents.embedding_provider String(30) NOT NULL DEFAULT 'local_hash'`（存量回填）；`search_chunks` 增加 `embedding_provider == 当前` 过滤；`MIN_SCORE` 常量改配置
- UI 操作路径：admin 总览 Provider 卡显示 embedding 模型 / 维度 / 「N 篇文档需重嵌入」+「全量重嵌入」按钮（确认框）+ 告警（Provider 为 local_hash 时「文献检索为词面级演示嵌入」）；知识页列表对 `embedding_provider` 不一致文档显示「需重嵌入」徽标；导入提示文案去掉「D05 转正后可全量重嵌入」
- 异步或外部系统依赖：国内 OpenAI 兼容 embeddings 接口（服务器出网；厂商 / 模型由 `.env` 决定，选可输出 1024 维者）；密钥仅存 `backend/.env`，不入库不入日志；测试全部离线（httpx `MockTransport` + 桩 Provider）
- 医学规则、引用和审核门禁：本卡不产生医学结论；**阈值标定直接影响「无依据」判定**（卡 A 依赖），标定过程与结果须记入状态文档；默认配置下行为零变化；D11 登记知识文本外发至 embedding 服务商

## 可复现验收用例

1. 正常路径：配置 `EMBEDDING_PROVIDER=openai_compatible`（测试用 MockTransport 桩返回 1024 维）→ admin 导入合成文档 → 块向量维度 1024、文档 `embedding_provider=openai_compatible` → `search_chunks` 只命中同 Provider 文档（`local_hash` 文档被排除）→ 调重嵌入 → `local_hash` 文档翻为新 Provider、返回计数正确、审计 `knowledge_reembedded` 写入。
2. 错误输入／权限异常：返回维度 ≠ 配置维度 → 抛错且**不回落 hash**、导入整篇回滚无半成品；429 / 5xx → 退避重试 2 次后失败；缺 `EMBEDDING_API_KEY` → 调用时明确报错；医生 token 调重嵌入 403；重嵌入期间单文档失败 → 该文档如实失败、其余继续、结果如实返回失败清单。
3. 数据追溯与版本：文档行记录 Provider；ai-config 密钥掩码不返回原文；重嵌入审计含 Provider 名与计数。
4. 医学/证据不足：阈值标定——dev 重嵌入后用真实文档做相关 / 无关查询各 3～5 条，记录相似度分布与选定 `KNOWLEDGE_MIN_SCORE`（默认 0.1 保持 hash 行为不变）。
5. 迁移：0013 upgrade / downgrade 于测试库通过；存量文档回填 `local_hash`。
6. 回归：默认 `local_hash` 下全量 pytest 基线不变（含 G5 检索测试）。

## 完成定义
[ ] 读过现有源码且避免重复代码（复用 Protocol / 工厂 / citation_snapshot 不动）
[ ] API/数据模型/前端实际可用（重嵌入端点 + ai-config + admin 两页）
[ ] 迁移 0013 测试库通过（升级 + 回滚）
[ ] 相关 pytest 实际运行并有结果（新增 + 全量基线）
[ ] dev 库真实 embedding：配置国内模型 → 全量重嵌入 → 阈值标定记录
[ ] 安全和医学边界复核（密钥不入库不入日志 / 失败不回落 / D11 登记）
[ ] `docs/workflow/current-status.md` 已更新
[ ] 本轮停止，卡 A（Knowledge-evidence-mode）不自动开工

## 验证结果
- 实际命令：（实施后填写）
- 真实输出摘要：（实施后填写）
- 未运行项与原因：（实施后填写）
- 修改文件／API／数据表：（实施后填写）
- 新阻塞、下一建议：（实施后填写）
