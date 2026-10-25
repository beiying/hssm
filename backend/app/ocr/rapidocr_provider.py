"""RapidOCR Provider：本地真实识别（CPU/零外发，RapidOCR + RapidTable）。

统一流水线 + 运行时降级（不做简单/复杂预分类）：
  文件分流 →（Excel 直读 | PDF 文本层短路 | 图像识别）
  → 图像：RapidOCR 检测框 → 尝试 RapidTable 表格还原 → 结构校验通过走
    单元格矩阵；不通过或非表格版式降级为 y 聚类成行 + 模式匹配切分
  → 去噪（跨页页眉页脚）与 PHI 过滤（不产出/不入库/不入日志）
  → 同名跨页重复保留全部行（公共层标 needs_review 交人工裁决）。

模型懒加载并常驻（worker 进程复用）；单文件协作式超时（逐页检查）。
引擎只产结构化文本，不产生任何医学判断；is_demo 在 D01 验收前保持演示态。
"""
import time
from importlib.metadata import version as _pkg_version
from io import BytesIO
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.ocr import noise, pipeline, zoning
from app.ocr.excel_reader import read_xlsx_items
from app.ocr.pdf_reader import read_pdf_pages
from app.ocr.provider import OcrParseError

# 模型实测选定（任务卡前置拍板：优先 PP-OCRv5、以实际版本支持为准，回退 v4）：
# rapidocr-onnxruntime 1.4.4 内置 PP-OCRv4 det/rec（该发行线无 v5），RapidTable
# 默认 SLANet-plus（首跑自动下载，可离线预置，见 README）。
OCR_MODEL = "PP-OCRv4"
TABLE_MODEL = "slanet-plus"

_OCR_ENGINE: Any = None
_TABLE_ENGINE: Any = None


def _get_ocr_engine() -> Any:
    """懒加载 + 进程内常驻（避免每次任务重复加载模型）。"""
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _get_table_engine() -> Any:
    global _TABLE_ENGINE
    if _TABLE_ENGINE is None:
        from rapid_table import RapidTable

        _TABLE_ENGINE = RapidTable()
    return _TABLE_ENGINE


def _engine_version() -> str:
    try:
        rocr = _pkg_version("rapidocr-onnxruntime")
        rtable = _pkg_version("rapid-table")
    except Exception:  # pragma: no cover - 元数据缺失时降级为模型名
        rocr, rtable = "?", "?"
    return f"rapidocr-onnxruntime/{rocr}({OCR_MODEL})+rapid-table/{rtable}({TABLE_MODEL})"


def _check_deadline(deadline: float) -> None:
    """协作式超时：逐页检查；超时 → failed（走既有重试链路）。"""
    if time.monotonic() > deadline:
        raise OcrParseError(
            "解析超时：超过单文件时限（OCR_TIMEOUT_SECONDS），请重试或拆分文件"
        )


def _ocr_image(image) -> tuple[list, list[str], list[float]]:
    """单页图像 → 检测框/文本/置信度（RapidOCR 本地推理，零外发）。"""
    result, _elapse = _get_ocr_engine()(np.asarray(image))
    if not result:
        return [], [], []
    boxes = [r[0] for r in result]
    texts = [r[1] for r in result]
    scores = [float(r[2]) for r in result]
    return boxes, texts, scores


def _lines_from_boxes(boxes, texts, scores) -> list[dict]:
    return pipeline.cluster_lines(boxes, texts, scores)


def _try_table(image, boxes, texts, scores) -> tuple[list[dict], list] | None:
    """RapidTable 表格还原 + 结构校验；通过返回（矩阵条目, 单元格矩形），否则 None。"""
    try:
        table_out = _get_table_engine()(
            np.asarray(image),
            [(np.array(boxes, dtype=np.float32), tuple(texts), tuple(scores))],
        )
        matrix = pipeline.parse_table_html(table_out.pred_htmls[0])
        if not pipeline.validate_table_structure(matrix, texts):
            return None
        cell_rects = [
            # 8 点多边形 → 外接矩形
            (min(p[0::2]), min(p[1::2]), max(p[0::2]), max(p[1::2]))
            for p in table_out.cell_bboxes[0]
        ]
        logic_points = [list(lp) for lp in table_out.logic_points[0]]
        confs = pipeline.cell_row_confidences(
            cell_rects, logic_points, len(matrix), boxes, scores
        )
        return pipeline.table_matrix_to_items(matrix, confs), cell_rects
    except Exception:
        return None  # 表格还原失败/不可用 → 降级，不猜测


