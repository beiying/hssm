"""G9：异常指标三态派生纯函数（数据层几何比较，非医学结论）。

派生口径：值与参考范围均取报告原始层（raw_value × raw_reference_range），
与 G3 flag 比较同源；优先级 unrecognized > low_confidence > abnormal >
borderline > normal；无范围/无值 → not_comparable（不猜测）。
"""
from app.models.ocr_indicator import (
    FLAG_ABNORMAL,
    FLAG_LOW_CONFIDENCE,
    FLAG_NORMAL,
    FLAG_UNRECOGNIZED,
)
from app.services.indicator_mark_service import (
    BORDERLINE_RATIO_DEMO,
    MARK_ABNORMAL,
    MARK_BORDERLINE,
    MARK_NOT_COMPARABLE,
    MARK_NORMAL,
    derive_mark,
)


# ---------------------------------------------------------------- 透传优先级


def test_unrecognized_passthrough():
    assert derive_mark(FLAG_UNRECOGNIZED, "42", "25 - 70") == "unrecognized"


def test_low_confidence_takes_priority_over_borderline():
    """低置信优先于临界：LDL-C 3.36 贴上边界但置信 0.48 → 透传低置信。"""
    assert derive_mark(FLAG_LOW_CONFIDENCE, "3.36", "2.07 - 3.37") == "low_confidence"


# ---------------------------------------------------------------- 异常（超区间）


def test_out_of_range_abnormal():
    assert derive_mark(FLAG_ABNORMAL, "480", "208 - 428") == MARK_ABNORMAL


# ---------------------------------------------------------------- 临界（区间内贴边）


def test_upper_edge_borderline():
    """恰好等于上界：在区间内、距边界 0 → 临界（mock 样本：血葡萄糖 99）。"""
    assert derive_mark(FLAG_NORMAL, "99", "70 - 99") == MARK_BORDERLINE


def test_within_band_borderline():
    """区间内且距上界 ≤10% 区间宽度：5.5 vs 3.10-5.70（带宽 0.26，距 0.20）。"""
    assert derive_mark(FLAG_NORMAL, "5.5", "3.10 - 5.70") == MARK_BORDERLINE


def test_lower_edge_borderline():
    """贴下界：3.2 vs 3.10-5.70（距 0.10 ≤ 0.26）。"""
    assert derive_mark(FLAG_NORMAL, "3.2", "3.10 - 5.70") == MARK_BORDERLINE


def test_band_boundary_exact():
    """距边界恰等于带宽（==）→ 临界（闭区间口径）。"""
    assert derive_mark(FLAG_NORMAL, "9.0", "0 - 10") == MARK_BORDERLINE


def test_center_normal():
    assert derive_mark(FLAG_NORMAL, "135", "115 - 150") == MARK_NORMAL


def test_outside_band_normal():
    """区间内但远离边界：5.4 vs 3.10-5.70（距 0.70 > 0.26）→ 正常。"""
    assert derive_mark(FLAG_NORMAL, "5.4", "3.10 - 5.70") == MARK_NORMAL


# ---------------------------------------------------------------- 无法比较（不猜测）


def test_missing_reference_not_comparable():
    assert derive_mark(FLAG_NORMAL, "5.2", None) == MARK_NOT_COMPARABLE
    assert derive_mark(FLAG_NORMAL, "5.2", "阴性") == MARK_NOT_COMPARABLE


def test_missing_value_not_comparable():
    assert derive_mark(FLAG_NORMAL, None, "3.10 - 5.70") == MARK_NOT_COMPARABLE
    assert derive_mark(FLAG_NORMAL, "abc", "3.10 - 5.70") == MARK_NOT_COMPARABLE


# ---------------------------------------------------------------- 边界与参数化


def test_zero_width_range():
    """零宽区间退化情形：值等于上下界 → 距离 0 → 临界。"""
    assert derive_mark(FLAG_NORMAL, "5.0", "5.0 - 5.0") == MARK_BORDERLINE


def test_custom_ratio_parameterized():
    """比例可参数化（D02 转正时按正式策略替换，不动结构）：
    ratio=0.5 时 135 vs 115-150（距上界 15 ≤ 17.5）→ 临界。"""
    assert derive_mark(FLAG_NORMAL, "135", "115 - 150", ratio=0.5) == MARK_BORDERLINE


def test_demo_ratio_constant_is_documented():
    """演示参数常量锁定：10% 纯演示数字，D02 交付前不得用于正式结论。"""
    assert BORDERLINE_RATIO_DEMO == 0.1
