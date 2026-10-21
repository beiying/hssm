# 能力任务卡：G4 State 规则引擎 + 八大系统状态

- 任务卡 ID／名称：G4-state-engine（Rule Engine 技术框架 / 八大系统状态 / 追溯链 / 医生最终结论存储）
- 业务场景与目标：医生在案例维度发起 State 计算：规则引擎读取该案例全部 `calculable` 任务的标准化指标，按规则集（D04 未交付，先以 `is_demo=true` 演示规则夹具驱动）匹配出八大系统（肝脏、血管、肠道、代谢、免疫、内分泌、神经、骨骼肌肉）各自的一级状态（稳态/亚健康/风险/失衡），**结构化结论只能由规则引擎产生，禁止 LLM 自由生成**；全程保存追溯链（输入值→标准化值→命中规则→系统状态→规则版本）；算法结果与医生最终结论分存、互不覆盖；某系统无可用数据时输出「未评估」（≠稳态），证据不足不产生结论。
- 对应 PRD V1.1 章节：8.1 输出模型（四级一级状态；「代偿阶段」仅说明文案）、8.2 规则职责（优先级/互斥组/覆盖策略/人工复核标记；医生最终结论分存；追溯链六环）、8.3 暂待医学定义的关键规则（全部属 D04，见下"明确不做"）、6 业务流程步骤 4、2.2 术语（八大系统命名）
- 对应 Master Prompt 章节：五（State Engine：原始值→标准化值→规则匹配→命中规则→系统状态→医生审核；algorithm_result 与 doctor_final_result 不能覆盖）、六（规则未交付时先实现 Rule 模型/Engine/Condition/Version/Execution/Trace/Conflict/Mock Fixture，`is_demo=true`；**规则内容与执行引擎完全分离，替换正式规则不重写引擎**）、七（数据模型 StateRule/StateRuleExecution/SystemStateResult/DoctorStateReview；不建无意义表）、十一（前端"系统总览"导航）、十二（状态颜色+文字双通道）、十六（API：POST /api/v1/cases/{id}/state/calculate、GET /api/v1/cases/{id}/state）、十九（测试 3.State Rule、4.Rule Priority、5.Rule Conflict、6.Rule Version、7.State Trace、8.Doctor Override）、二十（Phase 4）
- 当前关卡与前置能力：G4；前置 G3（已关闭：2026-10-20 用户复核通过，提交 d29e9da）
- 已有代码（AI 盘点后填写）：
  - 后端：G3 全套——`ocr_indicators`（raw/normalized 并存）+ `indicator_dictionary`（22 条 is_demo 夹具，code 如 FPG/TC/ALT/CREA…）+ calculable 门禁 + `app/rules/fixtures/` 夹具模式先例；案例 CRUD 与 owner 隔离；审计框架；无任何规则/状态代码
  - 前端：四级状态双通道色板（tokens.css：稳态绿/亚健康黄/风险橙/失衡红/未评估灰）、StatusBadge 组件（五态）、P07 八大系统总览原型已完成（SystemStateCard 4×2 + 图例 + 追溯链，hssm-v1.pen，代码未实现）；客户详情「进入分析」按钮当前为待实现提示；侧栏「系统总览」「异常指标」标记 pending G4
- 允许修改的范围：backend（新增 `app/rules/engine.py`（纯函数规则执行引擎）、`app/rules/fixtures/state_rules.py`、models/schemas/services/api + 迁移 0004；audit 事件）、frontend（P07 系统总览页 + 案例选择入口 + 路由 + 侧栏「系统总览」转正 + 客户详情「进入分析」转正；types/api）、`.env.example`（如需）、README、`docs/workflow/current-status.md`、`docs/workflow/authenticity-register.md`
- 明确不做／禁止改动：
  - **任何正式医学阈值、四级状态医学定义、聚合算法、指标→功能失衡→系统映射的正式化**（D04 未交付；夹具规则的数字与归属仅为引擎测试驱动数据，`is_demo=true` 且生产不可启用，UI 全链路演示标注）
  - AI 三维解释/机制解读（G6）、风险等级（G7）、干预（G8）、报告（G10）
  - 年龄/性别/病史/用药/生活方式等非检测字段参与 State（PRD 8.3 待交付；本卡输入仅为检测指标标准化值）
  - HealthProfile/Questionnaire（D03）、「异常指标」独立页面（归 G9 串联时定）、规则运营后台（V1 排除项）
  - 修改 G1～G3 既有 API 行为与鉴权语义、既有表结构（只增不改）
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：案例下全部 calculable OCR 任务的 `ocr_indicators`（normalized_indicator_id + normalized_value；未映射/未换算行不参与）+ is_demo 演示规则集（结构化条件：指标 code + 操作符 + 阈值方向；含 system、priority、exclusive_group、action 状态级别、version）
  - 输出：`system_state_results`（每系统 algorithm_state 或 unassessed、命中规则摘要、doctor_final 可空）；`state_rule_executions`（一次计算的完整追溯 JSONB：逐条输入值/标准化值/命中规则快照含版本/互斥与优先级裁决过程）；审计事件；未计算过或无 calculable 数据时的明确空态与错误信息
