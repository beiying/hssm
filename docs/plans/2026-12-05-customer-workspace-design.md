# 客户工作区（customer-workspace）设计定稿

- 日期：2026-12-05
- 状态：设计定稿（brainstorming 五节逐节经用户确认；2026-12-05 经用户审核提交 11146c4）；工程按任务卡分五批实施
- 性质：纯前端导航重组——侧栏信息架构主轴从「功能模块」改为「客户」；**后端零改动，医学结论 / 校验墙 / 发布门禁 / 审核留痕零改动**
- 关联现状：`docs/plans/2026-10-29-header-nav-buttons-design.md`（跨页案例上下文 `caseContext`——本设计把「当前客户 + 当前AI分析」的事实源收敛为工作区 URL，`caseContext` 保留给全局 OCR 等页沿用）；`docs/design/hssm-v1.pen`（侧栏信息架构原型——本设计有意偏离，登记见第九节）
- 关联任务卡：`docs/tasks/Customer-workspace.md`（2026-12-05 起草并审核定稿）
- 受影响文档：`docs/manual/doctor-workbench-guide.md` + PDF（第 2 步起重写）
- UI 设计稿：`docs/design/hssm-v1.pen`「页面 1」新增 **P17–P20**（第四行 y=2970，P01–P16 与既有组件未改动）；PNG 导出 `docs/design/exports/workspace-p17-ai-analysis.png` / `workspace-p18-upload.png` / `workspace-p19-empty.png` / `workspace-p20-narrow.png`（见第十节）

## 一、背景与拍板

**目标（用户 2026-12-05 提出）**：侧栏只保留 Dashboard、客户列表、客户信息；在客户列表选中客户新建AI分析 / 上传报告后，进入针对该客户的工作区；内容区承载新建AI分析、上传报告、OCR 校验、AI 分析等内容。

**拍板清单（2026-12-05，brainstorming 逐项确认）**：

1. **报告预览 / 审核发布并入工作区**，作为最后两个 Tab（否决「留在侧栏」「合并为一个报告 Tab」）。
2. **工作区内部导航用顶部横向 Tab**（否决「左侧二级竖向导航」「步骤条」）。
3. **侧栏保留「OCR 校验」作为跨客户全局队列入口**（用户补充）。跨客户「谁有待处理」的聚合视图（首页真实队列 / 客户列表状态列）本轮不做，另立卡。
4. **客户档案卡原位保留、字段不动**（否决「压缩成页头摘要 + 档案抽屉」）。
5. **AI分析表格保留，常驻 Tab 内容左侧**——骨架 C「列表-详情」（否决 A「表格与档案卡并排、表格即切换器」、B「表格作为概览 Tab、页头下拉并存」）；**接受三处容器驱动改造与 1440 下干预单列**。
6. **AI分析切换器二选一**：宽屏只有左列表格（点行切换），窄屏只有页头下拉，不同时出现。

**现状盘点（2026-12-05，路径省略 `frontend/src/`）**：

