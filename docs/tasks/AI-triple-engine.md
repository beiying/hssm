# 任务卡：AI-triple-engine（三引擎 AI 分析 · 后端）

- 任务卡 ID／名称：AI-triple-engine
- 设计依据：`docs/plans/2026-11-22-ai-triple-engine-design.md`（十项拍板+全部技术细节）；关联登记 D13（方向二）/D15（评分）/D16（框架）/D11（外发）
- 业务场景与目标：业务方确认三引擎（State/Knowledge/Decision）全部 AI 实现，一次 AI 分析同时产出三类内容；本卡实现后端全链路（编排/契约/校验/落库/评分/迁移/旧端点退役），完成后系统即刻可端到端（旧五页自动显示 AI 结论）。
- 对应 PRD V1.1 章节：2.2 八大系统、8.1 四级状态、风险与干预章节——**与基线存在已登记冲突（D13），凭证齐前全链路演示态**
- 对应 Master Prompt 章节：五/六（结构化结论边界）——同上，已登记冲突走 D13 凭证制
- 当前关卡与前置能力：G1～G11 关闭 + OCR-real-engine + Admin-console 收官；本卡为非能力关卡大卡（同 Admin-console 先例）
- 已有代码（盘点）：
  - `app/ai/`：provider 协议 + deepseek/local_demo + service.run_task（读 DB active 模板 + prompt_versions 追溯 + 表空回退）
  - `app/rules/`：三引擎纯函数（保留，admin 试算依赖）+ fixtures
  - `app/services/`：state/risk/intervention_service（写四张结果表的模式参考）、prompt_service
  - 结论表模型：system_state_results / risk_results / intervention_results / ai_explanations / knowledge_citations
  - 检索：knowledge_chunk pgvector + citation_snapshot 构造（G6 引用接地）
  - admin：规则版本化/试算（纯函数引擎，不受本卡影响）
- 允许修改的范围：`app/ai/`（编排层+契约+校验）、三张结果表加列、`ai_analysis_tasks` 扩展、新表 `ai_agent_steps`、迁移 0012、三 calculate 路由退役、报告门禁判据、相关测试、pyproject 新增 pydantic-ai 依赖
- 明确不做／禁止改动：**前端零改动（归卡 2）**；规则引擎代码不删；`doctor_final_*` 医生覆盖机制不动；GET 查询端点不动；admin console 不动；`ai_analysis_versions` 医生编辑层退役但表保留（历史数据）；禁词/完整性校验不得移入可编辑模板
- 输入与输出（示例合成）：输入=已确认指标（标准名+数值+单位+参考范围+方向）+ text_blocks + 性别/年龄；输出=三段 JSON（契约见设计文档第四节，真实枚举）+ 评分 + 落库行
- API／数据表／迁移影响：`POST /api/v1/cases/{id}/ai-analysis` 新增；任务查询扩展 analysis_type+阶段进度；`POST /state|/risk|/interventions/calculate` → 410；迁移 0012（任务表 6 列 / ai_agent_steps 新表 / 三结果表 source+ai_task_id / system_state_results 补 is_demo / elevated→high 数据映射 / prompt 三 key 种子）
- UI 操作路径：本卡无前端；验证经 API + 旧五页自动展示（读同表）
- 异步或外部系统依赖：Dramatiq worker（**改动须重启 worker**——10-25 教训）；DeepSeek 真实 API（dev 默认）；Pydantic AI 新依赖（D16 白名单）
- 医学规则、引用和审核门禁：三凭证（D13）齐前一切结论演示态；输出校验墙四层（结构/拒答/禁词/重试失败）不可绕过；评分公式版本化（D15）；agent 工具全只读；轨迹全量留痕；is_demo OR 三链（provider/知识/规则）

## 可复现验收用例

1. 正常路径：mock provider（脚本化轨迹）跑通 full_analysis → 四表落库（source='ai'、is_demo 正确、hit_rule_codes ⊆ 装载集）+ score 正确 + ai_agent_steps 轨迹完整 + input_snapshot/raw 三段可回放。
2. 错误输入／权限异常：契约违规（枚举越界/条数不符/引用编造/必填缺失）→ 带纠正重试一次 → 仍败 failed（错误如实记录）；越权案例 404；轮次/预算超限 failed；白名单外工具调用拒绝。
3. 数据追溯与版本：同结论同分（评分确定性）；prompt_versions 落三 key；模型版本留任务；轨迹逐轮可查。
4. 医学/证据不足：无肝功能指标输入 → 肝脏 unassessed_reason 必填；无白名单 → 补剂类 no_recommendation+empty_reason；无检索依据维度 → insufficient 固定文案不经 LLM；禁词文本 → failed。
5. 旧端点：三 calculate 410；GET 全部 200 不变；报告门禁新判据（full_analysis 成功）生效、旧判据路径不再放行。
6. 迁移：0012 upgrade/downgrade 于测试库通过；存量 elevated → high 映射核验。
7. is_demo OR：真实 provider 配置 + 演示知识 → 任务演示态（集成测试锁定）。

## 完成定义

[x] 读过现有源码且避免重复代码（编排层复用 service.run_task 模式）
[x] API/数据模型实际可用（含 410 退役）
[x] 迁移 0012 测试库通过（升级+回滚）
[x] pytest 全量真实运行（新增：护栏/契约/评分/注入/端到端；改写：旧 calculate 集成测试）并记录结果
[x] dev 库真实 DeepSeek 端到端一次（任务成功、四表落库、报告链路走通、演示标注正确）
[x] 安全和医学边界复核（校验墙四层/工具只读/is_demo OR/外发清单与 D11 登记一致）
[x] `docs/workflow/current-status.md` 已更新
[x] 本轮停止，卡 2（AI-analysis-page）不自动开工