- API／数据表／迁移影响：
  - 迁移 0004 新增 3 张表（取舍见前置条件①）：`state_rules`（code、system 枚举、name、condition JSONB、priority、exclusive_group、action、version、is_demo、source、status、created_at；夹具数据由迁移版本化插入）；`state_rule_executions`（case_id、rule_set_version 快照、input_snapshot JSONB、trace JSONB、result_summary JSONB、calculated_by、calculated_at）；`system_state_results`（case_id + system 联合唯一、algorithm_state 不可变、hit_rule_codes JSONB、doctor_final_state、doctor_final_reason、doctor_final_by/at、execution_id 外键、unassessed_reason）
  - API：POST /api/v1/cases/{id}/state/calculate（前置：案例下存在 calculable 任务，否则 409/422 明确提示；每次计算生成新 execution，结果覆盖 system_state_results 的 algorithm 侧但历史 execution 全保留）、GET /api/v1/cases/{id}/state（最新各系统结果 + 追溯摘要 + is_demo 标记）、PUT /api/v1/cases/{id}/state/{system}/doctor-final（body：state + reason 必填；保留 algorithm_state 原值不动；写审计）
  - 规则引擎为纯函数模块（`app/rules/engine.py`）：输入（indicators, rules）→ 输出（hit/裁决/各系统状态），不依赖 DB/HTTP，可独立单测；夹具与引擎分离，D04 交付后仅替换规则数据
- UI 操作路径：侧栏「AI 辅助分析→系统总览」（转正）→ 我的案例选择 → P07 系统总览页：SystemStateCard 4×2（系统名 + 状态徽标颜色+文字双通道 + 命中规则数/关键指标摘要）+ 图例 + 「重新计算」按钮 + 无数据系统显示灰色「未评估」+ 点击卡片展开追溯链（输入值→标准化值→命中规则→规则版本）+ 已有医生最终结论时并列显示「算法结果 / 医生结论」；页顶演示数据标注（is_demo 规则）+ 无 calculable 数据时引导去上传/校验；客户详情案例行「进入分析」转正跳转本页
- 异步或外部系统依赖：无新增（计算同步执行，单案例指标量级小；不占用 Dramatiq）
- 医学规则、引用和审核门禁：夹具规则全部 `is_demo=true`（阈值数字与系统归属均为演示，非医学依据），规则集带版本，执行快照永久留痕；无数据系统输出「未评估」而非「稳态」；无 calculable 任务时拒绝计算并明示原因；医生最终结论仅存储与留痕（reason 必填、人/时间/审计），不改写算法结果；本卡不产生任何面向客户的输出；LLM 不参与状态计算

## 开工前置条件（已确认：2026-10-20 用户拍板，三项均按推荐执行）

| 事项 | 决定 |
|---|---|
| 表结构取舍 | 3 张表：`state_rules` / `state_rule_executions` / `system_state_results`；规则版本与医生结论以执行快照和字段形式内嵌（追溯完整，D04 交付后可无痛演进，不建 StateRuleVersion/DoctorStateReview 独立表） |
| 夹具规则范围 | 八系统全覆盖约 15～20 条演示规则（基于 G3 字典 22 指标；含优先级/互斥组裁决演示；神经、骨骼肌肉等无数据系统演示「未评估」空态）；阈值数字纯属演示，`is_demo=true` |
| 医生覆盖 UI | G4 仅做后端 doctor-final API + P07 并列只读展示「算法/医生结论」；完整覆盖编辑交互并入 G9 医生工作台串联 |

## 可复现验收用例
1. 正常路径：上传→校验至 calculable → 案例系统总览页「重新计算」→ 八系统出结果（含命中规则摘要；无数据系统显示「未评估」）→ 点击系统展开追溯链（输入值→标准化值→命中规则→规则版本完整可查）→ 刷新仍在 → 重新计算生成新 execution 且历史 execution 可查（版本追溯）
2. 错误输入／权限异常：无 calculable 任务时 calculate 409/422 且 message 明示需先完成校验；未登录 401；他人案例 calculate/state/doctor-final 404；system 路径参数非法 422；doctor-final 缺 reason 422
3. 数据追溯与版本：规则命中快照含规则 code/version/条件文本；同一次 execution 内每系统裁决过程可查（优先级/互斥组）；算法结果一经生成不被 doctor-final 改写（两字段并存可对比）；审计含 state_calculated / state_doctor_override
4. 医学/证据不足：某系统无可用指标 → unassessed（≠稳态）；全案例无有效映射 → 全部未评估且不产生结论；LLM 不参与（引擎为纯函数）；演示规则全链路 is_demo 标注（API + UI + 页脚注释）；低置信未处置数据已在 G3 门禁挡住、无法进入计算

