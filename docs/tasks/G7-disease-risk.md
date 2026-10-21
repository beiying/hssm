# 能力任务卡：G7 疾病风险 / 白名单风险规则

- 任务卡 ID／名称：G7-disease-risk（白名单风险规则引擎 / 数据不足拒答 / 风险引用 / 医生复核 / P12 前端）
- 业务场景与目标：医生对已计算 State 的案例执行风险规则计算 → **白名单内**风险类别逐条评估（规则引擎纯函数，指标+条件→风险等级，与 LLM 无关）→ 每类输出：等级或拒答态（数据不足四态）+ 关键指标 + 确定性模板机制链说明 + G5 引用快照 → 医生复核（算法/医生分存，留痕）→ 全程审计。**不做疾病终态预测、不输出发生概率与时间窗（PRD 10 章硬边界）；白名单外类别永不出现；证据不足时输出四态拒答而非编造**。
- 对应 PRD V1.1 章节：10（疾病/健康风险分析：白名单/等级待 D06；不做概率与「未来 1-3 年」时间窗；证据不足/数据不足/超出覆盖→「暂无法判断/证据不足/需进一步检查或医生判断」）、9.2（AI 与规则边界：高风险结构化结论不得仅靠 LLM 自由生成）、12（医生端导航「疾病风险」菜单）、报告章节字段（风险等级/关键指标/机制链/依据——仅支持业务方确认的风险范围）
- 对应 Master Prompt 章节：Risk 章节（疾病/健康风险只能输出业务方确认支持的风险；无正式规则返回 evidence_insufficient/unable_to_determine/need_further_examination/need_doctor_review；禁止为「给出答案」编造风险结论）、LLM「不负责」清单（未验证疾病概率/高风险结构化结论自由生成）、七（RiskDefinition/RiskRule/RiskResult 数据模型）、二（技术边界）、十一（导航分组「疾病风险」）、十九（测试项 9 Risk Rule、12 Evidence Insufficient）
- 当前关卡与前置能力：G7；前置 G4（已关闭 2026-10-21，规则引擎先例与门禁语义）+ G5（已关闭，检索与引用素材）+ G6（已关闭，引用快照与确定性模板文案先例）
- 已有代码（AI 盘点后填写）：
  - 后端可复用：G4 `app/rules/engine.py` 纯函数引擎模式（indicator+operator+threshold→action 同构，风险规则语义独立新建引擎不复用 State 表）；`state_rule_executions` 全留痕先例、`system_state_results` 算法/医生分存先例、doctor-final 门禁（先计算后复核 409）；G5 `search_chunks`（system 过滤检索，供风险引用）；G6 `knowledge_citations` 11 字段快照模式（风险引用照搬字段）与 `LocalDemoLLM` 确定性模板文案先例（禁词测试锁定）；案例属主 404 语义、统一错误体、审计框架；迁移 0001~0006
  - 前端可复用：P07 `StateOverviewView`（案例选择器/query.caseId/卡片+追溯抽屉/演示横幅/三型空态）、P08 `AiAnalysisView`（证据侧栏/引用卡渲染/拒答态标签）、StatusBadge、types 手工类型模式；侧栏「疾病风险」当前为待实现提示（TrendCharts 图标）
  - 不存在：任何 risk_* 表/引擎/服务/API、疾病风险页面；**设计原型 11 页（P01~P11）无疾病风险页——本卡含 Pencil 原型先行阶段（前置决定）**
- 允许修改的范围：backend 新增 `app/rules/risk_engine.py`（纯函数）+ `app/rules/fixtures/risk_rules.py`（is_demo 夹具：3 类白名单）+ `app/services/risk_service.py` + models 5 张 + 迁移 0007 + schemas/api（3 端点）+ 审计 2 事件；前端（原型核对通过后）`views/RiskAnalysisView.vue` + `api/risk.ts` + types + 路由 `/risk` + 侧栏「疾病风险」转正 + P07/P08 入口跳转（query.caseId）；Pencil 原型阶段：`docs/design/hssm-v1.pen` 新增 P12 帧 + `docs/design/pencil-code-mapping.md` 增补；README、current-status、authenticity-register；pyproject **零新增依赖**
- 明确不做／禁止改动：
  - 疾病终态预测、发生概率、时间窗（PRD 10 硬边界；文案禁词测试沿 G6 先例锁定「概率/确诊/未来 X 年/一定/必然」）
  - 趋势规则（短/中期/长期）：本卡不做（前置决定；数据模型预留 trend 相关字段但不实现计算，D06 交付后落地）
  - LLM 生成风险等级或说明文案（等级仅规则引擎；说明=确定性模板组装，零 LLM 零外发；正式文案随 D06/G10）
  - 白名单外任何风险类别（恒定白名单断言测试锁定）；无规则命中/数据不足不编造等级
  - 干预建议与复查（G8）、报告风险章节（G10）、医生复核完整编辑 UI（G9，本卡仅 API+并列展示沿 G4）
  - 修改 G1~G6 既有 API 行为与表结构（只增不改）；不引入微服务/复杂框架
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：已计算 State 的案例（dev 库 case 3 可直接用：TC 5.2 / UA 480 / FPG 5.4+5.4945；测试自建链路沿 G4/G6 模式）+ G5 演示知识库（血管 3 篇/代谢 2 篇支撑引用）
  - 输出：白名单恒定 3 类（血脂异常 vascular·TC/LDLC、尿酸升高 metabolic·UA、糖代谢 metabolic·FPG/HBA1C——**均为演示夹具非医学依据**）逐类结果：status ∈ assessed / evidence_insufficient / unable_to_determine / need_further_examination / need_doctor_review；assessed 时 level ∈ elevated / no_elevation（演示值域，D06 转正时替换）+ 关键指标值 + 模板说明 + ≥1 引用快照或 0 引用+拒答文案；execution 留痕（input_snapshot/trace/result_summary）；医生复核层（doctor_* 分存）