- 侧栏 `components/AppSidebar.vue` L92–123：工作台 / 客户列表 → 客户数据上传（客户信息 / 报告上传 / OCR 校验）→ AI 分析 → 报告预览 / 审核发布；管理员「系统管理」组 L66–74 不动。
- 客户详情页 `views/CustomerDetailView.vue` 已是工作区雏形：PageHeader 两按钮 L221–233（新建AI分析 → 对话框 L369–385；上传报告 → `ReportFilesDialog` L362–367）；档案卡 L235–271（`.kv-grid` 三列 × 2 行）；AI分析表 L274–307（`.current` 行高亮已有）；上传报告记录 L310–348；健康档案占位 L350–356；`.split` 为 `flex-wrap`、`.case-card min-width: 560px`、`.right-col 380px`。
- 跨页案例上下文 `stores/caseContext.ts`（`hssm_last_case_id`：显式 query > 上次 > 列表第一个）；12-05 起报告上传页读 / 写、OCR 列表写。
- 五个内容页各自带 PageHeader + 案例下拉（上传页含客户下拉）：`views/ReportUploadView.vue` L283–317、`views/AiAnalysisView.vue` L353–371（内层五 Tab 用 `?tab=`）、`views/ReportPreviewView.vue` L72–90、`views/ReportPublishView.vue` L69–87；`views/OcrReviewListView.vue` 筛选独立一行，支持 `?caseId=` 预筛选（L197–201）与页头「AI 分析」按钮（L108–109）。
- 布局数值：`styles/tokens.css` `--hssm-sidebar-w: 240px`、`--hssm-header-h: 68px`，内容区内边距 24px。三处按**视口**断点：`components/analysis/InterventionsTab.vue` L52 `matchMedia('(max-width: 1100px)')` 折单列；`SystemsTab.vue` L633 `repeat(4, minmax(220px, 1fr))`；`RiskTab.vue` L420 `repeat(3, minmax(280px, 1fr))`。
- 入口现状：`views/CustomersView.vue` L98–114（新建客户 → 向导；新建AI分析 → `/customer-intake?customerId=`；详情 → `/customers/:id`；上传报告 → `/report-upload?customerId=&caseId=`）；`views/DashboardView.vue` L110「最近AI分析」→ `/customers/:id`；客户详情「进入分析 / 专业解读」→ `/ai-analysis?caseId=&tab=`（L185–189）；OCR 校验详情「前往 AI 分析」→ `/ai-analysis?caseId=&tab=indicators`。
- `layouts/MainLayout.vue`：`<router-view>` KeepAlive 仅 `OcrReviewListView`。
- 旧路由重定向 `router/index.ts` L49–63：`/state-overview` `/abnormal-indicators` `/risk` `/interventions` → `/ai-analysis?tab=`。

## 二、信息架构与入口

**侧栏**（`AppSidebar.vue`）改为四项 + 管理员组：工作台 `/`、客户列表 `/customers`、客户信息 `/customer-intake`（建档向导，仍只负责新客户）、OCR 校验 `/ocr-review`（全局队列，现有组件不动）；系统管理组不变。报告上传 / AI 分析 / 报告预览 / 审核发布 从侧栏移除。

**工作区 = `/customers/:id` 升级**：现有客户详情页演进为 `CustomerWorkspaceView`，不是新页面；页头对话框「新建AI分析」直接复用。工作区内侧栏高亮「客户列表」（现有 `isActive` 前缀匹配自然成立，语义正确——工作区是客户列表的下级）。`AppHeader` 标题「客户工作区」、上下文 chip 为客户名（页面内经 `usePageContext` 覆盖）。

**进入与落地 Tab**（按动作决定，可预期）：

| 入口 | 落地 |
|---|---|
| 客户列表「上传报告」 | 上传报告 |
| 客户列表「新建AI分析」→ 对话框创建成功 | 上传报告（新案例下一步即传报告） |
| 客户列表「详情」、首页「最近AI分析」 | 有可分析报告 → AI 分析；否则 → 上传报告 |
| 全局 OCR 列表「进入工作区 →」/ 校验详情「前往 AI 分析」 | OCR 校验 / AI 分析 |
| 建档向导完成 | 上传报告 |

AI分析选择沿用现有优先级：URL `caseId` > 上次选择（须属于该客户）> 最新一个（创建时间倒序第一个）。浏览器返回一步回来源页。**两个 OCR 校验面的关系**：侧栏是跨客户队列（保留客户 / 案例筛选与勾选列）；工作区 Tab 是**同一组件固定到当前案例**（隐藏客户 / 案例下拉，勾选列直接显示）。

## 三、工作区骨架（骨架 C：列表-详情）

```
PageHeader   客户工作区                                                    [+ 新建AI分析]
档案卡       全宽不动（头像 · 姓名 · 性别年龄 │ 三列 kv）
┌ AI分析（3）──────────────┐ ┌ Tab 条   上传报告 │ OCR 校验 ② │ AI 分析 │ 报告预览 │ 审核发布 ┐
│ AI分析名称        日期    状态 │ │                                                             │
│ ● 2026 年度体检   11-23   当前 │ │   Tab 内容（当前 AI分析 的对应内容）                            │
│ ○ 2026-11 复查    11-05   已创建│ │                                                             │
│ ○ 2026-06 初检    06-10   已创建│ │                                                             │
│                             │ │                                                             │
│  sticky：右列滚动时常驻        │ │                                                             │
└───────────────────────────┘ └─────────────────────────────────────────────────────────────┘
   左列固定约 280px                   右列 flex: 1
```

