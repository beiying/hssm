# 能力任务卡：G10 审核后报告 / 客户 H5·PDF / 版本不可覆盖

- 任务卡 ID／名称：G10-report-publishing（标准化客户发布报告：P10 医生端报告预览与发布 + P11 客户 H5（390×844）+ PDF 导出 + 发布门禁 + 版本不可覆盖 + 全量内容快照）
- 业务场景与目标：医生完成 State（G4）/ 异常指标标注（G9）/ AI 解读审核（G6）/ 风险（G7）/ 干预（G8）后，在「报告预览」页组装**一套客户发布报告**（PRD 13.1：不做医生版/客户版/机构版三套模板）→ 系统按 PRD 13.2 章节基线从**已落库结果**组装八章节全量快照（不重算、不调用引擎、零 LLM）→ 医生查看门禁面板补齐缺失前置 → 填写医生审核意见 → **发布**（生成不可变版本行 + AI published 层复制 + PDF 渲染落对象存储 + 客户 H5 签名链接）→ 客户经 H5/PDF 查看；已发布版本永久只读，修改=重新生成新版本（PRD 13.3 不可静默覆盖）。全程审计（生成/发布/导出）。
- 对应 PRD V1.1 章节：13（13.1 报告定位一套客户发布报告；13.2 章节基线+D09《标准报告内容结构与字段清单》最终确认说明；13.3 版本规则：医生可编辑后发布、已发布不可静默覆盖、修改生成新版本保留旧版本及审计、V1 以发布门禁与审核记录实现「所有对外 AI 内容必须医生审核」）、14（历史报告保存当时推荐结果的业务快照）、15.2（客户报告通过 H5/PDF 交付，响应式 Web 无独立 App）、16（审计事件至少含发布、导出）、4.2/5（客户无账号体系仅 H5/PDF 查看）
- 对应 Master Prompt 章节：十三（报告：一套客户发布报告、章节清单、必须支持编辑/审核/发布/PDF、发布后不可覆盖、修改必须新版本+保留旧版本）、九（AI 内容三级版本 original_generation/doctor_edited/published_version——G6 已落前两层，published 层本卡补齐）、十一（医生端侧栏「报告」组：报告预览/发布报告）、十二（状态颜色+文字双通道）、禁止事项（**禁止在数据库存 PDF Base64**、**禁止已发布报告被直接覆盖**）
- 当前关卡与前置能力：G10；前置 G1~G9 全部关闭（本卡纯消费各关卡已落库结果：G1 客户/案例、G2 存储与 token 先例、G4 system_state_results、G6 ai_analysis_versions/knowledge_citations、G7 risk_results/risk_citations、G8 intervention_results/review_recommendations、G9 指标标注）
- 已有代码（AI 盘点后填写）：
  - 后端可复用：`StorageBackend`/`LocalFileStorage`（G2，PDF 字节落对象存储先例）、G3 短时效签名 content-token（5 分钟、绑定文件、防重放——本卡延长时效版先例）、G4 `system_state_results`（algorithm/doctor_final 分存）+ `state_rule_executions`（版本留痕）、G6 `ai_analysis_task/ai_analysis_version/ai_explanation/knowledge_citations`（版本层 generated/doctor_edited 常量在 `app/models/ai_analysis_version.py`、doctor_review 状态机、edit 层复制先例、customer_draft 话术、引用快照对知识表无外键）、G7 `risk_results` + `risk_citations`、G8 `intervention_results`（doctor_review 三态）+ `review_recommendations`、G9 `indicator_mark_service`（GET 汇总含三态/医生标注/state_usage）、统一错误体/审计框架/案例属主 404；迁移 0001~0009、审计事件 25 个
  - 前端可复用：P07~P13 页面骨架（案例选择器+query.caseId/信息条/抽屉/对话框/三型空态/演示横幅/页脚边界注释）、StatusBadge 双通道、各分析页页脚入口模式、G8 侧栏多项同页锚点先例（query.group 定位）；独立布局先例 P01 登录页（H5 页需要脱离 MainLayout 的独立路由段）
  - 不存在：报告版本表与组装服务、PDF 渲染链路（无 PDF 依赖）、公开无登录 API 段（现有端点全部要求 Bearer）、前端报告预览页与 H5 页（侧栏「报告预览」「审核发布」均为 `pending: 'G10'` 占位）；**P10/P11 原型帧已在 hssm-v1.pen 第二轮画好**（P10 报告预览 1440×900 八章节+版本历史+发布门禁；P11 客户 H5 390×844），无需新画，实现后比对并登记 pencil-code-mapping.md（当前该文档未覆盖 P05~P11）
