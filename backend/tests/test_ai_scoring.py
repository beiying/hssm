"""健康评分公式单测（AI-triple-engine / D15 登记突破）。

评分 = 代码公式确定性推导（LLM 不打分）：同结论必同分、参数服务端钉死、
公式版本化常量随任务留痕；演示公式 v1（转正前口径，公式细节非医学依据）。
"""
from app.ai.contracts import DecisionOutput, StateOutput
from app.ai.scoring import SCORE_FORMULA_VERSION, compute_score


def _state(states: dict[str, str | None]) -> StateOutput:
    """按给定映射构造恰好八系统输出（缺省 stable）。"""
    systems = ("liver", "vascular", "gut", "metabolic", "immune",
               "endocrine", "nerve", "musculoskeletal")
    return StateOutput.model_validate(
        {
            "systems": [
                {
                    "system": s,
                    "state": states.get(s, "stable"),
                    "rule_refs": [],
                    "unassessed_reason": "no_input"
                    if states.get(s, "stable") is None
                    else None,
                }
                for s in systems
            ]
        }
    )


def _decision(risks: list[dict]) -> DecisionOutput:
    base = [
        {"risk_code": "DLP", "status": "assessed", "level": "no_elevation",
         "explanation": "x", "rule_refs": []},
        {"risk_code": "HUA", "status": "evidence_insufficient", "level": None,
         "explanation": "x", "rule_refs": []},
    ]
    return DecisionOutput.model_validate(
        {"risks": [*(risks or base)], "interventions": []}
    )


def test_perfect_inputs_score_100_excellent():
    result = compute_score(_state({}), _decision([]))
    assert result.score == 100
    assert result.grade == "优秀"


def test_same_conclusions_same_score_deterministic():
    state, decision = _state({"liver": "subhealth"}), _decision([])
    assert compute_score(state, decision) == compute_score(
        _state({"liver": "subhealth"}), _decision([])
    )


def test_state_deductions_demo_formula():
    """演示公式 v1：imbalance −12 / risk −8 / subhealth −4 / 未评估 −2。"""
    r = compute_score(_state({"liver": "imbalance"}), _decision([]))
    assert r.score == 88 and r.state_deduction == 12
    r = compute_score(_state({"liver": "risk"}), _decision([]))
    assert r.score == 92 and r.state_deduction == 8
    r = compute_score(_state({"liver": "subhealth"}), _decision([]))
    assert r.score == 96 and r.state_deduction == 4
    r = compute_score(_state({"liver": None}), _decision([]))
    assert r.score == 98 and r.state_deduction == 2


def test_risk_deductions_demo_formula():
    """演示公式 v1：high −10 / moderate −6 / low −3 / no_elevation 与拒答 0。"""
    risks = [
        {"risk_code": "DLP", "status": "assessed", "level": "high",
         "explanation": "x", "rule_refs": []},
        {"risk_code": "HUA", "status": "assessed", "level": "moderate",
         "explanation": "x", "rule_refs": []},
    ]
    r = compute_score(_state({}), _decision(risks))
    assert r.score == 100 - 10 - 6 and r.risk_deduction == 16
    r_low = compute_score(
        _state({}),
        _decision([{"risk_code": "DLP", "status": "assessed", "level": "low",
                    "explanation": "x", "rule_refs": []}]),
    )
    assert r_low.score == 97
    r_reject = compute_score(
        _state({}),
        _decision([{"risk_code": "DLP", "status": "need_doctor_review",
                    "level": None, "explanation": "x", "rule_refs": []}]),
    )
    assert r_reject.score == 100  # 拒答态不扣分


def test_grade_bands_boundaries():
    # 90 / 80 / 70 分界：构造精确分数核对
    r90 = compute_score(
        _state({"liver": "subhealth", "vascular": "subhealth",
                "gut": "subhealth", "metabolic": "subhealth",
                "immune": "subhealth"}),  # −20
        _decision([]),
    )
    assert r90.score == 80 and r90.grade == "良好"
    r89 = compute_score(
        _state({"liver": "subhealth", "vascular": "subhealth",
                "gut": "subhealth", "metabolic": "subhealth",
                "immune": "subhealth", "endocrine": "subhealth"}),  # −24
        _decision([]),
    )
    assert r89.score == 76 and r89.grade == "一般"


def test_score_never_negative_clamped():
    heavy = _state({s: "imbalance" for s in
                    ("liver", "vascular", "gut", "metabolic", "immune",
                     "endocrine", "nerve", "musculoskeletal")})  # −96
    risks = [
        {"risk_code": "DLP", "status": "assessed", "level": "high",
         "explanation": "x", "rule_refs": []},
        {"risk_code": "HUA", "status": "assessed", "level": "high",
         "explanation": "x", "rule_refs": []},
        {"risk_code": "GLU", "status": "assessed", "level": "moderate",
         "explanation": "x", "rule_refs": []},
    ]  # −26
    r = compute_score(heavy, _decision(risks))
    assert r.score == 0 and r.grade == "需关注"


def test_formula_version_recorded():
    r = compute_score(_state({}), _decision([]))
    assert r.formula_version == SCORE_FORMULA_VERSION
    assert SCORE_FORMULA_VERSION == "demo-v1"
