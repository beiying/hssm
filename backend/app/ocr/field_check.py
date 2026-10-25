"""公共层字段校验（纯函数，与引擎无关）：数值/单位/参考范围/指标名。

任一不过 → needs_review（不猜测、不丢弃），交人工校验裁决；
parse_value / parse_reference 为全项目唯一实现（indicator_service 重导出），
指标名匹配链：精确 → 别名 → 编辑距离 ≤1（仅用于校验通过性与提示，模糊命中
不自动改变 G3 的精确映射语义）。
"""
import re
from collections import Counter

_REFERENCE_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*[-–~－]\s*(-?\d+(?:\.\d+)?)")


def parse_value(raw: str | None) -> float | None:
    """数值解析：失败返回 None（不猜测）。"""
    if raw is None:
        return None
    try:
        return float(str(raw).strip())
    except ValueError:
        return None


def parse_reference(raw: str | None) -> tuple[float, float] | None:
    """参考范围解析：'低 - 高' 取第一对数字；失败返回 None。"""
    if raw is None:
        return None
    m = _REFERENCE_RE.search(str(raw))
    if m is None:
        return None
    return float(m.group(1)), float(m.group(2))


def _levenshtein_within_one(a: str, b: str) -> bool:
    """编辑距离 ≤1 判定（长度差 >1 直接排除）。"""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    # a 为较短串
    i = j = 0
    used = False
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        if used:
            return False
        used = True
        if len(a) == len(b):
            i += 1  # 替换
        j += 1  # 插入（b 多一字符）
    return True


def fuzzy_match(name: str, candidates: list[str]) -> str | None:
    """精确优先；否则返回编辑距离 ≤1 的第一个候选；过短名（<2）不模糊匹配。"""
    if not name:
        return None
    for c in candidates:
        if c == name:
            return c
    if len(name) < 2:
        return None
    for c in candidates:
        if _levenshtein_within_one(name, c):
            return c
    return None


def _clean_unit(unit: str) -> str:
    """单位归一化：去空格 + `~`→`^`（幂符号 OCR 误读归一，与 pipeline 同规则）。"""
    return re.sub(r"\s+", "", unit or "").replace("~", "^")


def _unit_accepted(entry, raw_unit: str | None) -> bool:
    """单位在字典单位表：标准单位或换算规则源单位（空格归一化后比较）。"""
    if raw_unit is None:
        return False
    unit = _clean_unit(raw_unit)
    if not unit:
        return False
    if unit == _clean_unit(entry.standard_unit):
        return True
    for rule in entry.unit_conversion or []:
        if unit == _clean_unit(rule.get("from_unit", "")):
            return True
    return False


def check_item_fields(item: dict, entry) -> list[str]:
    """四项校验，返回失败原因列表（空 = 全过）。

    - value：数值可 parse_value 解析；
    - name：精确 → 别名 → 编辑距离 ≤1 匹配字典（entry=None 即未匹配）；
    - unit：在字典单位表（标准单位/换算源单位；entry 未匹配时跳过）；
    - reference：可 parse_reference 解析（缺失也算不过 → 人工补）。
    """
    reasons: list[str] = []
    if parse_value(item.get("value")) is None:
        reasons.append("value_unparseable")
    if entry is None:
        reasons.append("name_unmatched")
    else:
        if not _unit_accepted(entry, item.get("unit")):
            reasons.append("unit_not_in_dictionary")
        if parse_reference(item.get("reference_raw")) is None:
            reasons.append("reference_unparseable")
    return reasons


def find_duplicate_names(items: list[dict]) -> set[str]:
    """同名指标（归一化）出现 ≥2 次的名字集合：跨页重复保留全部行并交人工裁决。"""
    counts = Counter(re.sub(r"\s+", "", str(i.get("raw_name", ""))).lower() for i in items)
    return {name for name, n in counts.items() if name and n >= 2}