- **左列**（AI分析表）：点行切换当前AI分析，右列五个 Tab 整体跟随；「当前」行用现有 `.current` 高亮。列收窄为 名称 · 日期 · 状态，备注作名称下的灰色次行；「进入分析 / 专业解读」操作列撤（去向已被 Tab 条覆盖）。`position: sticky`，右列再长导航不丢；案例多时左列自身滚动，不限行数。
- **右列**：顶部 Tab 条只对当前 AI分析 负责；工作区 Tab（卡片式）与 AI 分析面板内的五 Tab（下划线式）都嵌在右列，层级天然清楚。
- **页头**：标题 + 「+ 新建AI分析」；窄屏时在此出现案例下拉（见下）。
- **现有块去向**：

| 现有块（`CustomerDetailView.vue`） | 去向 |
|---|---|
| 页头「新建AI分析」按钮 + 对话框 | **原样保留** |
| 页头「上传报告」按钮 → `ReportFilesDialog` | 撤（上传是 Tab，页内直接传；对话框退役） |
| 档案卡 | **原位保留**，字段不动 |
| AI分析表 | **保留为左列**，列收窄、操作列撤 |
| 上传报告记录卡 | 并入「上传报告」Tab（上传页自带文件列表 + OCR 状态 + 校验 / 重试） |
| 健康档案占位卡 | 撤（档案卡 kv 行「健康档案 · 待完善」已在，点按提示不变） |

**宽度与容器驱动改造（必做前置）**：1440 屏内容区 = 1440 − 240 − 48 = 1152px，右列 ≈ **852px**（左列 280 + 间距 20）；1280 屏右列 ≈ 692px。三处现有布局按视口断点，1440 下不会让位，会溢出或挤压：八大系统 4 列需 928px > 852；疾病风险三列需 872px > 852；结构化干预双列按 `matchMedia(1100px)` 在 1440 视口仍双列（每列约 410px，元信息单行折行）。改造：

- `SystemsTab` / `RiskTab` 栅格改 `repeat(auto-fill, minmax(…, 1fr))`；
- `InterventionsTab` 双列折叠改测**容器宽度**（`useElementSize` / 容器查询，实施时择一）；
- 效果：1440 下八大系统 3 列、疾病风险 2 列、干预单列——用户已接受；
- 阈值以容器实测宽度标定；批 1 在现有页面（内容区未变窄）下须保证 1440 / 1280 / 1024 三档布局与改造前一致（截图比对）。

**窄屏规则**：内容区不足约 1000px（视口 ≈ 1280 以下）左列隐藏，PageHeader 出现案例下拉（绑定同一 `caseId`）；宽屏只有表格、窄屏只有下拉。

## 四、Tab 条、徽标、状态保持、空态

**徽标只标「需要行动」的**：
- OCR 校验 →「待校验 N」，N>0 才显示，口径 = 当前案例 `waiting_review`（与现有信息条一致）；
- AI 分析 → 任务进行中「分析中」、失败「失败」（红色）；
- 上传报告 / 报告预览 / 审核发布不挂徽标，进入后沿用各页现有前置提示与门禁清单；「待发布」徽标为可选项，本轮不做；
- 数据由工作区薄壳从现有接口取（`GET /ocr/tasks` 按案例过滤 + AI 任务状态）；面板内完成一次操作（校验完 / 触发分析 / 上传解析完成）后发事件让薄壳刷新徽标，不做额外轮询（面板内已有的解析轮询照旧）。

**两级 Tab 靠样式区分**：工作区 Tab 用卡片式（`el-tabs type="card"`），AI 分析面板内五 Tab 保持现有下划线式；外重内轻，全局只这一处两级。

**状态保持**：五个面板 KeepAlive，切 Tab 不丢筛选 / 展开 / 滚动，激活时刷新数据（OCR 列表现有模式）；Tab 切换用 `router.replace`，不堆历史。

**空态**：
- 客户不存在 / 无权访问：沿用现有提示 + 返回客户列表；
- 客户无AI分析：左列空卡「暂无AI分析」，右列整体换成空态卡「该客户暂无AI分析 → 创建AI分析」（唯一主按钮，不渲染五个空 Tab）；创建成功 → 左列出现该行，落「上传报告」；
- 单个 Tab 的前置缺失（如报告预览「尚未计算八大系统状态」、AI 分析前置提示）：沿用各面板现有空态，文案里的引导改为**工作区内跳 Tab**（「去上传报告」「去 OCR 校验」），不再跳路由；Tab 不做禁用。

