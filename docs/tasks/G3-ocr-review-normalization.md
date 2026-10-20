# 能力任务卡：G3 OCR 人工校验 + 指标标准化

- 任务卡 ID／名称：G3-ocr-review-normalization（OCR 人工校验 / Indicator Dictionary / 指标标准化）
- 业务场景与目标：OCR 解析完成的报告进入人工校验。医生在 P06 校验页左侧对照原始报告文件，右侧逐条核对指标（名称/数值/单位/参考范围/置信度），修正低置信或识别错误项、确认或更换标准指标映射；系统按指标字典生成标准化值，**原始值与标准化值并存、永不只存标准化结果**。任务状态经 waiting_review→confirmed→calculable；`calculable` 即"可计算门禁"（G4 State 计算的输入资格），存在未处置的低置信/未识别/异常项时不得通过。同步补齐 G2 遗留：OCR 失败重试、原始文件预览/下载端点。
- 对应 PRD V1.1 章节：6（业务流程步骤 3：解析中→待校验→已确认→可计算）、7.2 OCR 与人工校验（低置信/异常/无法识别进人工校验；四态状态机；≥90% 准确率口径属 D01，本卡不宣称）、7.3 标准化规则（优先报告原始参考范围；单位经字典统一；原始+标准化并存；V1 不做历史批次对比）、7.4 待交付依赖（D01/D02）
- 对应 Master Prompt 章节：八（Data Layer：raw_value/raw_unit/raw_reference_range + normalized_value/normalized_unit/normalized_indicator_id 并存；字典四要素 standard_name/aliases/standard_unit/unit_conversion；OCR 状态 parsing/waiting_review/confirmed/calculable）、十一（前端"客户数据→OCR 校验"页面）、十二（状态颜色+文字双通道）、十五（安全与审计）、十六（API：POST /api/v1/ocr/tasks/{id}/confirm）、十九（测试：1. Indicator 标准化、2. 单位换算）、二十（Phase 3 = OCR 校验 + Indicator Dictionary + 指标标准化）
- 当前关卡与前置能力：G3；前置 G2（已关闭：2026-10-18 用户浏览器复核通过，提交 2f24bbf）
- 已有代码（AI 盘点后填写）：
  - 后端：`report_files`/`ocr_tasks` 表与 API（GET /api/v1/ocr/tasks/{id} 等）；`StorageBackend` 抽象 + `LocalFileStorage`；Dramatiq worker（queue/inline 双模式）；Mock OCR 引擎（固定 3 条合成低置信指标，`is_demo=true` + disclaimer）；JWT owner 隔离；审计事件 file_uploaded/file_viewed。**注意**：`ocr_tasks.status` 现为 pending/parsing/parsed/failed，`parsed` 需在本卡迁移为 `waiting_review` 语义
  - 前端：ReportFilesDialog（上传+文件表）、客户详情右栏文件列表 + 3s 轮询；AppSidebar 已含"OCR 校验"导航项（当前点击提示待实现）；P06 校验页原型已完成（hssm-v1.pen：左原始报告预览/右指标表联动），代码未实现
  - G2 遗留待补：OCR 重试接口、文件内容下载/预览端点