- 允许修改的范围：backend 新增 `app/services/report_service.py`（八章节快照组装[纯读] + 发布门禁校验 + draft 生成/发布/链接管理 + token 签发校验）+ `app/reporting/`（WeasyPrint HTML/CSS 报告模板与渲染器，H5 与 PDF 共用一套章节模板）+ schemas/api（医生端 4 端点 + 公开 2 端点）+ 迁移 0010（`report_versions` 一张表，见下）+ 审计 4 事件（report_generated/report_published/report_pdf_exported/report_h5_link_regenerated）；pyproject **新增唯一依赖 weasyprint**（系统库 pango/cairo 本机 brew 安装，G11 Docker 镜像补包登记遗留）；前端新增 `views/ReportPreviewView.vue`（P10）+ `views/H5ReportView.vue`（P11，独立路由段 `/h5/report/:token` 无侧栏布局）+ `api/report.ts` + types G10 段 + 路由 2 条 + 侧栏两项转正（同页锚点沿 G8）+ P07/P08/P12/P13/干预页页脚「查看报告」入口（query.caseId）；`app/models/ai_analysis_version.py` 增 `LAYER_PUBLISHED = "published"` 常量（发布时复制生成 published 层，沿 doctor_edited 复制先例）；README、current-status、authenticity-register、pencil-code-mapping.md（登记 P10/P11）
- 明确不做／禁止改动：
  - 不做三套报告模板（PRD 13.1：一套客户发布报告，医生工作台即专业视图）；不建复杂「待审核/待发布」状态机（PRD 13.3 明确 V1 以发布门禁+审核记录实现，仅 draft/published 二值）
  - **不重算任何医学结论**：组装纯读消费 G4~G9 已落库结果与快照，不调用 State/Risk/干预引擎、不触发 LLM、不检索知识库、零外部网络调用
  - **已发布版本不可修改不可删除**（无 UPDATE content/DELETE 端点；修改=重新生成新 version_no；服务层禁止已发布行变更）；**PDF 禁止 Base64 入库**（字节落 StorageBackend，DB 仅存 storage key——Master Prompt 禁止事项逐条落实）
  - 不做 D09 正式模板与正式免责声明：章节结构按 PRD 13.2 基线、免责声明为演示文案 is_demo（D09 交付后仅换模板与文案走 P06 审查，组装结构不动）；商品映射章节恒空态沿 G8（D08）
  - 不改 G1~G9 既有 API 行为与表结构（只增不改；ai_analysis_versions 仅新增层复制，既有层逐字不动）；不做客户账号/登录/注册、分享管理后台、复查执行闭环、报告定时推送
  - 禁词文案约束沿 G7~G9（概率/确诊/治愈/疗效保证/一定/必然不入文案，测试锁定）；不引入微服务/复杂框架
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：案例已落库全链路结果——dev 库 case 3 完整可用（State 3 次 execution+医生结论、AI 2 任务 3 版本含 doctor_edited 层与话术、风险 2 execution+2 类医生复核、干预 2 execution+2 类医生复核、指标 7 行含医生标注）；测试自建链路沿 G7~G9 模式
  - 输出：GET = 版本列表（version_no/status/生成发布人时间）+ 当前版本八章节快照 + 门禁清单（缺失项逐条+跳转目标）+ is_demo 透传；八章节 = ①客户基本信息+检测日期+数据来源（G1/G2）②健康状态摘要+八系统状态（G4 医生结论优先、未覆盖展示算法结论）③异常指标三态（G9 医生标注优先并列）④AI 辅助解释三维+客户话术（G6 已审核层，queried 条目如实标注「医生存疑」）⑤疾病风险（G7 医生优先）⑥五类干预+复查建议（G8 含空态原因，D08 商品空态）⑦医学依据/引用（G6/G7 引用快照）⑧医生审核意见+生成/发布日期+报告版本+免责声明；publish = 不可变版本行 + AI published 层 + PDF（storage key）+ H5 链接；H5/PDF = token 访问该版本内容
