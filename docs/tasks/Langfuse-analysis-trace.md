# 任务卡：Langfuse-analysis-trace（分析主路径补齐 Langfuse 跟踪）

- 任务卡 ID／名称：Langfuse-analysis-trace
- 起草日期／状态：2026-12-25 用户确认「根据建议实现对应的跟踪和附属观测」后开工；同日工程完成，待用户审核
- 业务场景与目标：检索已进入 Langfuse，但输入快照、依据装载、引用编号、各段可见依据、正式评分仍不可见；根 Trace 也晚于快照。本卡按既有建议补齐这些跟踪与附属观测。
- 前置：Langfuse-retrieval-trace。无迁移。不跟踪入队、落库、审计、pgvector SQL、医生审核。

## 拍板口径

1. 根 Trace 从输入快照开始；快照失败也留下 Trace。
2. 记录 `input.snapshot`、`evidence.load`、`evidence.refs`、`evidence.stage.<stage>`、`scoring.compute`。
3. 每次检索的 embedding 作为 `RETRIEVER` 下的附属观测；不上传向量本身。
4. 根 metadata 补 `knowledge_top_k` / `knowledge_min_score`。
5. token 预算超限、轮次超限记 event。
6. 正文跟随 `LANGFUSE_CAPTURE_CONTENT`；Langfuse 故障不影响分析。

## 验收

- 开启 Langfuse 的全量分析 Trace 含上述观测，且 `input.snapshot` 早于检索与状态段
- 关闭正文时快照 / 引用表不含指标值与 quote
- 预算或轮次超限时有对应 event，任务仍 failed
- 定向测试通过

## 完成记录

- 新测试 RED 后 GREEN。定向 57/57。真实 Langfuse 合成冒烟可见快照、装载、引用编号、检索与 embedding。worker 已重启。
- 真实 DeepSeek 全量分析 Trace 未验证。历史 Trace 不回填。
