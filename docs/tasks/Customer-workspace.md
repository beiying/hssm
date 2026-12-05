# 任务卡：Customer-workspace（客户工作区 · 导航重组）

- 任务卡 ID／名称：Customer-workspace
- 起草日期／状态：2026-12-05 起草；**2026-12-05 用户审核通过——设计留白十项全部按默认取值**，工程开工待批 1
- 设计依据：`docs/plans/2026-12-05-customer-workspace-design.md`（提交 11146c4；UI 设计稿 `hssm-v1.pen` P17–P20 与 PNG 同提交）
- 业务场景与目标：侧栏信息架构从「功能模块」改为「客户」主轴——侧栏收敛为 **工作台 / 客户列表 / 客户信息 / OCR 校验（跨客户全局队列）**，报告上传 / OCR 校验 / AI 分析 / 报告预览 / 审核发布并入 `/customers/:id` 升级而成的**客户工作区**（骨架 C 列表-详情：档案卡全宽 + 左列AI分析表常驻 + 右列卡片式 Tab 与面板）。医生处理一个客户不离开工作区。
- 当前关卡与前置能力：纯前端重组，后端零改动；前置 = 设计定稿已提交。dev 四件套 + Playwright 环境可用；`/tmp/hssm-pw/` 既有脚本已随过夜清理丢失，本卡重建
- 已有代码（盘点 2026-12-05；路径省略 `frontend/src/`；详见设计稿第一节）：
  - 侧栏 `components/AppSidebar.vue` L92–123（四组 + 管理员组）
  - 客户详情 `views/CustomerDetailView.vue`：页头对话框「新建AI分析」L369–385（复用）、档案卡 L235–271（原样）、AI分析表 L274–307、`ReportFilesDialog` 仅此页使用（随页退役）
  - 五个内容视图各带 PageHeader + 案例下拉：`views/ReportUploadView.vue` L283–317、`views/AiAnalysisView.vue` L353–371（内层 Tab 读写 `route.query.tab`，L170–186，`router.replace`）、`views/ReportPreviewView.vue` L72–90、`views/ReportPublishView.vue` L69–87；`views/OcrReviewListView.vue` 筛选行 + `?caseId=` 预筛选 L197–201 + 页头「AI 分析」L108–109
  - 跨页案例 `stores/caseContext.ts`；布局 `layouts/MainLayout.vue`（KeepAlive 仅 `OcrReviewListView`）
  - 三处视口断点：`components/analysis/InterventionsTab.vue` L46–57（`matchMedia('(max-width: 1100px)')`）、`SystemsTab.vue` L631–647（4 列 → `max-width:1280px` 2 列 → 680 1 列）、`RiskTab.vue` L418–434（3 列 → 1280 2 列 → 680 1 列）
  - 入口：`views/CustomersView.vue` L98–114、`views/DashboardView.vue` L110、`views/CustomerIntakeView.vue` `goUpload` L196–201 / `goCustomerDetail` L203–207、`views/OcrReviewDetailView.vue` `goAiAnalysis` L186–193；旧重定向 `router/index.ts` L49–63
  - 类型：`AnalysisCase.customer_id`（`types/api.ts` L40）可反查客户；`api/cases.ts` 仅 `listCases` / `createCase`