## 验证结果

- 实际命令：
  - `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib uv run pytest -q`（全量）
  - `uv run alembic upgrade head`（dev 库 0011→0012）
  - dev 端到端：redis-server + `uv run dramatiq app.workers` + `uv run uvicorn app.main:app`（API 带 DYLD 变量，PDF 渲染所需）→ 登录 e2e_doctor → 上传合成 xlsx（rapidocr/excel-direct 5 行）→ 逐行确认 → confirm calculable → `POST /api/v1/cases/13/ai-analysis` → 轮询 → 报告 generate/publish/h5-link → 公开 H5/PDF curl
- 真实输出摘要：
  - **pytest 全量 461/461 全绿（18:01 真实运行）**；新增 61 项（契约对抗 24 / 评分 8 / 语料 5 / 迁移升降级 2 / 端到端与旧页联动 7 / 护栏与注入 8 / 端点退役 2 / 门禁新判据 3 + 若干断言随改写吸收）；改写 9 个旧测试文件（state/risk/intervention/ai_analysis/report_sections/report_publishing/admin_console/admin_rules 拼写/indicator_marks/夹具），旧 calculate 语义类测试改服务层直调或并入新端点
  - 迁移 0012：测试库升降级全链路过（独立 schema 真实跑 alembic）；dev 库升级核验：risk_results 5 行 elevated→high、doctor_final_level 零残留、干预条件 match_level 零残留、六 key v1 active 种子、7 条存量任务回填 explanation
  - **dev 真实 DeepSeek 端到端（案例 13，任务 8）**：三段全过 succeeded/stage=done/**score 71（demo-v1）**/model=deepseek-chat/**is_demo=True（OR 链：演示规则+演示知识）**/token 138,911（预算内）/输入快照 5 指标/三段 raw 齐备；轨迹 44 轮（state 15/decision 6/knowledge 23，真实多轮工具调用）；四表落库 source='ai'（八系统行×8、风险三类 **DLP low/GLU no_elevation/HUA moderate 真实四级**、干预五类 clinical 2+lifestyle 4+nutrition 2 条目+物理修复/精准抗衰空态）；解释 24/24 supported + 50 条接地引用；禁词零命中；报告门禁两项全过 → 草稿 v1 → 发布（审核意见必填）→ H5 公开 200（is_demo True）→ PDF 200（%PDF-1.7 / 446KB 中文）；旧系统总览页自动显示 AI 结论（截图晋升 `docs/design/exports/triple-engine-e2e-state-overview.png`，API 日志实证 GET /cases/13/state 200）
  - dev 端到端排障两处（如实登记）：①Pydantic AI 匿名输出工具下 DeepSeek 以文本收尾致结构校验失败 → 改命名 ToolOutput（submit_state/decision/knowledge，恰好落实分段提交语义）+ 框架内 retries=1 结构纠正；②token 预算默认 150k 对全量语料三段实测 150k~300k 标定过紧 → 调 400k（护栏防失控口径，.env 可调）
- 未运行项与原因：PydanticAI 路径的单元级 mock 测试未做（在线依赖真实 API，以 dev 端到端覆盖；护栏/契约测试经脚本 runner 同一编排层覆盖）；queue 模式在公网 ECS 的验证待下次发版
- 修改文件／API／数据表：后端新增 `app/ai/{contracts,scoring,corpus,runner,pydantic_agent,orchestrator,prompts}.py` + `tests/{test_ai_contracts,test_ai_scoring,test_ai_corpus,test_ai_full_analysis,test_ai_guardrails,test_endpoint_retirement,test_report_gate_full_analysis,test_migration_0012,full_analysis_utils}.py`；改 `app/ai/{service,deepseek_provider}.py`、三规则 API（410 退役）、`ai_analysis.py`（新 POST + /start 410）、`report_service.py`（门禁两项）、三个 GET 服务（calculated 判据 + source 字段）、`prompt_service.py`（六 key 加载）、`risk_engine.py`（四级词表+别名归一）、`risk_templates.py`、`schemas/{risk,ai,state,intervention}.py`、`config.py`、`pyproject.toml`（+pydantic-ai 2.71.0）、迁移 `0012_ai_triple_engine.py`、模型四文件、干预夹具 REVIEW/ENTRIES 词表归一。API：新 `POST /cases/{id}/ai-analysis`；退役 410 ×4（三 calculate + /ai-analysis/start）；GET 全部零改动（brief/schema 增量字段）。数据表：ai_analysis_tasks +9 列、新表 ai_agent_steps、三结果表 +source/+ai_task_id、system_state_results +is_demo、prompt_templates 种子 6 key
- 新阻塞、下一建议：无新阻塞。遗留三件待用户裁决/后续卡：①AdminRulesView 的 RISK_ACTIONS 下拉与旧风险页标签映射仍为旧两级词表（本轮按「admin console 不动/前端零改动」未触碰；admin 建新规则可用 JSON 模式输四级值，引擎已兼容；建议随卡 2 或 admin 微调卡做 3 行数据同步）②公网 ECS 待发版（迁移 0012 + pydantic-ai 依赖镜像重建 + worker 重启）③卡 2 AI-analysis-page 按需另起
