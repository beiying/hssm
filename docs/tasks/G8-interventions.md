# 能力任务卡：G8 五类干预 / 复查建议 / 商品映射空态

- 任务卡 ID／名称：G8-interventions（Decision Engine 规则匹配 / 五类干预与合法空态 / 复查建议 / 禁忌过滤 / 医生复核 / 商品映射空表 / P09 前端）
- 业务场景与目标：医生对已算 State 与 Risk 的案例执行干预计算 → **规则引擎纯函数**（State 结果 + Risk 结果 + 干预规则 → 五类干预）→ 每类输出：干预条目（名称/优先级[业务命名：优先/建议/可选，禁用 P0/P1/P2]/理由/依据规则码/禁忌/审核要求）或**合法空态**（物理修复/精准抗衰无批准白名单→不推荐并说明原因；无依据不强行推荐）+ 复查建议（周期 is_demo 示意）+ 医生复核（采纳/调整/存疑，与算法结果分存留痕）+ 全程审计。**禁忌过滤真实实现**（演示夹具含 1 条禁忌规则证明过滤链路）；商品/服务映射建表零数据=空态呈现（D08 未交付，不得反向改变医学优先级）；LLM 不参与任何干预结论。
- 对应 PRD V1.1 章节：11.1（五类干预输出边界：临床仅就医/专科建议不做转诊；物理修复/精准抗衰仅白名单项目，无白名单不主动生成）、11.2（推荐安全原则：有足够依据且满足适用条件才匹配；无合适干预/需进一步检查/需医生判断为合法输出；干预规则必须含适用条件/禁忌/冲突/风险级别/人工复核条件；商品只匹配已确认医学建议）、11.3（复查建议：报告与干预可含复查项目及周期，规则库待交付；不扩展为复查执行/依从性/效果闭环）、12（医生端「干预总览/复查建议」等模块）
- 对应 Master Prompt 章节：Decision Engine（结构 State+Risk+Customer Context+Intervention Rules→Intervention Result；规则字段 applicable_conditions/contraindications/conflicts/risk_level/evidence/doctor_review_required/rule_version）、数据模型（InterventionDefinition/InterventionRule/InterventionResult/ReviewRecommendation/ProductService/ProductServiceMapping）、测试项 10 Contraindication、11 Decision Rule、十二 Evidence Insufficient（沿 G7）
- 当前关卡与前置能力：G8；前置 G4（已关闭）+ G7（已关闭 2026-10-21，引擎/留痕/分存/拒答先例）
- 已有代码（AI 盘点后填写）：
  - 后端可复用：G4/G7 双引擎先例（`app/rules/engine.py` + `risk_engine.py`：纯函数、互斥组、白名单恒定、四态拒答、全留痕 execution、algorithm/doctor 分存、门禁 409 语义）；G7 `risk_service` 输入组装与检索复用模式；`risk_templates` 确定性文案与禁词测试先例；统一错误体、审计框架、案例属主 404；迁移 0001~0007
  - 前端可复用：P09 原型（**已存在且与本卡口径一致**：三类演示分组[临床 2/生活方式 4/营养 2]+物理修复/精准抗衰空态卡+复查建议组 2 项+详情抽屉[关联状态/依据/适用条件/禁忌/冲突/审核要求]+合法空态页脚说明）；P07/P12 页面骨架（案例选择器/计算按钮/信息条/抽屉/医生复核对话框/三型空态/演示横幅）；StatusBadge
  - 不存在：任何 intervention_*/review_recommendation/product_* 表、干预引擎/服务/API、干预页面接线
