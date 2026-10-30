# 能力任务卡：G11 云端部署（内测/演示环境，ECS + Docker Compose，IP 直连）

- 任务卡 ID／名称：G11-cloud-deploy（**G11 关卡缩小为内测部署卡**——审计体系 G1~G10 已随各关卡落地（`audit_events` 全链路留痕），正式生产部署/HTTPS/域名/OSS 接入/备份监控体系不在本卡，另卡处理）
- 业务场景与目标：把当前仅能在开发机本地跑通的全链路（登录→建档→上传→OCR→分析→干预→报告发布/客户 H5）部署到一台阿里云 ECS 上，供**内测/演示**使用：浏览器访问 `http://<ECS公网IP>:8000` 即可用，无需域名、证书、备案。**内测定性 = 全链路维持 is_demo 演示态**，不对客正式上线，医学 blockers（D01~D12）不因部署而解锁。
- 对应 PRD V1.1 章节：非功能性部署要求与 16（客户健康数据按敏感个人信息处理：RDS 白名单内网互通、密钥不入 Git、Redis 不暴露公网）；正式依据以同目录 DOCX 为准。
- 对应 Master Prompt 章节：技术边界（模块化单体 + Docker Compose，不引入微服务/K8s）。**有意偏离登记**：技术栈约定的 Caddy 本卡暂不引入——无域名时 Caddy 自动 HTTPS 不可用，内测由 uvicorn 同端口直出替代，正式部署卡回归 Caddy。
- 当前关卡与前置能力：G1~G10 全部关闭 + OCR-real-engine 工程完成；本卡为 G11 起步卡，前置能力全部就绪（零新功能开发，纯部署工程）。
- 已有代码（AI 盘点后填写）：
  - 可复用：`config.validate_runtime()`（env=prod 时强制独立 SECRET_KEY，防呆已内置）、`/health` 端点（api/v1 router）、G2 local 对象存储（`var/storage` 目录后端）、README 既有启动命令（uvicorn/dramatiq）、alembic 迁移链 0001~0010（dev 库已验证）、`.env.example` 模板先例、前端 `baseURL: '/api/v1'` **相对路径**（同源部署零前端改动）。
  - 不存在：任何 Dockerfile；生产 compose；后端静态托管（`main.py` 未挂 StaticFiles，SPA 深链刷新会 404）；部署文档；SPA fallback。
- **技术方案（2026-10-30 与用户确认部署定性后起草）**：
  1. **访问形态：单端口同源直出**——uvicorn 0.0.0.0:8000 同时服务 API 与前端构建产物（`frontend/dist`）；浏览器与后端同源，无跨域、无 nginx/Caddy。前端 axios 相对路径天然命中，**前端代码零改动**。
  2. **backend Dockerfile**：`python:3.12-slim` + apt 系统库 **libpango/libpangoft2/libharfbuzz**（WeasyPrint PDF 渲染，G10 遗留明确登记）+ `uv sync` 安装依赖（含 rapidocr-onnxruntime/rapid-table）；**构建期预热 RapidTable 模型**（SLANet-plus ~7.4MB 下载烧入镜像层，运行时零模型外网依赖）；非 root 用户运行。
  3. **deploy/docker-compose.yml**（与开发用根 docker-compose.yml 分离，四容器）：`api`（uvicorn，ports 8000:8000）+ `worker`（同镜像，command=dramatiq app.workers，**与 api 共享同一 storage 卷**——OCR worker 读上传原件、报告 worker 写 PDF）+ `redis:7-alpine`（仅容器网络，**不映射宿主端口**）+ `db`（pgvector/pg16，仅容器网络，见第 6 条）；所有 compose 命令带 `--env-file .env.prod`（变量替换与容器 env 同源）。
  4. **后端小改（唯一代码改动）**：SPA 静态托管——`STATIC_DIST_DIR` 环境变量设置时挂载 dist（`StaticFiles(html=True)` + 未命中路径回 `index.html` 的子类，挂载在 API 路由之后，不遮蔽 `/api/v1` 与 `/public/*`）；**未设置时零行为变化**（本地 dev/测试不受影响）。TDD 补 2~3 项测试（深链回退/不遮 API）。
  5. **配置模板** `deploy/env.prod.example` 入仓，真实 `.env.prod` 仅存服务器：`env=prod`（触发密钥防呆）、`SECRET_KEY=openssl rand -hex 32`、`DATABASE_URL=RDS 内网直连`（见决策表）、`REDIS_URL=redis://redis:6379/0`（容器服务名）、`CORS_ORIGINS=http://<IP>:8000`、`STORAGE_BACKEND=local`、`OCR_PROVIDER=rapidocr`、`AI_PROVIDER`/`DEEPSEEK_API_KEY` 按 .env 现状迁移。
  6. **数据库（内测自包含 Docker 库——2026-10-31 用户拍板，替代沿用 RDS）**：compose `db` 服务（`pgvector/pgvector:pg16`，named volume `hssm_pgdata`，不映射宿主端口）；部署零外部依赖（不连 RDS、无需 VPN/公网地址/白名单）。**数据经一次性搬运（方案 A）**：本机（经 OpenVPN 连 RDS）`pg_dump -n hssm` 导出 dev 库 hssm schema（31 表，RDS PG 16.12）→ 服务器 `pg_restore --no-owner --no-privileges` 导入（前置 `CREATE EXTENSION vector`——vector 列类型依赖）；表结构与 dev 同构（`hssm_dev` 库 + `DB_SCHEMA=hssm`）；搬运后两端数据各自演化（隔离）。`alembic upgrade head` 保留为发布核验步骤（搬数据后 no-op、空库则全量）。
  7. **发布流程（1 人内测，不做 CI/CD）**：服务器 `git clone`/rsync → 手写 `.env.prod` → `docker compose --env-file .env.prod build` → 起 db + `CREATE EXTENSION vector` +（首次）数据搬运 → `run --rm api alembic upgrade head` → `up -d`；更新 = `git pull` → build → 迁移 → `up -d`。全流程固化为 `docs/deploy/staging-deploy.md`（含回退章节）。
  8. **安全最低集（内测口径）**：安全组仅开 8000 + 22（SSH 限源 IP）；Redis/RDS 不对公网；密钥不入 Git 不入日志（沿 G6 先例）；**明文 HTTP 传输风险登记为已知遗留**（内测可接受；正式环境必须 HTTPS，JWT/密码不得明文过公网）。