- 允许修改的范围：backend（新增 models/schemas/services/api + 迁移 0003；`ocr_engine.py` 夹具扩展为多行指标输出含置信度与参考范围；`ocr.py` API 扩展）、frontend（新增 P06 校验页 + 路由 + 侧栏"OCR 校验"转正；客户详情文件列表增加校验入口；types/api、api client）、`.env.example`（如需）、README、`docs/workflow/current-status.md`、`docs/workflow/authenticity-register.md`
- 明确不做／禁止改动：
  - State 计算、八大系统、阈值与聚合（G4/D04）；风险（G7）；干预（G8）；报告生成/发布（G10）
  - 健康问卷 V1 与数据充分度/异常阻断正式规则（D03，待业务交付后另行安排；本卡门禁仅用"低置信/未识别/异常项全部处置"的工程规则）
  - 正式指标字典与正式单位换算规则（D02 未交付：本卡仅 `is_demo=true` 夹具，禁止把夹具置为正式启用）
  - 正式 OCR 引擎选型接入与"准确率 ≥90%"宣称（D01；Mock 引擎继续用并保持演示标注）
  - 历史批次对比、检测日期多批次排序（PRD 7.3 V1 不承诺）
  - G1/G2 既有 API 行为与鉴权语义；既有表只增不改（`ocr_tasks.status` 值域扩展 + 少量新列除外，见迁移说明）
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：waiting_review 任务下的指标行（Mock 引擎合成为多行：指标名/数值/单位/参考范围/置信度，**必须包含至少 1 条低置信、1 条无法映射到字典、1 条超出原始参考范围的样本**）；指标字典夹具（约 20～30 条常见血常规/肝肾功能/血脂血糖合成条目 + 2～3 条常见单位换算规则，全部 `is_demo=true`）；医生逐条修正/映射/确认操作
  - 输出：`ocr_indicators` 行（raw_* 与 normalized_* 并存，未映射行 normalized_* 为空且 UI 显示"未映射"）；任务状态流转与时间戳；修正留痕（原 OCR 值不可变，记录修改人/时间）；审计事件
- API／数据表／迁移影响：
  - 迁移 0003 新增 `indicator_dictionary`（code、standard_name、aliases JSONB、standard_unit、unit_conversion JSONB、is_demo、source、version、created_at；夹具数据 is_demo=true）与 `ocr_indicators`（ocr_task_id、raw_name、raw_value、raw_unit、raw_reference_range、confidence、flag: unrecognized/low_confidence/abnormal/normal、needs_review、normalized_indicator_id FK 可空、normalized_value、normalized_unit、edited_by、edited_at、reviewed_by、reviewed_at；原始 OCR 字段一经写入不可变，修正仅更新业务字段并留痕）
  - `ocr_tasks` 扩展：status 值域增加 waiting_review/confirmed/calculable，历史 `parsed` 数据迁移为 `waiting_review`（开发库仅演示数据，可安全迁移）；新增 confirmed_at、confirmed_by
  - API：POST /api/v1/ocr/tasks/{id}/confirm（门禁校验：存在 needs_review 未处置项时 422/409 拒绝；仅 waiting_review 可确认）、PUT /api/v1/ocr/tasks/{id}/indicators/{row_id}（修正值/单位/参考范围或更换映射，触发标准化重算）、POST /api/v1/ocr/tasks/{id}/retry（仅 failed 可重试，G2 遗留）、GET /api/v1/files/{id}/content（原始文件流/预览，owner 校验，G2 遗留）、GET /api/v1/indicator-dictionary（映射下拉与字典查看，只读）；既有 GET /api/v1/ocr/tasks/{id} 扩展返回指标行
- UI 操作路径：客户详情文件列表（或侧栏"客户数据→OCR 校验"待校验列表）→ 待校验任务 → P06 校验页：左原始报告预览（图片内联直显；PDF 用浏览器内嵌；xlsx 无预览时显示文件信息与说明）/ 右指标表（raw 列 + 映射 + 标准化列 + 置信度 + 状态徽标颜色+文字双通道）→ 逐条修正/换映射/确认 → 全部处置后「确认完成」→ 状态 confirmed→calculable 徽标；失败任务行提供「重试」
- 异步或外部系统依赖：无新增外部系统（复用 Redis + Dramatiq 与既有 worker；修正/确认/标准化在请求内同步完成，数据量为单报告几十行内）
- 医学规则、引用和审核门禁：人工校验与标准化是数据层处理，**不产生任何状态判断、风险等级、诊断或干预建议**；"异常"标记仅指数值超出报告原始参考范围的数据层比较结果，非医学结论；字典与单位换算全部 is_demo 夹具，API 与 UI 显式"演示"标注，D02 交付前禁止正式化；无法映射的指标标准化列留空并显示"未映射"，不得猜测映射；`calculable` 仅表示数据资格，不构成任何医学结论；逐条修正留痕 + 审计（ocr_confirmed / ocr_indicator_edited / ocr_task_retried / 文件查看沿用 file_viewed）

