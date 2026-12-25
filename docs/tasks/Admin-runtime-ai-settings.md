# 任务卡：Admin-runtime-ai-settings（管理台实时配置分析依据）

- 任务卡 ID／名称：Admin-runtime-ai-settings
- 起草日期／状态：2026-12-25 用户确认「先实现第一张卡」后开工；同日工程完成，待用户审核
- 业务场景与目标：依据模式、每系统文献 top-k、检索阈值目前只来自 `.env`，且 `get_settings()` 进程内缓存；API 与 Dramatiq worker 是两个进程，改环境变量必须重启两边才生效。本卡让管理员在管理总览修改这三项，保存后无需重启，下一次新分析 / 新检索立即使用新值。
- 对应既有设计：`docs/plans/2026-11-29-knowledge-evidence-mode-design.md`（开关可逆）；管理台最小突破沿 Admin-console（D14）。密钥与 Provider 仍只读 `.env`。
- 当前关卡与前置能力：Knowledge-evidence-mode、Knowledge-embedding、Admin-console 已关闭。本卡迁移 `0021_runtime_ai_settings`（down_revision=`0020_report_indicator_aliases`）。

## 拍板口径（本卡按此实施）

1. **库覆盖环境默认**：`runtime_settings` 有合法行则以库为准；无行则回落 `Settings`。管理员改过之后，改 `.env` 并重启**不会**打回库值。
2. **恢复环境默认**：管理台可清除这三项覆盖行，重新跟随 `.env`。
3. **实时边界**：只影响之后新发起的分析与检索；进行中任务沿用启动时快照；历史任务与已发布报告不变。
4. **本卡只做三项**：`AI_EVIDENCE_MODE`、`AI_KNOWLEDGE_TOP_K`、`KNOWLEDGE_MIN_SCORE`。Provider、密钥、Embedding 厂商、worker 模式、OCR、Langfuse 仍留 `.env`。
5. **追溯**：任务行已有 `evidence_mode` 快照；本卡为新任务补记执行时点的 `knowledge_top_k` 与 `knowledge_min_score`（存量行可空）。
6. **切知识库不硬拦**：规则型文档为 0 或 Embedding 为 `local_hash` 时沿用现有告警，确认后仍允许保存。

## 允许修改的范围

- 后端：迁移 `0021`、`runtime_settings` 模型与解析服务、`admin` 读写接口与审计、编排 / 检索改读解析结果、任务快照列、测试、`conftest` 清理覆盖行
- 前端：管理总览编辑区、`api/admin.ts`、类型、侧栏与规则页随保存刷新
- 文档：本卡、`docs/workflow/current-status.md`、操作手册管理员段

## 明确不做

- 不把密钥、数据库 / Redis 连接、Provider、Embedding 地址入库或做成热切换
- 不改校验墙、报告门禁、医生审核流
- 不改干预文献写死的 top-k 6
- 不发版、不改生产 `.env`

## 验收

1. 表空时行为与现在一致：跟随 `.env` / 测试钉死值。
2. 管理员保存后，不清缓存、不改环境变量，`GET /admin/ai-config` 与下一次 `full_analysis` 使用新值。
3. 库覆盖优先于随后改动的环境变量。
4. 恢复默认后重新跟随环境变量。
5. 医生 403；非法值 422；审计记录新旧值。
6. 历史任务快照不被改写。
7. `vue-tsc` / `build` 通过；管理总览可保存并看到侧栏随模式变化。