- 允许修改的范围：backend 新增 `Dockerfile` + `main.py`（或 `app/core/static.py`）静态托管小改 + config 增 `static_dist_dir` 一项 + 测试 2~3 项；新增 `deploy/docker-compose.yml`、`deploy/env.prod.example`、`docs/deploy/staging-deploy.md`；`.gitignore` 核对（`.env.prod` 不入仓）；README 部署段、current-status；**前端零改动、零迁移、零新 API、零规则/引擎改动**。
- 明确不做／禁止改动：
  - 不做域名/HTTPS/Caddy/备案（用户拍板暂缓）；不做 OSS/S3 接入（保持 local）；不做 CI/CD、K8s、独立推理服务、多机扩容。
  - 不做正式对客上线（医学规则全 is_demo，D01~D12 未核实——AGENTS.md 三/五红线不因部署放松）；不摘任何 is_demo 标注。
  - 不做备份体系与监控告警（登记遗留：RDS 自带自动备份可用；`var/storage` 卷未备份，演示数据丢失可重建，正式卡补）；LLM token 用量观测（G6 遗留）留正式卡。
  - 不动 G1~G10 任何 API/引擎/门禁行为；不动测试基线（conftest 钉死的 provider 不变）。
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：合成报告文件（xlsx/表格图 PNG/文本层 PDF，沿 OCR-real-engine 夹具口径）用于验收；不提交任何真实病历。
  - 输出：一台可通过 `http://<IP>:8000` 访问的演示环境 + 可复现部署文档；数据落 RDS `hssm_dev` 库（与本地开发共用）与 ECS 本地 storage 卷。
- API／数据表／迁移影响：**零新 API 零新表零新迁移**（仅执行既有 0001~0010）；新增环境变量 `STATIC_DIST_DIR`（可选，默认不启用）。
- 异步或外部系统依赖：Redis（compose 容器）；RDS PostgreSQL+pgvector（内网互通，白名单）；DeepSeek API 出网（仅 `AI_PROVIDER=deepseek` 时 api.deepseek.com:443 出方向）；构建期 ModelScope 模型下载；ECS 规格 ≥4C8G（OCR onnx CPU 推理 + 模型常驻 ~500MB + PDF 渲染）。
- 医学规则、引用和审核门禁：部署动作不触碰任何医学规则与门禁；全链路 is_demo 演示态原样上云（页面/字段/README 三重标注在演示环境保持可见，作为验收项）；演示规则与演示知识不因"已上云"口径漂移为正式；H5/PDF 公开链接的免责声明与演示标注不变。

## 开工前置条件（2026-10-30 用户拍板）

| 事项 | 决定 |
|---|---|
| 部署定性 | **内测/演示环境**——不对客正式上线，全链路 is_demo 维持，医学 blockers 不解锁 |
| 数据库 | **内测自包含 Docker 库**（2026-10-31 用户拍板，替代「沿用 RDS hssm_dev」）：pgvector/pg16 容器 + 一次性 `pg_dump` 搬运演示数据（方案 A，保住开箱即演示）；RDS 完全不动不暴露；两端数据隔离 |
| ~~RDS 连接地址~~ | （随上条作废）曾评估 OpenVPN 接入/外网地址两路，均需额外依赖，被 Docker 库方案替代 |
| 对象存储 | **保持现有 local 后端**（`var/storage` 挂 docker 卷，api/worker 共享；备份留正式卡） |
| 域名/HTTPS | **暂不上**——`http://<IP>:8000` 明文访问；明文传输风险登记遗留，正式环境必须 HTTPS |
| LLM Provider | 服务器 `.env.prod` 按 dev 现状迁移（当前 deepseek 真实调用；D11 法域评估未完成，内测沿用现状口径） |
| ECS 采购 | 实际为**腾讯云 ECS**（用户 2026-10-30 提供：124.223.60.249，Ubuntu 24.04 / 4C / 3.6G，与既有 Langfuse 全家桶共存，已加 4G swap；跨云与 RDS 内网不通——促成本卡数据库改 Docker 自包含方案）；安全组放行 8000 需用户在腾讯云控制台操作 |