## 开工前置条件（已确认：2026-10-19 用户拍板，三项均按推荐执行）

| 事项 | 决定 |
|---|---|
| 状态语义迁移 | 迁移 0003 中将历史 `parsed` 批量改为 `waiting_review`（开发库仅演示数据，可安全改写） |
| 字典夹具范围 | 约 20～30 条常见四类（血常规/肝肾功能/血脂血糖）+ 2～3 条换算规则，全部 `is_demo=true`；正式范围属 D02，不扩大 |
| PDF 原件预览 | 鉴权端点输出文件流 + 前端 iframe 内嵌（浏览器原生 PDF 查看器，零新依赖）；实现注意：iframe 加载不带 Authorization 头，需短时效签名 URL 传递访问权并防重放（签名过期短、不可猜测）；xlsx 仍只显示文件信息 |

## 可复现验收用例
1. 正常路径：上传 → Mock 解析 → 任务 `waiting_review` 且带多行指标（含低置信/未映射/异常样本）→ P06 逐条处置（修正 1 条、换映射 1 条、确认其余）→ 标准化值生成且 raw_* 原值保留 → 「确认完成」→ confirmed→calculable → 刷新后指标行、留痕、状态仍在（可追溯）
2. 错误输入／权限异常：未登录 401；他人任务/指标行 404；非 waiting_review 任务 confirm 409/422；存在未处置 needs_review 项时 confirm 被门禁拒绝；非法数值/单位 422 统一错误体；retry 仅对 failed 生效（其他状态 409）
3. 数据追溯与版本：每行 raw_* 不可变，修正后可看出原值→新值、修改人与时间；任务 waiting_review/confirmed 时间戳完整；审计含 ocr_indicator_edited / ocr_confirmed / ocr_task_retried；字典条目带 is_demo 与版本字段
4. 医学/证据不足：未映射指标 normalized 为空 + UI"未映射"，不猜测；字典/换算夹具全链路演示标注；单位换算仅在字典规则内执行、无规则时保持原单位；无任何状态/诊断/建议输出（State 计算接口仍不存在）

## 完成定义
[ ] 读过现有源码且避免重复代码
[ ] API/数据模型/前端实际可用
[ ] 必要迁移可在测试库运行（干净库 alembic upgrade head 成功，含 0003 与状态数据迁移）
[ ] 相关 pytest 等检查实际运行并有结果（新增：指标行 CRUD/修正留痕、标准化与单位换算、门禁拒绝、状态机流转、retry、401/越权/422、审计）
[ ] 前端类型检查与构建实际运行
[ ] 安全和医学边界复核（owner 校验、文件流鉴权、演示标注、未映射空值、无医学结论）
[ ] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[ ] 本轮停止，不自动开始下个关卡（G4）

## 验证结果（2026-10-20 实际执行）

- 实际命令与结果：
  - `cd backend && uv run pytest -q`：**38 通过 / 0 失败**（28 旧回归含 G2 语义更新 + 10 新增：多行指标生成与标记、字典端点、修正留痕与映射更换/解除、非法映射 422、门禁拒绝与 calculable、全解除映射停留 confirmed、G2 遗留空任务 confirm 拒绝/重试重建、failed 重试与非 failed 409、短时效文件流 token 全路径、跨用户 404、我的任务列表上下文）。TDD：新增用例先运行确认失败（RED）后实现转绿
  - `cd backend && uv run alembic upgrade head`：成功（0002→0003，dev schema 新增两表 + ocr_tasks 三列；历史 4 条 `parsed` 迁移为 `waiting_review`；22 条字典夹具入库）
  - `cd frontend && npm run build`：通过（vue-tsc 0 错误）
  - queue 模式实测（redis + uvicorn + dramatiq worker）：上传→worker 消费→`waiting_review` 且 7 行指标（3 低置信/1 异常/1 别名+换算 99 mg/dL→5.4945 mmol/L/1 未映射留空/1 正常）；门禁拒绝 409 带具体条数 message；修正尿酸 480→420 后 flag 回 normal 且 `ocr_original` 保留 480、edited_by 留痕；全部处置后 confirm → `calculable`（confirmed_by/at、calculated_at 落库）；重复 confirm 409；审计 ocr_confirmed×1、ocr_indicator_edited×5；content-token 签发 300s → token 取文件 200 字节一致；token 用于其他文件 401；无凭据 401；fail 文件重试链路（pending→worker→再次 failed，error 留痕）
  - Chrome headless 截图核对：校验列表页（导航高亮/状态徽标颜色+文字/演示标记/门禁注释）与 P06 详情页（8 列指标表完整、待校验行黄色高亮、换算值与映射正确、待处置 5 条与 2/7 计数 DOM 复核一致、PNG 原件预览真实渲染）；布局按宽度自适应（1440 堆叠 / ≥1720 左右并排）
