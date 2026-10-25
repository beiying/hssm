# 能力任务卡：OCR 真实引擎接入（Provider 化 + RapidOCR/RapidTable + PDF·Excel 三通道）

- 任务卡 ID／名称：OCR-real-engine（G2/G3 引擎升级卡，**非能力关卡**——D01 后补验收后另行转正）
- 业务场景与目标：将 OCR 识别从 Mock 演示引擎升级为**真实识别**（RapidOCR 文字识别 + RapidTable 表格还原），打通"上传任意真实报告 → 识别 → 标准化 → 人工校验"的产品闭环；业务输入（D01 Golden Set/模板范围/验收口径）**后补**，本卡产出全链路 **is_demo 演示态**，不宣称任何准确率；D01 到位后由后续卡（定向版面规则+验收跑分）转正，引擎与管道结构不动。
- 对应 PRD V1.1 章节：8（Data Layer：报告解析、结构化指标映射）、15.1（单份报告解析 ≤60 秒目标）、16（客户健康数据按敏感个人信息处理、最小化传输）；blockers D01（报告模板范围/OCR Golden Set/验收口径——本卡不依赖，转正卡依赖）、D02（标准指标字典——不依赖，人工校验兜底）
- 对应 Master Prompt 章节：Phase 3（OCR 校验 + Indicator Dictionary + 指标标准化——本卡仅升级其引擎层）；「禁止：为 20~50 人系统设计微服务集群」（RapidOCR 进 worker 进程，不引入独立推理服务）
- 当前关卡与前置能力：G1~G10 全部关闭后追加；前置 G2（ocr_tasks 状态机/worker/存储）+ G3（indicator_dictionary 别名与换算、parse_value/parse_reference、needs_review 门禁、人工校验页）已关闭
- 已有代码（AI 盘点后填写）：
  - 可复用：`MockOcrEngine`（保留为测试/演示失败路径）、`ocr_task_service.run_task/dispatch`（状态机/重试/inline|queue 双模式）、`indicator_service`（别名匹配/单位换算/数据层比较/parse_value/parse_reference）、`ocr_indicators.ocr_original` 不可变快照、`ocr_tasks.engine` 字段（引擎标识落库）、G5/G6 的 Provider+工厂先例（`EMBEDDING_PROVIDER`/`AI_PROVIDER`）
  - 不存在：真实引擎、文件字节读取契约（现 Mock 只收 filename/mime）、PDF 处理、Excel 直读、表格还原、行聚类降级、字段级校验策略、去噪与 PHI 跳过
