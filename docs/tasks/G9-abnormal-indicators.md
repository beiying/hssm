# 能力任务卡：G9 异常指标标记 / 医生人工标注 / OCR 与 State 联动 / 医生结论编辑 UI

- 任务卡 ID／名称：G9-abnormal-indicators（异常指标三态标记：正常/临界/异常 + 医生覆盖标注 / 案例级指标汇总页 P13 / P07 医生结论编辑与追溯对比表优化）
- 业务场景与目标：医生在案例级「异常指标」页查看全部已确认指标行的**三态标记汇总**（数值/单位/参考范围一目了然）→ 系统按**数据层几何规则**派生 正常/临界/异常（临界=值在报告参考区间内但距上下限 ≤10% 区间宽度，演示参数 is_demo，非医学结论）→ 医生可逐条**覆盖标注**（三态 + 人工备注，算法派生与医生标记分存留痕）→ 与 **OCR 校验**（来源任务跳转）和 **State 追溯**（该指标参与的系统与命中规则码反查）双向联动；同时补齐 **G4 遗留**：P07 医生结论编辑对话框（走既有 doctor-final API）与追溯抽屉顶部算法/医生结论对比表视觉优化。全程审计，LLM 零参与。
- 对应 PRD V1.1 章节：12（医生端模块表「异常指标标记」：正常/临界/异常、数值、单位、参考范围、人工备注；**与 OCR 校验、State 追溯联动**；同表「系统总览」行明确 V1 不要求历史批次时间轴）、13.2（报告章节含「异常指标」——本章仅定位来源，报告渲染归 G10）
- 对应 Master Prompt 章节：八（原始值与标准化值并存、无法解析/无规则不猜测——临界派生沿同一口径：无参考范围或无值不派生、显示「无法比较」）、十一（医生端侧栏「AI 辅助分析」组含「异常指标」导航项）、十二（状态颜色+文字双通道、数据可追溯优先、重要医学信息优先展示）
- 当前关卡与前置能力：G9；前置 G3（已关闭，ocr_indicators/字典/数据层 flag 先例）+ G4（已关闭，state_rule_executions.input_snapshot 逐行 source.row_id / algorithm 与 doctor 分存先例 / doctor-final API）+ G8（已关闭，页面与侧栏接线先例）
- 已有代码（AI 盘点后填写）：
  - 后端可复用：`ocr_indicators` 行模型（raw_*/normalized_*/ocr_original 快照/edited_by·at/reviewed_by·at）、`indicator_service.refresh_row_state`（flag 二值比较与优先级链 unrecognized > low_confidence > abnormal/normal）、`parse_reference/parse_value`（参考范围解析）、`_build_observations`（案例级 calculable 指标行查询模式）、G4 `state_rule_executions`（input_snapshot 含逐行 source.row_id、trace 含命中规则）、G4 `PUT /cases/{id}/state/{system}/doctor-final` API（编辑 UI 直接接线，后端零改动）、统一错误体/审计框架/案例属主 404；迁移 0001~0008
  - 前端可复用：P07/P12 页面骨架（案例选择器+query.caseId/信息条/筛选/抽屉/对话框/三型空态/演示横幅/页脚）、StatusBadge 双通道、P06 校验页跳转模式、P07 医生结论并列展示位
  - 不存在：「临界」任何判定逻辑与展示、医生指标标注字段/表列、案例级指标汇总 API、异常指标页面（侧栏项现为 `pending: 'G9'` 占位）、P07 医生结论编辑对话框