- API／数据表／迁移影响：
  - 迁移 0010：`report_versions` 一张表——id、case_id FK、version_no（case 内自增）、status（draft/published）、content JSONB（八章节全量快照+逐章节来源 execution/version id 与规则版本 is_demo 透传）、doctor_review_note String(2000)、generated_by/at、published_by/at、h5_token_hash nullable、h5_token_expires_at nullable、pdf_storage_key nullable；draft 同版本号可重新生成（覆盖重建）、published 永久只读；干净库可执行且不破坏 G1~G9
  - 医生端 API（登录+案例属主 404）：`POST /api/v1/cases/{id}/report/generate`（无 State 409 引导沿先例；缺其余章节生成显式空态、发布才拦截；同案例有 draft 则覆盖重建同 version_no，否则递增）、`GET /api/v1/cases/{id}/report`（版本列表+最新内容+门禁清单）、`POST /api/v1/cases/{id}/report/publish`（**全门禁**：State 已算+AI 当前版本解释条目 doctor_status 无 pending+风险已算+干预已算，缺项 409 逐条引导；审核意见必填 422→发布：published_by/at、AI published 层复制（parent=当前版本、内容逐字复制）、PDF 同步渲染落存储、token 签发）、`POST /api/v1/cases/{id}/report/h5-link`（重新生成 token 使旧链失效）
  - 公开 API（签名 token，无 Bearer，沿 G3 token 先例扩展为 7 天可重复）：`GET /api/v1/public/report-h5/{token}`（该版本章节 JSON；错/过期/已失效 token 404）、`GET /api/v1/public/report-pdf/{token}`（PDF 字节流；报告导出审计沿 16 章）
  - 审计 4 事件（meta 含 version_no/case_id；h5-link 含新旧失效语义）
- UI 操作路径：侧栏「标准化报告生成 → 报告预览／审核发布」→ `/report-preview`（同页锚点沿 G8）（按 P10：案例选择器+版本历史侧栏[版本号/状态/时间，点击切换查看]+门禁面板[缺失前置逐条+跳转 P07/P08/P12/干预页]+八章节渲染+演示横幅[模板 D09 is_demo]+医生审核意见输入+发布按钮二次确认+发布后只读+「生成新版本」+H5 链接复制/重新生成+PDF 下载）；P07/P08/P12/P13/干预页页脚「查看报告」入口（query.caseId）；P11 客户 H5：`/h5/report/:token`（390×844 移动版式、无工作台布局：章节卡片流+状态双通道+引用折叠+页脚免责声明与演示标注+PDF 下载按钮）；空态三型（无案例/无已计算结果[引导 P07]/从未生成）
- 异步或外部系统依赖：无 Worker（生成/发布/PDF 渲染均同步，单报告毫秒~秒级；业务规模见 PRD 15.1，V1 无需异步）；WeasyPrint 本地渲染零外部网络；新增系统库 pango/cairo（brew 安装；G11 Docker 镜像补包——遗留登记）
- 医学规则、引用和审核门禁：报告模板结构 is_demo（D09 未交付，横幅+页脚+GET 字段标注，转正仅换模板走 P06）；内容快照逐字固化（发布后 source 表变化不影响已发布报告——沿 G6/G7 引用快照语义，测试锁定改知识 chunk 后已发布报告逐字不变）；**对外 AI 内容仅取医生已处置层**（门禁硬校验当前版本无 pending 解释；queried 条目如实标注医生存疑；原始 generated 层不入客户报告）；医生结论优先并列（G4/G7/G8/G9 未覆盖条目展示算法结论，由发布人整体签发兜底——前置决定三项之一）；无依据章节显式空态不编造（沿 G7/G8 空态先例）；文案禁词测试锁定；零 LLM 零外发

## 开工前置条件（已确认：2026-10-22 用户拍板，三项）

