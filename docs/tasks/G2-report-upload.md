# 能力任务卡：G2 报告上传 + 对象存储 + OCR Task

- 任务卡 ID／名称：G2-report-upload（报告上传 / Object Storage / OCR 异步任务）
- 业务场景与目标：医生在客户案例下上传检测报告文件（PDF/JPG/PNG/Excel），文件存入 S3 兼容对象存储（不入库 Base64）；系统创建 OCR 异步任务，任务状态（解析中/完成/失败）可查询、可追溯；前端提供上传入口与文件/任务状态展示。
- 对应 PRD V1.1 章节：7.1 支持输入、7.2 OCR 与人工校验（G2 仅覆盖至"解析完成"，人工校验与可计算门禁属 G3）、7.4 待交付依赖（D01）
- 对应 Master Prompt 章节：三（技术栈：S3 兼容对象存储、Redis + Dramatiq）、十六（API：POST /api/v1/reports/upload、GET /api/v1/ocr/tasks/{id}）、十九（测试）、十五（审计）
- 当前关卡与前置能力：G2；前置 G1（已关闭，提交 a6a5c18）
- 已有代码（AI 盘点后填写）：backend FastAPI + SQLAlchemy + Alembic（hssm schema）；JWT 鉴权与 owner 隔离；audit_logs；前端 P04 客户详情已有"上传报告"按钮（当前提示待实现）与"上传报告记录"卡片（诚实空态）
- 允许修改的范围：backend（新增 models/schemas/services/api/workers + 迁移 0002）、frontend（P05 页面/组件、P04 接入真实上传）、docker-compose.yml、.env.example、README、current-status.md
- 明确不做／禁止改动：指标标准化与标准指标字典映射（G3/D02）、OCR 人工校验流程（G3）、八大系统/AI/风险/干预（G4+）、既有 G1 API 行为与鉴权语义、数据库既有表结构（只增不改）、医学规则
- 输入与输出（示例数据必须脱敏或合成）：输入=挂接本人案例的 multipart 文件（pdf/jpg/png/xlsx，大小上限待定，默认 ≤20MB）+ 可选备注；输出=文件元数据记录、OCR 任务记录与状态、解析产出（Mock 或引擎原始输出，存任务结果字段）。演示用文件必须为合成/脱敏样本
- API／数据表／迁移影响：
  - 迁移 0002 新增 `report_files`（case_id、original_filename、storage_key、mime、size、checksum、uploaded_by、created_at）与 `ocr_tasks`（file_id、status: pending/parsing/parsed/failed、engine、is_demo、result JSONB、error、trace 标识、started_at/finished_at）
  - API：POST /api/v1/reports/upload（multipart，customer/case 归属校验）、GET /api/v1/cases/{id}/files、GET /api/v1/files/{id}、GET /api/v1/ocr/tasks/{id}（owner 校验）
  - POST /api/v1/ocr/tasks/{id}/confirm 属 G3，本卡不实现
- UI 操作路径：客户详情 →「上传报告」（原待实现按钮转正）→ 上传对话框（P05：拖拽/选择文件、列表、进度、状态徽标）→ 文件列表展示 OCR 任务状态（解析中/完成/失败轮询刷新）→ P04 右栏"上传报告记录"接入真实数据
- 异步或外部系统依赖：Redis + Dramatiq worker（独立进程）；S3 兼容对象存储（见选型）
- 医学规则、引用和审核门禁：OCR 输出仅为原始报告数据结构化，不产生任何医学结论/阈值/诊断；Mock 解析结果必须 `is_demo=true` 显式标记且 UI 标注"演示数据"，禁止进入正式报告链路；正式 OCR 准确率验收依赖 D01，未交付前不宣称达标；上传/查看文件写审计日志

## 开工前置条件（三选型，待用户确认）

| 事项 | 待选项 | 推荐 |
|---|---|---|
| 对象存储 | ① 云 OSS/S3/COS 现有凭据 ② 本地目录模拟（storage backend 抽象，本地路径实现，后续切云） ③ MinIO（需 Docker，本机无） | ② 或 ① |
| Redis | ① 现有远程 Redis ② 本机 brew 安装 ③ 暂不用队列（同步+状态机，不推荐，后续要改架构） | ② |
| OCR 引擎 | ① 云 OCR API（需凭据）② 本地 PaddleOCR（重依赖）③ Mock 引擎（固定合成解析结果，is_demo 标记） | ③（D01 未交付，先立框架） |

