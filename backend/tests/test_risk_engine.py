"""G7：风险引擎纯函数单测（白名单恒定 / 四态拒答 / 等级裁决 / 追溯）。"""
import pytest

from app.rules.engine import Observation
from app.rules.risk_engine import (
    LEVEL_ELEVATED,
    LEVEL_NO_ELEVATION,
    STATUS_ASSESSED,
    STATUS_EVIDENCE_INSUFFICIENT,
    STATUS_NEED_DOCTOR_REVIEW,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_UNABLE_TO_DETERMINE,
    RiskDefinition,
    RiskRule,
    evaluate_risk,
    summarize,
)

DEF_DLP = RiskDefinition(
    code="DLP", name="血脂异常", system="vascular",
    description="演示类别", version="demo-risk-1",
)
DEF_HUA = RiskDefinition(
    code="HUA", name="尿酸升高", system="metabolic",
    description="演示类别", version="demo-risk-1",
)


def _obs(code: str, value: float, unit: str = "mmol/L") -> Observation:
    return Observation(
        code=code, standard_name=code, value=value, unit=unit,
        source={"task_id": 1, "row_id": 1},
    )


def _rule(
    code: str, indicator: str, operator: str, threshold: float, action: str,
    priority: int = 10, group: str | None = "g1", definition: str = "DLP",
) -> RiskRule:
    return RiskRule(
        code=code, definition_code=definition, name=code, indicator=indicator,
        operator=operator, threshold=threshold, action=action,
        priority=priority, exclusive_group=group, version="demo-risk-1",
    )


# 标准演示规则组（与夹具同构）：ELEV/NORM 成对互斥 + 临界区间
_DLP_RULES = [
    _rule("DLP-TC-ELEV", "TC", ">=", 5.18, LEVEL_ELEVATED, 10, "dlp_tc"),
    _rule("DLP-TC-NORM", "TC", "<", 5.18, LEVEL_NO_ELEVATION, 30, "dlp_tc"),
    _rule("DLP-LDL-ELEV", "LDLC", ">=", 3.37, LEVEL_ELEVATED, 10, "dlp_ldl"),
    _rule("DLP-LDL-NORM", "LDLC", "<", 3.37, LEVEL_NO_ELEVATION, 30, "dlp_ldl"),
]


# ---------------------------------------------------------------- 四态拒答（不编造）


def test_definition_without_rules_unable_to_determine():
    result = evaluate_risk([_obs("TC", 5.2)], [DEF_DLP], [])
    ev = result["DLP"]
    assert ev.status == STATUS_UNABLE_TO_DETERMINE  # 无正式规则 → 暂无法判断
    assert ev.level is None
    assert ev.reject_reason == "no_rule"


def test_missing_observations_evidence_insufficient():
    result = evaluate_risk([], [DEF_DLP], _DLP_RULES)
    ev = result["DLP"]
    assert ev.status == STATUS_EVIDENCE_INSUFFICIENT  # 无数据 → 证据不足
    assert ev.level is None
    assert ev.reject_reason == "no_input"
    assert ev.inputs == []


def test_observations_but_no_rule_hit_unable_to_determine():
    """只有升高规则、指标未达阈值 → 无命中不编造等级。"""
    only_elev = [_rule("DLP-TC-ELEV", "TC", ">=", 5.18, LEVEL_ELEVATED)]
    result = evaluate_risk([_obs("TC", 4.5)], [DEF_DLP], only_elev)
    ev = result["DLP"]
    assert ev.status == STATUS_UNABLE_TO_DETERMINE
    assert ev.level is None
    assert ev.reject_reason == "no_rule_hit"
    assert ev.inputs and ev.inputs[0]["value"] == 4.5  # 输入仍入快照


# ---------------------------------------------------------------- 等级裁决


def test_elevated_via_rule_with_trace():
    result = evaluate_risk([_obs("TC", 5.2)], [DEF_DLP], _DLP_RULES)
    ev = result["DLP"]
    assert ev.status == STATUS_ASSESSED
    assert ev.level == LEVEL_ELEVATED
    assert ev.hit_rule_codes == ["DLP-TC-ELEV"]
    hit = ev.matched[0]
    assert hit["condition_text"] == "TC >= 5.18 mmol/L"
    assert hit["version"] == "demo-risk-1"
    assert hit["value"] == 5.2


def test_no_elevation_requires_explicit_rule():
    """「未升高」也是规则命中（显式 NORM 规则），不是默认补位。"""
    result = evaluate_risk([_obs("TC", 4.5)], [DEF_DLP], _DLP_RULES)
    ev = result["DLP"]
    assert ev.status == STATUS_ASSESSED
    assert ev.level == LEVEL_NO_ELEVATION
    assert ev.hit_rule_codes == ["DLP-TC-NORM"]


