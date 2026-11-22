"""三段输出契约与校验墙单测（AI-triple-engine）。

契约层职责：结构（枚举/条数/闭集/必填互斥）机器校验——违规即拒，
宁可任务 failed 不出野结论；禁词为代码层红线不随 Prompt 模板可改。
"""
import pytest
from pydantic import ValidationError

from app.ai.contracts import (
    ContractError,
    DecisionOutput,
    InterventionCategory,
    KnowledgeOutput,
    StateOutput,
    check_forbidden_texts,
    validate_decision,
    validate_knowledge,
    validate_state,
)

RULE_CODES = {"ST-LIVER-1", "RK-DLP-1", "IV-NUT-1"}
RISK_WHITELIST = ["DLP", "HUA", "GLU"]
SUPPORTED_PAIRS = {
    ("liver", "clinical"),
    ("liver", "functional"),
    ("metabolic", "clinical"),
}
CITATION_REFS = {1, 2, 3}


def _state_item(system: str, state: str | None = "stable", **kw) -> dict:
    return {
        "system": system,
        "state": state,
        "rule_refs": kw.pop("rule_refs", []),
        "unassessed_reason": kw.pop("unassessed_reason", None),
        **kw,
    }


def _valid_state_output() -> StateOutput:
    items = [
        _state_item("liver", "subhealth", rule_refs=["ST-LIVER-1"]),
        _state_item("vascular"),
        _state_item("gut"),
        _state_item("metabolic", None, unassessed_reason="no_input"),
        _state_item("immune"),
        _state_item("endocrine"),
        _state_item("nerve"),
        _state_item("musculoskeletal"),
    ]
    return StateOutput.model_validate({"systems": items})


# ---------------------------------------------------------------- State 段


def test_state_valid_passes():
    validate_state(_valid_state_output(), RULE_CODES)  # 不抛即通过


def test_state_rejects_wrong_count():
    out = StateOutput.model_validate(
        {"systems": [_state_item(s) for s in
                     ("liver", "vascular", "gut", "metabolic", "immune",
                      "endocrine", "nerve")]}
    )
    with pytest.raises(ContractError):
        validate_state(out, RULE_CODES)


def test_state_rejects_duplicate_and_missing_system():
    dup = StateOutput.model_validate(
        {"systems": [_state_item(s) for s in
                     ("liver", "liver", "gut", "metabolic", "immune",
                      "endocrine", "nerve", "musculoskeletal")]}
    )
    with pytest.raises(ContractError):
        validate_state(dup, RULE_CODES)


def test_state_rejects_unknown_system_at_model_level():
    with pytest.raises(ValidationError):
        StateOutput.model_validate(
            {"systems": [_state_item("not_a_system", "stable")]}
        )


def test_state_rejects_bad_state_enum_at_model_level():
    with pytest.raises(ValidationError):
        StateOutput.model_validate({"systems": [_state_item("liver", "critical")]})


def test_state_null_state_requires_reason():
    out = _valid_state_output()
    out.systems[3].unassessed_reason = None  # state=None 且无原因
    with pytest.raises(ContractError):
        validate_state(out, RULE_CODES)


def test_state_assessed_state_forbids_reason():
    out = _valid_state_output()
    out.systems[0].unassessed_reason = "no_input"  # state=subhealth 且带原因
    with pytest.raises(ContractError):
        validate_state(out, RULE_CODES)


def test_state_rule_refs_must_be_in_closed_set():
    out = _valid_state_output()
    out.systems[0].rule_refs = ["ST-LIVER-1", "FABRICATED-1"]
    with pytest.raises(ContractError):
        validate_state(out, RULE_CODES)


# ---------------------------------------------------------------- Decision 段


def _risk(code: str, status="assessed", level="low", **kw) -> dict:
    return {
        "risk_code": code,
        "status": status,
        "level": level,
        "explanation": kw.pop("explanation", "演示说明"),
        "rule_refs": kw.pop("rule_refs", []),
        **kw,
    }


def _iv(category: str, status="recommended", **kw) -> dict:
    return {
        "category": category,
        "status": status,
        "empty_reason": kw.pop("empty_reason", None),
        "items": kw.pop(
            "items",
            [{"title": "t", "content": "c", "reason": "r",
              "priority": "recommended"}]
            if status == "recommended"
            else [],
        ),
        **kw,
    }


def _valid_decision_output() -> DecisionOutput:
    return DecisionOutput.model_validate(
        {
            "risks": [
                _risk("DLP", "assessed", "low", rule_refs=["RK-DLP-1"]),
                _risk("HUA", "evidence_insufficient", None),
                _risk("GLU", "need_doctor_review", None),
            ],
            "interventions": [
                _iv("clinical"),
                _iv("lifestyle"),
                _iv("nutrition"),
                _iv("physical_recovery"),
                _iv("precision_antiaging", "no_recommendation",
                    empty_reason="whitelist_not_delivered", items=[]),
            ],
        }
    )


def test_decision_valid_passes():
    validate_decision(_valid_decision_output(), RISK_WHITELIST, RULE_CODES)


def test_decision_risk_whitelist_must_match_exactly():
    out = _valid_decision_output()
    out.risks[2].risk_code = "DLP"  # 白名单外类别 GLU 消失 + DLP 重复
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)


def test_decision_assessed_requires_level():
    out = _valid_decision_output()
    out.risks[0].level = None  # assessed 无等级
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)


