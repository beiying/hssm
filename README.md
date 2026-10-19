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
backend/           FastAPI 后端（app/{api,core,db,models,schemas,services,audit} + migrations + tests）
frontend/          Vue 3 前端（src/{api,layouts,router,stores,types,views}）
docs/              基线文档（PRD / Master Prompt）与工作流文档
docker-compose.yml 标准开发环境（db + redis；本机无 Docker 时可直接连远程库）
```

## 本地启动

前置：Node 22+、[uv](https://docs.astral.sh/uv/)（含 Python 3.12）、`backend/.env` 已配置数据库连接（不入库）。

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

## 验证命令（G1 实测记录）

| 命令 | 结果（2026-10-18） |
|---|---|
| `cd backend && uv run pytest` | **28 通过 / 0 失败**（G1 用例 + G2 上传/状态机/越权/审计；测试库 hssm_test 每次重建并真实执行迁移） |
| `cd backend && uv run alembic upgrade head` | 成功（0001→0002，hssm schema 共 6 张表） |
| `cd frontend && npm run build` | **通过**（vue-tsc 严格类型检查 + vite build） |
| curl API 链路 | G1：登录→建客户→建案例→重读一致、401/422；G2（queue 模式）：上传→pending→worker 消费→parsed（演示标记）、失败路径、文件落盘 |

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
| GET | /ocr/tasks/{id} | OCR 任务详情（状态机：pending→parsing→parsed/failed） |

错误响应统一为 `{"code": "...", "message": "...", "details": [...]}`。

## 数据库表（schema：hssm）

- `users`：登录用户（bcrypt 密码哈希；V1 医生/健康管理师权限相同）
- `customers`：客户档案（G1 最小字段，`created_by` 数据隔离）
- `analysis_cases`：分析案例（`status=created`，G3 起扩展状态流转）
- `audit_logs`：审计（login / login_failure / view_sensitive_data / customer_created / case_created / file_uploaded / file_viewed）
- `report_files`：报告文件元数据（内容存对象存储——当前本地目录 `backend/var/storage`，G2）
- `ocr_tasks`：OCR 任务（pending/parsing/parsed/failed；Mock 引擎结果 `is_demo=true`，正式引擎待 D01）

## 已知问题与限制

- JWT 无刷新机制，12 小时过期后需重新登录
- 数据可见范围为「本人创建」；机构内共享可见范围未实现（按 PRD 由实施方案后续落地）
- 前端 TS 类型为手工维护，尚未按 Master Prompt 建议从 OpenAPI 自动生成
- Element Plus 全量引入导致构建 chunk >500KB（G1 取舍，后续可改按需引入）
- `fastapi.testclient` 存在 httpx 弃用告警（库层面，不影响结果）
- G2：OCR 为 Mock 演示引擎（结果 is_demo 标记，正式引擎与验收口径待 D01）；重试与文件下载端点未实现（建议并入 G3）；对象存储当前为本地目录实现（切云时新增 StorageBackend 实现并改配置即可）
- 生产部署（Caddy、HTTPS、审计加固、密钥管理）属 G11，未开始

## 安全说明

- `backend/.env` 含数据库凭据，已被 `.gitignore` 忽略，**严禁提交或外传**
- 开发演示账号仅用于开发库，正式使用前请更换密码