def test_exclusive_group_keeps_highest_priority():
    rules = [
        _rule("R-ELEV", "TC", ">=", 5.18, LEVEL_ELEVATED, 10, "grp"),
        _rule("R-FUR", "TC", ">=", 4.0, STATUS_NEED_FURTHER_EXAMINATION, 20, "grp"),
    ]
    result = evaluate_risk([_obs("TC", 5.2)], [DEF_DLP], rules)
    ev = result["DLP"]
    assert ev.status == STATUS_ASSESSED and ev.level == LEVEL_ELEVATED
    assert ev.hit_rule_codes == ["R-ELEV"]
    assert [s["code"] for s in ev.suppressed] == ["R-FUR"]
    assert ev.suppressed[0]["reason"] == "exclusive_group"


def test_aggregation_any_elevated_wins_across_indicators():
    """TC 升高 + LDLC 未升高 → 类别整体 elevated。"""
    result = evaluate_risk(
        [_obs("TC", 5.2), _obs("LDLC", 2.1)], [DEF_DLP], _DLP_RULES
    )
    ev = result["DLP"]
    assert ev.status == STATUS_ASSESSED and ev.level == LEVEL_ELEVATED
    assert ev.hit_rule_codes == ["DLP-TC-ELEV", "DLP-LDL-NORM"]


def test_aggregation_need_further_examination_boundary():
    """FPG 6.5 落在演示临界区间 [6.1, 7.0)：输出拒答态而非等级。"""
    rules = [
        _rule("GLU-FPG-ELEV", "FPG", ">=", 7.0, LEVEL_ELEVATED, 10, "glu_fpg", "GLU"),
        _rule("GLU-FPG-FUR", "FPG", ">=", 6.1,
              STATUS_NEED_FURTHER_EXAMINATION, 20, "glu_fpg", "GLU"),
        _rule("GLU-FPG-NORM", "FPG", "<", 6.1,
              LEVEL_NO_ELEVATION, 30, "glu_fpg", "GLU"),
    ]
    glu = RiskDefinition(
        code="GLU", name="糖代谢", system="metabolic",
        description="演示", version="demo-risk-1",
    )
    result = evaluate_risk([_obs("FPG", 6.5)], [glu], rules)
    ev = result["GLU"]
    assert ev.status == STATUS_NEED_FURTHER_EXAMINATION
    assert ev.level is None
    assert ev.hit_rule_codes == ["GLU-FPG-FUR"]


def test_aggregation_need_doctor_review():
    rules = [
        _rule("H1-ELEV", "HBA1C", ">=", 6.0, LEVEL_ELEVATED, 10, "h1"),
        _rule("H1-REVIEW", "HBA1C", ">=", 5.7, STATUS_NEED_DOCTOR_REVIEW, 20, "h1"),
        _rule("H1-NORM", "HBA1C", "<", 5.7, LEVEL_NO_ELEVATION, 30, "h1"),
    ]
    result = evaluate_risk([_obs("HBA1C", 5.8, "%")], [DEF_DLP], rules)
    assert result["DLP"].status == STATUS_NEED_DOCTOR_REVIEW
    assert result["DLP"].level is None


def test_same_code_multiple_observations_all_in_snapshot():
    result = evaluate_risk(
        [_obs("TC", 5.4), _obs("TC", 5.4945)], [DEF_DLP], _DLP_RULES
    )
    ev = result["DLP"]
    values = [i["value"] for i in ev.inputs if i["code"] == "TC"]
    assert values == [5.4, 5.4945]


# ---------------------------------------------------------------- 白名单恒定


def test_result_keys_exactly_equal_whitelist():
    defs = [DEF_DLP, DEF_HUA]
    result = evaluate_risk([_obs("TC", 5.2)], defs, _DLP_RULES)
    assert set(result) == {"DLP", "HUA"}  # 白名单外类别永不出现


def test_summarize_counts_statuses_and_levels():
    hua_rules = [
        _rule("HUA-ELEV", "UA", ">=", 420, LEVEL_ELEVATED, 10, "ua", "HUA"),
        _rule("HUA-NORM", "UA", "<", 420, LEVEL_NO_ELEVATION, 30, "ua", "HUA"),
    ]
    result = evaluate_risk(
        [_obs("TC", 5.2), _obs("UA", 480, "μmol/L")],
        [DEF_DLP, DEF_HUA],
        _DLP_RULES + hua_rules,
    )
    summary = summarize(result)
    assert summary == {
        "assessed": 2,
        "rejected": 0,
        "by_status": {"assessed": 2},
        "by_level": {"elevated": 2},
    }


# ---------------------------------------------------------------- 输入校验


def test_invalid_rule_rejected():
    with pytest.raises(ValueError):
        _rule("BAD-OP", "TC", "!=", 1, LEVEL_ELEVATED)
    with pytest.raises(ValueError):
        _rule("BAD-ACTION", "TC", ">=", 1, "critical")


def test_invalid_definition_system_rejected():
    with pytest.raises(ValueError):
        RiskDefinition(
            code="X", name="x", system="notasystem",
            description="", version="v",
        )
