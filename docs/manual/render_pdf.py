"""操作手册 PDF 导出：markdown 渲染为打印样式 HTML → headless Chrome 打印。

用法（仓库根目录）：
    uv run --with markdown python docs/manual/render_pdf.py

产物：docs/manual/doctor-workbench-guide.pdf（更新 .md 后重跑即可同步）。
依赖：uv（临时安装 markdown，不进项目依赖）+ 本机 Google Chrome（中文用系统字体）。
"""
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "doctor-workbench-guide.md"
HTML_OUT = HERE / ".guide-print.html"
PDF_OUT = HERE / "doctor-workbench-guide.pdf"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# 打印样式：A4、系统中文字体、青色主题（与工作台品牌色一致）、表格/代码块打印友好
CSS = """
@page { size: A4; margin: 17mm 15mm; }
* { box-sizing: border-box; }
body { font-family: -apple-system, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
       font-size: 10.5pt; line-height: 1.75; color: #1f2937; margin: 0; }
h1 { font-size: 19pt; color: #0f766e; border-bottom: 3px solid #0f766e; padding-bottom: 8px; margin: 0 0 14px; }
h2 { font-size: 14pt; color: #0f766e; margin: 22px 0 10px; padding-left: 9px; border-left: 4px solid #0f766e; break-after: avoid; }
h3 { font-size: 11.5pt; color: #134e4a; margin: 16px 0 6px; break-after: avoid; }
p { margin: 6px 0; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 9.5pt; }
th { background: #e6f4f2; color: #134e4a; font-weight: 600; }
th, td { border: 1px solid #cbd5d1; padding: 5px 8px; text-align: left; vertical-align: top; }
tr { break-inside: avoid; }
blockquote { margin: 8px 0; padding: 6px 12px; background: #f0fdfa; border-left: 3px solid #5eead4; color: #115e59; border-radius: 3px; }
blockquote p { margin: 2px 0; }
code { font-family: "SF Mono", Menlo, monospace; font-size: 9pt; background: #f3f4f6; padding: 1px 4px; border-radius: 3px; }
pre { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; }
pre code { background: none; padding: 0; font-size: 8.5pt; line-height: 1.45; white-space: pre-wrap; }
ol, ul { padding-left: 22px; margin: 6px 0; }
li { margin: 3px 0; }
hr { border: none; border-top: 1px solid #d1d5db; margin: 16px 0; }
strong { color: #111827; }
"""


def main() -> int:
    import markdown

    body = markdown.markdown(
        SRC.read_text(encoding="utf-8"),
        extensions=["tables", "fenced_code", "sane_lists"],
    )
    HTML_OUT.write_text(
        f'<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        f"<style>{CSS}</style>{body}",
        encoding="utf-8",
    )
    subprocess.run(
        [
            CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
            f"--print-to-pdf={PDF_OUT}", HTML_OUT.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    HTML_OUT.unlink()  # 中间产物即用即删
    size_kb = PDF_OUT.stat().st_size // 1024
    print(f"已导出 {PDF_OUT}（{size_kb} KB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