def test_decision_reject_status_forbids_level():
    out = _valid_decision_output()
    out.risks[1].level = "low"  # 拒答态带等级
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)


def test_decision_bad_level_enum_at_model_level():
    with pytest.raises(ValidationError):
        DecisionOutput.model_validate(
            {"risks": [_risk("DLP", "assessed", "severe")],
             "interventions": []}
        )


def test_decision_interventions_must_cover_five_categories():
    out = _valid_decision_output()
    out.interventions[3].category = "clinical"  # physical_recovery 消失 + 重复
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)


def test_decision_recommended_requires_items_and_no_reason():
    out = _valid_decision_output()
    out.interventions[0].items = []  # recommended 但无条目
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)
    out2 = _valid_decision_output()
    out2.interventions[0].empty_reason = "no_match"  # recommended 带空态原因
    with pytest.raises(ContractError):
        validate_decision(out2, RISK_WHITELIST, RULE_CODES)


def test_decision_no_recommendation_requires_reason_and_empty_items():
    out = _valid_decision_output()
    out.interventions[4].empty_reason = None  # 空态无原因
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)
    out2 = _valid_decision_output()
    from app.ai.contracts import InterventionItem

    out2.interventions[4].items = [  # no_recommendation 带条目
        InterventionItem(
            title="t", content="c", reason="r", priority="optional"
        )
    ]
    with pytest.raises(ContractError):
        validate_decision(out2, RISK_WHITELIST, RULE_CODES)


def test_decision_bad_priority_enum_at_model_level():
    with pytest.raises(ValidationError):
        InterventionCategory.model_validate(_iv("clinical", items=[
            {"title": "t", "content": "c", "reason": "r", "priority": "P0"}
        ]))


def test_decision_rule_refs_closed_set():
    out = _valid_decision_output()
    out.risks[0].rule_refs = ["RK-DLP-1", "MADE-UP-9"]
    with pytest.raises(ContractError):
        validate_decision(out, RISK_WHITELIST, RULE_CODES)


# ---------------------------------------------------------------- Knowledge 段


def _kexp(system: str, dimension: str, refs=(1,), status="supported") -> dict:
    return {
        "system": system,
        "dimension": dimension,
        "content": "演示解释内容",
        "evidence_status": status,
        "citation_ids": list(refs),
    }


def test_knowledge_valid_passes():
    out = KnowledgeOutput.model_validate(
        {"explanations": [
            _kexp("liver", "clinical"),
            _kexp("liver", "functional", refs=[1, 2]),
            _kexp("metabolic", "clinical", refs=[3]),
        ]}
    )
    validate_knowledge(out, SUPPORTED_PAIRS, CITATION_REFS)


def test_knowledge_must_cover_supported_pairs_exactly():
    missing = KnowledgeOutput.model_validate(
        {"explanations": [_kexp("liver", "clinical"), _kexp("liver", "functional")]}
    )
    with pytest.raises(ContractError):
        validate_knowledge(missing, SUPPORTED_PAIRS, CITATION_REFS)
    extra = KnowledgeOutput.model_validate(
        {"explanations": [
            _kexp("liver", "clinical"),
            _kexp("liver", "functional"),
            _kexp("metabolic", "clinical"),
            _kexp("nerve", "clinical"),  # 无检索依据组合（服务端固定文案职责）
        ]}
    )
    with pytest.raises(ContractError):
        validate_knowledge(extra, SUPPORTED_PAIRS, CITATION_REFS)


def test_knowledge_duplicate_pair_rejected():
    out = KnowledgeOutput.model_validate(
        {"explanations": [
            _kexp("liver", "clinical"),
            _kexp("liver", "clinical"),  # 重复
            _kexp("liver", "functional"),
            _kexp("metabolic", "clinical"),
        ]}
    )
    with pytest.raises(ContractError):
        validate_knowledge(out, SUPPORTED_PAIRS, CITATION_REFS)


def test_knowledge_citation_refs_closed_set():
    out = KnowledgeOutput.model_validate(
        {"explanations": [
            _kexp("liver", "clinical", refs=[1, 99]),  # 99 不在快照闭集
            _kexp("liver", "functional"),
            _kexp("metabolic", "clinical"),
        ]}
    )
    with pytest.raises(ContractError):
        validate_knowledge(out, SUPPORTED_PAIRS, CITATION_REFS)


def test_knowledge_supported_requires_citations():
    out = KnowledgeOutput.model_validate(
        {"explanations": [
            _kexp("liver", "clinical", refs=[]),  # supported 无引用
            _kexp("liver", "functional"),
            _kexp("metabolic", "clinical"),
        ]}
    )
    with pytest.raises(ContractError):
        validate_knowledge(out, SUPPORTED_PAIRS, CITATION_REFS)


def test_knowledge_bad_dimension_enum_at_model_level():
    with pytest.raises(ValidationError):
        KnowledgeOutput.model_validate({"explanations": [_kexp("liver", "social")]})


# ---------------------------------------------------------------- 禁词（代码层红线）


def test_forbidden_words_rejected():
    for word in ("确诊", "概率", "治愈", "疗效保证", "必然"):
        with pytest.raises(ContractError):
            check_forbidden_texts(f"这段文字含有禁词{word}继续")
    check_forbidden_texts("正常表述不含禁词")  # 不抛


def test_forbidden_words_check_multiline_and_multiple_texts():
    with pytest.raises(ContractError):
        check_forbidden_texts("第一段正常", "第二段\n包含治愈字样")
