"""PDF 渲染（WeasyPrint，HTML→PDF）。

延迟导入：仅发布链路触发；依赖系统库 pango/cairo（macOS 需
DYLD_FALLBACK_LIBRARY_PATH 指向 Homebrew lib，部署镜像见 README 已知问题）。
"""
from app.reporting.templates import build_report_html  # noqa: F401  （发布链路复用）


def render_pdf(html: str) -> bytes:
    """渲染 HTML 为 PDF 字节（本地渲染，零外部网络调用）。"""
    from weasyprint import HTML  # 延迟导入：避免应用启动即要求系统库

    return HTML(string=html).write_pdf()
