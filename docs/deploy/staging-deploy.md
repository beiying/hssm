# HSSM 内测/演示环境部署手册（G11，ECS + Docker Compose，IP 直连）

> 适用：**内测/演示环境**——全链路 is_demo 演示态，不对客正式上线；医学 blockers（D01～D12）不因部署解锁。
> 形态：单台云服务器，浏览器访问 `http://<公网IP>:8000`（uvicorn 同端口托管前端 SPA 与 API）；**无域名/HTTPS**（明文传输，内测可接受，正式环境必须 HTTPS）。
> 数据库：**内测自包含 Docker 库**（compose 的 `db` 服务，pgvector/pg16，不连外部 RDS、不映射宿主端口）——部署零外部依赖；演示数据经一次性 `pg_dump` 从 dev 库（RDS 的 hssm schema）搬运，此后两端数据各自演化（隔离，互不干扰）。
> 任务卡：`docs/tasks/G11-cloud-deploy.md`；架构决策与边界见卡内「技术方案」「明确不做」。

## 0. 前置条件

| 项 | 要求 | 说明 |
|---|---|---|
| 服务器 | ≥4C8G（实测 4C/3.6G + 4G swap 可跑，见第 9 节） | OCR CPU 推理（模型常驻 ~500MB）+ PDF 渲染；与其他业务共存时须评估内存 |
| 操作系统 | Ubuntu 22.04/24.04 | 以下命令以 Ubuntu 为例 |
| 安全组 | 仅放行 8000（演示访问）+ 22（SSH，限源 IP） | 严禁放行 6379/5432（容器库与 redis 均不出容器网络） |
| 出网 | 可访问 pypi/npmmirror/ModelScope/deepseek | 构建期依赖与模型下载、运行期 LLM 调用（github 不通无碍：代码走 scp/rsync） |
| 一次性搬数据 | 一台能连 RDS 的机器（如本机经 OpenVPN）+ `pg_dump`(PG16) + `psql` | 仅初次部署需要；不搬则空库现场造数据（见第 4 节注） |

## 1. 服务器初始化（一次性）

```bash
# Docker Engine + Compose 插件
curl -fsSL https://get.docker.com | bash -s -- --mirror Aliyun
sudo usermod -aG docker $USER && newgrp docker   # 免 sudo（新会话生效）
docker compose version
# 与其他业务共存的低配机器建议加 swap（构建期内存峰值兜底）
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 2. 获取代码

```bash
# 方式一：git clone
git clone <仓库地址> ~/hssm

# 方式二：打包上传（服务器访问不了 github 时）
# 本机：git archive -o hssm.tar HEAD && rsync -av hssm.tar user@<IP>:~/
# 服务器：mkdir ~/hssm && tar xf hssm.tar -C ~/hssm
```

## 3. 配置环境变量

```bash
cd ~/hssm/deploy
cp env.prod.example .env.prod
vim .env.prod    # 必填：SECRET_KEY（openssl rand -hex 32）、HSSM_DB_PASSWORD（openssl rand -hex 16）
                 #       DEEPSEEK_API_KEY、CORS_ORIGINS 的服务器公网 IP
chmod 600 .env.prod
```

- `DATABASE_URL` 指向 compose 的 `db` 服务（`hssm:<HSSM_DB_PASSWORD>@db:5432/hssm_dev`，两处密码一致）；表在 `hssm` schema（`DB_SCHEMA=hssm`，与 dev 库同构）。
- `.env.prod` 被 `.gitignore`（`.env.*`）忽略，不会提交；密钥不入日志（沿 G6 先例）。
- **所有 compose 命令带 `--env-file .env.prod`**（compose 变量替换读它，api/worker 容器环境也注入它）。

## 4. 构建、起库与数据搬运

```bash
cd ~/hssm/deploy
docker compose --env-file .env.prod build          # 首次较久：npm ci + uv sync + RapidTable 模型下载(~7.4MB) 烧入镜像
docker compose --env-file .env.prod up -d db        # 起数据库（pgvector 镜像自带扩展，但需显式启用）
docker compose --env-file .env.prod exec -T db psql -U hssm -d hssm_dev -c "CREATE EXTENSION IF NOT EXISTS vector"
```

**一次性搬数据（从 dev 库）**——在能连 RDS 的机器上：

```bash
# 导出 RDS 上 hssm schema（连接串即 backend/.env 的 DATABASE_URL，主机用内网 IP 172.16.3.179）
pg_dump "$(grep '^DATABASE_URL=' backend/.env | cut -d= -f2- | sed -E 's/@[^:]+:/@172.16.3.179:/; s/postgresql\+psycopg/postgresql/')" -n hssm -Fc -f hssm-dev.dump
rsync -av hssm-dev.dump <user>@<IP>:~/