## 可复现验收用例

1. **健康与静态**：`curl http://<IP>:8000/api/v1/health` 200；浏览器开 `http://<IP>:8000/` 出登录页；**SPA 深链**（直接输入/刷新 `/risk`、`/report-preview` 等）不 404 回应用界面。
2. **上传解析**：上传合成 xlsx 与表格图 PNG → `OCR_PROVIDER=rapidocr` 解析成功 → 待校验 → 校验确认（全链路含 worker 容器，storage 卷共享实证）。
3. **分析链路**：系统总览计算 → 风险 → 干预（门禁链 409 引导行为与本地一致）；AI 解读按 `.env` provider 出结果（deepseek 时模型徽标为 deepseek-chat）。
4. **报告链路**：生成草稿 → 医生审核发布 → 公开 H5 链接**无登录态**可打开（演示标注可见）→ PDF 下载成功（**libpango 容器内生效实证**——PDF 有内容且非 500）。
5. **安全最低集**：无 token 访问业务 API 401；`<IP>:6379` 公网不可达；RDS 仅白名单内网 IP 可连；`.env.prod` 不在 Git 内（`git status` 核对）。
6. **本地回归不受影响**：`STATIC_DIST_DIR` 未设置时既有 pytest 全量通过 + `npm run build` 通过（静态托管零行为变化锁定）。
7. **文档可复现**：按 `docs/deploy/staging-deploy.md` 从一台空白 ECS 到服务可用的步骤可完整走通（含更新与回退章节）。

## 完成定义

[x] 已读现有源码并复用 validate_runtime/local storage/README 启动命令（不重复造轮子）
[x] backend Dockerfile（libpango + fonts-noto-cjk 中文字体 + 依赖 + RapidTable 模型预热）与 deploy/docker-compose.yml（api/worker/redis，hssm_storage 卷共享，redis 不暴露宿主端口）落地（2026-10-30；开发机无 Docker，语法目检通过，构建验证待 ECS 实机）
[x] SPA 静态托管小改（TDD：7 项先 RED 后 GREEN——首页/深链×3/静态资产/API 不遮蔽/未设零行为变化；**排查一处**：StaticFiles 未命中是 raise HTTPException(404) 非返回 404 响应，回退改为 except 捕获）
[x] deploy/env.prod.example + docs/deploy/staging-deploy.md（前置/初始化/构建启动/验收 8 项/更新/回退/常见问题/遗留边界）完成
[x] 实机部署（2026-10-31，腾讯云 ECS 124.223.60.249）：数据库改 Docker 自包含库（方案 A 搬数据——SSH 反向隧道 + host 网络容器 `pg_dump -n hssm` 217K → `CREATE EXTENSION vector` → pg_restore 31 表 → alembic no-op 核验）→ 四容器全 healthy → **验收 8 项服务器内全过**：health 200 / SPA 深链 200 / 登录+11 案例搬运输证 / OCR 上传 `rapidocr/excel-direct` 四字段+待校验门禁 / 干预重算 / AI 处置→发布门禁 409 如实拦截→发布→H5 公开 200 / **PDF 200·512KB·%PDF-1.7（中文字体实证）** / 无 token 401——**外部访问待用户放行安全组 TCP 8000**
[x] 本地全量回归：pytest **365/365 全绿**（含新增 7 项）+ `npm run build` 通过；另以真实构建产物冒烟（uvicorn 挂 frontend/dist + dev 库实测）：首页/深链 /risk、/report-preview 200 html、真实 JS 资产 200、/api/v1/health 200 JSON、无 token 401——6/6 过
[x] 安全与医学边界复核：密钥模板全占位（.env.* 被 gitignore 覆盖）、明文 HTTP 遗留登记（部署手册第 9 节）、零医学口径改动（本卡仅静态托管与部署件）、is_demo 体系未触碰
[x] `docs/workflow/current-status.md`、README 部署段已更新；遗留问题（HTTPS/OSS/备份/监控/LLM 观测→正式生产卡）登记
[ ] 本轮停止（仓库侧工程完成，实机部署待 ECS 后继续）；正式生产部署卡（HTTPS/域名/OSS/备份监控）待需要时另行起草