- 允许修改的范围：backend 新增 `app/rules/intervention_engine.py`（纯函数）+ `app/rules/fixtures/intervention_rules.py`（is_demo 夹具：三类条目+规则+1 条禁忌演示+复查规则）+ `app/rules/intervention_templates.py`（确定性理由文案，沿 G7）+ `app/services/intervention_service.py` + models 7 张 + 迁移 0008 + schemas/api（3 端点）+ 审计 2 事件；前端 `views/InterventionsView.vue`（按 P09 实现）+ `api/interventions.ts` + types + 路由 `/interventions` + 侧栏「干预总览」转正与五个子项跳转同页分组锚点 + P07/P12 页脚入口（query.caseId）；README、current-status、authenticity-register；pyproject **零新增依赖**。P09 原型沿用不重画（前置决定），实现中发现细节问题可小幅修订 .pen 并同步说明
- 明确不做／禁止改动：
  - 转诊单流程、剂量/周期处方级输出（营养剂量规则待 D07，文案不展示剂量数字）、复查执行/依从性跟踪/效果反馈闭环（PRD 11.3 排除项）
  - 物理修复/精准抗衰任何演示推荐（无批准白名单，空态是唯一合法输出，恒定断言锁定）
  - 商品/服务映射填入任何演示数据（表结构+空态呈现；商品不得改变医学优先级——无映射即无影响）
  - LLM 生成干预/优先级/复查结论（全部规则引擎+确定性模板；零 LLM 零外发）
  - 0-100 分、疗效承诺、确诊/概率类文案（禁词测试沿 G7 锁定：概率/确诊/治愈/疗效保证/一定/必然）
  - 修改 G1~G7 既有 API 行为与表结构（只增不改）；不引入微服务/复杂框架
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：已算 State 与 Risk 的案例（dev 库 case 3 可直接用：血管亚健康+代谢亚健康、DLP/HUA 升高、GLU 未升高；测试自建链路沿 G7 模式）
  - 输出：恒定五类（clinical/lifestyle/nutrition/physical_recovery/precision_antiaging）逐类结果：status ∈ recommended（≥1 命中条目）/ no_recommendation（空态，附原因：无依据/无白名单/禁忌全被过滤）+ 条目快照列表（名称/优先级标签/理由/依据规则码/禁忌说明/审核要求）+ 复查建议列表（名称/优先级/周期[is_demo 示意]/关联系统或风险类别）；execution 留痕（input_snapshot=State+Risk 摘要/trace=逐类匹配与禁忌过滤/裁决/result_summary）；医生复核层（doctor_final_status ∈ adopted/adjusted/queried + reason/by/at 分存）；商品映射恒空列表+说明
- API／数据表／迁移影响：
  - 迁移 0008 七张表（均含 is_demo 与时间戳，沿 0004/0007 模式）：
    - `intervention_definitions`：干预条目（code 唯一/category 五类枚举/name/description/version/is_demo；演示夹具：临床 2+生活方式 4+营养 2 条目，物理修复/精准抗衰**零条目**）
    - `intervention_rules`：definition 外键 + condition JSONB（输入源为结构化结论：{"source":"state","system":...,"match_state":...} 或 {"source":"risk","code":...,"match_status":...,"match_level":...}）+ contraindication JSONB（同构，nullable）+ priority_label ∈ priority/recommended/optional + require_review + conflicts JSONB（条目互斥，nullable）+ version + is_demo
    - `intervention_rule_executions`：一次计算全留痕（不可变，重算新增；沿 G7）
    - `intervention_results`：case×category 唯一；algorithm 侧（status/items JSON 快照/empty_reason/execution_id）与 doctor_final_* 分存
    - `review_recommendations`：复查建议（case 外键/name/priority_label/period_demo 文案/related_ref/system 或 risk code/execution_id/is_demo；随计算重建）
    - `product_services` + `product_service_mappings`：商品与服务映射**空表**（结构就位零数据；D08 交付后填数据，映射仅可关联医生已确认建议）
  - API：`POST /cases/{id}/interventions/calculate`（门禁：State 与 Risk 均已算 409 含引导语，对齐 Decision Engine 输入结构与侧栏流程 状态→风险→干预；同步执行无 Worker）、`GET /cases/{id}/interventions`（恒定五类+逐类结果+复查建议+商品映射空态+最新 execution 追溯；未计算显式空态）、`PUT /cases/{id}/interventions/{category}/doctor-review`（status ∈ adopted/adjusted/queried + reason 必填；先计算后复核 409；算法侧不动）
  - 审计：intervention_calculated / intervention_doctor_reviewed
  - 说明文案：`intervention_templates.py` 确定性模板（条目名/优先级/关联状态或风险/命中规则码→固定句式；空态=固定文案含原因；含「演示」与「须医生确认」标注；剂量数字不入文案）
- UI 操作路径：侧栏「干预总览」（结构化干预组）→ `/interventions` 页（按 P09：案例选择器+重新计算干预按钮+TopNote[优先级业务命名/商品映射边界]+三类分组卡片[条目/优先级徽标/理由/依据码/禁忌/审核要求]+复查建议组+物理修复/精准抗衰空态卡[原因说明]+详情抽屉[关联状态/风险依据/适用条件/禁忌/冲突/审核要求/采纳到方案]+医生复核并列与对话框）；五个干预子项导航跳转同页对应分组；空态：未选案例 / 未算 State 或 Risk（引导 P07/P12）/ 已算未算干预（引导 calculate）
- 异步或外部系统依赖：无新增（同步计算；无外部网络调用；商品映射零数据零外联）
- 医学规则、引用和审核门禁：干预结论仅由规则引擎产生（输入=已批准链路的 State/Risk 结构化结论；演示规则 is_demo=true 全链路标注，生产不可启用）；五类恒定且物理修复/精准抗衰恒空态（无白名单不推荐，测试断言）；无依据/禁忌全滤/无白名单→no_recommendation 空态不编造；禁忌过滤真实实现并留痕（测试项 10）；优先级业务命名（优先/建议/可选）；商品映射不改变医学优先级（空态呈现）；医生复核分存留痕（人/时间/原因）；D07 交付后仅替换规则数据并走 P06 审查，引擎结构不动