- API／数据表／迁移影响：
  - 迁移 0007 五张表（均含 is_demo 与时间戳，沿 0004/0006 模式）：
    - `risk_definitions`：白名单类别（code 唯一/name/system/description/version/status/is_demo；3 条演示夹具）
    - `risk_rules`：definition 外键 + condition JSONB（indicator/operator/threshold）+ level + priority + version + is_demo（沿 state_rules 模式；演示阈值纯编造）
    - `risk_rule_executions`：一次计算全留痕（input_snapshot/trace/result_summary；case 外键；不可变，重算新增）
    - `risk_results`：case×definition 唯一；algorithm 侧（status/level/hit_rule_codes/execution_id）与 doctor_final_*（status/level/reason/by/at）分存
    - `risk_citations`：risk_result 外键 + 11 字段快照（照搬 G6 knowledge_citations 字段；对知识表不设外键）
  - API：`POST /cases/{id}/risk/calculate`（门禁：案例无 State 计算结果 409；同步执行无 Worker——规则引擎毫秒级）、`GET /cases/{id}/risk`（恒定白名单+逐类结果+引用+最新 execution 追溯；未计算显式空态）、`PUT /cases/{id}/risk/{code}/doctor-review`（status/level + reason 必填；先计算后复核 409；算法侧不动）
  - 审计：risk_calculated / risk_doctor_reviewed
  - 说明文案：`app/rules/risk_templates.py` 纯模板组装（等级/命中规则码/指标值/引用标题→固定句式；无命中=拒答四态固定文案；含「演示」与「须医生结合临床判断」标注）
- UI 操作路径：**阶段一（Pencil 原型先行）**：hssm-v1.pen 新增 P12「疾病风险」页（沿二轮设计令牌：案例选择器+白名单风险卡列表[等级徽标/拒答态灰卡/关键指标/说明折叠/引用计数]+追溯抽屉+医生复核并列+演示横幅+三型空态）→ 导出 PNG 人工核对 → 更新 pencil-code-mapping.md；**阶段二（实现）**：侧栏「疾病风险」→ `/risk` 页（结构同原型）；空态：未选案例 / 案例未计算 State（引导跳 P07）/ 已计算未评估风险（引导 calculate）
- 异步或外部系统依赖：无新增（同步计算，不引入 Redis/Dramatiq 环节；无任何外部网络调用）
- 医学规则、引用和审核门禁：风险等级仅由规则引擎产生（演示规则 is_demo=true 全链路标注，生产不可启用）；白名单恒定且白名单外永不输出（测试断言）；数据不足四态拒答不编造（每类必为 assessed 或四态之一，无中间态）；文案禁词锁定（概率/时间窗/确定性断言）；引用快照不可变（照搬 G6 语义）；医生复核分存留痕（人/时间/原因）；D06 交付后仅替换规则与白名单数据并走 P06 审查，引擎结构不动

## 开工前置条件（已确认：2026-10-21 用户拍板，四项）

| 事项 | 决定 |
|---|---|
| 前端页面形式 | **Pencil 原型先行**：先在 hssm-v1.pen 新增 P12「疾病风险」页，人工核对通过后再实现代码（沿 G0 二轮设计令牌） |
| 机制链/说明文案来源 | **确定性模板+引用**：规则事实+检索标题+固定句式，每条风险绑定 G5 引用快照；零 LLM 零外发 |
| 趋势规则 | **本卡不做**：数据模型预留字段，计算随 D06 交付后落地 |
| 演示风险白名单 | **3 类**：血脂异常（TC/LDLC·血管）、尿酸升高（UA·代谢）、糖代谢（FPG/HBA1C·代谢）——与 Mock OCR 样本及知识库对齐 |