- 允许修改的范围：backend 新增 `app/services/indicator_mark_service.py`（纯函数三态派生 + 查询组装 + 医生标注写入）+ schemas/api（2 端点）+ 迁移 0009（`ocr_indicators` 加 4 列：doctor_mark/doctor_note/doctor_marked_by/doctor_marked_at，algorithm 派生与医生标记分存沿 G4 先例）+ 审计 1 事件（indicator_doctor_marked）；前端阶段一 Pencil 新增 P13「异常指标」帧（1440×900，第三行；导出 PNG 用户核对后手动 Cmd+S），阶段二 `views/AbnormalIndicatorsView.vue` + `api/indicators.ts` + types + 路由 `/abnormal-indicators` + 侧栏「异常指标」转正 + P06 页脚/P07 入口联动（query.caseId）+ P07 医生结论编辑对话框与追溯对比表优化；README、current-status、authenticity-register、pencil-code-mapping.md；pyproject **零新增依赖**
- 明确不做／禁止改动：
  - 不改 G3 校验门禁与 `flag` 现有值域/语义（borderline 为**服务层派生层**不入 flag 列；needs_review 计算不受医生标注影响——G3 门禁管确认前数据处置，G9 标注发生在确认后医学侧，两者独立）
  - 不引入任何医学阈值：临界比例 10% 为**数据层几何演示参数**（is_demo，D02「参考范围策略」交付后按正式策略替换并走 P06 审查）；无参考范围/无值的行不派生临界，显示「无法比较」不猜测
  - 医生标注不改变算法派生结果（分存并列，沿 G4/G7/G8）；不作为 State/Risk/干预引擎输入（引擎输入仍仅取 normalized_*，不改 G4~G8 引擎）
  - 不做跨案例汇总/历史批次时间轴（PRD 12 明确 V1 不要求）；不做报告章节渲染（归 G10）；不做指标级 LLM 解释（归 G6 既有链路）
  - 禁词文案约束沿 G7/G8（概率/确诊/治愈/疗效保证/一定/必然不入文案）；不修改 G1~G8 既有 API 行为与表结构（只增不改）；不引入微服务/复杂框架
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：案例下全部 calculable 任务的指标行（dev 库 case 3 可用：mock 7 行样本——TC 5.2[异常]/LDL-C 3.36[正常]/FPG 5.4+别名换算行/低置信 3 行等；测试自建链路沿 G7/G8 模式）
  - 输出：GET 汇总 = 行列表（raw 名+标准名/code、raw 值+标准化值+换算标注、单位、报告参考范围原文、系统派生三态[含 unrecognized/low_confidence 透传与「无法比较」态]、医生标注三态+备注+留痕人/时间、来源任务与文件名、state_usage 联动[参与系统+命中规则码，取最新 state execution]）+ 三态计数汇总 + is_demo 标注；PUT = 医生标注落库留痕（mark 必填三态、note ≤1000 可选、by/at 留痕、重复标注覆盖更新）+ 审计事件
- API／数据表／迁移影响：
  - 迁移 0009：`ocr_indicators` 加 4 列（doctor_mark ∈ normal/borderline/abnormal nullable、doctor_note String(1000) nullable、doctor_marked_by FK users nullable、doctor_marked_at nullable）；**零新表**；干净库可执行且不破坏 G1~G8（hssm_test 同样通过）
  - API：`GET /api/v1/cases/{id}/indicators`（案例属主 404；仅 calculable 任务行；未确认任务存在时附带引导信息「N 个任务待校验」；无案例数据显式空态）、`PUT /api/v1/cases/{id}/indicators/{row_id}/doctor-mark`（行不属于该案例 404、非法 mark 422、note 超长 422、未登录 401）
  - 审计：indicator_doctor_marked（meta 含 row_id/mark/note 有无）
  - 医生结论编辑：前端接线既有 `PUT /cases/{id}/state/{system}/doctor-final`（后端零改动）
  - 派生纯函数：`derive_mark(flag, raw_value, raw_reference_range, ratio=0.1)`，优先级 unrecognized > low_confidence > abnormal > borderline > normal；ratio 常量 is_demo 标注；独立单测锁定
- UI 操作路径：侧栏「AI 辅助分析 → 异常指标」→ `/abnormal-indicators`（按 P13：案例选择器+信息条[客户/任务数/指标总数/三态计数/is_demo Tag]+筛选 tabs[全部/异常/临界/已人工标注]+指标表[8 列：指标/数值/单位/参考范围/系统判定/医生标注/来源/State 联动]+医生标注对话框[三态下拉+备注+留痕说明]+来源跳 P06 详情+State 联动 chip 跳 P07 追溯）；P07 增强：系统卡医生结论行「编辑结论」按钮 → 对话框（四态下拉+reason 必填+算法/医生并列预览）→ 既有 API；追溯抽屉顶部算法/医生对比表视觉优化；空态三型（无案例/无可计算数据[引导上传与 P06 校验]/有数据无异常提示）
- 异步或外部系统依赖：无新增（同步查询与写入；无 Worker；无外部网络调用；零 LLM）
- 医学规则、引用和审核门禁：三态标记为**数据层比较非医学结论**（页面明示，沿 G3 口径）；临界比例参数 is_demo 全链路标注（常量/GET 响应/页面横幅），D02 交付后仅替换参数与策略并走 P06 审查，派生结构不动；医生标注分存留痕（算法派生原值并列保留，人/时间/备注可查）；State 联动信息只读引用 G4 已留痕 execution（不重算不改引擎）；无参考范围/无值 → 「无法比较」不猜测；文案禁词测试锁定

## 开工前置条件（已确认：2026-10-22 用户拍板，两项）