## 开工前置条件（已确认：2026-10-21 用户拍板，四项）

| 事项 | 决定 |
|---|---|
| 前端页面形式 | **沿用 P09 直接实现**：原型已存在且与本卡口径一致；实现中发现细节问题再小幅修订 .pen 并同步 |
| 演示干预范围 | **三类演示 + 两类空态**：临床/生活方式/营养补充 is_demo 规则夹具；物理修复/精准抗衰无批准白名单→合法空态 |
| 复查建议 | **纳入，演示夹具**：周期数字纯演示（如「示意 3–6 个月，非正式标准」），D07 转正时替换 |
| 商品/服务映射（D08） | **建表 + 空态呈现**：ProductService/Mapping 表结构就位、零演示数据，页面合法空态 |

## 可复现验收用例
1. 正常路径：已算 State+Risk 案例（case 3）→ calculate → 临床/生活方式/营养三类 recommended（条目含优先级标签/理由/依据码/审核要求，理由为确定性模板无剂量无禁词）、物理修复/精准抗衰 no_recommendation（原因=白名单未交付）、复查建议 2 条（周期 is_demo 标注）、商品映射空列表+说明；execution 留痕含 State/Risk 输入摘要与逐类 trace；重算新 execution 历史保留；审计 intervention_calculated 落库
2. 禁忌与空态：演示禁忌规则（如肝 risk 时过滤某营养条目）命中→条目不出现在结果但 trace 留痕被滤原因（测试项 10）；构造无命中案例→三类 no_recommendation（无依据不编造）；未算 State 或 Risk → 409 引导；未登录 401；他人案例 404；非法 category/缺 reason 422；医生复核后算法侧原值保留（DB 直查）；重算不覆盖 doctor_*
3. 追溯与版本：恒定五类（GET 断言无第六类）；条目快照含依据规则码与版本；重算后历史 execution 可查
4. 诚实性与医学边界：空态文案固定（无依据/无白名单/禁忌过滤三原因）；物理修复/精准抗衰恒空态断言；文案禁词（概率/确诊/治愈/疗效保证/一定/必然）与剂量数字不入文案；零外部网络调用；is_demo 全链路三重标注（规则/结果/复查）；商品映射空态不改变优先级

## 完成定义
[ ] 读过现有源码且复用 G4/G7 引擎/留痕/分存、G7 模板与页面先例（不重复造轮子）
[ ] 迁移 0008 干净库可执行（hssm_test schema 同样通过；不破坏 G1~G7）
[ ] 干预引擎可独立单测；恒定五类/禁忌过滤/空态三原因/复查生成/医生分存集成测试（TDD：先 RED 后 GREEN）
[ ] API 实测（pytest + curl）：calculate/查询/doctor-review/401/404/409/422/审计
[ ] 前端 `/interventions` 构建通过 + 页面实测（截图核对：三类分组/空态卡/复查组/抽屉/医生复核/演示标注/空态；真实浏览器待用户复核）
[ ] 安全与医学边界复核（空态不编造、禁忌过滤、禁词、is_demo 全链路、商品映射空态）
[ ] `docs/workflow/current-status.md` 与 `authenticity-register.md` 已更新
[ ] 本轮停止，不自动开始 G9

## 验证结果（2026-10-21 执行完毕）

- 实际命令：
  - `cd backend && uv run pytest -q`（测试库 hssm_test 重建真实迁移 0001→0008）
  - `cd backend && uv run alembic upgrade head`（dev 库 0007→0008）
  - `cd frontend && npm run build`（vue-tsc 严格 + vite）
  - uvicorn :8000 curl 端到端（dev 库 case 3，脚本留存于会话临时目录）
  - Chrome headless 截图 4 张（1440 宽：空态页 / 完整页 / 医生复核对话框 / 详情抽屉）