# 服务器上导入（--no-owner/--no-privileges：属主角色不随库走）
cd ~/hssm/deploy && docker compose --env-file .env.prod exec -T db pg_restore -U hssm -d hssm_dev --no-owner --no-privileges < ~/hssm-dev.dump
```

**不搬数据的空库**：跳过上面两步，建登录用户后现场建档走全链路（顺带当部署验收）：
`docker compose --env-file .env.prod run --rm api .venv/bin/python -m app.cli create-user --username demo_doctor --display-name 演示医生 --password '<密码>'`

**迁移核验**（搬数据后为 no-op；空库则全量 0001→0010）：

```bash
docker compose --env-file .env.prod run --rm api .venv/bin/alembic upgrade head
```

## 5. 启动与验收（部署后逐项过一遍）

```bash
docker compose --env-file .env.prod up -d
docker compose --env-file .env.prod ps    # api/worker/redis/db 四容器 running，api healthy
```

| # | 验收项 | 命令/操作 | 预期 |
|---|---|---|---|
| 1 | 健康检查 | `curl http://127.0.0.1:8000/api/v1/health` | 200 JSON |
| 2 | SPA 首页/深链 | 浏览器开 `http://<IP>:8000/`；直接输入/刷新 `/risk`、`/report-preview` | 登录页/应用界面，不 404 |
| 3 | 登录与数据 | 登录既有账号（搬数据后如 alice/demo_doctor） | 工作台与案例数据可见 |
| 4 | OCR 链路 | 上传合成 xlsx/表格图 → 待校验 → 校验确认 | worker 日志见解析、行入库 |
| 5 | 分析链路 | 系统总览→风险→干预；AI 解读 | 门禁链 409 引导与本地一致；deepseek 徽标 |
| 6 | 报告链路 | 生成草稿→审核发布→公开 H5 链接→下载 PDF | H5 无登录态可开；PDF 中文正常（fonts-noto-cjk + libpango 实证） |
| 7 | 演示标注 | 检查页面 is_demo 标注 | 三重标注可见（上云不摘演示态） |
| 8 | 安全最低集 | 无 token `curl /api/v1/customers`；外部探测 `<IP>:6379`、`<IP>:5432`；`git status` | 401；不可达；`.env.prod` 不在待提交清单 |
| 9 | 报告勾选（2026-12 起） | `GET /api/v1/ocr/tasks`；带 `?caseId=` 打开 OCR 校验列表 | 列表项含 `selected_for_analysis`，calculable 行默认勾选；选中案例后才显示勾选列 |

排查：`docker compose --env-file .env.prod logs -f api` / `logs -f worker`。常见问题见第 8 节。

**第 8 项端口探测注意（2026-12-05）**：本机若开着 TUN 模式代理，`nc -z` 对任意端口都会「succeeded」（关闭端口亦然），不能作为依据。可靠做法：先在服务器侧核对 `docker port hssm-staging-redis-1` / `hssm-staging-db-1`（应为空），再用第三方拨测（如 check-host.net 的 check-tcp 接口）从外部节点探 `<IP>:6379` / `5432`（应连接超时）并与 `<IP>:8000`（应可达）对照。宿主机 `ss -ltn` 可能另有共存业务监听 6379——那不是 hssm 的 redis，以安全组外网拦截为准。

