# Pencil 原型 → 前端代码映射（hssm-v1.pen）

- 设计源：`docs/design/hssm-v1.pen`（pen.dev，读取方式：Pencil MCP `execute` + `Get`/`GetVariables`）
- 本轮覆盖：P01 登录、P02 Dashboard、P03 客户列表、P04 客户详情（G0/G1 范围页面）；P09/P12/P13/P10/P11 已随 G8/G7/G9/G10 实现登记；P14/P15 为 2026-10-24 新画原型帧（向导流程需求，实现待做，见下表）
- 未覆盖：P05 报告上传、P06 OCR 校验、P07 系统总览、P08 AI 解读（G2~G6 实现页沿原型要素落地，见 current-status 各关卡记录；表列补登待后续整理）
- 技术约束：Vue 3 + TS + Element Plus；未引入新 UI 框架

## 设计变量 → CSS Token

来源 `.pen` `GetVariables()`，落地于 `frontend/src/styles/tokens.css`（`:root`）：

| .pen 变量 | 值 | CSS Token |
|---|---|---|
| primary / primary-hover / primary-tint | #0DB5A7 / #07998D / #E6F7F5 | --hssm-primary(-hover/-tint) |
| bg / surface / surface-alt | #F5F7FA / #FFFFFF / #F8FAFC | --hssm-bg / surface(-alt) |
| border / border-strong | #E5EAF0 / #D4DCE5 | --hssm-border(-strong) |
| text-primary / secondary / muted | #171C24 / #758394 / #9AA6B6 | --hssm-text-* |
| state-stable / subhealth / risk / imbalance / unassessed（各含 -tint） | 四态+未评估 | --hssm-state-* |
| font-body / font-num | Noto Sans SC / Inter | --hssm-font-body / num |
| radius-sm / radius-card / radius-btn | 6 / 14 / 9 | --hssm-radius-* |
| sidebar-w / header-h | 240 / 68 | --hssm-sidebar-w / header-h |

Element Plus 主色经 `--el-color-primary*` 映射到上述 Token；字体经 index.html 引入 Google Fonts（Noto Sans SC + Inter，含系统回退）。

## Frame → 代码文件

