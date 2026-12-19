"""解析管道纯函数：行聚类、四字段切分、表格矩阵、结构校验、单元格置信度。

全部为无状态纯函数（零 DB / 零模型 / 零网络），供 RapidOCR Provider 编排调用；
统一流水线 + 运行时降级——RapidTable 表格还原经结构校验后走矩阵路径，
不通过则降级为检测框 y 聚类成行 + 模式匹配切分。
"""
import re
from html.parser import HTMLParser
from statistics import median

# 结果列常见标记（箭头/星号/高低标），切分数值前剥离
_MARKERS_RE = re.compile(r"^[↑↓↗↘\*]+|[↑↓↗↘\*]+$")
# 纯数值 token：可选负号 + 数字（小数点/逗号）
_NUMBER_TOKEN_RE = re.compile(r"^[-−]?\d+(?:[.,]\d+)?$")
# 参考范围：与 indicator_service 同语义（低-高 / 低–高 / 低~高 / 全角－）
_REFERENCE_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*[-–~－]\s*(-?\d+(?:\.\d+)?)")
# 紧凑行（CJK 场景 OCR 常无空格）尾段：字母/数字/^~%μ// 组成的单位或数值尾巴
_TAIL_SEG_RE = re.compile(r"[A-Za-z0-9μu%^~/·]+$")

# 表头关键词 → 四字段列（体检报告常见表头别名）
HEADER_KEYS: dict[str, tuple[str, ...]] = {
    "name": ("项目", "指标", "名称", "检验项目", "项目名称"),
    "value": ("结果", "数值", "测定值", "检测结果", "结果值", "浓度"),
    "unit": ("单位", "计量单位"),
    "reference": ("参考范围", "参考值", "正常范围", "正常参考值", "生物参考区间", "参考区间"),
}

_FIELD_KEYS = ("raw_name", "value", "unit", "reference_raw")


def strip_markers(token: str) -> str:
    """剥离结果值首尾的箭头/星号标记（如 480↑ → 480）。"""
    stripped = token.strip()
    stripped = _MARKERS_RE.sub("", stripped)
    # 末尾单字母高低标（H/L）
    if len(stripped) > 1 and stripped[-1] in "HL" and stripped[:-1].rstrip("."):
        if _NUMBER_TOKEN_RE.match(stripped[:-1]):
            stripped = stripped[:-1]
    return stripped


def _is_number_token(token: str) -> bool:
    return _NUMBER_TOKEN_RE.match(strip_markers(token)) is not None


def _clean_unit(tokens: list[str]) -> str | None:
    """单位 token 序列清洗：拼接去空格（OCR/表格还原常混入空格，如 μmol/ L）；
    `~` 归一为 `^`（10^9/L 的幂符号常被 OCR 误读为 ~，属字符级归一非猜测）。"""
    joined = "".join(t for t in tokens if t).replace(" ", "").replace("~", "^")
    return joined or None


def cluster_lines(
    boxes: list[list], texts: list[str], scores: list[float]
) -> list[dict]:
    """检测框 y 聚类成行、行内 x 排序；行置信度 = 行内各文本框最小值。

    降级路径的核心：把 RapidOCR 的散落检测框还原为视觉行。
    """
    if not boxes:
        return []
    frags = []
    for box, text, score in zip(boxes, texts, scores, strict=True):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        frags.append(
            {
                "text": text,
                "score": float(score),
                "xc": sum(xs) / len(xs),
                "yc": sum(ys) / len(ys),
                "h": max(ys) - min(ys),
            }
        )
    heights = [f["h"] for f in frags if f["h"] > 0]
    tolerance = (median(heights) if heights else 10.0) * 0.6
    frags.sort(key=lambda f: f["yc"])
    rows: list[list[dict]] = []
    for frag in frags:
        if rows:
            row_mean = sum(f["yc"] for f in rows[-1]) / len(rows[-1])
            if abs(frag["yc"] - row_mean) <= max(tolerance, 2.0):
                rows[-1].append(frag)
                continue
        rows.append([frag])
    lines = []
    for row in rows:
        row.sort(key=lambda f: f["xc"])
        lines.append(
            {
                "texts": [f["text"] for f in row],
                "text": " ".join(f["text"] for f in row),
                "confidence": min(f["score"] for f in row),
                "y": sum(f["yc"] for f in row) / len(row),
                # 分区用的几何信息：片段 x 中心与框中心（app/ocr/zoning）
                "xs": [f["xc"] for f in row],
                "centers": [(f["xc"], f["yc"]) for f in row],
            }
        )
    return lines