**验收形态取决于线上数据（2026-12-05 客户工作区版发版）**：内测库数据是三引擎之前搬入的，没有任何案例跑过完整三引擎分析，所有案例的「AI 分析已完成」门禁为未通过——「审核发布」Tab 在线上只显示「尚未计算八大系统状态」空态，第 6 项「报告链路」里门禁通过后的审核意见 / 发布 / H5 / PDF 形态无数据可验（后端零改动时以 dev 验证为准，登记「未重验」）。冒烟脚本两处易错：①客户工作区按落地规则缺省进 Tab（该AI分析有可分析报告 → AI 分析，否则上传报告），不要假设缺省 Tab，更不要点当前 Tab 后等 URL 变化（点当前 Tab 按设计不动作）；②一律显式 `?caseId=&tab=` 固定目标，按接口实际返回的门禁 / 结果形态断言。

## 6. 更新流程

```bash
cd ~/hssm && git pull        # 或重新 rsync 覆盖（方式二见下方注意）
cd deploy
docker compose --env-file .env.prod build
docker compose --env-file .env.prod run --rm --no-deps api .venv/bin/alembic upgrade head
docker compose --env-file .env.prod up -d
```

**方式二（tar 覆盖）注意——不要原地解包覆盖**：`tar xf` 只覆盖不删除，仓库里已删除的旧文件会在服务器残留；Dockerfile `COPY frontend/ ./` 会把残留一并拷进镜像，`vue-tsc` 对全目录做类型检查即失败（2026-12-04 发版实际踩坑：已删除的 `RiskAnalysisView.vue` 等旧视图报 TS 错误，构建 exit 2）。正确做法是**新目录解包后整体切换**，旧树留作回滚：

```bash
cd ~ && mkdir hssm.new && tar xf hssm.tar -C hssm.new
cp -p hssm/deploy/.env.prod hssm.new/deploy/.env.prod      # 密钥文件不在包内，手工带入
mv hssm hssm.old-<日期> && mv hssm.new hssm                   # compose 项目名固定为 hssm-staging（name:），目录名不影响容器归属
```

发版前先看磁盘：`df -h /` 与 `docker system df`——重建镜像需 3～3.5G 余量，构建缓存可 `docker builder prune -af` 回收；根分区写满会直接威胁运行中的数据库。redis 已开 AOF（`--appendonly yes` + `hssm_redis` 卷），队列消息随容器重建保留。

内测库独立于 dev 库——迁移在本环境执行即可（两端各自演化，注意双端都跑迁移保持链一致）。迁移前建议留一份库快照：`docker compose --env-file .env.prod exec -T db pg_dump -U hssm -d hssm_dev -n hssm -Fc > ~/hssm-pre-<目标版本>.dump`。

**定点发版（只发到某个提交，之后的提交不发）**：打包用提交号而不是 `HEAD`——本机 `git archive -o hssm.tar <提交号>`，与本地工作区当前所在提交无关（2026-12-05 发 `805ed61` 时工作区已在 e69a0ed）。切换前用 `diff -rq ~/hssm ~/hssm.new | grep -v docs/` 核对两棵树的非文档差异恰好等于预期文件集；服务器本地的非仓库文件（如 `.env.prod.bak-*`）会计入差异，需排除而非带入。**发版前给运行中的镜像打回滚 tag**：`docker tag hssm-backend:staging hssm-backend:rollback-<日期>`——同一镜像多一个名字，不占磁盘，回退免重建（见第 7 节）。

## 7. 回退

```bash
cd ~/hssm && git checkout <上一可用提交>
cd deploy && docker compose --env-file .env.prod build && docker compose --env-file .env.prod up -d
# 数据库不回滚（迁移向后兼容由 Alembic downgrade 手工处理，内测环境优先重建数据）
```