| .pen Frame / 组件 | 代码 |
|---|---|
| P01 登录 (xjKqg) | `frontend/src/views/LoginView.vue`（620/820 分栏、渐变品牌区、400px 表单卡） |
| P09 五大干预总览 (j6AgBw，G8 实现沿用未重画——2026-10-21 前置决定) | `frontend/src/views/InterventionsView.vue`（路由 `/interventions`；Sidebar「结构化干预」六项高亮（子项 query.group 锚点）+ Header + PageHeader[五大干预总览/Decision Engine 副标题]+重新计算干预主按钮 + 演示横幅 + 信息条 + TopNote[优先级业务命名/商品映射边界] + 两列三行网格[Row1 临床+生活方式/Row2 营养+复查建议/Row3 物理修复+精准抗衰空态卡] + 条目[标题+优先级三色徽标+确定性理由折叠+meta 依据码/禁忌/需人工审核] + 详情抽屉[类别 tag/七栏/采纳到方案走医生复核留痕] + 医生复核对话框[三态+reason 必填] + 四型空态 + 页脚边界注释） |
| P12 疾病风险 (lxsDz，2026-10-21 G7 新增，第三行 x=4590/y=1980) | `frontend/src/views/RiskAnalysisView.vue`（路由 `/risk`；结构沿 P07：Sidebar 高亮「疾病风险」+ Header + PageHeader+主按钮 + 信息条[客户/检测日期/风险白名单/评估结果/演示规则 is_demo Tag] + 图例[升高/未升高/拒答四态] + 三张等宽风险卡[名称+等级徽标+所属系统+关键指标+机制链说明+引用数/is_demo chip+查看追溯+医生结论行] + 风险追溯链卡[输入值→标准化值→命中规则→风险等级→引用快照→规则版本→医生复核] + 页脚医学边界注释；原型示例数据三种状态各一张：血脂异常=升高、尿酸升高=未升高、糖代谢=证据不足拒答；实现端空态/抽屉沿 P07 模式） |
| P13 异常指标 (VGW0E，2026-10-22 G9 补画，第三行 x=6120/y=1980——执行当日 Pencil 未连接，实现先行按 P07/P12 规范落地，原型随后补画；2026-10-22 二次修订：信息条改行内「标签：值」+表头「原始 / 标准化」对齐实现) | `frontend/src/views/AbnormalIndicatorsView.vue`（路由 `/abnormal-indicators`；Sidebar 高亮「异常指标」+ PageHeader[异常指标/三态标记·数据层比较副标题] + 案例选择器 + 演示横幅[临界规则 note] + 信息条[行内 客户/任务/三态计数[异常红·临界黄·正常绿着色]/已人工标注/临界参数演示 tag] + 筛选 6 项 tabs[全部/异常/临界/低置信/未映射/已人工标注]+行数计数 + 7 列指标表[指标 raw+code/数值 raw+标准化换算标注/参考范围/系统判定徽标双通道+置信/医生标注 徽标+备注+署名时间+填写修改/来源跳 P06/State 联动 chip 命中·参与未命中·未引用] + 医生标注对话框[系统判定徽标+三态单选+备注 0/1000+分存说明] + 三型空态 + 页脚边界注释；徽标色：正常绿/临界黄/异常红/低置信橙/未映射·无法比较灰——颜色+文字双通道；原型示例数据=mock 7 行样本真实派生，尿酸行带描边「医生 · 异常」覆盖徽标；PNG 导出 `exports/VGW0E.png`；**已知有意差异**：实现侧医生徽标为虚线 outline（覆盖语义），pen 无虚线以实线代之） |
| P14 客户信息建档 (zCr7J，2026-10-24 新画，x=7650/y=1980；同日实现) | `frontend/src/views/CustomerIntakeView.vue`（路由 `/customer-intake`；**已知有意差异（2026-10-24 用户要求）**：实现页「已有客户？继续分析」卡在左、向导表单卡在右（原型为向导左/已有客户右）；三步向导：①新建客户表单→②新建分析案例表单（含已建档客户摘要卡）→③完成并去上传；右侧「已有客户？继续分析」搜索卡；步骤条 ✓已完成/②进行中/③待完成；底部边界注释。**画布备注**：帧壳由 P13 副本重建——直接 Insert 的帧出现不可解释的整帧 +50px 内偏移（存储坐标正确、渲染偏移、P13 同参数副本无此问题），已规避并经布局扫描 0 问题验证） |
| P15 报告上传 (nT4jI，2026-10-24 新画，x=9180/y=1980；同日实现) | `frontend/src/views/ReportUploadView.vue`（路由 `/report-upload`；页头双选择器[客户/案例，从向导带入则锁定]+信息条[检测日期/已上传数/待校验·解析中计数+OCR 演示引擎 is_demo tag]+大拖拽区[格式/≤20MB/多文件/选择文件主按钮]+文件表[文件/大小/状态徽标：解析中灰·待校验黄/操作：「进入 OCR 校验 →」仅待校验行]+页脚注释；侧栏「报告上传」将转正为真实路由） |
| P10 标准化报告预览 (rQdff，第二轮已画，G10 实现后比对登记 2026-10-22) | `frontend/src/views/ReportPreviewView.vue`（路由 `/report-preview`；Sidebar「报告预览/审核发布」两项同页高亮（query.view 锚点滚动发布门禁面板）+ 演示横幅[模板 D09 is_demo] + 发布门禁卡[四项 ✓/✗ 清单+前往处理跳转+门禁通过 tag] + 版本历史横条[vN 已发布/草稿 chip+时间，点击 ?version_no= 切换查看] + 八章节文档流[ReportSections 共享组件] + 发布流[审核意见必填 0/2000+二次确认]/已发布操作[复制 H5 链接/下载 PDF/重新生成链接] + 三型空态[无案例/未算 State 引导/从未生成] + 页脚边界注释；**已知有意差异**：原型为右侧发布+版本三栏侧栏，实现为纵向堆叠卡（门禁卡置顶，发布按钮在内容卡头，1440 桌面 Element Plus 惯例）；原型门禁为标签横幅，实现为逐项清单（可逐项引导跳转，任务卡要求）） |
| P11 客户 H5 报告 (oE1LU，第二轮已画，G10 实现后比对登记 2026-10-22) | `frontend/src/views/H5ReportView.vue`（独立路由 `/h5/report/:token`，无登录态无工作台布局，390 版式；头部白卡[客户名+版本 vN+检测日期+「演示报告·非医学诊断」描边 tag] + 八章节卡片流[ReportSections compact：双列 kv/紧凑表格/引用 quote 块] + 下载 PDF 主色按钮 + 页脚免责声明全文 + 链接失效态[无效/过期/已轮换→提示联系医生]；**已知有意差异**：①原型八大系统两列网格+箭头（下钻示意），实现为紧凑表格（发布快照只读无下钻）；②原型底部通栏「查看完整报告/咨询」按钮，实现为「下载 PDF」（分享由医生端复制链接承担，客户页不放二次分发入口）；③原型姓名脱敏「张**」，实现按发布快照原样显示（脱敏口径待业务确认 D09/D11）） |
| ReportSections 章节组件 (G10 新建，无 .pen 对应组件) | `frontend/src/components/report/ReportSections.vue`（八章节渲染共享组件：P10 桌面版与 P11 H5 compact 版同一实现；内容来自后端 report_versions.content 快照） |
| P02 Dashboard 工作台 (Akmu8) | `frontend/src/views/DashboardView.vue`（新增页面，路由 `/`） |
| P03 客户列表 (I9nqFG) | `frontend/src/views/CustomersView.vue`（9 列表格、脱敏、客户端分页） |
| P04 客户详情 (i3REr) | `frontend/src/views/CustomerDetailView.vue`（信息卡 + 案例表 + 右栏） |
| AppSidebar (LflTG) | `frontend/src/components/AppSidebar.vue`（17 项导航；「AI 辅助分析」分组顺序 2026-10-21 用户调整为：系统总览→异常指标→疾病风险→AI 分析解读，.pen 组件与 Vue 已同步；2026-10-24「客户信息/报告上传」由禁用占位改为 goHint 引导跳客户列表+操作提示——功能入口实际在客户详情页，与 .pen 信息架构项保持一致） |
| AppHeader (p49zX) | `frontend/src/components/AppHeader.vue`（标题/chip 由 usePageContext 提供） |
| PageHeader (g9k2JJ) | `frontend/src/components/PageHeader.vue` |
| MetricCard (z8ELI，含 DemoTag 示例标) | `frontend/src/components/MetricCard.vue` |
| StatusBadge (rJLSZ，点+文字) | `frontend/src/components/StatusBadge.vue` |
| EmptyState (W7imd) | `frontend/src/components/EmptyState.vue` |
| ModalDialog (R17EYb) | 沿用 ElDialog + tokens.css 全局样式（r14、按钮 r9） |
| DataTable / SearchFilterBar / ChartCard 等 | 未单独建组件：表格与筛选栏样式内聚在对应页面（G1 仅 2 处使用，避免过度抽象）；G2+ 复用≥3 处时再抽出 |