def _process_image_page(image) -> tuple[list[dict], str, list[str]]:
    """图像页 →（条目, 路径, 叙述留痕行）。

    - 表格还原成功：矩阵条目 + 表格外（检测框中心不落任何单元格）叙述行留痕；
    - 降级路径：列对齐分区——网格行/可切分单片段行产出条目，叙述行原文留痕
      （PHI 行不产出不入留痕）。
    """
    boxes, texts, scores = _ocr_image(image)
    if not texts:
        return [], "ocr-empty", []
    lines = [
        ln
        for ln in _lines_from_boxes(boxes, texts, scores)
        if not noise.is_phi_line(ln["text"])
    ]
    table_result = _try_table(image, boxes, texts, scores)
    if table_result is not None:
        items, cell_rects = table_result
        blocks = [
            ln["text"]
            for ln in lines
            if all(not zoning.in_any_rect(c, cell_rects) for c in ln["centers"])
        ]
        return items, "table", blocks
    items, blocks = zoning.partition_lines(lines)
    return items, "lines", blocks


class RapidOcrProvider:
    name = "rapidocr"

    def parse(self, file_bytes: bytes, mime: str, filename: str) -> dict[str, Any]:
        settings = get_settings()
        deadline = time.monotonic() + settings.ocr_timeout_seconds

        lowered = (filename or "").lower()
        is_excel = "spreadsheetml" in (mime or "") or lowered.endswith((".xlsx", ".xls"))
        is_pdf = (mime or "").lower() == "application/pdf" or lowered.endswith(".pdf")

        if is_excel:
            try:
                return self._result(read_xlsx_items(file_bytes), "rapidocr/excel-direct", ["excel"])
            except OcrParseError:
                raise
            except Exception as exc:
                raise OcrParseError(f"Excel 文件无法解析：{exc}") from exc
        if is_pdf:
            try:
                return self._parse_pdf(file_bytes, deadline)
            except OcrParseError:
                raise
            except Exception as exc:
                # 损坏/加密 PDF（pypdfium2 PdfiumError 等）→ 解析失败，走重试链路而非 500
                raise OcrParseError(f"PDF 文件无法解析：{exc}") from exc
        if (mime or "").startswith("image/") or lowered.endswith((".jpg", ".jpeg", ".png")):
            from PIL import Image

            image = Image.open(BytesIO(file_bytes))
            image.load()
            items, path, blocks = _process_image_page(image)
            return self._result(
                items,
                "rapidocr/onnx",
                [path],
                text_blocks=[{"page": 1, "text": "\n".join(blocks)}] if blocks else None,
            )
        raise OcrParseError(f"不支持的文件类型：{mime or '未知'}（PDF/JPG/PNG/XLSX）")

    def _parse_pdf(self, file_bytes: bytes, deadline: float) -> dict[str, Any]:
        """PDF：文本层页短路；图像页先聚类留行，统一跨页去噪后再分区定形。"""
        settings = get_settings()
        pages = read_pdf_pages(file_bytes, settings.ocr_max_pages)

        # 第一阶段：每页产出「行集合」；图像页缓存表格还原结果（条目+单元格矩形）
        page_lines: list[list[dict] | None] = []  # 文本页转伪行（text/confidence=1.0）
        page_tables: list[tuple[list[dict], list] | None] = []
        kinds: list[str] = []
        for page in pages:
            if page.kind == "text":
                page_lines.append(
                    [{"text": ln, "confidence": 1.0, "y": 0.0} for ln in page.lines]
                )
                page_tables.append(None)
                kinds.append("text")
            else:
                boxes, texts, scores = _ocr_image(page.image)
                lines = _lines_from_boxes(boxes, texts, scores)
                page_lines.append(lines)
                page_tables.append(
                    _try_table(page.image, boxes, texts, scores) if texts else None
                )
                kinds.append("image")
            _check_deadline(deadline)

        # 第二阶段：跨页页眉页脚去噪（页缘行归一化后在 ≥2 页重复 → 过滤）
        noise_pages = []
        for lines, page in zip(page_lines, pages, strict=True):
            if lines is None:
                noise_pages.append({"lines": [], "edge_lines": []})
                continue
            texts_of_lines = [ln["text"] for ln in lines]
            if page.kind == "text":
                # 文本层：首末行视作页缘候选
                edge = texts_of_lines[:1] + texts_of_lines[-1:]
            else:
                h = float(page.image.height)
                edge = [ln["text"] for ln in lines if ln["y"] <= h * 0.12 or ln["y"] >= h * 0.88]
            noise_pages.append({"lines": texts_of_lines, "edge_lines": edge})
        kept_pages = noise.filter_cross_page_repeats(noise_pages)

        # 第三阶段：条目定形与叙述留痕——图像页表格结果优先（表格外行留痕），
        # 降级路径列对齐分区；文本页切分失败行留痕
        items: list[dict] = []
        paths: list[str] = []
        page_blocks: list[list[str]] = []
        for lines, table_result, kept, kind in zip(
            page_lines, page_tables, kept_pages, kinds, strict=True
        ):
            kept_lines = [ln for ln in (lines or []) if ln["text"] in set(kept["lines"])]
            if kind == "image" and table_result is not None:
                table_items, cell_rects = table_result
                items.extend(table_items)
                paths.append("table")
                page_blocks.append(
                    [
                        ln["text"]
                        for ln in kept_lines
                        if not noise.is_phi_line(ln["text"])
                        and all(not zoning.in_any_rect(c, cell_rects) for c in ln["centers"])
                    ]
                )
                continue
            if kind == "text":
                paths.append("pdf-text")
                blocks: list[str] = []
                for ln in kept_lines:
                    if noise.is_phi_line(ln["text"]):
                        continue  # PHI 不产出、不入留痕
                    item = pipeline.split_four_fields(ln["text"])
                    if item is not None:
                        item["confidence"] = 1.0  # 文本层直抽：无识别不确定性
                        items.append(item)
                    else:
                        blocks.append(ln["text"])  # 切分失败 → 叙述原文留痕
                page_blocks.append(blocks)
            else:
                paths.append("lines")
                clean = [ln for ln in kept_lines if not noise.is_phi_line(ln["text"])]
                page_items, blocks = zoning.partition_lines(clean)
                items.extend(page_items)
                page_blocks.append(blocks)

        text_blocks = [
            {"page": i + 1, "text": "\n".join(blocks)}
            for i, blocks in enumerate(page_blocks)
            if blocks
        ]
        if paths and all(p == "pdf-text" for p in paths):
            engine = "rapidocr/pdf-text-layer"  # 全部页短路：未触发 OCR 模型
        else:
            engine = "rapidocr/onnx"
        return self._result(items, engine, paths, text_blocks=text_blocks or None)

    def _result(
        self,
        items: list[dict],
        engine: str,
        paths: list[str],
        text_blocks: list[dict] | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "engine": engine,
            "engine_version": _engine_version(),
            "is_demo": True,  # D01 验收口径未交付：全链路演示态，不宣称准确率
            "disclaimer": (
                "真实引擎识别（演示态）：RapidOCR 本地识别，验收口径（D01）未交付，"
                "结果仅供演示与人工校验，不构成医学依据"
            ),
            "paths": paths,  # 每页处理路径留痕（excel/pdf-text/table/lines）
            "items": items,
        }
        if text_blocks:
            # 非结构化叙述原文留痕（页级）：仅展示对照用，不参与指标计算与任何判断
            result["text_blocks"] = text_blocks
        return result
