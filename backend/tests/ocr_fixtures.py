"""OCR 真实引擎测试夹具工厂：全部合成数据（不提交任何真实病历）。

- 表格图/段落图：Pillow + 系统 CJK 字体程序化绘制（确定性输入）；
- 文本层 PDF：纯字节手写最小 PDF（Helvetica 标准字体 + ASCII 别名行，零外部依赖）；
- 无文本层 PDF：Pillow 图像直接转 PDF；
- xlsx：openpyxl 程序化生成。
"""
from io import BytesIO

_FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
]


def find_cjk_font() -> str:
    """返回可用的系统 CJK 字体路径（测试绘制确定性中文图像用）。"""
    import os

    for path in _FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    raise RuntimeError(
        "未找到系统 CJK 字体（测试需要绘制中文图像）：" + ", ".join(_FONT_CANDIDATES)
    )


def draw_table_image() -> bytes:
    """四列指标表格 PNG（含表头/数据行/PHI 行），Pillow 程序化绘制。"""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(find_cjk_font(), 30)
    width, height = 1000, 430
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    cols = [20, 320, 520, 700, 980]
    rows = [20, 80, 140, 200, 260, 320, 400]
    for y in rows:
        d.line([(20, y), (980, y)], fill="black", width=2)
    for x in cols:
        d.line([(x, 20), (x, 400)], fill="black", width=2)
    data = [
        ["项目", "结果", "单位", "参考范围"],
        ["姓名", "张三", "", ""],  # PHI 行：必须被过滤，不产出不入库
        ["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"],
        ["血红蛋白", "135", "g/L", "115 - 150"],
        ["尿酸", "480", "μmol/L", "208 - 428"],
        ["空腹血糖", "5.4", "mmol/L", "3.90 - 6.10"],
    ]
    for ri, row in enumerate(data):
        for ci, cell in enumerate(row):
            if cell:
                d.text((cols[ci] + 10, rows[ri] + 14), cell, fill="black", font=font)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def draw_plain_lines_image() -> bytes:
    """无表格线的段落式版式 PNG（触发降级路径：行聚类 + 模式匹配）。"""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(find_cjk_font(), 32)
    img = Image.new("RGB", (1000, 280), "white")
    d = ImageDraw.Draw(img)
    lines = [
        "白细胞计数 6.2 10^9/L 3.5 - 9.5",
        "血红蛋白 135 g/L 115 - 150",
        "尿酸 480 μmol/L 208 - 428",
    ]
    y = 40
    for line in lines:
        d.text((40, y), line, fill="black", font=font)
        y += 80
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def draw_mixed_image() -> bytes:
    """混合版式 PNG：上半区四列表格（含 PHI 行），下半区叙述性文字段落。

    表格区无外框线 → RapidTable 结构校验不过 → 走降级分区路径：
    指标行（多片段列对齐/单片段可切分）产出条目，叙述段原文留痕。
    """
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(find_cjk_font(), 30)
    small = ImageFont.truetype(find_cjk_font(), 26)
    width, height = 1000, 640
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    # 表格区（列对齐：x = 30/330/530/710）
    rows = [
        (30, ["项目", "结果", "单位", "参考范围"]),
        (30, ["姓名", "张三", "", ""]),  # PHI 行：须被过滤
        (30, ["白细胞计数", "6.2", "10^9/L", "3.5 - 9.5"]),
        (30, ["尿酸", "480", "μmol/L", "208 - 428"]),
    ]
    y = 30
    for _, cells in rows:
        for cell, x in zip(cells, (30, 330, 530, 710)):
            if cell:
                d.text((x, y), cell, fill="black", font=font)
        y += 56
    # 叙述区（自由文本，不对齐）
    d.text((40, 300), "双肾形态大小正常，皮髓质分界清晰，", fill="black", font=small)
    d.text((40, 350), "集合系统未见分离，未见结石及积水征象。", fill="black", font=small)
    d.text((40, 410), "检验结论：上述各项未见明显异常。", fill="black", font=small)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_text_pdf(page_lines: list[list[str]]) -> bytes:
    """手写最小文本层 PDF（多页）：每页 Helvetica + Tj 文本行。

    行内容用 ASCII（字典字母别名如 WBC/HGB/UA），无需嵌入字体，
    pypdfium2 可直接提取文本层。
    """
    n_pages = len(page_lines)
    objects: list[bytes] = []
    page_ids = [3 + 2 * i for i in range(n_pages)]  # 页对象号：3,5,7...
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Catalog /Pages 2 0 R >>".encode())
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    for i, lines in enumerate(page_lines):
        parts = ["BT /F1 12 Tf 72 720 Td 16 TL"]
        parts.extend(f"({line}) Tj T*" for line in lines)
        parts.append("ET")
        content = " ".join(parts).encode("latin-1", "replace")
        content_id = page_ids[i] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {2 + 2 * n_pages + 1} 0 R >> >> /Contents {content_id} 0 R >>".encode()
        )
        objects.append(
            b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    return _assemble_pdf(objects)


def make_image_pdf() -> bytes:
    """无文本层 PDF：Pillow 图像直接转 PDF（识别走渲染位图路径）。"""
    from PIL import Image

    img = Image.open(BytesIO(draw_table_image()))
    buf = BytesIO()
    img.save(buf, format="PDF")
    return buf.getvalue()


def make_xlsx() -> bytes:
    """指标表 xlsx：表头 + PHI 行 + 分组行 + 数据行。"""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "检验报告"
    rows = [
        ["某某医院体检报告", None, None, None],
        ["姓名", "张三", None, None],  # PHI 行（表外信息，直读须跳过）
        ["项目", "结果", "单位", "参考范围"],
        ["血常规", None, None, None],  # 分组行
        ["白细胞计数", 6.2, "10^9/L", "3.5 - 9.5"],
        ["血红蛋白", 135, "g/L", "115 - 150"],
        ["尿酸", 480, "μmol/L", "208 - 428"],
    ]
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _assemble_pdf(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
    ).encode()
    return bytes(out)
