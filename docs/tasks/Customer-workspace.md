# 任务卡：Customer-workspace（客户工作区 · 导航重组）

- 任务卡 ID／名称：Customer-workspace
- 起草日期／状态：2026-12-05 起草；**2026-12-05 用户审核通过——设计留白十项全部按默认取值**；工程进行中——批 1 已审核提交 a6ae028、批 2 已审核提交 e69a0ed；批 3 完成（2026-12-05，按用户指示「完成批 3 就继续下一步」直接提交，待事后审核），批 4 进行中、批 5 未开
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
- 验证结果（每批记录真实命令与结果，未跑不得写通过）：
  - **批 1 容器驱动改造（2026-12-05；完成，待用户审核）**
    - 实现：`InterventionsTab` 去 `matchMedia`，改 `useElementSize(rootEl)`，`rootWidth > 0 ∧ ≤ 812` 判窄（未测得宽度按宽屏，与原初值一致）；`SystemsTab` / `RiskTab` 在既有 `@media` 之后追加 `@container ws-panel` 五条规则，视口规则未动。生产构建产物中为 range 语法 `@container ws-panel (width<=Npx)`。
    - 阈值标定（实测）：headless Chrome 无经典滚动条，根宽 = 视口 − 288（侧栏显示）或 − 48（视口 ≤ 900 侧栏隐藏）；视口 1100 → 根宽 812.00、1101 → 813.00。
    - Playwright `/tmp/hssm-pw/verify-container-layout.mjs`（零写库；首视口真实取数、其后回放缓存的 GET 响应；测量前显式等网络字体就绪）：**before（`git stash` 回原始代码采集）6/18 → after 42/42**。after 明细：三档 1440 / 1280 / 1024 + 等效点 1101 / 1100 / 901 三 Tab 几何逐值一致 18/18；差异带 900 / 880（侧栏隐藏）干预单列 → 双列、其余一致 6/6；新行为 16/16（根宽 700 / 812 → 单列、813 → 双列；ws-panel 852 / 900 → 系统卡 3 列、720 → 2 列、460 → 1 列、901 → 4 列；风险卡 852 / 900 → 2 列、600 → 1 列、901 → 3 列）；视口实时折叠 / 展开不重载；无页面错误。
    - 截图：三档九张前后对照，最终复跑九张全部逐字节相同（首轮 after 的 1280 三张曾有亚像素抗锯齿噪声，平均通道差 0.03～0.06、满量程 255，重拍即消失——单次运行瞬态，与代码无关）。证据晋升 `docs/design/exports/container-sim852-{systems,risk,interventions}.png`（运行时挂容器模拟右列 852px，非真实工作区）。
    - `npx vue-tsc -b` 退出码 0；`npm run build` 退出码 0；回归 `verify-iv-layout.mjs` 8/8；文档改动后整轮复跑结果一致。后端零改动，未跑 pytest。
    - 偏离（可否决）：新增直接依赖 `@vueuse/core`（精确钉 15.0.0，与 element-plus 一致）——`useElementSize` 是 VueUse 组合式函数，此前 `@vueuse/core` 仅为 element-plus 的传递依赖、全仓零 VueUse import；diff 仅 `package.json` / `package-lock.json` 各 +1 行。本卡「允许修改的范围」未列这两个文件；否决则改手写 ResizeObserver 组合式函数。
    - 登记：①既有缺陷——干预窄屏单列只占固定两轨栅格的左轨（视口 1024：根宽 736、卡片宽 360），12-04 验证未量宽度，本批按「零视觉变化」不修，建议批 3 改单轨占满；②设计稿「1440 下干预单列」与阈值 812 不一致——实测右列 852 下双列每列 418px、当前案例元信息全部单行、栅格高 674px（单列占满 1231px）；**用户 2026-12-05 拍板：维持 812 双列**，设计稿三处已加日期更正；③批 3 挂容器时须同步处理 `SystemsTab` / `RiskTab` 的旧视口 `@media`（1280 视口右列约 992px 仍会被压成 2 列）；设计稿「1280 屏右列 ≈ 692px」与其窄屏规则（1280 下左列隐藏 → 右列约 992px）不一致，已在设计稿加注，批 3 按实际形态标定阈值；④本卡「`/tmp/hssm-pw/` 既有脚本已丢失」与实际不符（未重启、目录与脚本均在）。
    - 环境：dev 库经 VPN（`utun4`）往返 412～1184ms，接口 2～7 秒一个；脚本一律条件等待。
  - **批 2 面板抽取（2026-12-05；完成，待用户审核）**
    - 实现：新 `components/workspace/`——五面板（`ReportUpload` / `OcrReview` / `AiAnalysis` / `ReportPreview` / `ReportPublish`）+ `analysisTabs.ts`（内层五 Tab 的键 / 文案 / 归一化，面板与调用方共用）+ `usePageCaseSelection.ts`（薄壳页案例解析：显式 query > 上次选择 > 列表第一个）；`useCaseReport` 改为接收外部案例（`caseId` / `customerName` / `pageContextPrefix` / `onChanged`），去掉自身的案例列表加载。五视图合计 2138 → 341 行，只剩案例下拉（经 `header-select` 插槽传给面板）、案例解析、`?tab=` 同步（AI 分析页）与未选空态（上传页经 `empty` 插槽给出）；OCR 列表薄壳只剩组件名（KeepAlive 按名缓存）。面板契约：props `customer` / `case` / `page` / `hasCases` / `section`，emits `update:section` / `changed` / `busy`（上传进行中）。
    - 偏离卡文（可否决）：卡文写「面板去 PageHeader 与客户 / 案例下拉」，实施为**薄壳页模式下面板自渲染页头**（`page` 为真时）——页头的「AI 分析 / 重新分析」「生成报告草稿」「OCR 校验」按钮依赖正文状态，留在面板内免于跨组件桥接，批 3 工作区不传 `page` 即无页头；下拉仍属薄壳（插槽传入）。OCR 面板例外：自由模式自带筛选下拉（选项来自其任务列表），固定模式不渲染页头与下拉。页面上下文（面包屑 chip）与页脚仅薄壳页模式生效。另新增两个共享文件在「新 `components/workspace/`」范围内但卡文未逐个列名。
    - 验证：薄壳页特征化冒烟 `/tmp/hssm-pw/verify-panels-smoke.mjs` 12 场景 × 1440×900（上传空态 / 已选、OCR 自由 / `?caseId=` 预筛选、AI 分析五个内层 Tab、预览、发布、跨页案例带入），每场景比对 URL / 页头上下文 / 正文全文 / 输入框值 / 正文尺寸 / 全部元素类名与几何——对 HEAD `a6ae028` 基线 **62/62 逐值精确一致**，12 张截图**逐字节相同**；固定模式（工作区形态）`verify-panels-fixed.mjs` **17/17**——经临时挂载页（固定客户 / 案例、容器 852px、包 KeepAlive；验证后已删除、不入库）：五面板无页头 / 页脚 / 下拉，OCR 固定案例只列该案例任务且勾选列直接显示，AI 分析内层 Tab 受 `section` 掌控并上抛 `update:section`，勾选变化上抛 `changed`（PATCH 全部拦截）；既有回归 7 脚本 18 / 19 / 17 / 11 / 16 / 8 / 19 全过（`verify-ocr-list`、`verify-ai-reports-strip` 在 HEAD 上即失败，为 12-04 改版前的过期断言，不作依据）；`npx vue-tsc -b` / `npm run build` 退出码 0。后端零改动，未跑 pytest。
    - 方法与环境如实：网络字体竞态两次干扰结论——`document.fonts.ready` 在字体尚未开始加载时立即 resolve（最早三个场景量到回退字体）；系统代理 `127.0.0.1:7890` 中途停止监听而系统设置仍指向它，Chrome 取 Google Fonts 失败回退系统字体（一轮出现 7～34px 差异），Node 直连正常——脚本改为显式 `fonts.load` + **字体文件磁盘缓存**（直连取一次，基线 / 改造后回放同一份）；AI 分析页另有运行间亚像素噪声（同代码两次运行 ≤0.15px），比对逻辑单列不计失败，最终一轮为逐值精确一致。挂载页首版未包 KeepAlive 致 OCR 面板不出数据（其首次加载走 `onActivated`），补齐后通过并在面板注释写明前提。
    - 交接批 3：①工作区右列须 KeepAlive（OCR 面板首次加载走 `onActivated`）；②OCR 固定模式空态文案仍写「清除客户/AI分析筛选」，按形态改；③「AI 分析 / 重新分析」启动按钮与预览「生成草稿」按钮在薄壳页位于页头，工作区模式需在面板内加工具条；④面板 `page` 分支（页头 / 页脚 / 页面级空态 / 面包屑）随批 4 删薄壳时清理。
  - **批 3 工作区壳（2026-12-05；完成；用户指示「完成批 3 就继续下一步」，直接提交、待事后审核）**
    - 实现：新 `views/CustomerWorkspaceView.vue`（替换并删除 `CustomerDetailView.vue`；`ReportFilesDialog.vue` 一并删除），`/customers/:id` 指向新视图（路径不变）。页头（标题「客户工作区」/ 流程副标题 / 「+ 新建AI分析」对话框原样复用 / 窄屏案例下拉）+ 档案卡（原样迁入）+ 左列AI分析表（名称 · 日期 · 状态，备注作灰色次行；点行切换 / 当前行高亮 / sticky）+ 卡片式五 Tab（`el-tabs type="card"`，激活项主色顶边）与徽标（OCR「待校验 N」、AI「分析中 / 失败」）+ 右列 `ws-panel` 容器与五面板 KeepAlive。URL `?caseId=&tab=&section=&new=1`（切换一律 `router.replace`，不堆历史）；当前案例 = 显式 query > 上次选择（须属该客户）> 最新一个，进入 / 切换写 `caseContext.remember`；缺省 Tab = 有可分析报告（calculable ∧ 已勾选）→ `analysis`，否则 `upload`，徽标数据未到前右列显示加载（避免判早）；`new=1` 自动开对话框并从 URL 一次性移除；客户无AI分析 → 左列空卡 + 右列整体空态卡（唯一主按钮「创建AI分析」，创建成功选中该行并落 `upload`）；上传进行中左列行与窄屏下拉置灰并提示，分析进行中允许切换；客户不存在 / 无权访问沿用原提示。
    - 入口改向：客户列表「上传报告」→ `/customers/:id?tab=upload&caseId=`、「新建AI分析」→ `?new=1`、「详情」路径不变；首页「最近AI分析」→ `?tab=analysis&caseId=`。
    - 容器接线：`.ws-panel { container: ws-panel / inline-size }`；`SystemsTab` 3 列阈值 900 → 1000（1280 视口右列约 992px 仍 3 列，与设计稿 P17 / P20 一致），`SystemsTab` / `RiskTab` 追加宽容器恒等规则压过仍在生效的旧视口 `@media`；干预窄屏单列改单轨占满（批 1 登记的半宽缺陷；实测 1340 视口下栅格宽 = 列宽）。
    - 面板收尾：整页内边距限定薄壳页模式（根节点 `is-page`）；工作区模式下「AI 分析 / 重新分析」启动按钮落在报告条右端、预览「生成 / 重新生成草稿」落在版本行右端；OCR 固定模式空态文案改「可切换「全部」查看该AI分析的全部报告」；上传解析全部结束上抛 `changed`（徽标随之刷新）。
    - 取舍（可否决）：①右列**未包**设计稿 P17 的白色整块容器——面板沿用各自卡片（与现有各页一致）；若包一层内边距，干预面板根宽会从 852 变成 812 而落到单列，与已确认的「1440 双列」相悖。②徽标不轮询：进入 / 切换案例 / 切 Tab / 面板 `changed` 时刷新；AI 分析的结束由面板自身轮询结束时的 `changed` 触发。③内层 Tab 状态保留在 `?section=`，切到别的 Tab 再回来不丢。
    - 验证（真实运行；零写库）：主链路 `/tmp/hssm-pw/verify-workspace.mjs` **33/33**（dev 案例 13）——客户列表「详情」进入路径不带 query、页头 chip「客户 · 当前AI分析」、缺省落地「AI 分析」、宽屏左列在 / 页头无下拉、当前行高亮、右列 852px 下八大系统 3 列、启动按钮在报告条右端且无页头；五次切 Tab URL 与历史长度（replace）、上传 / OCR（固定形态：无页头与下拉、只列当前案例、勾选列直接显示）/ 预览（版本行 + 生成按钮右端）/ 发布面板；KeepAlive（OCR 筛选切走再回来保留）；内层 Tab `?section=risk / interventions`（风险卡 2 列、干预双列 418px）；刷新保持 Tab 与内层 Tab；返回一步回客户列表；首页与客户列表三个入口的落地参数、`new=1` 对话框、客户不存在提示；1280 左列收起 + 页头下拉 + 右列 992px 三列；1340 干预单列占满。mock 形态 `/tmp/hssm-pw/verify-workspace-mock.mjs` **25/25**——无案例空态（不渲染五个空 Tab、chip「· 暂无AI分析」、对话框）；多案例点行切换（URL / 高亮 / chip / 右列跟随 / 假案例走空态 / localStorage）；待校验徽标；分析中徽标；慢上传（POST 延迟回放）：1440 左列全行置灰 + 提示 + 点行不切换、结束后恢复，1280 页头下拉置灰。
    - 既有页面：薄壳页特征化冒烟对 `a6ae028` 基线 **62/62**（根节点新增的 `is-page` 标记类在比对时剔除，几何逐值一致）；回归 8 脚本 18 / 19 / 17 / 11 / 16 / 8 / 8 / 19 全过；`npx vue-tsc -b` / `npm run build` 退出码 0。后端零改动。
    - 过程如实：首跑抓到真缺陷 1 个——无案例客户的页头 chip 不出现（chip 只在「当前案例变化」时写，零案例时从不触发），改为加载后显式同步，复测通过。脚本问题三处（首页行选择器不是 `tr`；关闭上下文时在途 mock 请求抛错；批量改动生成器一处缩进笔误，编译期拦下未写文件）。批 1 的容器布局脚本阈值已随本批变化（系统卡 3 列步进 900 → 1000），该脚本不再重跑，改由工作区主链路覆盖。
    - 并行会话如实：验证期间另一会话完成公网定点发版（84042aa → 805ed61）并有未提交的登记（状态文档 / 部署手册 / 四张 prod 截图）；本批提交只含本人文件，状态文档按「HEAD + 本批条目」构造暂存版本，那边的登记原样留在工作区。
    - 证据截图（晋升 `docs/design/exports/`）：`ws-1440-analysis.png`、`ws-1440-upload.png`、`ws-1280-narrow.png`（真实案例 13）；`ws-1440-ocr-badge.png`、`ws-1440-empty.png`（mock 形态）。
    - 交接批 4：侧栏收敛四项；五条旧路由重定向薄壳（`LegacyRedirectView`）；全局 OCR「进入工作区 →」与两处「AI 分析」入口改向；建档向导 `goUpload` / `goCustomerDetail`；删五个视图薄壳、面板 `page` 分支（页头 / 页脚 / 页面级空态 / 面包屑 / `header-select` 与 `empty` 插槽）与两处旧视口 `@media`、`usePageCaseSelection`；手册第 2 步起重写在批 5。已知：窄屏阈值 1000 处左列显隐有跳变（右列宽度从 1000 变约 700）。
- 完成定义：五批全部经用户审核提交；手册与 PDF 同步；Playwright 覆盖清单全绿；状态文档登记真实变化、遗留与下一建议