- 真实输出摘要：
  - pytest **210/210**（G1～G7 164 项回归全过 + G8 新增 46 项：引擎 22 + 夹具 9 + 模板 5 + API 10；TDD 全程先 RED 后 GREEN）
  - dev 库迁移成功：7 张表 + 8 条目（临床 2/生活方式 4/营养 2，物理修复/精准抗衰零条目实测）+ 8 规则入库，`product_services`/`product_service_mappings` 零行
  - curl 端到端：门禁 409×2（无 State→「系统总览」引导；有 State 无 Risk→「疾病风险」引导）；未算 GET 显式空态（五类恒定+复查 0+商品 0）；calculate → 三类 recommended（条目 2/4/2，理由确定性模板含优先级业务命名）+ 物理/抗衰 `whitelist_not_delivered` 空态 + 复查 2 条（RVW-DLP-LIPID 优先/risk:DLP、RVW-HUA-URIC 建议/risk:HUA，周期「示意…非正式标准」）+ 商品映射 0 条+说明；GET 持久化一致；医生复核 clinical=adopted、physical_recovery=queried（算法侧不动）；重算 execution 1→2 历史保留、doctor_* 原样；401/404/422×3（非法类别 surgery/缺 reason/非法 status rejected）；审计 4 条落库（2×intervention_calculated 带 summary + 2×intervention_doctor_reviewed 带 category/status meta）
  - 截图核对通过：未算 State 空态（引导系统总览，侧栏「结构化干预」六项全部转正、干预总览高亮）；完整页（Row1 临床+生活方式 / Row2 营养+复查 / Row3 物理+抗衰空态卡，优先级三色徽标[优先橙/建议黄/可选青]+文字双通道、理由折叠展开、依据码/禁忌/需人工审核 meta、医生复核行、演示横幅+TopNote+页脚）；详情抽屉（类别·优先级 tag、七栏 descriptions 含禁忌说明与冲突检查、采纳到方案→医生复核留痕、合法空态 note）；医生复核对话框（三态下拉+原因必填 0/2000）
  - 复查禁忌过滤 API 实测（测试内）：DB 直改肝系统=risk 后计算 → NUT-LIVER 不出现在结果、nutrition 仅剩 NUT-OMEGA、trace 留痕 `contraindication` 与禁忌条件；构造全拒答输入 → 三类 `no_match` 空态不编造、复查同样不生成
- 排查与修复：① RDS 双 A 记录问题再现（28.0.0.130 坏），沿 G3/G4/G6/G7 先例全程直连 172.16.3.179；② **bulk_insert 对 JSON 列的 None 落为 JSON null 而非 SQL NULL**（contraindication/conflicts 全表 IS NULL=0）——迁移 0008 增加显式归位 UPDATE + dev 库手工修补 + 新增迁移层断言测试锁定（8 规则仅 1 条禁忌非 NULL、conflicts 全 NULL）；③ 旧 uvicorn（G7 代码）重启加载 G8；④ 服务层首版把 Pydantic 对象写入 JSON 列（TypeError）——改为纯 dict 落库、序列化时构造输出模型
- 未运行项与原因：无（队列/Worker 不涉及——干预为同步计算；真实浏览器点击链路待用户复核）
- 修改文件／API／数据表：
  - 后端新增：`app/rules/intervention_engine.py`（纯函数引擎）、`app/rules/intervention_templates.py`、`app/rules/fixtures/intervention_rules.py`（8 条目+8 规则+1 禁忌+复查 2）、`app/services/intervention_service.py`、`app/schemas/intervention.py`、`app/api/v1/interventions.py`、models 7 个（intervention_definition/rule/rule_execution/result、review_recommendation、product_service、product_service_mapping）、迁移 0008、tests 4 个文件 46 项
  - 后端小改：`app/audit/logger.py`（+2 事件）、`app/api/v1/router.py`（注册）、`app/models/__init__.py`
  - 前端新增：`views/InterventionsView.vue`（P09 布局）、`api/interventions.ts`、types/api.ts G8 段、路由 `/interventions`、侧栏「结构化干预」六项转正（子项 query.group 锚点）、P07/P12 页脚「查看干预建议」入口（query.caseId）
  - API：`POST /api/v1/cases/{id}/interventions/calculate`、`GET /api/v1/cases/{id}/interventions`、`PUT /api/v1/cases/{id}/interventions/{category}/doctor-review`
  - 表：迁移 0008 七张（见任务卡表结构节）；README 待补 G8 段（随下轮或用户要求）
- 新阻塞、下一建议：无新阻塞。遗留：D07 未交付前干预/复查规则全 is_demo（转正仅换夹具数据走 P06 审查，引擎结构不动）；D08 未交付前商品映射恒空表；报告干预章节归 G10。**下一建议：G9（异常指标标记）或按需先复核 G8**
