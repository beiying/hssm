# 任务卡：AI-analysis-page（三引擎 AI 分析 · 前端单页五 Tab）

- 任务卡 ID／名称：AI-analysis-page
- 设计依据：`docs/plans/2026-11-22-ai-triple-engine-design.md` 第八节（前端设计，P16 原型）；关联登记 D13（方向二·演示态）/D15（评分展示）/D16（框架，无前端影响）
- 业务场景与目标：卡 1（后端全链路，56ba33b）完成后旧五页读同表自动显示 AI 结论；本卡把五个分析页收敛为 `/ai-analysis` 单页五 Tab（指标/八大系统/疾病风险/专业解读/结构化干预），页头统一「AI 分析」入口（新 POST 端点 + 三阶段进度），旧五路由退役重定向。
- 对应 PRD V1.2 章节：2.2 八大系统、8.1 四级状态、风险与干预章节——**D13 登记路径下演示态**（转正前置=业务方新版 PRD）
- 对应 Master Prompt 章节：五/六（结构化结论边界）——同 D13 登记
- 当前关卡与前置能力：G1～G11 关闭 + Admin-console + AI-triple-engine 卡 1 收官；本卡为前端卡（同 Admin-console 前端部分先例）
- 提交记录：2026-11-28 用户审核通过，随「卡 2 + 11-23 OCR 任务取消/删除增量」一笔提交入库（同批含 11-28 文案统一落在卡 2 文件内的改动）；完成定义 6/6，本卡关闭
- 已有代码（盘点）：
  - 旧五视图：`AbnormalIndicatorsView`（708 行）/`StateOverviewView`（1177，含已过时的规则/AI 双视图切换）/`RiskAnalysisView`（897，旧两级词表）/`AiAnalysisView`（1091，旧解释流+医生分块操作）/`InterventionsView`（1016）
  - `api/aiAnalysis.ts`：start 指向已退役 `/ai-analysis/start`（410）——**必须改新 POST**
  - `types/api.ts`：RiskLevel 旧两级、AiTaskBrief 无 analysis_type/stage/score 字段
  - `stores/caseContext.ts` 跨页案例保持、`useCaseReport.ts` 门禁跳转（target=/ocr-review、/ai-analysis）
  - 跨页引用：CustomerDetailView 两处、OcrReviewDetailView 一处、侧栏两组九项
- 允许修改的范围：仅前端——五个旧视图内容迁入 `components/analysis/*Tab.vue`、`AiAnalysisView.vue` 重写为容器、`router/index.ts` 重定向、`AppSidebar.vue` 收敛、`api/aiAnalysis.ts`、`types/api.ts`、`useCaseReport.ts`/`CustomerDetailView`/`OcrReviewDetailView` 跳转、`AdminRulesView.vue` RISK_ACTIONS 词表（遗留①）
- 明确不做／禁止改动：**零后端零迁移零新 API**（GET 全部原样消费）；后端 doctor-review/retry/cancel 端点保留但新页面不提供分块医生操作入口（拍板⑥：AI 结论直接落库有效，医生审核归报告级）；指标层医生标注保留（设计明示「指标层规则机制不动」）；演示标注与医学红线文案不得删除
- 输入与输出（示例合成）：输入=GET state/risk/interventions/indicators/ai-analysis（含 analysis_type/stage/score 新字段）；输出=单页五 Tab 渲染 + POST 启动任务 + 轮询进度
- API／数据表／迁移影响：消费侧新增字段（AiTaskBrief 四字段、结果行 source）；`POST /cases/{id}/ai-analysis` 替代旧 start；无表变更无迁移
- UI 操作路径：侧栏「AI 辅助分析 → AI 分析」单项 → 页头选案例 → 「AI 分析」按钮（门禁=指标校验完成+无进行中任务）→ 三阶段进度 → 五 Tab 查看；旧路由（/abnormal-indicators、/state-overview、/risk、/interventions）301 语义重定向到对应 Tab（保留 caseId）
- 异步或外部系统依赖：无新增（轮询既有 GET；演示 Provider 同步返回时直接 succeeded）
- 医学规则、引用和审核门禁：页脚红线说明常驻（AI 结论须经医生审核、演示态不构成医学依据）；专业解读只读；风险四级标签与后端词表一致（升高/中度升高/轻度升高/未升高）；评分卡展示公式版本（demo-v1）；报告级审核发布红线不动

## 可复现验收用例

1. 新页五 Tab：`/ai-analysis`（默认八大系统）渲染评分卡（分数/等级/四段色带/结论分布/公式版本）+ 八系统卡（AI 来源标注 + 依据与引用抽屉）；指标 Tab 保留筛选/医生标注/State 联动；疾病风险四级标签；专业解读只读 + 引用折叠；结构化干预五类 + 空态原因。
2. AI 分析按钮：未确认指标禁用（tooltip 说明）；启动 → 轮询三阶段进度（state/decision/knowledge/done）→ 完成自动刷新各 Tab；失败显示错误 + 重试；进行中可取消。
3. 旧路由重定向：/abnormal-indicators→?tab=indicators、/state-overview→?tab=systems、/risk→?tab=risk、/interventions→?tab=interventions，caseId 保留。
4. 侧栏收敛：「AI 辅助分析」+「结构化干预」两组九项 → 「AI 辅助分析 / AI 分析」单项。
5. 跨页跳转：客户详情两入口、OCR 校验「前往异常指标标记」、报告门禁「前往处理」均落新页正确 Tab。
6. 案例保持：换案例后各 Tab 数据联动刷新；caseContext 跨页保持不回退。
7. 演示态诚实：is_demo 演示标注、页脚红线、无数据系统「无法评估·证据不足」空态、专业解读无医生操作按钮。
8. admin 词表（遗留①）：AdminRulesView 风险规则动作下拉为四级+两拒答态（high/moderate/low/no_elevation/need_further_examination/need_doctor_review）。