## 可复现验收用例
1. 正常路径：已算 State 案例（TC 5.2/UA 480/FPG 5.4）→ calculate → 血脂与尿酸命中演示规则（elevated，各带 ≥1 引用快照全字段），糖代谢未达演示阈值（assessed·no_elevation 或按实现时的夹具分配，测试锁定）；execution 留痕含输入值/命中规则/版本；重算生成新 execution 历史保留；审计 risk_calculated 落库
2. 边界与异常：未算 State 409（含引导语）；未登录 401；他人案例 404；白名单恒定 3 类（GET 断言无第四类出现）；doctor-review 缺 reason/非法值 422；未计算先复核 409
3. 追溯与版本：医生复核后算法侧原值保留（测试断言 DB 直查）；重算不覆盖 doctor_*；引用快照含 chunk 原文（知识后续更新不受影响）
4. 诚实性与医学边界：无命中/数据不足类别输出四态拒答固定文案（无等级无编造）；文案禁词断言（概率/确诊/未来 X 年/一定/必然）；演示规则阈值不入文案；零外部网络调用；is_demo 三重标注（规则/知识/结果）

## 完成定义
[x] Pencil 原型 P12 经用户核对通过（阶段一，含 pencil-code-mapping.md 增补）——**2026-10-21 用户复核通过**（.pen 已保存落盘 0ad8637；复核期并确认侧栏「疾病风险」上移调整 877eefc）
[x] 读过现有源码且复用 G4 引擎/留痕/分存、G5 检索、G6 快照与模板先例（不重复造轮子）
[x] 迁移 0007 干净库可执行（hssm_test schema 同样通过；不破坏 G1~G6）
[x] 风险引擎可独立单测；白名单恒定/四态拒答/引用绑定/医生分存集成测试（TDD：先 RED 后 GREEN）
[x] API 实测（pytest + curl）：calculate/查询/doctor-review/401/404/409/422/审计
[x] 前端 `/risk` 构建通过 + 页面实测（截图/浏览器复核：卡片布局、拒答态、引用侧栏、医生复核、演示标注、空态）——headless 截图 3 张通过；真实浏览器用户复核通过（2026-10-21）
[x] 安全与医学边界复核（白名单外不输出、四态拒答、禁词、快照不可变、is_demo 全链路）
[x] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[x] 本轮停止，不自动开始 G8

## 验证结果
- 实际命令：`uv run pytest`（164/164，测试库 hssm_test 重建真实迁移 0001→0007；遇 RDS DNS 问题一次，按先例 HSSM_TEST_DATABASE_URL 直连 172.16.3.179 后全过）；`uv run alembic upgrade head`（dev 库 0006→0007 成功，3 类别/12 规则实测入库，序列重置正确）；`npm run build`（vue-tsc 严格 0 错误）；curl 端到端（G7 重启后的 uvicorn）；Chrome headless 截图 3 张（整页/追溯抽屉/复核对话框，视觉模型核对通过）
- 真实输出摘要：门禁 409 含「系统总览」引导语；计算 exec1=白名单 3 类全 assessed（DLP 升高=TC-ELEV+LDL-NORM 聚合、HUA 升高=UA 480、GLU 未升高=FPG 5.4<6.1 显式 NORM 规则），三类各 3 条引用快照全字段（含 chunk 原文与 demo-a/demo-b）；说明=确定性模板（禁词与阈值数字测试锁定）；医生复核 assessed+level 与 need_doctor_review 两种均算法侧不动；重算 exec2 新增、doctor_* 原样；401×2/404/422×3（白名单外 CANCER/assessed 缺 level/拒答带 level）/409；审计 risk_calculated×2（带 summary）+ risk_doctor_reviewed×2（带 meta）落库；API 测试另实测：知识 chunk 改写后引用快照逐字不变、重算后 DB 直查 2 条 execution 全保留
- 未运行项与原因：真实浏览器点击链路（后台会话无法操作用户浏览器，headless 已覆盖三视图，待用户复核）；P12 .pen 磁盘保存（Pencil MCP 画布变更不自动写盘，须用户 Cmd+S）
- 修改文件／API／数据表：新增 backend app/rules/risk_engine.py、risk_templates.py、fixtures/risk_rules.py、services/risk_service.py、schemas/risk.py、api/v1/risk.py、models/risk_{definition,rule,rule_execution,result,citation}.py、migrations/0007、tests/test_risk_{engine,templates,fixtures,api}.py；修改 audit/logger.py（2 事件）、api/v1/router.py、models/__init__.py；前端新增 views/RiskAnalysisView.vue、api/risk.ts，修改 types/api.ts、router/index.ts、AppSidebar.vue（转正）、StateOverviewView.vue 与 AiAnalysisView.vue（入口）；docs：pencil-code-mapping.md、current-status.md、authenticity-register.md、README。API 3 端点与迁移 0007 五表见上文章节
- 新阻塞、下一建议：无新阻塞（RDS DNS 间歇为已知问题）；下一步=用户复核（P12 保存+核对、/risk 浏览器链路）→ 关闭 G7 → G8 任务卡起草（依赖 D07/D08 未交付，is_demo 夹具驱动）