def _split_compact(text: str) -> dict | None:
    """紧凑行切分（CJK 场景 OCR 常无空格，如 白细胞计数6.210~9/L3.5-9.5）。

    从右向左剥壳：参考范围（最后一个 匹配且到行尾）→ 尾段（幂单位 10^9/L
    整段保留，否则首字母起为单位）→ 数值 → 剩余为指标名。
    """
    s = re.sub(r"\s+", "", text)
    if not s:
        return None
    reference_raw = None
    rest = s
    last_ref = None
    for m in _REFERENCE_RE.finditer(s):
        last_ref = m
    if last_ref is not None:
        reference_raw = s[last_ref.start(1):]
        rest = s[: last_ref.start(1)]
    # 剥单位尾段
    unit = None
    seg_m = _TAIL_SEG_RE.search(rest)
    if seg_m is not None:
        seg = seg_m.group(0)
        # 幂单位边界：10^9/L、10^12/L（^ 常被 OCR 误读为 ~）——"10^"/"10~" 起为单位
        power_hits = [i for i in (seg.find("10^"), seg.find("10~")) if i >= 0]
        if power_hits:
            cut = min(power_hits)
            unit = seg[cut:]
            rest = rest[: seg_m.start() + cut]
        else:
            first_non_digit = next((i for i, ch in enumerate(seg) if not ch.isdigit()), None)
            if first_non_digit is not None:
                unit = seg[first_non_digit:]
                rest = rest[: seg_m.start() + first_non_digit]
        # 全数字尾段：留给 value，不剥
    # 剥结果值
    value_m = re.search(r"[-−]?\d+(?:\.\d+)?$", rest)
    if value_m is None:
        return None
    value = strip_markers(value_m.group(0))
    name = rest[: value_m.start()].rstrip("：:；;,，")
    if not name:
        return None
    return {
        "raw_name": name,
        "value": value,
        "unit": _clean_unit([unit]) if unit else None,
        "reference_raw": reference_raw,
    }


def split_four_fields(text: str) -> dict | None:
    """单行文本 → {raw_name, value, unit, reference_raw}；无值/无名行返回 None。

    策略一（空格 token）：从行尾定位参考范围（低-高），其前最后一个数值 token
    为结果值，值与范围之间为单位；无参考范围时第一个数值 token 为结果值，
    其后到行尾（剥离箭头与纯中文备注）为单位。
    策略二（紧凑剥壳）：CJK 无空格行从右向左剥（见 _split_compact）。
    不猜测：解析不出即返回 None。
    """
    tokens = text.split()
    item = _split_by_tokens(text, tokens)
    if item is not None:
        return item
    return _split_compact(text)


def _split_by_tokens(text: str, tokens: list[str]) -> dict | None:
    if not tokens:
        return None
    if not any(_is_number_token(t) for t in tokens):
        return None  # 纯标题/机构名等无数值行

    m = _REFERENCE_RE.search(text)
    if m is not None:
        reference_raw = text[m.start(1):].strip()
        prefix = text[: m.start(1)].split()
    else:
        reference_raw = None
        prefix = tokens

    value_idx = None
    for i in range(len(prefix) - 1, -1, -1):
        if _is_number_token(prefix[i]):
            value_idx = i
            break
    if value_idx is None:
        return None  # 数值都落在参考范围里（如日期行），无结果值
    value = strip_markers(prefix[value_idx])
    name = " ".join(prefix[:value_idx]).strip().rstrip("：:").strip()
    if not name:
        return None
    unit = _clean_unit(prefix[value_idx + 1:])
    return _place_unit_and_reference(name, value, unit, reference_raw)


def _place_unit_and_reference(
    name: str, value: str, unit: str | None, reference_raw: str | None
) -> dict:
    """单位写在参考范围之后、或参考范围被放进单位列时，把两者归位。"""
    from app.ocr.field_check import canonical_unit, split_reference_unit

    if reference_raw and not unit:
        reference_raw, unit = split_reference_unit(reference_raw)
    elif unit and not reference_raw:
        body, recovered = split_reference_unit(unit)
        if recovered and body and body[:1] in "≤≥＜＞<>":
            reference_raw, unit = body, recovered
        elif recovered and body and field_check_pair(body):
            reference_raw, unit = body, recovered
    return {
        "raw_name": name,
        "value": value,
        "unit": canonical_unit(unit) if unit else None,
        "reference_raw": reference_raw,
    }


def field_check_pair(text: str) -> bool:
    from app.ocr.field_check import parse_reference

    bounds = parse_reference(text)
    return bounds is not None and bounds[0] is not None and bounds[1] is not None


class _TableHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.matrix: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.matrix.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def parse_table_html(pred_html: str) -> list[list[str]]:
    """RapidTable 输出的 HTML 表格 → 单元格矩阵（行 → 列文本）。"""
    parser = _TableHTMLParser()
    parser.feed(pred_html)
    return parser.matrix


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", "", s)