- **技术方案（2026-10-25 与用户逐项确认）**：
  1. **Provider 化**：`app/ocr/` 新包——`provider.py`（`OcrProvider` Protocol：`parse(file_bytes, mime, filename) -> OcrRawResult{items:[{raw_name,value,unit,reference_raw,confidence}], engine, engine_version, is_demo}` + 工厂 `OCR_PROVIDER=mock|rapidocr`）；"原始输出→统一 schema"适配**全部在 Provider 内部**（换引擎零改下游）；Mock 永久保留
  2. **依赖（pyproject 新增 4 个，全部纯 pip/无系统库/支持 ARM）**：`rapidocr-onnxruntime`（文字识别，模型优先 PP-OCRv5 ONNX、以 RapidOCR 实际版本支持为准实测选定，回退 v4）、`rapid-table`（SLANet(-plus) 表格还原）、`pypdfium2`（PDF 渲染+文本层提取；**刻意不用 PyMuPDF——AGPL 与商业闭源冲突**）、`openpyxl`（Excel 直读）
  3. **文件分流**：Excel(.xlsx) → openpyxl 直读（表头推断定位指标列，不走图像识别）；PDF → pypdfium2 检测文本层，**有文本层直接抽文本短路**（跳过整个图像识别），无文本层逐页渲染 300dpi 位图；JPG/PNG 直入
  4. **统一流水线 + 运行时降级（不做简单/复杂预分类）**：图像 → RapidOCR 识别（检测框+文本+行级置信度）→ 尝试 RapidTable 表格还原 → **结构校验**（行列数合理/单元格填充率/与 OCR 总文本一致性）通过→单元格矩阵→四字段切分；不通过或非表格版式→降级为检测框 y 聚类成行、行内 x 排序→模式匹配四字段；纯段落页天然走降级路径
  5. **字段校验（公共层，与引擎无关）**：数值可 `parse_value` 解析、单位在字典单位表、参考范围可 `parse_reference` 解析、指标名匹配字典（精确→别名→编辑距离 ≤1）——**任一不过 → needs_review=true**（不猜测不丢弃）
  6. **置信度策略**：行置信度=行内各文本框最小值；`OCR_REVIEW_CONF_THRESHOLD=0.85`（配置化）以下 → needs_review
  7. **去噪与 PHI**：页眉页脚（跨页重复文本）过滤；命中「姓名/性别/年龄/身份证/门诊号/条码」等关键字的行**不产出、不入库、不入日志**
  8. **多页合并**：同名指标跨页重复保留两行并标 needs_review（人工裁决，不自动取舍）
  9. **运行时**：worker 懒加载模型并常驻（约 500MB 内存）；单文件超时 `OCR_TIMEOUT_SECONDS=120` → failed → 既有重试链路；`OCR_MAX_PAGES=30` 超出 422 提示拆分；模型资产首次运行自动下载（离线环境可手动放置 var/models）
  10. **留痕**：`ocr_tasks.engine` 落 `rapidocr/<模型版本>`；`ocr_original` 快照语义不变
- 允许修改的范围：backend 新增 `app/ocr/`（provider/rapidocr 适配/解析管道纯函数：行聚类、四字段切分、结构校验、字段校验、去噪与 PHI、多页合并）+ `app/services/ocr_engine.py` 保留 Mock（实现新契约）+ `ocr_task_service` 小改（调用签名传 file_bytes、超时与页数校验）+ config 4 项 + pyproject 4 依赖 + 前端仅文案（P15 信息条与 P06 校验页演示标注改「OCR 引擎（演示态·验收待 D01）」）；README、current-status、authenticity-register；**零迁移零新表**（needs_review/engine 列均已存在）
- 明确不做／禁止改动：
  - **不做机构定向版面规则**（归转正卡，需 D01 模板范围）；**不做 Golden Set 验收与任何准确率数字**（页面/文档/汇报均不出现"准确率 XX%"，只说"演示环境已接真实引擎，验收待 D01"）
  - **不摘 is_demo**：结果行/页面/GET 字段全链路演示态标注，生产不可用口径不变；**人工校验门禁保留**（全部行仍进 waiting_review，不因识别质量跳过）
  - 不接云 OCR / 多模态 LLM（Provider 契约已预留，涉外的走 D11 评估）；不引入独立推理服务/Docker/GPU；不做 OCR 结果页 UI 大改
  - 不动任务状态机语义、G3 人工校验门禁与字典语义、G4~G10 任何引擎与 API 行为
- 输入与输出（示例数据必须脱敏或合成）：
  - 输入：任意真实报告文件（PDF 扫描件/电子件、JPG/PNG 拍照、结构化 Excel）——**测试全部用合成文件**（Pillow 程序化绘制表格图、手写最小文本层 PDF 夹具、openpyxl 生成 xlsx），不提交任何真实病历
  - 输出：ocr_indicators 行（raw 四字段+置信度+needs_review）+ ocr_original 引擎输出快照 + engine 版本；前端 P06/P15 状态流转与现有完全一致
- API／数据表／迁移影响：**零新 API 零迁移**（复用 G2/G3 全部端点与表）；仅错误提示新增"页数超限 422"
- 异步或外部系统依赖：无新增外部网络（模型自动下载仅首跑；RapidOCR 本地推理零外发）；queue 模式沿用 Redis+Dramatiq，inline 模式测试可用（真实引擎测试在进程内跑）
- 医学规则、引用和审核门禁：引擎只产结构化文本，不产生任何医学判断（沿用 G2/G3 边界）；PHI 区域跳过且不入日志（PRD 16 敏感信息最小化）；is_demo 全链路标注三重（结果行/页面 tag/README）；字段校验不通过与低置信一律 needs_review 交人工裁决；Mock 引擎回归保证既有 28 项 OCR 测试零改动

