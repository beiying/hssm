"""PDF 通道（pypdfium2，Apache 许可——刻意不用 PyMuPDF/AGPL）。

- 有文本层页：直接抽取文本行短路（跳过图像识别，engine 记录短路路径）；
- 无文本层页：逐页渲染 300dpi 位图交 RapidOCR 识别；
- 页数超限：OcrParseError（上传侧另有 422 前置校验，此处防御重试链路）。
"""
from dataclasses import dataclass, field

from app.ocr.provider import OcrParseError

# 文本层判定：单页可提取字符数低于该值视为扫描页（渲染识别）。
# 取 10：扫描件文本层为 0，电子 PDF 短页（几行指标）也不低于此。
TEXT_LAYER_MIN_CHARS = 10
RENDER_DPI = 300


@dataclass
class PdfPage:
    kind: str  # "text" | "image"
    lines: list[str] = field(default_factory=list)
    image: object | None = None  # PIL.Image（仅 image 页）


def count_pdf_pages(file_bytes: bytes) -> int:
    """PDF 页数（上传侧 422 页数校验复用；非 PDF 由调用方分流）。"""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(file_bytes)
    try:
        return len(pdf)
    finally:
        pdf.close()


def read_pdf_pages(file_bytes: bytes, max_pages: int) -> list[PdfPage]:
    """逐页分流：有文本层直接抽文本；无文本层渲染位图。"""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(file_bytes)
    try:
        n_pages = len(pdf)
        if n_pages > max_pages:
            raise OcrParseError(
                f"页数超限：{n_pages} 页 > 上限 {max_pages} 页，请拆分后分次上传"
            )
        pages: list[PdfPage] = []
        for i in range(n_pages):
            page = pdf[i]
            textpage = page.get_textpage()
            try:
                text = textpage.get_text_range()
            finally:
                textpage.close()
            if text and len(text.strip()) >= TEXT_LAYER_MIN_CHARS:
                lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                pages.append(PdfPage(kind="text", lines=lines))
                page.close()
                continue
            bitmap = page.render(scale=RENDER_DPI / 72)
            try:
                pil_image = bitmap.to_pil()
            finally:
                bitmap.close()
            pages.append(PdfPage(kind="image", image=pil_image))
            page.close()
        return pages
    finally:
        pdf.close()
