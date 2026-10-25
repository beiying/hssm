"""版面分区（无模板先验，方案一）：列对齐启发式区分表格区与叙述文本区。

体检报告指标表的强先验——列对齐：同一行带内检测框 x 坐标在相邻行间形成
稳定的重复对齐模式；叙述段落是多片段但不对齐（或单条长片段）的自由文本。

分区规则：
- 网格行（≥2 片段且与相邻行共享 ≥2 个列簇）→ 表格区 → 四字段切分；
  切分失败的网格行（表头等）丢弃，不留痕（表格内部噪声）；
- 多片段不共享列簇行 → 叙述区 → 原文留痕，不做切分（防把描述句误切成指标）；
- 单片段行按内容裁决：切分成功 → 指标条目（OCR 打包整行的既有行为保持）；
  失败 → 叙述留痕。

列簇：全页片段 x 中心一维聚类（间隙 ≤ column_gap 归同列）——吸收单元格内
文本长度带来的中心抖动，避免按点对点距离误判。
"""
from app.ocr.pipeline import split_four_fields

# 列簇间隙阈值（图像像素）：约单元格半宽，同列中心抖动（±40px）归并、
# 相邻列（≥200px）分开
DEFAULT_COLUMN_GAP = 100.0


def _column_clusters(lines: list[dict], gap: float) -> list[list[float]]:
    """全页片段 x 中心一维聚类 → 列簇（每簇为 x 值列表）。"""
    xs = sorted(x for ln in lines for x in (ln.get("xs") or []))
    clusters: list[list[float]] = []
    for x in xs:
        if clusters and x - clusters[-1][-1] <= gap:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    return clusters


def _cluster_ids(xs: list[float], clusters: list[list[float]]) -> set[int]:
    """片段 x 中心 → 所在列簇编号集合。"""
    ids: set[int] = set()
    for x in xs:
        for idx, cluster in enumerate(clusters):
            if cluster[0] - 1 <= x <= cluster[-1] + 1:
                ids.add(idx)
                break
    return ids


def _is_grid_line(line_ids: set[int], other_ids: set[int]) -> bool:
    """相邻两行是否共享 ≥2 个列簇。"""
    return len(line_ids & other_ids) >= 2


def partition_lines(
    lines: list[dict], column_gap: float = DEFAULT_COLUMN_GAP
) -> tuple[list[dict], list[str]]:
    """行分区 →（表格区条目, 叙述区原文行）。

    叙述行不做任何结构化尝试——原文留痕交人工对照，不猜测。
    """
    clusters = _column_clusters(lines, column_gap)
    line_ids = [
        _cluster_ids(ln.get("xs") or [], clusters)
        if len(ln.get("xs") or []) >= 2
        else set()
        for ln in lines
    ]
    items: list[dict] = []
    blocks: list[str] = []
    for i, ln in enumerate(lines):
        single = len(ln.get("texts")) <= 1
        grid = any(
            _is_grid_line(line_ids[i], line_ids[j])
            for j in (i - 1, i + 1)
            if 0 <= j < len(lines) and line_ids[j]
        )
        if grid or single:
            item = split_four_fields(ln["text"])
            if item is not None:
                item["confidence"] = ln["confidence"]
                items.append(item)
                continue
            if single:
                # 单片段切分失败 → 叙述留痕
                blocks.append(ln["text"])
            # 网格行切分失败（表头等）→ 丢弃，不留痕
            continue
        # 多片段不共享列簇 → 叙述留痕
        blocks.append(ln["text"])
    return items, blocks


def in_any_rect(center: tuple[float, float], rects: list) -> bool:
    """点是否落在任一矩形内（表格还原成功后，判定检测框是否属于表格外叙述）。"""
    xc, yc = center
    for x1, y1, x2, y2 in rects:
        if x1 <= xc <= x2 and y1 <= yc <= y2:
            return True
    return False
