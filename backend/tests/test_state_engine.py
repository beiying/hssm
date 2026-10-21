"""G4：State 规则引擎纯函数单测（不依赖 DB/HTTP，规则内容与执行引擎分离）。"""
import pytest

from app.rules.engine import (
    Observation,
    RuleInput,
    STATE_RISK,
    STATE_SUBHEALTH,
    SYSTEMS,
    evaluate,
    summarize,
)


def _obs(code: str, value: float, name: str = "", unit: str = "") -> Observation:
    return Observation(
        code=code,
        standard_name=name or code,
        value=value,
        unit=unit or "mmol/L",
        source={"task_id": 1, "row_id": 1, "raw_name": "原始名", "raw_value": str(value)},
    )


def _rule(
    code: str = "R-TEST",
    system: str = "metabolic",
    indicator: str = "FPG",
    operator: str = ">=",
    threshold: float = 6.1,
    action: str = STATE_SUBHEALTH,
    priority: int = 30,
    exclusive_group: str | None = None,
    version: str = "demo-state-1",
) -> RuleInput:
    return RuleInput(
        code=code,
        system=system,
        name=f"演示规则 {code}",
        indicator=indicator,
        operator=operator,
        threshold=threshold,
        action=action,
        priority=priority,
        exclusive_group=exclusive_group,
        version=version,
    )


def test_rule_hits_when_condition_met():
    result = evaluate([_obs("FPG", 6.8)], [_rule()])
    met = result["metabolic"]
    assert met.state == STATE_SUBHEALTH
    assert met.hit_rule_codes == ["R-TEST"]
    assert len(met.matched) == 1
    snapshot = met.matched[0]
    # 命中快照含规则版本与条件文本（追溯链：命中规则 → 规则版本）
    assert snapshot["code"] == "R-TEST"
    assert snapshot["version"] == "demo-state-1"
    assert snapshot["condition_text"] == "FPG >= 6.1 mmol/L"
    assert snapshot["value"] == 6.8


def test_rule_not_hit_when_value_within_threshold():
    result = evaluate([_obs("FPG", 5.4)], [_rule()])
    met = result["metabolic"]
    assert met.state is None
    assert met.unassessed_reason == "no_rule_hit"  # 有输入但无命中：证据不足，不产生结论
    assert met.hit_rule_codes == []


def test_missing_indicator_is_unassessed_no_input():
    result = evaluate([_obs("TC", 5.2)], [_rule()])
    met = result["metabolic"]
    assert met.state is None
    assert met.unassessed_reason == "no_input"  # 系统无可用指标 → 未评估（≠稳态）
    assert met.inputs == []


def test_priority_decides_within_exclusive_group():
    rules = [
        _rule(code="ALT-H", system="liver", indicator="ALT", operator=">=",
              threshold=45, action=STATE_SUBHEALTH, priority=20,
              exclusive_group="liver_alt"),
        _rule(code="ALT-R", system="liver", indicator="ALT", operator=">=",
              threshold=90, action=STATE_RISK, priority=10,
              exclusive_group="liver_alt"),
    ]
    # ALT 100 同时命中两条：同互斥组内仅最高优先级（数值更小）存活
    result = evaluate([_obs("ALT", 100.0, unit="U/L")], rules)
    liver = result["liver"]
    assert liver.state == STATE_RISK
    assert liver.hit_rule_codes == ["ALT-R"]
    assert [s["code"] for s in liver.suppressed] == ["ALT-H"]
    assert liver.suppressed[0]["reason"] == "exclusive_group"


def test_priority_decides_when_values_overlap_across_priority():
    """互斥组裁决必须按优先级而非规则顺序：低优先级排前也不得存活。"""
    rules = [
        _rule(code="ALT-H", system="liver", indicator="ALT", operator=">=",
              threshold=45, action=STATE_SUBHEALTH, priority=20,
              exclusive_group="liver_alt"),
        _rule(code="ALT-R", system="liver", indicator="ALT", operator=">=",
              threshold=60, action=STATE_RISK, priority=10,
              exclusive_group="liver_alt"),
    ]
    result = evaluate([_obs("ALT", 70.0, unit="U/L")], rules)
    liver = result["liver"]
    assert liver.state == STATE_RISK
    assert [s["code"] for s in liver.suppressed] == ["ALT-H"]


def test_severity_aggregation_across_groups():
    rules = [
        _rule(code="TC-S", system="vascular", indicator="TC", threshold=5.18,
              action=STATE_SUBHEALTH, priority=30, exclusive_group=None),
        _rule(code="LDL-R", system="vascular", indicator="LDLC", threshold=4.9,
              action=STATE_RISK, priority=25, exclusive_group=None),
    ]
    result = evaluate(
        [_obs("TC", 5.2), _obs("LDLC", 5.1)], rules
    )
    vascular = result["vascular"]
    # 跨组（无互斥）命中并存，系统状态取最重
    assert set(vascular.hit_rule_codes) == {"TC-S", "LDL-R"}
    assert vascular.state == STATE_RISK


def test_multiple_observations_same_code_hits_if_any_matches():
    """同码多观测值（如 空腹血糖 + 血葡萄糖→FPG）逐条评估，任一命中即命中。"""
    result = evaluate(
        [_obs("FPG", 5.4), _obs("FPG", 6.8)], [_rule()]
    )
    met = result["metabolic"]
    assert met.state == STATE_SUBHEALTH
    assert met.matched[0]["value"] == 6.8
    assert len(met.inputs) == 2  # 输入快照含全部观测值


def test_evaluate_returns_all_eight_systems():
    result = evaluate([_obs("FPG", 6.8)], [_rule()])
    assert set(result.keys()) == set(SYSTEMS)
    # 无规则无数据的系统 → 未评估（合法空态，不猜测稳态）
    assert result["gut"].state is None
    assert result["gut"].unassessed_reason == "no_input"


def test_operators_cover_four_comparisons():
    rules = [
        _rule(code="HDLC-L", system="vascular", indicator="HDLC", operator="<",
              threshold=1.0, action=STATE_SUBHEALTH, priority=30),
        _rule(code="WBC-H", system="immune", indicator="WBC", operator=">",
              threshold=10.0, action=STATE_SUBHEALTH, priority=30),
        _rule(code="ALB-L", system="liver", indicator="ALB", operator="<=",
              threshold=35.0, action=STATE_RISK, priority=25),
    ]
    result = evaluate(
        [
            _obs("HDLC", 0.9),
            _obs("WBC", 11.2, unit="10^9/L"),
            _obs("ALB", 35.0, unit="g/L"),
        ],
        rules,
    )
    assert result["vascular"].state == STATE_SUBHEALTH
    assert result["immune"].state == STATE_SUBHEALTH
    assert result["liver"].state == STATE_RISK


def test_invalid_operator_rejected():
    with pytest.raises(ValueError):
        RuleInput(
            code="BAD",
            system="liver",
            name="非法操作符",
            indicator="ALT",
            operator="==",
            threshold=40,
            action=STATE_SUBHEALTH,
            priority=30,
            exclusive_group=None,
            version="demo-state-1",
        )


def test_result_summary_counts():
    result = evaluate(
        [_obs("FPG", 6.8), _obs("TC", 5.2)],
        [_rule(), _rule(code="TC-S", system="vascular", indicator="TC", threshold=5.18)],
    )
    summary = summarize(result)
    assert summary["assessed"] == 2
    assert summary["unassessed"] == 6
    assert summary["by_state"][STATE_SUBHEALTH] == 2