## 开工前置条件（已确认：2026-10-25 用户拍板）

| 事项 | 决定 |
|---|---|
| 功能先行、验收后补 | D01（模板范围/Golden Set/验收口径）后补：本卡 is_demo 不摘、不宣称准确率；转正卡（定向版面规则+跑分）另行起草 |
| 引擎路线 | **RapidOCR**（纯 pip/CPU/ARM，模型同源 PaddleOCR）+ RapidTable 表格还原；不上完整 PP-StructureV3（部署重、本场景收益小，作演进备选） |
| 管道形态 | **统一流水线 + 运行时降级**（RapidTable 尝试→结构校验→行聚类兜底），不做"简单/复杂"预分类路由 |
| PDF 库 | **pypdfium2**（Apache 许可）；PyMuPDF 为 AGPL 与商业闭源冲突，排除 |
| 默认参数 | 置信度阈值 0.85、单文件超时 120s、页数上限 30（均配置化，验收前可调） |

## 可复现验收用例
1. Excel 直读：openpyxl 合成 xlsx（含指标表）→ 上传解析 → 行入库四字段正确、engine=excel 直读标识、不经图像识别
2. 文本层 PDF 短路：手写最小文本层 PDF 夹具 → 解析走文本直抽（不触发 OCR 模型，engine 记录短路路径）；Pillow 图片转 PDF（无文本层）→ 渲染识别路径
3. 图片全链路：Pillow 程序化绘制四列指标表格图（确定性输入）→ RapidOCR+RapidTable → 四字段断言、行置信度入库、engine 版本落库、ocr_original 快照、is_demo=true
4. 降级路径：无表格线版式图（或单测 mock RapidTable 结构校验不过）→ 行聚类路径仍产出四字段
5. 字段校验与 PHI：数值不可解析/单位非法/字典未匹配 → needs_review；姓名/身份证行不产出不入库；跨页页眉重复过滤；多页同名指标保留两行并 needs_review；低置信（<0.85）→ needs_review
6. 门禁与回归：全部行进 waiting_review 人工校验门禁（不因引擎升级跳过）；页数 >30 → 422；超时 → failed → 重试链路通；`OCR_PROVIDER=mock` 时既有 G2/G3 测试**零改动全过**；G1~G10 全量回归通过
7. 诚实性：页面/文档无准确率字样（文案断言）；演示态标注三重；零外发（代码无外部 HTTP 调用路径，模型下载除外且仅首跑）

## 完成定义
[x] 读过现有源码且复用 G2 状态机/存储、G3 字典与解析、G5/G6 Provider 先例（不重复造轮子）
[x] OcrProvider 契约 + Mock 实现新契约 + RapidOCR Provider（内含适配与降级管道纯函数）
[x] TDD：纯函数单测（聚类/切分/结构校验/字段校验/置信度/去噪/PHI/多页合并）+ 合成文件集成测（xlsx/两层 PDF/表格图/无表格图）先 RED 后 GREEN——60 项新增
[x] dev 库真实文件端到端（curl 上传三类文件 → 解析 → 人工校验页可见）+ P06/P15 文案更新 + 截图核对（2026-10-25，像素+DOM 双通道；el-tag 入场动画首帧冻结为 headless 工具限制，真实浏览器待复核）
[x] `OCR_PROVIDER=mock` 回归全过 + 全量 pytest 回归（317/317）+ `npm run build`
[x] 医学边界复核（引擎零医学判断、PHI 不入库、is_demo 不摘、门禁保留、无准确率宣称——grep+API+DB 三重实测）
[x] `docs/workflow/current-status.md`、`authenticity-register.md`、README（依赖与模型下载说明）已更新
[x] 本轮停止；转正卡（D01 定向规则+Golden Set 验收）待业务方输入后另行起草
