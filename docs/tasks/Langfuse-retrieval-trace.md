# 任务卡：Langfuse-retrieval-trace（分析检索过程接入 Langfuse）

- 任务卡 ID／名称：Langfuse-retrieval-trace
- 起草日期／状态：2026-12-25 用户确认「检索过程也要被Langfuse跟踪到」后开工；同日工程完成，待用户审核
- 业务场景与目标：三引擎分析的真正向量检索发生在编排器预检索与干预文献检索，不在 `search_knowledge` 工具。当前第一次检索发生在根 Trace 启动之前，第二次检索夹在阶段之间且无独立观测。本卡让这两次检索都出现在同一次 `full_analysis` Trace 中，可按系统查看 query、阈值、命中与分数。
- 对应既有设计：Langfuse 旁路（`observability.py`）只读、故障隔离、`LANGFUSE_CAPTURE_CONTENT` 控制正文。
- 当前关卡与前置能力：Langfuse 接入、Knowledge-evidence-mode、运行时依据配置。无迁移。

## 拍板口径（本卡按此实施）

1. **根 Trace 提前**：`full_analysis` 根观测在八系统预检索之前启动，检索与三段分析同一条 Trace。
2. **观测形态**：父 Span `retrieval.systems` 下挂八个 `as_type=retriever` 的 `retrieval.system.<code>`；知识模式在状态段之后、决策段之前记录 `retrieval.intervention`。
3. **记录内容**：metadata 始终含 system / top_k / min_score / include_rule_kinds / hit_count。`LANGFUSE_CAPTURE_CONTENT=true` 时 input 含 query，output 含命中的 chunk_id / document_id / title / section / score / 截断正文；关闭正文时只保留 query 长度与命中标识，不上报 query 与 chunk 正文。
4. **故障隔离**：Langfuse 打点失败不影响检索与分析主流程。
5. **不改检索语义**：query 构造、top-k、阈值、过滤条件与现口径一致。`search_knowledge` 仍是快照回读，不改成现场检索。

## 允许修改的范围

- 后端：`observability.py`、`orchestrator.py` 检索打点与 Trace 起点、观测测试、本卡、`current-status.md`
- 不改：检索算法、Prompt、前端、迁移、管理台

## 验收

- 开启 Langfuse 的全量分析 Trace 中，八系统检索观测出现在 `stage.state.attempt_1` 之前
- 知识模式另有 `retrieval.intervention`
- 关闭正文时观测中不含 query 原文与 chunk 正文
- Langfuse 故障时分析仍 succeeded
- 定向测试通过

## 完成记录

- 新测试 RED 后 GREEN。定向 41/41。真实 Langfuse 合成检索冒烟可见 8 个 RETRIEVER。worker 已重启。
- 真实 DeepSeek 全量分析 Trace 未验证。历史 Trace 不回填。