## 完成定义
[x] 读过现有源码且避免重复代码（复用 G3 指标行/字典/夹具模式）
[x] API/数据模型/前端实际可用；规则引擎与规则内容彻底分离（纯函数可独立单测）
[x] 必要迁移可在测试库运行（干净库 alembic upgrade head 成功，含 0004 与夹具插入）
[x] 相关 pytest 实际运行并有结果（新增：规则命中/不命中、优先级裁决、互斥组冲突、规则版本快照、追溯链完整、医生覆盖不改写算法结果、无 calculable 拒绝、无数据未评估、401/越权/422、审计）
[x] 前端类型检查与构建实际运行
[x] 安全和医学边界复核（owner 校验、is_demo 全链路、未评估≠稳态、无医学结论外泄、LLM 不参与）
[x] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[x] 本轮停止，不自动开始下个关卡（G5/G6）

## 验证结果（2026-10-20 执行）

- 用户浏览器复核：**2026-10-21 通过**（G4 关闭）
- 实际命令：
  - `cd backend && uv run pytest`（含新增 `tests/test_state_engine.py` 11 项、`tests/test_state_fixtures.py` 6 项、`tests/test_state_api.py` 8 项；均先 RED 后 GREEN）
  - `cd backend && uv run alembic upgrade head`（dev 库 0003→0004；夹具 20 条入库实测 `count(*)=20`）
  - `cd frontend && npm run build`（vue-tsc 严格模式 0 错误）
  - uvicorn + dramatiq + vite 真实链路 curl（登录→建客户/案例→上传→校验 5 行→confirm→calculable→calculate→doctor-final→重算）；Chrome headless 截图 2 张（系统总览页 + 程序化点击展开追溯抽屉）
- 真实输出摘要：
  - pytest **63 通过 / 0 失败**（38 G1～G3 回归 + 25 G4 新增）
  - 计算：`summary={"assessed":2,"unassessed":6,"by_state":{"subhealth":2}}`；血管 subhealth（VASC-TC-ELEV，TC 5.2 vs ≥5.18）、代谢 subhealth（MET-UA-ELEV，UA 480 vs ≥420）、其余 6 系统 `no_input` 未评估；追溯含原始名/任务 id/规则版本 demo-state-1；FPG 双观测值（5.4 + 5.4945）均在输入快照
  - 门禁：无 calculable → 409「案例下无可计算数据…」；未登录 401；他人案例三端点 404；非法 system/缺 reason/非法 state → 422
  - 医生结论：algorithm subhealth 与 doctor risk 并存（by/at 落库）；重算后 execution 1→3 全保留、doctor_* 原样；审计含 state_calculated ×3 + state_doctor_override
  - UI：8 卡片 4×2（亚健康黄/未评估灰双通道）、图例 5 项、演示横幅+页脚注释、医生结论并列显示、抽屉三区块（结论对比/输入指标含来源/命中规则含版本）均核对通过
- 未运行项与原因：抽屉顶部结论对比表视觉对齐为 el-descriptions 默认呈现（视觉分析提示可优化，功能正确，留 G9 一并处理）；未做生产部署（G11）
- 修改文件／API／数据表：
  - 后端新增：`app/rules/engine.py`、`app/rules/fixtures/state_rules.py`、`app/models/{state_rule,state_rule_execution,system_state_result}.py`、`app/schemas/state.py`、`app/services/state_service.py`、`app/api/v1/state.py`、`migrations/versions/0004_g4_state_engine.py`、`tests/test_state_{engine,fixtures,api}.py`
  - 后端修改：`models/__init__.py`、`migrations/env.py`、`api/v1/router.py`、`audit/logger.py`（+2 事件）
  - 前端新增：`views/StateOverviewView.vue`、`api/state.ts`；修改：`types/api.ts`、`router/index.ts`、`components/AppSidebar.vue`（系统总览转正/异常指标归 G9）、`views/CustomerDetailView.vue`（进入分析转正）
  - 文档：README、`docs/workflow/current-status.md`、`docs/workflow/authenticity-register.md`、本任务卡
  - API：POST /api/v1/cases/{id}/state/calculate、GET /api/v1/cases/{id}/state、PUT /api/v1/cases/{id}/state/{system}/doctor-final
  - 迁移 0004：`state_rules`（20 条 is_demo 夹具 bulk_insert）、`state_rule_executions`、`system_state_results`（case+system 唯一）
- 新阻塞、下一建议：无新阻塞（D04 未交付为既有依赖，演示规则全链路标注）。下一建议：用户浏览器复核 P07 页面；复核通过后按流程创建 G5（知识库/RAG，依赖 D05）或 G6（AI 解读，依赖 G4+G5）任务卡