| 事项 | 决定 |
|---|---|
| PDF 生成方案 | **WeasyPrint**：HTML/CSS→PDF，与客户 H5 共用同一套章节模板（排版/中文/引用块还原度高）；pyproject 新增 weasyprint 为 G10 唯一新增 Python 依赖 + 系统库 pango/cairo（本机 brew、G11 Docker 镜像补包登记遗留） |
| 客户 H5 链接策略 | **签名 token·7 天·可重复访问**：沿 G3 content-token 先例延长时效，绑定具体报告版本、无需登录；医生在报告预览页复制链接发给客户，可随时重新生成使旧链失效 |
| 发布门禁与结论口径 | **AI 内容硬门禁+整体审核**：门禁=State/风险/干预已计算 + AI 当前版本解释条目无 pending（PRD 13.3 对外 AI 内容必须医生审核）+ 医生审核意见必填；报告内容医生复核结论优先、未复核条目展示算法结论，由发布人整体签发兜底 |

## 可复现验收用例
1. 正常路径：case 3 → generate（v1 draft：八章节快照完整——八系统医生优先并列、指标 7 行含医生标注、AI 三维+已审核话术、风险 3 类、干预 5 类+复查、引用列表、逐章节来源与 is_demo 透传）→ publish（审核意见 → published_by/at 落库、AI published 层复制 parent=当前版本且原始层逐字不动、PDF 落 backend/var/storage **DB 无 Base64 断言**、token 签发）→ GET 版本列表 v1 published → 公开 report-h5/{token} 200 章节与快照一致 → report-pdf/{token} 返回真 PDF（%PDF header 校验）→ 审计 report_generated/report_published/report_pdf_exported 落库
2. 门禁与不可覆盖：新造案例缺 State/AI 未审核/风险未算 → publish 409 逐条引导（跳转目标正确）；发布后 regenerate → v2 新行、v1 DB 直查 content 逐字不变；v1 旧 token 仍可访问 v1 内容、GET 默认指向最新已发布；重新生成链接 → 旧 token 404 新 token 200；未登录医生端 401、他人案例 404、公开端点无需 Authorization
3. 快照固化与边界：发布后修改知识 chunk/重算 State/改医生标注 → 已发布 v1 报告 GET/公开端点逐字不变；空态章节（如商品映射）如实呈现空态原因不编造；免责声明为演示文案且 H5/PDF/预览三处一致
4. 诚实性与回归：模板 is_demo 三重标注（横幅/页脚/GET 字段）；「演示报告·非医学诊断」H5 页明示；禁词不入文案（测试锁定）；零 LLM 零外部网络调用；WeasyPrint 渲染中文字体正常（截图/PDF 目视核对）；G1~G9 全量测试回归通过（234 项+G10 新增）

## 完成定义
[x] 读过现有源码且复用 G2 存储/token、G6 版本层与引用快照、G4/G7/G8 分存结果、G9 指标汇总（不重复造轮子）
[x] 迁移 0010 干净库可执行（hssm_test schema 同样通过；不破坏 G1~G9）；weasyprint 依赖安装与中文字体渲染验证
[x] 组装/门禁/发布/token 服务层与 API 集成测试（TDD：先 RED 后 GREEN；含快照固化、不可覆盖、Base64 禁令、token 边界）
[x] API 实测（pytest + curl）：generate/GET/publish/h5-link/公开 2 端点/401/404/409/422/审计
[x] 前端 `/report-preview` 与 `/h5/report/:token` 构建通过 + 截图核对（P10：门禁面板/八章节/版本历史/发布流；P11：390×844 移动版式/免责与演示标注）；与 .pen P10/P11 原型帧比对并登记 pencil-code-mapping.md（P10=rQdff/P11=oE1LU，三处有意差异登记）；PDF 人工打开核对（中文/章节/引用）；真实浏览器链路待用户复核
[x] 安全与医学边界复核（发布不可覆盖、AI 层门禁、快照固化、is_demo 标注、零重算零 LLM、公开 token 边界）
[x] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[x] 本轮停止，不自动开始 G11

## 验证结果（2026-10-22 执行完毕）

