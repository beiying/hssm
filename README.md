# HSSM V1.0（医生/健康管理师健康服务支持系统）

当前进度：**G1 已完成**——登录、客户（Customer）、分析案例（AnalysisCase）最小闭环。
开发规范见 `AGENTS.md`，能力顺序见 `docs/workflow/capability-map.md`，当前状态见 `docs/workflow/current-status.md`。

## 技术栈

- 前端：Vue 3 + TypeScript（严格模式）+ Vite + Element Plus + Vue Router + Pinia + Axios
- 后端：Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2.x + Alembic + psycopg3
- 数据库：PostgreSQL（远程实例，HSSM 数据位于独立 schema `hssm`，测试用 `hssm_test`）
- 部署（标准环境）：Docker Compose（PostgreSQL 16 + Redis 7）

## 目录结构

```
backend/           FastAPI 后端（app/{ai,api,audit,core,db,knowledge,models,rules,schemas,services,storage,workers} + migrations + tests）
frontend/          Vue 3 前端（src/{api,layouts,router,stores,types,views}）
docs/              基线文档（PRD / Master Prompt）、工作流文档与操作手册（docs/manual/doctor-workbench-guide.md）
docker-compose.yml 标准开发环境（db + redis；本机无 Docker 时可直接连远程库）
```

## 本地启动

