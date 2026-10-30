# HSSM 内测/演示环境部署手册（G11，ECS + Docker Compose，IP 直连）

> 适用：**内测/演示环境**——全链路 is_demo 演示态，不对客正式上线；医学 blockers（D01～D12）不因部署解锁。
> 形态：单台阿里云 ECS，浏览器访问 `http://<ECS公网IP>:8000`（uvicorn 同端口托管前端 SPA 与 API）；**无域名/HTTPS**（明文传输，内测可接受，正式环境必须 HTTPS）；数据库沿用阿里云 RDS **hssm_dev 库**（与本地开发共用数据）。
> 任务卡：`docs/tasks/G11-cloud-deploy.md`；架构决策与边界见卡内「技术方案」「明确不做」。

## 0. 前置条件

| 项 | 要求 | 说明 |
|---|---|---|
| ECS | ≥4C8G，与 RDS 同地域同 VPC | OCR CPU 推理（模型常驻 ~500MB）+ PDF 渲染 |
| 操作系统 | Ubuntu 22.04/24.04 或 Alibaba Cloud Linux | 以下命令以 Ubuntu 为例 |
| 安全组 | 仅放行 8000（演示访问）+ 22（SSH，限源 IP） | 严禁放行 6379/5432 |
| RDS 白名单 | 添加 ECS **内网 IP** | 与白名单现有本机出口 IP 并存 |
| 出网 | ECS 可访问 pypi/npmmirror/ModelScope/deepseek | 构建期依赖与模型下载、运行期 LLM 调用 |

## 1. 服务器初始化（一次性）

```bash
# Docker Engine + Compose 插件（Ubuntu 官方源）
curl -fsSL https://get.docker.com | bash -s -- --mirror Aliyun
sudo usermod -aG docker $USER && newgrp docker
docker compose version   # 确认插件可用
```

## 2. 获取代码

```bash
# 方式一：git clone（推荐）
git clone git@github.com:beiying/hssm.git ~/hssm

# 方式二：本机打包上传（无远端权限/临时部署）
# 本机：git archive -o hssm.tar HEAD && rsync -av hssm.tar user@<ECS_IP>:~/
# 服务器：mkdir ~/hssm && tar xf hssm.tar -C ~/hssm
```

## 3. 配置环境变量

```bash
cd ~/hssm/deploy
cp env.prod.example .env.prod
vim .env.prod    # 必填：SECRET_KEY（openssl rand -hex 32）、DATABASE_URL 账号密码、DEEPSEEK_API_KEY、CORS_ORIGINS 的 ECS 公网 IP
chmod 600 .env.prod
```

- `DATABASE_URL` 主机用 RDS **内网 IP**（如 172.16.3.179，历次验证稳定；域名有双 A 记录坏 IP 前科，不用域名）。RDS 换实例时需手改此值（内测可接受）。
- `.env.prod` 被 `.gitignore`（`.env.*`）忽略，不会提交；密钥不入日志（沿 G6 先例）。

## 4. 构建与启动

```bash
cd ~/hssm/deploy
docker compose build          # 首次较久：npm ci + uv sync + RapidTable 模型下载(~7.4MB) 烧入镜像
docker compose run --rm api .venv/bin/alembic upgrade head   # 迁移（dev 库已在 0010，幂等 no-op，兼作两端迁移链一致性核验）
docker compose up -d
docker compose ps             # api/worker/redis 三容器 running，api healthy
```

- 镜像 `hssm-backend:staging` 同时供 api/worker 使用（command 区分）。
- 上传原件与发布 PDF 落 named volume `hssm_storage`（`docker volume inspect hssm-staging_hssm_storage` 查看宿主路径）；未纳入备份（演示数据可重建，正式卡补）。

## 5. 验收（部署后逐项过一遍）

| # | 验收项 | 命令/操作 | 预期 |
|---|---|---|---|
| 1 | 健康检查 | `curl http://127.0.0.1:8000/api/v1/health` | 200 JSON |
| 2 | SPA 首页/深链 | 浏览器开 `http://<IP>:8000/`；直接输入/刷新 `/risk`、`/report-preview` | 登录页/应用界面，不 404 |
| 3 | 登录与数据 | 登录既有账号（dev 库共用，如 alice） | 工作台与案例数据可见 |
| 4 | OCR 链路 | 上传合成 xlsx/表格图 → 待校验 → 校验确认 | worker 容器日志见解析、行入库 |
| 5 | 分析链路 | 系统总览→风险→干预；AI 解读 | 门禁链 409 引导与本地一致；deepseek 徽标 |
| 6 | 报告链路 | 生成草稿→审核发布→公开 H5 链接→下载 PDF | H5 无登录态可开；PDF 中文正常（fonts-noto-cjk + libpango 生效实证） |
| 7 | 演示标注 | 检查页面 is_demo 标注 | 三重标注可见（上云不摘演示态） |
| 8 | 安全最低集 | 无 token `curl /api/v1/customers`；`curl <IP>:6379`；`git status`（服务器仓库内） | 401；不可达；`.env.prod` 不在待提交清单 |

排查：`docker compose logs -f api` / `logs -f worker`。常见问题见第 8 节。

## 6. 更新流程

```bash
cd ~/hssm && git pull        # 或重新 rsync 覆盖
cd deploy
docker compose build
docker compose run --rm api .venv/bin/alembic upgrade head
docker compose up -d          # 重建变更容器（旧容器自动替换）
```

注意：本地 dev 与服务器共用 hssm_dev 库——**本机已把迁移跑到最新时，服务器侧迁移为 no-op**；反之亦然。两端迁移链始终一致（同仓同 migrations）。

## 7. 回退

```bash
cd ~/hssm && git checkout <上一可用提交>
cd deploy && docker compose build && docker compose up -d
# 数据库不回滚（迁移向后兼容由 Alembic downgrade 手工处理，内测环境优先重建数据）
```

## 8. 常见问题

- **构建期 RapidTable 模型下载失败**：ModelScope 不可达——重试 `docker compose build`（层缓存续传）；或在有网机器构建后 `docker save/load`。
- **api 起不来、日志报 SECRET_KEY**：`ENV=prod` 触发防呆校验，`.env.prod` 需独立随机密钥。
- **PDF 中文空白**：镜像已装 `fonts-noto-cjk`；若自行改 Dockerfile 勿删。
- **连接 RDS 超时**：查 RDS 白名单是否含 ECS 内网 IP；`DATABASE_URL` 是否误用域名（双 A 记录坏 IP 前科）。
- **worker 解析任务一直 pending**：`docker compose logs worker`；确认 REDIS_URL 用服务名 `redis` 而非 localhost。

## 9. 已知边界与遗留（内测定性接受）

- **明文 HTTP**：登录密码与 JWT 明文过公网，内测可接受；正式环境必须 HTTPS + 域名 + Caddy（另卡）。
- **共用 hssm_dev 库**：本机开发与服务器写入互通（演示开箱有数据；也会互相看见对方的操作）。
- **存储无备份**：`hssm_storage` 卷未纳入备份（演示数据可重建）；RDS 自带自动备份。
- **is_demo 全链路演示态**：页面/字段/README 三重标注保持；不构成医学依据、不对客正式上线。