| 事项 | 决定 |
|---|---|
| 临界判定方式 | **系统数据层判定 + 医生可覆盖**：值在报告参考区间内但距上下限 ≤10% 区间宽度 → 系统派生「临界」；纯几何比较、沿 G3「数据层比较、非医学结论」口径标注；10% 为 is_demo 演示参数（D02 交付后按正式参考范围策略替换）；医生可逐条覆盖标注（分存留痕） |
| 前端页面形式 | **Pencil 原型先行**：沿 G7 P12 先例，先在 hssm-v1.pen 第三行新增 P13「异常指标」帧（1440×900，复用二轮组件），导出 PNG 经用户核对后再实现；.pen 需用户手动 Cmd+S 保存 |

## 可复现验收用例
1. 正常路径：case 3 → GET indicators → 7 行（mock 样本：TC 异常、FPG 别名换算行标准化值正确、低置信 3 行透传 low_confidence、未映射行透传 unrecognized）三态派生正确、参考范围与单位展示、state_usage 联动（TC/UA/FPG 显示参与系统与命中规则码，与 G4 最新 execution 一致）、三态计数汇总一致；医生标注 borderline+备注 → 留痕 by/at、GET 重读一致、审计 indicator_doctor_marked 落库
2. 覆盖与分存：医生标注后系统派生值并列保留（响应两字段分存，DB 直查 doctor_* 与 flag 互不影响）；重复标注覆盖更新（人/时间刷新）；未登录 401、他人案例 404、行不属于该案例 404、非法 mark 422、note 超长 422；未确认任务行不出现在列表且响应含待校验引导数
3. 派生边界：无参考范围或无值 → 不派生临界、显示「无法比较」；值贴边（距边界 ≤10% 区间宽度）→ 临界；值居中 → 正常；超区间 → 异常；低置信/未映射优先于临界（优先级链测试锁定）；P07 医生结论编辑对话框提交 → 已有 doctor-final API 行为不变（算法侧不动，DB 直查）、P08 AI 解读页不受影响
4. 诚实性与医学边界：临界参数 is_demo 三重标注（常量注释/GET 响应字段/页面横幅）；「数据层比较，非医学结论」文案页面明示；禁词不入文案（测试锁定）；零外部网络调用、零 LLM；G3 门禁回归（needs_review 与确认链路行为不变，G1~G8 全量测试通过）

## 完成定义
[ ] 读过现有源码且复用 G3 flag/解析、G4 分存与 input_snapshot、G8 页面先例（不重复造轮子）
[ ] 阶段一：P13 原型帧新增并导出 PNG 经用户核对；.pen 已提醒用户手动保存
[ ] 迁移 0009 干净库可执行（hssm_test schema 同样通过；不破坏 G1~G8）
[ ] 派生纯函数可独立单测（优先级链/贴边/无法比较）；GET/PUT/分存/联动集成测试（TDD：先 RED 后 GREEN）
[ ] API 实测（pytest + curl）：GET/PUT/401/404/422/审计/待校验引导
[ ] 前端 `/abnormal-indicators` 构建通过 + 页面实测（截图核对：信息条/筛选/表格三态双通道/医生标注对话框/联动跳转/空态/演示标注）；P07 编辑对话框与对比表优化截图核对（真实浏览器待用户复核）
[ ] 安全与医学边界复核（派生不猜测、分存留痕、is_demo 标注、G3 门禁回归、G4 引擎不动）
[ ] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[ ] 本轮停止，不自动开始 G10

## 验证结果（2026-10-22 执行完毕）

- 实际命令：
  - `cd backend && uv run pytest -q`（测试库 hssm_test 重建真实迁移 0001→0009；RDS 双 A 记录问题再现，沿先例以 HSSM_TEST_DATABASE_URL 直连 172.16.3.179）
  - `cd backend && uv run alembic upgrade head`（dev 库 0008→0009，直连同上）
  - `cd frontend && npm run build`（vue-tsc 严格 + vite）
  - uvicorn :8000 重启加载 G9 后 curl 端到端（dev 库 case 3，脚本留存于会话临时目录）
  - Chrome headless 截图 5 张（1440 宽，--virtual-time-budget 修复 SPA 挂载时序）