## 诚实性规则（要求 7/8 的落地）

- **真实数据**：我的客户数/本周新增（customers API）、最近客户表（customers+cases API）、客户详情全部字段、客户列表全部列
- **显式示例**（保持 .pen 的 DemoTag/（示例）标注）：待处理报告 12、待 OCR 校验 7、待审核 3、环形图、柱状图、AI 任务状态、待处理任务卡、Dashboard 问候副标题——页底注释明示真实/示例边界
- **待实现交互**（点击提示，不伪装）：上传报告（P02/P04）、侧栏 G2+ 全部导航项、个人中心、通知中心、AI 任务列表链接、进入分析、状态/创建时间筛选（后端仅支持 search）、健康档案
- **空态即真相**：P04 上传报告记录显示"暂无上传记录（待 G2）"而非 .pen 中的示例文件行（.pen 示例行属 G2 流程演示，渲染成真会违反要求 7）

## 与原型的已知差异

1. P03/P04 内嵌的"表格状态规范展示区（StatesGallery）"是设计规范画板，不随页面渲染；空态/加载态以 EmptyState/v-loading 实际生效
2. P01 的"登录中…（加载状态示意）"行映射为登录按钮 loading 态，未保留静态示意行
3. 图标库用 @element-plus/icons-vue 替代 .pen 的 lucide 系图标（保持技术栈），个别图形语义近似
4. 联系方式按 .pen 口径前端脱敏显示（138****6721）；后端仍返回完整值（G1 API 未改）
5. 分页为前端分页（每页 10 条，真实切片）；服务端分页 API 待开发
6. `frontend/src/assets/hero.png` 现有文件未在 .pen 任何 Frame 中被引用，本轮未使用，待确认去留
7. 响应式：<900px 隐藏侧栏与品牌区（.pen 仅定义 1440 桌面版）；移动端布局未在原型范围

## 维护约定

- 改设计先改 `.pen`，再同步 tokens.css 与对应组件；变量名保持一一对应
- 新页面开工前：`Get("<Frame id>", visitor, {resolveVariables:true, resolveInstances:true})` 读取结构与覆盖，按上表文件落位