## 完成定义

- [x] 读过现有源码且避免重复代码（五视图内容迁入复用，不重写展示逻辑）
- [x] `npm run build`（vue-tsc 严格）真实通过
- [x] dev 库 headless 验证：AI 态案例五 Tab + 旧路由重定向 + 侧栏/跨页入口，截图晋升 `docs/design/exports/`
- [x] 安全和医学边界复核（演示标注/页脚红线/只读边界/四级词表一致）
- [x] `docs/workflow/current-status.md` 已更新
- [x] 本轮停止，不自行推进后续卡（ECS 发版等）

## 验证结果

- 实际命令：
  - `npm run build`（frontend，vue-tsc 严格 0 错误；删除临时种子页后复建再次通过）
  - dev 库实机：uvicorn（DYLD 变量）+ vite dev + Playwright（channel=chrome）注入登录态跑断言与截图（e2e_doctor / 案例 13 / AI 任务 8 succeeded full_analysis score 71）
- 真实输出摘要：
  - **Playwright DOM 断言 25/25 全过**：页头标题/侧栏单项收敛/评分卡（71·一般·demo-v1·四段色带·结论分布）/五 Tab 标签/演示标注/医生审核提示/**无分块医生操作**（采纳/医生复核零出现）/指标 Tab 表格与医生标注/风险四级标签（轻度·中度·未升高实测命中）/AI 来源标注/解读 24 条+引用折叠/只读提示/五类干预卡/复查建议卡隐藏（AI 路径 0 条）/空态说明/四条旧路由重定向（caseId 保留）/「AI 依据与引用」抽屉（规则码+输入指标+三维解释）
  - **截图六张目检通过并晋升** `docs/design/exports/card2-{tab-systems,tab-indicators,tab-risk,tab-interpretation,tab-interventions,drawer-ai-basis}.png`（1440px 全页）
  - 后端零改动零迁移（GET 消费侧核对：state/risk/interventions source='ai' 四级等级实测返回）
- 未运行项与原因：新一轮「AI 分析」真实启动链路（DeepSeek 全程）待用户浏览器点验（服务四件套已起；轮询/取消/占用卡已用合成僵尸任务实测，见下）；规则引擎期案例的降级展示（source='rule_engine' 分支）未目检（e2e_doctor 名下仅案例 13，demo_doctor 密码不可考——代码分支已覆盖：信息条/追溯抽屉按 source 切换文案）
- **追加修复（用户实测反馈）**：用户点验案例 9 报 409「已有进行中任务」但页面无任何进行中状态——根因两层：①dev 库案例 9 存在 11-15 遗留僵尸任务（任务 7，explanation 类型 pending，当时入队的 redis 消息已丢失永不执行）阻塞启动门禁；②页面 inFlight 检测只看 full_analysis 类型，旧类型任务占用时不可见不可取消。**修复**：inFlightTask 改为全类型口径（与后端门禁一致），非 full 类型进行中任务显示通用占用卡（任务号/创建时间/队列消息丢失说明 + 取消按钮），取消/轮询/完成刷新 watch 一并改挂 inFlightTask。**验证**：合成同形态僵尸任务于案例 13（INSERT pending explanation 行）→ Playwright 实测占用卡出现/三阶段条不出现/页头按钮禁用/点取消后占用卡消失按钮恢复（4+1 断言全过，1 项首轮 FAIL 系选择器误中侧栏按钮非产品问题，复测 count=1 disabled=true）→ 测试行已 DELETE 零残留；截图晋升 `card2-stale-task-banner.png`；build 复验通过
- 过程排障（如实）：Chrome `--headless=new --screenshot` 与 `--virtual-time-budget` 不兼容（对照实验：同参数 `--dump-dom` 落正确页、screenshot 停在首帧登录页且种子页内联脚本未执行）→ 改用 Playwright 完成验证；期间误用二次登录致前 token 失效的假线索已排除（后端日志零 401 证实）
- 修改文件／API／数据表：新增 `components/analysis/{Indicators,Systems,Risk,Interpretation,Interventions}Tab.vue`；重写 `views/AiAnalysisView.vue`（单页五 Tab 容器）；删除旧四视图（StateOverview/AbnormalIndicators/RiskAnalysis/Interventions，内容全部迁入 Tab）；改 `router/index.ts`（四重定向+meta）、`AppSidebar.vue`（两组九项收敛单项）、`api/aiAnalysis.ts`（start→POST /cases/{id}/ai-analysis）、`types/api.ts`（RiskLevel 四级+RISK_LEVEL_LABELS+RISK_LEVEL_BADGE_STATES、AiTaskBrief +analysis_type/stage/score/score_formula_version、三结果项 +source、AI_STAGE_LABELS/SCORE_BANDS/scoreBandLabel 常量）、`useCaseReport.ts`（门禁 target 文案 /ocr-review·/ai-analysis）、`CustomerDetailView.vue`（两入口→新页 Tab）、`OcrReviewDetailView.vue`（异常指标入口→tab=indicators）、`AdminRulesView.vue`（RISK_ACTIONS 四级+两拒答态，遗留①关闭）。零后端零迁移零新 API
- 新阻塞、下一建议：无新阻塞。遗留：①公网 ECS 发版（迁移 0012+pydantic-ai 镜像+本卡前端 dist）待另起部署卡 ②真实浏览器人工复核（中文输入法/悬停等 headless 盲区）③新一轮 AI 分析启动链路待下次实测