- 允许修改的范围：`router/index.ts`；`components/AppSidebar.vue`；`views/{CustomerDetailView→CustomerWorkspaceView, ReportUploadView, OcrReviewListView, AiAnalysisView, ReportPreviewView, ReportPublishView, CustomersView, DashboardView, CustomerIntakeView, OcrReviewDetailView}.vue`；新 `components/workspace/`（五面板 + `LegacyRedirectView`）；`components/analysis/{InterventionsTab,SystemsTab,RiskTab}.vue`（仅布局断点）；删除 `components/ReportFilesDialog.vue`；文档：本卡、`current-status.md`、`docs/manual/doctor-workbench-guide.md` + PDF
- 明确不做／禁止改动：后端 / 接口 / 迁移零改动；医学文案、校验墙、门禁逻辑、审核留痕零改动（五面板为现有页面内容原样搬迁）；不做跨客户「待处理」聚合视图（另卡）、审核发布「待发布」徽标、左列表格跨案例小徽标、档案抽屉、案例删除 / 重命名；不改 `caseContext` 存储键与语义；不动 admin 页面、H5 报告、登录页；不推送远端、不发版（发版另卡）
- 输入与输出（示例合成）：输入 = dev 真实 e2e_doctor 案例 13（主链路）+ 路由 mock（匹配 vite 代理 `**/api/v1/...`，非 GET 拦截，零写库）：无案例客户 9001 / 多案例客户 / 待校验 / 分析中 / 慢上传；输出 = URL 与界面形态断言 + 证据截图晋升 `docs/design/exports/`
- API／数据表／迁移影响：无
- 异步或外部系统依赖：无
- 医学规则、引用和审核门禁：不触碰；工作区仅重组导航与容器，五面板内的前置提示、门禁清单、审核流原样
- 设计留白的默认取值（审核可逐条否决）：
  1. **URL 参数**：`/customers/:id?caseId=&tab=&section=&new=1`——`tab ∈ upload | ocr | analysis | preview | publish`；`section` = AI 分析内层 Tab（原 `tab` 五值）；Tab 切换 `router.replace`（不堆历史），内层 Tab 沿用现有 `replace`；缺省 `tab` = 有可分析报告 → `analysis`，否则 `upload`
  2. **徽标**：OCR 校验「待校验 N」（当前案例 `waiting_review`，N>0 才显示）；AI 分析「分析中 / 失败」；其余 Tab 不挂；数据由工作区薄壳取 `GET /ocr/tasks`（按案例过滤）+ AI 任务状态，面板 `changed` 事件触发刷新，不新增轮询
  3. **窄屏**：按右列（Right）实测宽度 `< 1000px` 隐藏左列、页头出现案例下拉（`useElementSize`，不用视口媒体查询）；宽屏只有表格、窄屏只有下拉
  4. **容器阈值**：干预 `useElementSize` 测根节点，`≤ 812` 判窄（= 旧视口 1100 − 侧栏 240 − 内边距 48，现有页面行为零变化；唯一差异在视口 860–900 的侧栏隐藏带，无人使用）；系统卡 / 风险卡用 `@container ws-panel` 规则（系统 ≤900 → 3 列、≤720 → 2 列、≤460 → 1 列；风险 ≤900 → 2 列、≤600 → 1 列），**批 1 只追加惰性规则（无祖先容器即不生效，页面零变化），批 3 在右列面板挂 `container-type: inline-size`**
  5. **上传进行中**：左列行与窄屏下拉 `disabled` + 提示「有文件正在上传，完成后可切换AI分析」；分析进行中允许切换
  6. **落地规则**（入口 → Tab）：列表「上传报告」→ `upload`；「新建AI分析」（`new=1` 自动开对话框）创建成功 → `upload`；列表「详情」/ 首页「最近AI分析」→ 带 `tab=analysis`，缺省按第 1 条规则；全局 OCR「进入工作区 →」→ `tab=ocr`；OCR 页头「AI 分析」与校验详情「前往 AI 分析」→ `tab=analysis&section=indicators`；向导完成 → `upload`
  7. **命名**：`views/CustomerWorkspaceView.vue`（替换并删除 `CustomerDetailView.vue`）；面板 `components/workspace/{ReportUpload,OcrReview,AiAnalysis,ReportPreview,ReportPublish}Panel.vue`，props `customer` / `case`，事件 `busy` / `changed`；旧路由薄壳 `components/workspace/LegacyRedirectView.vue`
  8. **旧路由**：`/report-upload`、`/ai-analysis`、`/report-preview`、`/report-publish`、`/customer-intake?customerId=` 保留路径 → 薄壳读 query → `listCases()` 按 `customer_id` 反查客户 → `replace` 到工作区；解析失败 → `/customers` + 提示；四个更早的重定向（`/state-overview` 等）改为直达 `tab=analysis&section=…`
  9. **`ReportFilesDialog` 删除**（仅客户详情页使用；上传在面板内完成）
  10. **Playwright 脚本位置**：沿现状放 `/tmp/hssm-pw/`（过夜会清），脚本名与覆盖点登记进状态文档；如需持久化另议
- 建议实施顺序（一批一验收，批间停下给摘要待审核）：
  1. **容器驱动改造（零视觉变化）**：`InterventionsTab` 改 `useElementSize`；`SystemsTab` / `RiskTab` 追加 `@container ws-panel` 规则。验证：`vue-tsc -b` + `npm run build`；Playwright 重建布局脚本——改造前后在 1440 / 1280 / 1024 三档比对干预列数、系统卡列数、风险卡列数一致
  2. **面板抽取（行为零变化）**：五个视图各抽出面板（去 PageHeader 与客户 / 案例下拉，`caseContext.resolve` 留在薄壳）；`AiAnalysisPanel` 内层 Tab 改 props / emit `section`；`OcrReviewPanel` 固定案例时隐藏下拉、勾选列直接显示。验证：vue-tsc / build；五页冒烟（进入 / 选案例 / 核心区块）
  3. **工作区壳（最大的一批）**：`CustomerWorkspaceView`——页头（标题 / 新建AI分析对话框复用 / 窄屏下拉）、档案卡、左列表格（点行切换 / 当前行高亮 / sticky）、卡片式 Tab + 徽标、右列 `ws-panel` 容器 + 五面板 KeepAlive、URL 参数与落地规则、`caseContext.remember`、空态、上传中禁切换；客户列表与首页入口改向；`/customers/:id` 指向新视图；删除 `CustomerDetailView.vue` / `ReportFilesDialog.vue`。验证：vue-tsc / build；Playwright 真实案例 13 主链路 + mock 形态（无案例 / 多案例 / 待校验 / 分析中 / 慢上传 / 1440 与 1280 布局实测）
  4. **收尾改向**：全局 OCR「进入工作区 →」与两处「AI 分析」入口；向导 `goUpload`；`LegacyRedirectView` + 路由表；侧栏收敛四项；删五个视图薄壳。验证：vue-tsc / build；Playwright 五条重定向 + 入口改向 + 侧栏项数 + 旧书签直达
  5. **文档与验证资产**：医生手册第 2 步起重写 + 截图重拍 + PDF 重渲（`render_pdf.py`，文本核对两侧 NFKC）；Playwright 脚本集定稿；`current-status.md` 登记。发版另卡
- 验证结果：待填（每批记录真实命令与结果，未跑不得写通过）
- 完成定义：五批全部经用户审核提交；手册与 PDF 同步；Playwright 覆盖清单全绿；状态文档登记真实变化、遗留与下一建议
