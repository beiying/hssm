"""去噪与 PHI 过滤（纯函数）。

- 跨页页眉页脚：页缘区域文本在 ≥2 页重复出现（数字归一化后比较）→ 全部过滤；
- PHI：命中姓名/性别/年龄/身份证/门诊号/条码等关键字的行不产出、不入库、不入日志
  （PRD 16 敏感信息最小化）。
"""
import re

# PHI 关键字（子串匹配）：命中任一即整行丢弃。覆盖体检报告常见身份/联系字段。
PHI_KEYWORDS: tuple[str, ...] = (
    "姓名",
    "名字",
    "性别",
    "年龄",
    "身份证",
    "出生",
    "门诊号",
    "住院号",
    "登记号",
    "条形码",
    "条码",
    "编号",
    "样本号",
    "科别",
    "科室",
    "床号",
    "电话",
    "地址",
    "送检医师",
    "检验医师",
    "审核",
    "采样者",
    "签名",
)


def is_phi_line(text: str) -> bool:
    """行文本命中 PHI 关键字 → True（整行丢弃，不入库不入日志）。"""
    return any(k in text for k in PHI_KEYWORDS)


def _normalize_for_repeat(text: str) -> str:
    """跨页重复比较的归一化：去空白；页码类文本（含「页」）数字替换为 #。

    仅页码模式做数字归一——指标行（如跨页同名 WBC 6.2 / WBC 7.1）数值不同
    即视为不同内容，避免误杀跨页重复指标（它们由同名合并逻辑保留交人工）。
    """
    s = re.sub(r"\s+", "", text)
    if "页" in s:
        return re.sub(r"\d+", "#", s)
    return s


def filter_cross_page_repeats(pages: list[dict]) -> list[dict]:
    """页眉页脚过滤：页缘候选行归一化后在 ≥2 页出现 → 从所有页移除该文本。

    输入/输出同构：pages = [{"lines": [行文本...], "edge_lines": [页缘行...]}]，
    edge_lines 由调用方按版面给出（文本层 PDF 取首末行；图像页取顶/底 12% 区域行）。
    返回新列表，不修改入参。
    """
    from collections import Counter

    edge_counts: Counter[str] = Counter()
    for page in pages:
        seen: set[str] = set()
        for line in page.get("edge_lines", []):
            key = _normalize_for_repeat(line)
            if key:
                seen.add(key)
        edge_counts.update(seen)
    repeated = {key for key, n in edge_counts.items() if n >= 2}
    if not repeated:
        return [dict(page, lines=list(page["lines"])) for page in pages]
    kept = []
    for page in pages:
        lines = [ln for ln in page["lines"] if _normalize_for_repeat(ln) not in repeated]
        kept.append(dict(page, lines=lines))
    return kept