def validate_table_structure(matrix: list[list[str]], ocr_texts: list[str]) -> bool:
    """结构校验：表格还原结果可信才采用，否则降级。

    判据：列数 2~12、行数 ≤200、非空单元格填充率 ≥0.3、
    单元格内容与 OCR 实际识别文本一致性 ≥0.8（防表格模型幻觉编造）。
    """
    if not matrix:
        return False
    cols = max(len(r) for r in matrix)
    rows = len(matrix)
    if not 2 <= cols <= 12 or rows > 200:
        return False
    total = sum(len(r) for r in matrix)
    non_empty = sum(1 for r in matrix for c in r if c and c.strip())
    if total == 0 or non_empty / total < 0.3:
        return False
    ocr_normed = [_norm_text(t) for t in ocr_texts if t and t.strip()]
    if not ocr_normed:
        return False
    matched = 0
    checked = 0
    for row in matrix:
        for cell in row:
            cell_norm = _norm_text(cell)
            if not cell_norm:
                continue
            checked += 1
            if any(cell_norm in ot or ot in cell_norm for ot in ocr_normed):
                matched += 1
    return checked > 0 and matched / checked >= 0.8


def _header_column_map(row: list[str]) -> dict[str, int] | None:
    """行内命中 ≥2 类表头关键词 → 列映射；否则 None。"""
    col_of: dict[str, int] = {}
    for idx, cell in enumerate(row):
        norm = _norm_text(cell)
        for field, keys in HEADER_KEYS.items():
            if field in col_of:
                continue
            if any(key in norm for key in keys):
                col_of[field] = idx
    return col_of if len(col_of) >= 2 else None


def table_matrix_to_items(
    matrix: list[list[str]], row_confidences: list[float | None] | None = None
) -> list[dict]:
    """单元格矩阵 → 四字段条目：表头关键词映射优先，无表头按列位置回退。

    分组标题行（无结果值）跳过；置信度取该行单元格覆盖的 OCR 框最小分。
    """
    from app.ocr.noise import is_phi_line

    col_of: dict[str, int] | None = None
    data_start = 0
    for i, row in enumerate(matrix[:3]):
        col_of = _header_column_map(row)
        if col_of is not None and "name" in col_of and "value" in col_of:
            data_start = i + 1
            break
    if col_of is None:
        # 位置回退：0名称 / 1结果 / 2单位 / 3参考范围（列数不足的字段置空）
        if len(matrix[0]) < 2:
            return []
        col_of = {"name": 0, "value": 1}
        if len(matrix[0]) >= 3:
            col_of["unit"] = 2
        if len(matrix[0]) >= 4:
            col_of["reference"] = 3

    def _cell(row: list[str], key: str) -> str | None:
        idx = col_of.get(key)  # type: ignore[arg-type]
        if idx is None or idx >= len(row):
            return None
        v = row[idx]
        return v if v and v.strip() else None

    items: list[dict] = []
    for i, row in enumerate(matrix):
        if i < data_start:
            continue
        name = _cell(row, "name")
        value = _cell(row, "value")
        if not name or not value:
            continue  # 分组标题/空行
        if is_phi_line(name):
            continue
        unit = _cell(row, "unit")
        conf = row_confidences[i] if row_confidences and i < len(row_confidences) else None
        items.append(
            {
                "raw_name": name.strip(),
                "value": strip_markers(value),
                "unit": _clean_unit([unit]) if unit else None,
                "reference_raw": _cell(row, "reference"),
                "confidence": conf,
            }
        )
    return items


def cell_row_confidences(
    cell_rects: list[tuple[float, float, float, float]],
    logic_points: list[list[int]],
    n_rows: int,
    boxes: list[list],
    scores: list[float],
) -> list[float | None]:
    """表格行置信度：OCR 框中心点落入的单元格所在行，取行内覆盖框的最小分。

    未覆盖任何 OCR 框的行置信度为 None（消费侧按低置信处置，不猜测）。
    """
    row_scores: list[list[float]] = [[] for _ in range(n_rows)]
    for box, score in zip(boxes, scores, strict=True):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        xc, yc = sum(xs) / len(xs), sum(ys) / len(ys)
        for (x1, y1, x2, y2), logic in zip(cell_rects, logic_points, strict=True):
            if x1 <= xc <= x2 and y1 <= yc <= y2:
                for r in range(logic[0], logic[1] + 1):
                    if 0 <= r < n_rows:
                        row_scores[r].append(float(score))
                break
    return [min(s) if s else None for s in row_scores]