## 可复现验收用例
1. 正常路径：登录 → 客户详情 → 上传合法 PDF/JPG → 文件落对象存储（storage_key 可查）→ `report_files`/`ocr_tasks` 落库 → 任务经 pending→parsing→parsed（Mock）→ 前端轮询显示最终状态 → 刷新后文件与任务记录仍在（可追溯）
2. 错误输入／权限异常：未登录 401；向他 人案例上传 404；非法扩展名/超限文件 422 统一错误体；损坏文件任务转 failed 且 error 可查
3. 数据追溯与版本：文件 checksum、uploaded_by、时间戳完整；任务 status 流转时间（started/finished）可查；审计含文件上传/查看事件
4. 医学/证据不足：Mock 结果在 API 与 UI 均带 is_demo/演示标注；无任何阈值判断、诊断、建议输出；confirm 接口不存在（404/405）

## 完成定义
[ ] 读过现有源码且避免重复代码
[ ] API/数据模型/前端实际可用
[ ] 必要迁移可在测试库运行（干净库 alembic upgrade 成功）
[ ] 相关 pytest 等检查实际运行并有结果（新增：上传/归属校验/状态机/失败路径/审计）
[ ] 安全和医学边界复核（文件类型与大小校验、路径安全、演示标记）
[ ] `docs/workflow/current-status.md` 已更新
[ ] 本轮停止，不自动开始下个关卡（G3）

## 验证结果（2026-10-18 实际执行）

- 实际命令与结果：
  - `cd backend && uv run pytest -q`：**28 通过 / 0 失败**（21 旧回归 + 7 新增：上传全链路含落盘/落库/状态机/审计、401、越权 404、非法类型 422、超大小 422、失败路径、跨用户文件与任务 404；hssm_test schema 每次重建并真实执行迁移 0001+0002）
  - `cd backend && uv run alembic upgrade head`：成功（0001→0002，dev schema 新增 report_files / ocr_tasks）
  - `cd frontend && npm run build`：通过（vue-tsc 0 错误）
  - queue 模式实测（redis-server 6379 + uvicorn + dramatiq worker）：上传返回 pending（异步）→ worker 消费 → `parsed`（is_demo=true + 演示 disclaimer）；文件名含 fail → `failed` 且 error 落库；无 token 401、非法类型 422、文件真实落盘 `backend/var/storage/cases/1/`
  - Chrome headless 截图客户详情页：右栏 4 文件（1 失败红底行 + 3 解析完成带"演示"标记）、「管理文件」链接、无溢出错位
- 未运行项与原因：无（四类验收用例全部实际运行）
- 修改文件／API／数据表：
  - 后端新增：`app/storage/`（backend 抽象+local 实现）、`app/workers/`（dramatiq broker+actor）、`app/services/{ocr_engine,ocr_task_service,report_file_service}.py`、`app/models/{report_file,ocr_task}.py`、`app/schemas/{report_file,ocr_task}.py`、`app/api/v1/{reports,ocr}.py`、迁移 0002、`tests/test_report_files.py`；修改：config、pyproject（+python-multipart/redis/dramatiq）、audit（+file_uploaded/file_viewed）、router、migrations/env.py、conftest（inline 模式+tmp 存储）
  - 前端新增：`api/files.ts`、`components/ReportFilesDialog.vue`；修改：`types/api.ts`、`CustomerDetailView.vue`（上传按钮转正、右栏真实文件列表、3s 轮询）
  - 基建：`.gitignore`（+backend/var/）；本机 `brew install redis` 已安装并运行
- 已知差异与遗留：
  - OCR 重试接口未实现（任务卡 API 清单未列；失败行 UI 提示"重试待实现"，建议并入 G3 校验流程）
  - 文件内容下载/预览端点未实现（G3 校验界面需要时再做）
  - Mock 引擎结果为固定合成数据（低置信+disclaimer），正式引擎待 D01
  - 排查记录：dramatiq worker 首启不消费，根因是 `app/workers/__init__.py` 未导入 actor 模块（worker 无消费者），已修复并经积压消息消费验证
- 新阻塞、下一建议：无新阻塞；建议用户浏览器复核后关闭 G2，随后创建 G3 任务卡（OCR 人工校验/指标标准化，依赖 D01/D02 业务交付的口径先以夹具实现）