- 实际命令：
  - `cd backend && uv run pytest -q`（全量 256/256：G1~G9 234 + G10 22；后补 `?version_no=` 历史版本查看用例单文件补跑 23/23，G10 最终共 23 项；测试库 hssm_test 重建真实迁移 0001→0010；RDS 双 A 记录再现沿先例以 HSSM_TEST_DATABASE_URL 直连 172.16.3.179）
  - `cd backend && uv run alembic upgrade head`（dev 库 0009→0010，直连同上；report_versions 15 列 information_schema 核对）
  - `cd frontend && npm run build`（vue-tsc 严格 + vite，0 错误）
  - uvicorn :8000 重启加载 G10（**需 export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib 供 WeasyPrint 加载 pango**）后 curl 端到端（dev 库 case 3）
  - Chrome headless 截图 2 张（--virtual-time-budget，1440/400 宽）
- 真实输出摘要：
  - pytest TDD 全程先 RED（首 RED：ImportError report_service 不存在）后 GREEN；首轮 GREEN 后 9 处失败定位三根因（统一错误体断言方式/AiVersionLayer Literal 缺 published/未算干预服务层门控）+ **JSON 列浅拷贝陷阱**（dict(content) 与原值相等致 SQLAlchemy 跳过 UPDATE、review 回填丢失——_stamp_review 改重建子字典并注释留档），修复后全过
  - weasyprint 70.0 入 pyproject（本卡唯一新增依赖）+ brew pango 1.58.2（两次 ghcr.io SSL 抖动循环重试成功）
  - curl 端到端：GET 门禁（dev case 3 AI 未审核如实拦截）→ 生成 v1（八章节：8 系统/7 指标行/9 AI 解释/3 风险/5 干预类/27 引用）→ 未审核发布 409 附四项清单（details 通道）→ adopt → 发布 v1（published、PDF 418KB 落 storage %PDF-1.7、H5 token 7 天）→ 公开 H5/PDF 200（无 Authorization、中文文件名）→ 轮换（旧 404 新 200）/篡改 404 → v2 发布（版本列表 [2,1] 均 published、?version_no=1 返回 v1 原文）→ 401/404 → 审计 4 类 6 条落库（report_generated×2/published×2/pdf_exported×1/h5_link_regenerated×1）
  - 截图核对：P10 完整态（门禁 4 绿/版本历史 v1v2/八章节全渲染/医生结论优先+来源 tag/免责声明/1440 无溢出）+ P11（390 卡片流/演示 tag/下载 PDF 按钮/v1 内容=token 绑定版本实证）；PDF 已打开目检（中文正常、字体嵌入）
- 未运行项与原因：真实浏览器点击链路待用户复核（headless 截图已核对视觉）；快照固化/不可覆盖/Base64 禁令等以 pytest + DB 直查锁定（真实迁移库）
- 修改文件／API／数据表：
  - 后端新增：`app/services/report_service.py`、`app/reporting/`（templates+pdf）、`app/schemas/report_publishing.py`、`app/api/v1/report_publishing.py`、`app/api/v1/public_reports.py`、`app/models/report_version.py`、迁移 0010、tests 2 文件 23 项
  - 后端小改：`app/core/security.py`（report token）、`app/core/errors.py`（details 透传，向后兼容）、`app/models/__init__.py`、`app/models/ai_analysis_version.py` + `app/schemas/ai.py`（LAYER_PUBLISHED）、`app/audit/logger.py`（+4 事件）、`app/api/v1/router.py`、pyproject（weasyprint）
  - 前端新增：`views/ReportPreviewView.vue`、`views/H5ReportView.vue`、`components/report/ReportSections.vue`（共享）、`api/report.ts`、types/api.ts G10 段、路由 2 条
  - 前端小改：侧栏两项转正（同页 query.view 锚点）、P07/P08/P12/P13/干预页页脚「查看报告」入口
  - 文档：README（API 6 行+表+已知问题）、current-status、authenticity-register、pencil-code-mapping（P10/P11+共享组件登记）
- 新阻塞、下一建议：无新阻塞。遗留：① D09 未交付前模板/免责声明 is_demo；② P11 客户姓名未脱敏（原型「张**」，口径待 D09/D11）；③ G11 Docker 镜像需装 libpango（README 已登记）。**下一建议：用户复核 G10（发布流/H5 链接/PDF 质量），通过后关闭并起草 G11**