## 五、路由、旧链接重定向、入口改向

**工作区路由**：`/customers/:id` 原路径不变（书签继续有效）。参数走 query，与全站 `?caseId=&tab=` 习惯一致：

- `caseId`：显式 > `caseContext` 上次选择（须属于该客户）> 最新一个；无效值按缺省处理，不报错；
- `tab`：`upload | ocr | analysis | preview | publish`；缺省按落地规则（有可分析报告 → `analysis`，否则 `upload`）；
- `section`：AI 分析面板的内层 Tab（原 `/ai-analysis?tab=` 五个值），外层 `tab` 与内层不再撞名；
- `new=1`：挂载后自动打开「新建AI分析」对话框（客户列表「新建AI分析」入口保留一键语义）；
- 进入 / 切换后写 `caseContext.remember`，全局 OCR 等页继续跟随。

**旧路由**：四个视图退役，路径保留为重定向薄壳（读 query → 解析客户 → `replace` 到工作区；解析失败回客户列表并提示）：

| 旧链接 | 去向 |
|---|---|
| `/report-upload?customerId=&caseId=` | `/customers/:id?caseId=&tab=upload` |
| `/ocr-review?caseId=`、`/ocr-review/:taskId` | 不变（侧栏全局队列与校验详情） |
| `/ai-analysis?caseId=&tab=systems` | `?caseId=&tab=analysis&section=systems`（四个更早的重定向链式到达） |
| `/report-preview` / `/report-publish` | `tab=preview` / `tab=publish` |
| `/customer-intake?customerId=` | 工作区（调用方全部改指向对话框后，只剩旧书签会走到） |

只有 `caseId` 没有 `customerId` 时用 `GET /cases/{id}` 反查客户。

**入口改向清单**：客户列表「新建AI分析」→ `?new=1`、「上传报告」→ `?tab=upload`；首页「最近AI分析」→ `?caseId=&tab=analysis`；全局 OCR 列表加「进入工作区 →」（选中案例后出现），其页头「AI 分析」与校验详情「前往 AI 分析」→ `tab=analysis&section=indicators`；建档向导完成 → `?caseId=&tab=upload`。客户列表「详情」与首页「最近AI分析」现有链接路径不变。后端零改动。

## 六、边界形态

- 上传进行中：左列行与窄屏下拉置灰并提示「有文件正在上传」，防止文件落到看不见的案例；分析进行中允许切换（任务在后端，切回来照常）。
- 解析中 / 分析中 / 失败 / 门禁未过：各面板沿用现有任务态与门禁清单。
- 删除报告 / 取消勾选 / 校验完成：面板事件通知薄壳刷新徽标。
- 窄屏：见第三节窄屏规则；与容器驱动改造共用同一套宽度测量。

## 七、验证范围

- 每批 `vue-tsc -b` + `npm run build`；后端零改动，不跑 pytest。
- Playwright：dev 真实案例 13（e2e_doctor）跑主链路；无案例 / 多案例 / 待校验 / 分析中 / 慢上传等形态用路由 mock（匹配 vite 代理 `**/api/v1/...`，非 GET 拦截，零写库）。覆盖：入口与落地 Tab、点行切换与 URL / `caseContext`、Tab 切换不堆历史、刷新保持、返回一步回来源、徽标出现与归零、两级 Tab 样式、1440 下三处容器布局实测、五条旧路由重定向、上传中禁切换、无案例空态与 `new=1`。
- 证据截图晋升 `docs/design/exports/`；`/tmp/hssm-pw/` 现有脚本以旧路由为前提，随改造作废、按新结构重建（`/tmp` 过夜会清，本就需重建）。
- 向导提交链路本身由 10-24 / 10-25 验证覆盖，本次只验完成后的跳转。

## 八、实施顺序（五批，每批用户审核后提交）