- 未运行项与原因：PDF 原件 iframe 预览在 Chrome headless 截图下不渲染（PDFium 在截图模式下的已知限制）；token URL 已 curl 验证 200+正确 content-type+字节一致，真实浏览器内渲染效果留待用户浏览器复核
- 修改文件／API／数据表：
  - 后端新增：`app/rules/fixtures/indicator_dictionary.py`（22 条夹具）、`app/models/{indicator_dictionary,ocr_indicator}.py`、`app/schemas/indicator.py`、`app/services/indicator_service.py`、`app/api/v1/indicators.py`、迁移 0003、`tests/test_ocr_review.py`；修改：`models/{ocr_task,__init__}.py`、`services/{ocr_engine→7 行样本,ocr_task_service}.py`、`api/v1/{ocr,reports,router}.py`、`api/deps.py`、`core/{security→文件 token,errors→detail dict message}.py`、`storage/{base,local}→read()`、`schemas/ocr_task.py`、`audit/logger.py`、`workers` 不变、`main.py` 描述、`migrations/env.py`、`tests/test_report_files.py`（状态语义更新）
  - 前端新增：`api/ocr.ts`、`views/OcrReview{List,Detail}View.vue`；修改：`types/api.ts`、`api/files.ts`（+getFile/content-token）、`router/index.ts`、`AppSidebar.vue`（OCR 校验转正；异常指标标记改 G4）、`CustomerDetailView.vue`、`ReportFilesDialog.vue`（查看/重试转正）
  - API 新增：GET /ocr/tasks、PUT /ocr/tasks/{id}/indicators/{row_id}、POST /ocr/tasks/{id}/confirm、POST /ocr/tasks/{id}/retry、POST /files/{id}/content-token、GET /files/{id}/content、GET /indicator-dictionary
  - 表/迁移：0003 新增 `indicator_dictionary`、`ocr_indicators`；`ocr_tasks` +confirmed_by/confirmed_at/calculated_at，状态值域扩展并迁移历史数据
- 排查与修复记录：
  - 截图暴露 G2 迁移任务（waiting_review 无指标行）可被 0/0 confirm 且无重试入口——后端补两处边界（空任务 confirm 409「请先重新解析」；retry 放行无指标行的 waiting_review 历史任务）+ 前端空态与「重新解析」按钮，并补测试
  - 8 列指标表在 1440 宽度被横向裁切——改为按宽度自适应布局（窄屏堆叠、≥1720 左右并排）
  - 发现并杀掉一个 G2 时代遗留的旧 dramatiq worker（旧代码）仍在消费同一 Redis 队列，避免旧代码写入脏状态
  - RDS 域名 DNS 双 A 记录（28.0.0.130 PG 握手不通 / 172.16.3.179 正常）导致间歇连接失败——本轮以环境变量临时指向可用 IP 执行，已记入 README 已知问题
- 新阻塞、下一建议：无新阻塞；D01/D02/D03 仍未交付（is_demo 夹具按登记册管理）。建议：1) 用户浏览器复核 G3（重点：PDF 原件 iframe 预览、修正对话框、确认完成流转、G2 遗留任务「重新解析」）；2) 复核通过后提交并关闭 G3；3) 下一关卡 G4（State 规则引擎，D04 未交付先建 is_demo 规则夹具）