前置：Node 22+、[uv](https://docs.astral.sh/uv/)（含 Python 3.12）、`backend/.env` 已配置数据库连接（不入库）。

面向医生/健康管理师的全链路操作手册见 [`docs/manual/doctor-workbench-guide.md`](docs/manual/doctor-workbench-guide.md)。

```bash
# 后端（http://localhost:8000，OpenAPI 文档 /docs）
cd backend
uv sync                              # 安装依赖
uv run alembic upgrade head          # 数据库迁移（首次部署/表结构变更时执行）
uv run uvicorn app.main:app --port 8000

# OCR worker（G2 异步任务；Redis 需在 6379 运行，如 redis-server --daemonize yes）
cd backend
uv run dramatiq app.workers --processes 1 --threads 2
# 无 Redis/worker 环境可在 backend/.env 设 OCR_WORKER_MODE=inline（上传后同步解析）

# 前端（http://localhost:5173，已配置 /api 代理到 8000）
cd frontend
npm install
npm run dev
```

创建登录用户（开发演示账号 `demo_doctor` / `Demo-Doctor-2026` 已存在于开发库）：

```bash
cd backend
uv run python -m app.cli create-user --username <用户名> --display-name <姓名> --password '<密码>'
uv run python -m app.cli check-db    # 数据库连通检查
```

有 Docker 的环境可改用本地库：`docker compose up -d`，并将 `backend/.env` 的 `DATABASE_URL` 指向 `postgresql+psycopg://hssm:hssm-dev@localhost:5432/hssm_dev`，执行 `DB_SCHEMA=public uv run alembic upgrade head`。

## 云端内测部署（G11）

内测/演示环境（ECS + Docker Compose，IP 直连 `http://<IP>:8000`，无域名/HTTPS；全链路 is_demo 演示态）：**完整手册见 [`docs/deploy/staging-deploy.md`](docs/deploy/staging-deploy.md)**，配置模板 [`deploy/env.prod.example`](deploy/env.prod.example)。要点：

- 三容器：`api`（uvicorn，同端口托管前端 SPA——`STATIC_DIST_DIR` 指向镜像内 `dist`，SPA 深链回退见 `app/core/static.py`）+ `worker`（dramatiq）+ `redis`（仅容器网络）。
- 数据库沿用阿里云 RDS `hssm_dev` 库（内网直连，与本机开发共用数据）；本地对象存储落 named volume。
- 镜像含 WeasyPrint 系统库（libpango）与中文字体（fonts-noto-cjk，PDF 中文必需）；RapidTable 模型构建期烧入（运行时零模型外网依赖）。
- 已知边界：明文 HTTP（内测接受，正式环境必须 HTTPS）；存储卷无备份——遗留清单见部署手册第 9 节。

## 验证命令（实测记录）

| 命令 | 结果（2026-10-21，G7） |
|---|---|
| `cd backend && uv run pytest` | **164 通过 / 0 失败**（G1～G6 用例 117 项 + G7 引擎/模板/夹具 36 项 + API 集成 10 项 + 全量回归含既有用例；测试库 hssm_test 每次重建并真实执行迁移 0001→0007） |
| `cd backend && uv run alembic upgrade head` | 成功（0006→0007：risk_definitions/risk_rules/risk_rule_executions/risk_results/risk_citations 五表 + 3 类别/12 规则演示夹具，hssm schema 共 23 张表） |
| `cd frontend && npm run build` | **通过**（vue-tsc 严格类型检查 + vite build，新增 P12 /risk 页面） |
| curl API 链路 | G1：登录→建客户→建案例→重读一致、401/422；G2（queue 模式）：上传→worker 消费→解析（演示标记）、失败路径、文件落盘；G3：待校验→门禁拒绝→修正留痕→confirm→calculable、重试、短时效文件流 token；G4：无 calculable 门禁 409→计算（八系统+追溯+版本）→医生最终结论（算法值保留）→重算（历史 execution 留痕、医生结论不被覆盖）、401/422/越权 404；G5：知识检索（排序/来源元数据/二次一致）→无匹配空列表→system 过滤→未登录 401/空白 query 与 top_k 超限与非法 system 422→文档列表 is_demo 全标→审计落库；G6（queue 模式）：start→pending→worker 消费→succeeded（9 条三维解释：血管/代谢 supported 各 3 引用、神经固定 insufficient 0 引用；引用快照全字段）→采纳→编辑（doctor_edited 新层，generated 逐字不变、18 条引用快照原样复制）→重新分析（历史任务全保留）→succeeded 任务 retry/cancel 409、缺 reason 422、未登录 401→6 条审计带完整 meta 落库；G7（同步）：无 State 结果 409（含引导语）→计算（白名单 3 类全 assessed：DLP 升高[TC-ELEV+LDL-NORM 聚合]/HUA 升高/GLU 未升高，各带 3 条引用快照全字段；确定性模板说明）→GET 持久一致→医生复核（assessed+level 与拒答态两种；算法侧不动）→重算（execution 2 条全保留、doctor_* 原样）→401/404/422×3（白名单外 code/assessed 缺 level/拒答带 level）→2×risk_calculated+2×risk_doctor_reviewed 审计落库 |

## API（/api/v1，Bearer Token 认证）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | /auth/login | 登录，返回 JWT（12h）与用户信息 |
| GET | /auth/me | 当前用户 |
| GET | /health | 健康检查 |
| GET | /customers?search= | 客户列表（仅本人创建，含案例数） |
| POST | /customers | 创建客户（name 必填） |
| GET | /customers/{id} | 客户详情（越权 404，记审计） |
| GET | /cases?customer_id= | 案例列表 |
| POST | /cases | 创建案例（customer 必须属于本人） |
| GET | /cases/{id} | 案例详情（越权 404，记审计） |
| POST | /reports/upload | 上传报告文件（multipart：file+case_id，PDF/JPG/PNG/XLSX ≤20MB） |
| GET | /cases/{id}/files | 案例文件列表（含 OCR 任务状态） |
| GET | /customers/{id}/files | 客户全部文件 |
| GET | /files/{id} | 文件元数据（越权 404） |
| POST | /files/{id}/content-token | 签发短时效（5 分钟）文件预览 token（iframe 场景） |
| GET | /files/{id}/content | 原始文件流（Bearer 头或 `?token=`；越权 404，记审计） |
| GET | /ocr/tasks?status= | 我的 OCR 任务工作列表（含客户/案例/文件上下文） |
| GET | /ocr/tasks/{id} | OCR 任务详情（状态机：pending→parsing→waiting_review→confirmed→calculable / failed，含指标行） |
| PUT | /ocr/tasks/{id}/indicators/{row_id} | 人工修正/更换映射/逐条确认（引擎原始输出快照不可变，自动重算标准化） |
| POST | /ocr/tasks/{id}/indicators/batch-review | 批量确认指标行（仅待校验态；标记已对照原件处置完成，与单条确认同语义；row_ids 属主原子校验；审计 ocr_indicator_batch_reviewed） |
| DELETE | /ocr/tasks/{id}/indicators/{row_id} | 删除指标行（仅待校验态；误识别/无关行的人工裁决；审计 ocr_indicator_deleted，引擎原始输出保留在 task.result） |
| POST | /ocr/tasks/{id}/indicators/batch-delete | 批量删除指标行（row_ids 全量校验属主后原子删除；单条审计事件挂任务） |
| POST | /ocr/tasks/{id}/confirm | 校验门禁：全部待校验行处置后方可确认；≥1 行有效映射才 calculable |
| POST | /ocr/tasks/{id}/retry | 重试解析（failed 任务，或无指标行的历史任务） |
| DELETE | /ocr/tasks/{id} | 删除上传记录（任务级：级联报告文件+指标行+存储字节；calculable 任务 409——已进入计算链路删除会破坏结论溯源；审计 ocr_task_deleted 留痕文件名/状态/行数/校验进度/存储清理结果） |
| GET | /indicator-dictionary | 标准指标字典（D02 未交付，当前全部 is_demo 夹具） |
| POST | /cases/{id}/state/calculate | 执行 State 计算：规则引擎纯函数裁决八大系统（无可计算任务 409；每次生成新 execution，历史全保留；LLM 不参与） |
| GET | /cases/{id}/state | 案例最新系统状态（恒定八系统；含追溯链：输入值→标准化值→命中规则→规则版本；未计算时返回显式空态） |
| PUT | /cases/{id}/state/{system}/doctor-final | 医生最终结论（state 四级之一 + reason 必填；与算法结果分存互不覆盖，写审计） |
| POST | /knowledge/search | 知识证据素材检索（query 必填、top_k 1~20 默认 5、可选 system 过滤；pgvector 余弦 top-k + 最低分阈值；结果仅证据素材字段无任何医学结论；本地演示嵌入结果确定一致；写审计） |
| GET | /knowledge/documents | 知识文档列表（is_demo 全标 + chunk 计数；写审计） |
| POST | /cases/{id}/ai-analysis/start | 启动 AI 异步分析（门禁：案例无 State 计算结果 409、同案例进行中任务 409；重新分析=对已完成案例再 start，历史任务全保留；LLM 仅做检索后解释；写审计） |
| GET | /cases/{id}/ai-analysis | 最新任务 + 当前生效版本（三维解释+结论级引用快照+话术草稿）+ 历史任务；未分析显式空态 |
| POST | /ai-analysis/tasks/{id}/retry | 重试失败任务（仅 failed，409 其他状态） |
| POST | /ai-analysis/tasks/{id}/cancel | 取消进行中任务（仅 pending/running，409 其他状态） |
| POST | /ai-analysis/tasks/{id}/doctor-review | 医生审核（action=adopt/query/edit，reason 必填；edit 生成 doctor_edited 新版本层快照，原始 generated 层逐字不可变；人/时间/原因留痕；写审计） |
| POST | /cases/{id}/risk/calculate | 执行白名单风险计算（同步毫秒级；门禁：案例无 State 计算结果 409；等级仅由规则引擎产生、LLM 不参与；每次生成新 execution 历史全保留；说明为确定性模板 + G5 引用快照；写审计） |
| GET | /cases/{id}/risk | 白名单恒定类别 + 逐类结果（assessed/四态拒答 + 等级 + 关键指标 + 说明 + 引用快照）+ 最新 execution 追溯；未计算显式空态 |
| PUT | /cases/{id}/risk/{code}/doctor-review | 医生复核（status 五态 + assessed 时 level 必填/拒答态禁带 + reason 必填；与算法结果分存互不覆盖，写审计） |
| POST | /cases/{id}/interventions/calculate | 执行五类干预计算（同步毫秒级；门禁：State 与 Risk 均已算 409 含引导语；结论仅由规则引擎产生、LLM 不参与；每次生成新 execution 历史全保留；写审计） |
| GET | /cases/{id}/interventions | 恒定五类（clinical/lifestyle/nutrition/physical_recovery/precision_antiaging）逐类结果 + 复查建议 + 商品映射空态说明 + 最新 execution 追溯；未计算显式空态 |
| PUT | /cases/{id}/interventions/{category}/doctor-review | 医生复核（status ∈ adopted/adjusted/queried + reason 必填；先计算后复核 409；与算法结果分存互不覆盖，写审计） |
| GET | /cases/{id}/indicators | 案例级异常指标标记汇总（仅 calculable 任务行；三态派生 正常/临界/异常 = 数据层几何比较，临界参数 is_demo 演示；低置信/未映射透传、无范围无值=无法比较不猜测；医生标注与算法派生分存；state_usage 只读联动最新 State 计算留痕；含待校验任务计数引导） |
| PUT | /cases/{id}/indicators/{row_id}/doctor-mark | 医生覆盖标注（mark ∈ normal/borderline/abnormal + note ≤1000 可选；仅 calculable 任务行可标注 409；行不属于该案例 404；留痕人/时间、算法派生与 flag 不动；写审计） |
| POST | /cases/{id}/report/generate | 生成报告草稿（draft 同版本号覆盖重建、发布后递增；八章节全量快照纯读组装 G1~G9 落库结果零重算零 LLM；无 State 409 引导；写审计） |
| GET | /cases/{id}/report | 版本列表 + 内容（?version_no= 切换历史版本）+ 发布门禁四项清单 + 模板 is_demo 标注；未生成显式空态 |
| POST | /cases/{id}/report/publish | 发布（门禁=State/AI 已医生审核/风险/干预均就绪 409 逐项引导 + 审核意见必填 422；不可变版本行 + AI published 快照层 + PDF 渲染落对象存储[禁 Base64 入库] + 客户 H5 签名 token 签发；写审计） |
| POST | /cases/{id}/report/h5-link | 重新生成最新已发布版本客户链接（旧链接立即失效；写审计） |
| GET | /public/report-h5/{token} | 客户 H5 视图数据（签名 token 无登录态，绑定版本 7 天可重复；无效/过期/已轮换统一 404） |
| GET | /public/report-pdf/{token} | 客户 PDF 下载（对象存储字节流；导出写审计） |

错误响应统一为 `{"code": "...", "message": "...", "details": [...]}`。

## 数据库表（schema：hssm）

- `users`：登录用户（bcrypt 密码哈希；V1 医生/健康管理师权限相同）
- `customers`：客户档案（G1 最小字段，`created_by` 数据隔离）
- `analysis_cases`：分析案例（`status=created`，G3 起扩展状态流转）
- `audit_logs`：审计（login / login_failure / view_sensitive_data / customer_created / case_created / file_uploaded / file_viewed）
- `report_files`：报告文件元数据（内容存对象存储——当前本地目录 `backend/var/storage`，G2）
- `ocr_tasks`：OCR 任务（pending/parsing/waiting_review/confirmed/calculable/failed；引擎经 `OCR_PROVIDER` 配置切换——mock 演示引擎 或 rapidocr 本地真实识别；结果 `is_demo=true` 演示态，验收口径待 D01）
- `indicator_dictionary`：标准指标字典（22 条 is_demo 夹具 + 别名 + 单位换算规则，待 D02 转正，G3）
- `ocr_indicators`：OCR 指标行（raw_* 现行值与 normalized_* 并存；`ocr_original` 引擎输出快照不可变；修正/复核留痕，G3）
- `state_rules`：State 规则（条件 JSONB + priority/exclusive_group/action/version；20 条 is_demo 夹具，待 D04 转正，G4）
- `state_rule_executions`：一次计算的完整留痕（input_snapshot/trace/result_summary JSONB；不可变，重算新增）
- `system_state_results`：案例×系统最新结果（algorithm 侧与 doctor_final_* 分存互不覆盖；重算仅刷新算法侧，G4）
- `knowledge_documents`：知识文档（source_type/source_name/version/system/evidence_level/is_demo；12 篇 is_demo 合成夹具随迁移版本化，待 D05 转正，G5）
- `knowledge_chunks`：知识分块（seq/section/page + embedding `vector(1024)`；文档外键 + (document_id, seq) 唯一；G6 结论级引用的素材来源，G5）
- `ai_analysis_tasks`：AI 分析任务（pending/running/succeeded/failed/cancelled/expired——expired 枚举预留；model_version/triggered_by/rule_set_version/knowledge_version 快照；G6）
- `ai_analysis_versions`：结果版本层（generated 原始层不可覆盖 / doctor_edited 医生编辑层 parent 指针成链；doctor_status 采纳/存疑/待处理；编辑留痕人/时间/原因；「最终发布」层归 G10；G6）
- `ai_explanations`：三维解释条目（system × dimension 一条=一个结论单元，(version, system, dimension) 唯一；G6）
- `knowledge_citations`：结论级引用快照（source_id/document_id/chunk_id/title/source_type/version/page/section/quote/evidence_level/is_demo；**对知识表刻意不设外键**——chunk 后续替换/删除不影响已生成引用；G6）
- `risk_definitions`：白名单风险类别（code 唯一；3 类 is_demo 夹具 DLP/HUA/GLU；trend_policy 为 D06 趋势口径预留恒空；待 D06 转正，G7）
- `risk_rules`：风险规则（condition JSONB + action∈elevated/no_elevation/need_further_examination/need_doctor_review + priority/exclusive_group/version；12 条 is_demo 夹具阈值纯编造，待 D06 转正，G7）
- `risk_rule_executions`：一次风险计算的完整留痕（input_snapshot/trace 按白名单逐类别/result_summary JSONB；不可变，重算新增，G7）
- `risk_results`：案例×类别最新结果（algorithm 侧 status/level/reject_reason/explanation/hit_rule_codes 与 doctor_final_* 分存互不覆盖；重算仅刷新算法侧并按新执行重建引用，G7）
- `risk_citations`：风险结论级引用快照（11 字段照搬 G6 knowledge_citations；对知识表不设外键，chunk 替换/删除不影响已生成引用；G7）
- `intervention_definitions`：干预条目（category 五类枚举；8 条 is_demo 夹具：临床 2/生活方式 4/营养 2，物理修复/精准抗衰零条目；待 D07 转正，G8）
- `intervention_rules`：干预规则（condition/contraindication 同构 JSONB，输入源为 State/Risk 结构化结论 + priority_label 业务命名 + require_review + conflicts；8 条 is_demo 夹具含 1 条禁忌演示，待 D07 转正，G8）
- `intervention_rule_executions`：一次干预计算的完整留痕（input_snapshot=State+Risk 摘要/trace=逐类匹配·禁忌过滤·冲突裁决/result_summary；不可变，重算新增，G8）
- `intervention_results`：案例×类别最新结果（algorithm 侧 status/items 快照/empty_reason 与 doctor_final_* 分存互不覆盖；重算仅刷新算法侧，G8）
- `review_recommendations`：复查建议结果行（period_demo 演示示意；随计算整体重建，待 D07 转正，G8）
- `product_services` / `product_service_mappings`：商品/服务映射**空表**（D08 未交付，结构就位零数据；映射仅可关联医生已确认建议，G8）
- `ocr_indicators` 医生标注四列（迁移 0009）：doctor_mark 三态/doctor_note ≤1000/doctor_marked_by/at 留痕——与算法派生（服务层纯函数，不入库）分存；临界参数 10% 区间宽度为 is_demo 演示，待 D02 参考范围策略转正，G9
- `report_versions`：客户发布报告版本（迁移 0010；content=八章节全量快照[发布后源数据变化不影响历史版本]；draft 同版本号可重建、published 永久只读不可覆盖，修改=新 version_no 新行；pdf_storage_key 指向对象存储 PDF 字节[禁 Base64 入库]；h5_token_hash 签名链接摘要支持轮换失效；模板与免责声明 is_demo 待 D09 转正，G10）

## 已知问题与限制

- OCR（OCR-real-engine 卡）：`OCR_PROVIDER=rapidocr` 后为本地真实识别（RapidOCR/PP-OCRv4 文字识别 + RapidTable/SLANet-plus 表格还原，CPU 推理零外发）；**全链路仍为 is_demo 演示态**——验收口径（D01 Golden Set）未交付前不宣称任何识别准确率，人工校验门禁不跳过；PDF 用 pypdfium2（Apache 许可，刻意不用 AGPL 的 PyMuPDF），有文本层直接抽取不走图像识别；Excel 直读不经图像识别；**混排报告（结构化指标表 + 非结构化文字描述）**：列对齐分区（无模板先验——全页片段 x 中心聚成列簇，相邻行共享 ≥2 列簇为表格区网格行）把表格区送四字段切分、叙述区原文留痕至 `task.result.text_blocks`，P06 校验页「文字描述」折叠区只读展示（不结构化、不参与计算与任何判断；表格还原成功页的表格外检测框行同样留痕；含数字的描述句若误切为候选行会经字段校验进 needs_review 人工兜底）；模型资产：RapidOCR 模型内置于 wheel（无需下载），RapidTable 的 SLANet-plus 首次运行自动从 ModelScope 下载约 7.4MB 至 site-packages（离线环境可预先手动放置，见 rapid-table 文档）；字段校验不通过（数值/单位/参考范围/指标名）或行置信度 <0.85 一律 needs_review 人工处置；同名指标跨页重复保留全部行交人工裁决；命中姓名/身份证等 PHI 关键字的行不产出、不入库、不入留痕与日志；默认 `OCR_PROVIDER=mock`（测试与无模型环境），dev 在 backend/.env 切 rapidocr
- JWT 无刷新机制，12 小时过期后需重新登录
- 数据可见范围为「本人创建」；机构内共享可见范围未实现（按 PRD 由实施方案后续落地）
- 前端 TS 类型为手工维护，尚未按 Master Prompt 建议从 OpenAPI 自动生成
- Element Plus 全量引入导致构建 chunk >500KB（G1 取舍，后续可改按需引入）
- `fastapi.testclient` 存在 httpx 弃用告警（库层面，不影响结果）
- G2：对象存储当前为本地目录实现（切云时新增 StorageBackend 实现并改配置即可）；重试与文件流端点已在 G3 落地
- G3：指标字典与单位换算为 is_demo 夹具（正式字典/参考范围策略待 D02）；「超出参考范围」仅为数据层比较非医学结论；confirmed→calculable 的数据充分度规则为夹具级（D03 未交付）；PDF 原件预览依赖浏览器内置查看器（token URL 已验证，Chrome headless 截图下不渲染属工具限制）
- G4：State 规则为 20 条 is_demo 演示夹具（阈值数字与系统归属均非医学依据，待 D04 正式规则交付后仅替换规则数据、引擎不动）；医生最终结论目前仅后端 API + 只读并列展示，完整覆盖编辑交互并入 G9；追溯抽屉顶部结论对比表为 el-descriptions 简单呈现（后续可随 G9 优化）
- G5：知识库 12 篇文档全部为自写 is_demo 合成文本（非真实文献，禁止作为正式医学依据或进入正式报告）；embedding 为本地哈希演示实现（`local_hash`，1024 维、确定性、离线零外发，检索质量为演示级词面近似，实测相关查询 ≥0.19/无关 ≤0.05、阈值 0.1 分离）；正式 embedding API 与知识源白名单/证据等级（demo-a/demo-b 为占位值域）待 D05 交付后接入——Provider 接口已预留，切换仅改配置与数据；知识向量检索暂未建 ANN 索引（演示数据量 48 chunk 全量扫描足够，正式化时加 ivfflat/hnsw）
- G6：LLM 为本地确定性演示实现（`local_demo`/local-demo-1，模板组装、离线零外发，解释质量为演示级；神经系统的「证据不足」为故意固定路径非真实检索判断）；正式 LLM API 接入需先完成密钥/费用/文本外发评估（LLMProvider 接口已预留，`AI_PROVIDER` 配置切换）；任务 `expired` 状态为枚举预留（PRD 9.4 超期策略待业务定义，未实现自动转换）；引用 evidence_level 透传 demo-a/demo-b 占位值域（随 D05 转正）；客户话术草稿仅医生端可见，「最终发布」版本层与客户可见路径归 G10
- 环境注意：开发库 RDS 域名当前解析出双 A 记录，其中 28.0.0.130 的 PostgreSQL 握手不通（172.16.3.179 正常）；如遇连接失败可将 `DATABASE_URL` 主机临时替换为可用 IP
- 生产部署（Caddy、HTTPS、审计加固、密钥管理）属 G11，未开始

- G10：WeasyPrint 渲染依赖系统库 pango/cairo——本机已 brew install pango；启动后端需 `export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib`（macOS Homebrew 环境通用做法），Linux/Docker 镜像已在 `backend/Dockerfile` 安装 libpango 与中文字体（G11 落地）；客户 H5 链接 token 仅在发布/轮换响应中返回（不落库、不进 GET 列表），刷新页面后需点「重新生成链接」获取新链接（旧链接立即失效）

## 安全说明

- `backend/.env` 含数据库凭据，已被 `.gitignore` 忽略，**严禁提交或外传**
- 开发演示账号仅用于开发库，正式使用前请更换密码