1. **容器驱动改造**：`InterventionsTab` / `SystemsTab` / `RiskTab` 三处视口断点 → 容器测量；现有页面下布局零变化（三档截图比对）。
2. **面板抽取**：五个视图各抽出面板组件（建议 `components/workspace/{ReportUpload,OcrReview,AiAnalysis,ReportPreview,ReportPublish}Panel.vue`，props 接 `customer` / `case`，替代页内下拉与 `caseContext.resolve`），视图改为薄壳包面板——行为零变化。
3. **工作区壳**：`CustomerWorkspaceView`（页头 / 档案卡 / 左列 / Tab 条 / KeepAlive / URL 参数与落地规则 / 徽标 / 空态 / 窄屏下拉 / 上传中禁切换）+ 客户列表与首页入口改向；客户详情旧内容退役。最大的一批。
4. **收尾改向**：全局 OCR / 建档向导 / 校验详情入口改向 + 旧路由重定向薄壳 + 侧栏收敛四项 + `ReportFilesDialog` 退役。
5. **文档与验证资产**：医生手册第 2 步起重写 + 重拍截图 + 重渲 PDF；Playwright 脚本重建；`current-status.md` 与任务卡登记。

## 九、不做的事与登记

**本轮不做**：跨客户「待处理」聚合视图（首页真实队列 / 客户列表状态列）；审核发布「待发布」徽标；左列表格行的跨案例小徽标；档案抽屉；案例级删除 / 重命名。

**登记**：
- **侧栏信息架构有意偏离 `docs/design/hssm-v1.pen` 原型**（原型为功能模块分组；本设计按用户 2026-12-05 拍板改为「客户」主轴，客户列表 / 客户信息 / OCR 校验 + 系统管理）。
- `caseContext`（2026-10-29 设计）职责收敛：工作区 URL 是「当前客户 + 当前AI分析」的事实源；`caseContext` 仅供全局 OCR 列表 / 校验详情 / 建档向导等工作区外页面沿用，不再作为工作区内的首选来源（仅作 `caseId` 缺省时的第二优先级）。
- 医学红线复核：本设计不触碰 State Engine / 校验墙 / 发布门禁 / 医生覆盖留痕 / 已发布版本不可覆盖；五 Tab 内容为现有页面原样搬迁，医学文案与数据零改动。

## 十、UI 设计稿（2026-12-05，pen.dev 原型）

| 画板 | 内容 | 尺寸 |
|---|---|---|
| `P17 客户工作区 · AI 分析` | 四项侧栏（客户列表高亮）+ 页头「新建AI分析」+ 档案卡 + 左列AI分析表（当前行高亮）+ 卡片式工作区 Tab（OCR 校验挂「待校验 2」徽标）+ 右列面板：内层五 Tab、参与分析的报告列表、八大系统卡 **3 列** | 1440×971 |
| `P18 客户工作区 · 上传报告` | 同壳，上传报告 Tab 激活；面板 = 检测日期信息条 + 拖拽上传区 + 文件表（列宽按 852 收窄） | 1440×900 |
| `P19 客户工作区 · 无AI分析空态` | 左列「暂无AI分析」提示；Tab 条不渲染；面板为居中空态卡 + 唯一主按钮「创建AI分析」；页头 chip「张伟 · 暂无AI分析」 | 1440×900 |
| `P20 客户工作区 · 窄屏 1280（左列收起）` | 左列隐藏，页头出现案例下拉；档案卡 kv 列收窄至 165 以适配 992px 内容区 | 1280×971 |

设计稿说明：
- **P17 / P20 高 971 而非 900**：如实反映骨架 C 的代价——AI 分析 Tab 在 900 高视口下需滚动约 70px（第三行系统卡被折到视口外），其余 Tab（P18 / P19）在 900 内完整。
- **侧栏为手搭**：原型的 `AppSidebar` 组件仍是早期信息架构（含系统总览 / 异常指标等已合并项），与代码不一致且被 P01–P16 共用，故未改组件，新画板按代码现状另搭四项侧栏（样式照组件：品牌区 / 导航项 / 用户块）。
- 档案卡复制自 P04（`案例数` 按新结构改为 3，空态为 0）；内层 Tab 条复制自 P16；上传面板三块复制自 P15；系统卡为 `SystemStateCard` 组件实例（八张，改 3 列）。
- P16 的「健康评分卡」未带入：V1 排除 0～100 分数，代码页面亦无该卡，改为代码现有的「参与分析的报告」列表（12-04）。