- 真实输出摘要：
  - pytest **234/234**（G1～G8 210 项回归全过 + G9 新增 24 项：派生纯函数 14 + API 10；TDD 全程先 RED 后 GREEN，首 RED 为 ModuleNotFoundError 与预期断言失败）
  - dev 库迁移 0009 成功：`ocr_indicators` 新增 doctor_mark/doctor_note/doctor_marked_by/doctor_marked_at 四列实测（information_schema 核对），零新表
  - curl 端到端：GET → 7 行（mock 样本派生：总胆固醇/低密度/空腹血糖=low_confidence 透传、血红蛋白=normal、尿酸=abnormal、**血葡萄糖 99=上界→borderline**、未映射行=unrecognized）+ summary 三态计数 + 临界规则演示字段（ratio 0.1/is_demo/note 含「非医学结论」）+ state_usage 联动（TC→vascular 命中 VASC-TC-ELEV、尿酸→metabolic 命中 MET-UA-ELEV、FPG 行=参与未命中、血红蛋白/未映射=未引用）；医生标注（尿酸→borderline+备注）→ 署名/时间返回、派生与 flag 不变（分存）、GET 复读一致 doctor_marked=1；改标覆盖（→abnormal）；401/404（案例/行）/422×3（非法 mark/缺 mark/note 超长）；无数据案例显式空态；审计 indicator_doctor_marked 2 条落库（meta 含 row_id/mark/note_provided）
  - 截图 5 张视觉核对通过：①/abnormal-indicators 完整页（演示横幅/信息条统计/筛选 6 项+计数/7 列 7 行/徽标色分布绿黄红橙灰与预期一致/尿酸行医生标注+署名时间/State 联动 chip 命中·参与未命中·未引用三态/页脚边界注释，1440 宽无溢出）②医生标注对话框（系统判定徽标+数值参考范围/三态单选/备注 0/1000/分存说明）③P07 完整页（八卡 4×2/医生结论行已填=值+编辑、未填=填写链接）④P07 追溯抽屉（算法/医生左右对比面板+「对比」分隔+填写结论按钮/输入表/命中规则表）⑤医生结论编辑对话框（四态单选/reason 必填 0/2000/分存说明/保存禁用态）
- 排查与修复：① RED 阶段三处修正——ReportFile 列名 file_name→original_filename、跨案例测试补 _make_calculable 构造、set_doctor_mark 查询加 calculable_only=False 使待校验任务行可命中 409 分支（而非 404）；② RDS 双 A 记录问题再现（沿 G3~G8 先例直连 172.16.3.179）；③ **headless 截图空白根因**：Chrome 截屏发生在 SPA 挂载前（既有页面同样空白，非 G9 代码问题）——加 `--virtual-time-budget` 等待挂载后 5 张全部有内容；④ 视觉核验通道遇 CDN 同名缓存干扰，以重拍唯一文件名解决
- 未运行项与原因：**阶段一 Pencil P13 原型帧未绘制**（执行当日）——Pencil 应用未连接（MCP transport not connected），改为直接按 P07/P12 设计规范实现（前置决定的偏差）。**同日已补画**：Pencil 恢复连接后绘制 P13 帧（Frame `VGW0E`，第三行 x=6120/y=1980，1440×900）——侧栏高亮「异常指标」/演示横幅/信息条/筛选段/7 行指标表（徽标 3 橙+1 绿+1 红+1 黄+1 灰、尿酸行描边「医生 · 异常」覆盖徽标、State 联动三态 chip）/页脚注释；TakeScreenshot 视觉核对通过 + 干净布局扫描零问题 + PNG 导出 `docs/design/exports/VGW0E.png`；pencil-code-mapping.md 已登记。**.pen 需用户手动 Cmd+S 落盘后单独提交**；真实浏览器点击链路待用户复核
- 修改文件／API／数据表：
  - 后端新增：`app/services/indicator_mark_service.py`（derive_mark 纯函数 + GET 组装 + PUT 标注 + state_usage 反查）、迁移 0009、tests 2 个文件 24 项
  - 后端小改：`app/models/ocr_indicator.py`（MARK_* 常量 + 4 列）、`app/schemas/indicator.py`（G9 段 5 模型）、`app/api/v1/indicators.py`（2 端点）、`app/audit/logger.py`（+1 事件）
  - 前端新增：`views/AbnormalIndicatorsView.vue`、`api/indicators.ts`、types/api.ts G9 段、路由 `/abnormal-indicators`
  - 前端小改：侧栏「异常指标」转正、P06 详情状态条「前往异常指标标记」入口（query.caseId）、P07（医生结论编辑对话框 + 卡片编辑/填写链接 + 追溯对比面板 + 页脚入口）、`api/state.ts`（setDoctorFinal）
  - API：`GET /api/v1/cases/{id}/indicators`、`PUT /api/v1/cases/{id}/indicators/{row_id}/doctor-mark`；README 已补 G8+G9 段
- 新阻塞、下一建议：无新阻塞。遗留：① D02 未交付前临界参数 10% 全 is_demo（转正仅换参数与策略走 P06 审查，派生结构不动）；② **P13 .pen 帧待用户侧 Pencil 补画**（含手动 Cmd+S）并同步 pencil-code-mapping.md；③ OCR 任务重试重建行后医生标注随旧行失效（已知边界，重标即可）；④ 医生标注历史仅保留最新一次（覆盖更新语义，逐次历史在审计日志可查）。**下一建议：G10（审核后报告 H5/PDF/版本）或按需先复核 G9**