**免重建回退（发版前打过回滚 tag 时优先用）**：代码树 `mv` 回旧树后，把 tag 重指为 staging 再 `up -d` 即可，不必重新构建：

```bash
cd ~ && mv hssm hssm.failed-<日期> && mv hssm.old-<日期> hssm
cd ~/hssm/deploy && docker tag hssm-backend:rollback-<日期> hssm-backend:staging && docker compose --env-file .env.prod up -d
```

## 8. 常见问题

- **构建期 RapidTable 模型下载失败**：ModelScope 不可达——重试 build（层缓存续传）；或先 `docker pull` 基础镜像（python:3.12-slim/node:20-alpine 经加速器）再 build（BuildKit 直连 Docker Hub 不走加速器，本机已有镜像则复用）。
- **api 起不来、日志报 SECRET_KEY**：`ENV=prod` 触发防呆校验，`.env.prod` 需独立随机密钥。
- **PDF 中文空白**：镜像已装 `fonts-noto-cjk`；自行改 Dockerfile 勿删。
- **db 连接失败**：`docker compose ps db` 是否 healthy；`.env.prod` 的 `DATABASE_URL` 密码与 `HSSM_DB_PASSWORD` 是否一致；是否漏带 `--env-file .env.prod`。
- **worker 解析任务一直 pending**：`logs worker`；确认 REDIS_URL 用服务名 `redis` 而非 localhost。
- **pg_restore 报 vector 类型不存在**：先执行第 4 节的 `CREATE EXTENSION vector` 再导入。
- **上传报告 500、api 日志 `PermissionError: ... /app/var/storage/cases/<id>`**：存储卷 `hssm-staging_hssm_storage` 里旧目录属主与容器内 `hssm` 用户的数字 uid 不一致（历史上 Dockerfile 的 `useradd` 未固定 uid，不同构建得到 1000 / 1002，卷按数字属主挂载；2026-12-05 发版后实证）。**修复**：`docker run --rm -v hssm-staging_hssm_storage:/s redis:7-alpine chown -R 1000:1000 /s`（服务不停），api 容器内 `id` 核对 uid；**预防**：Dockerfile 自 2026-12-05 固定 `--uid 1000 --gid 1000`，新构建不再漂移；重建镜像后若再出现同类报错，先核对 `docker compose exec api id` 与卷属主。
- **远端 ssh 批量杀进程**：`ssh host 'pkill -f "docker compose.*build"'` 的模式会匹配到承载它的远端 shell 自身（命令行含同样文字），把会话一起杀掉（exit 255，后续命令不执行）；用不自匹配的写法（如 `buil[d]`）或先 `pgrep -af` 确认。
- **远端后台构建拖住 ssh 会话**：`ssh host 'nohup docker compose ... build > log 2>&1 < /dev/null &'` 的会话不会按预期立即返回（2026-12-05 实测挂到构建结束）；构建本身已在跑，**另开一个 ssh 会话 `tail` 日志轮询即可，切勿重复起构建**。
- **与其他业务共存的机器内存吃紧**：确保 swap 存在；OCR 解析大文件时 worker 内存峰值 ~1G（4G swap 兜底实测可跑）。

## 9. 已知边界与遗留（内测定性接受）

- **明文 HTTP**：登录密码与 JWT 明文过公网，内测可接受；正式环境必须 HTTPS + 域名 + Caddy（另卡）。
- **数据快照隔离**：内测库与 dev 库在搬运后各自演化，不再同步（演示数据漂移属预期）。
- **容器库与存储卷均无备份**：`hssm_pgdata`/`hssm_storage` 未纳入备份（演示数据可重建/重搬）；正式环境回归托管库 + 备份体系。
- **资源共存**：实测与其他业务（Langfuse 等）共存于 4C/3.6G 机器 + 4G swap，OCR 大文件解析会变慢（CPU/内存争抢），演示可用、性能不承诺。
- **is_demo 全链路演示态**：页面/字段/README 三重标注保持；不构成医学依据、不对客正式上线。
