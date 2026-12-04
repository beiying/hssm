"""知识模式契约扩展与校验墙三条（Knowledge-evidence-mode 卡 A 批 3）。

契约：StateItem / RiskItem / InterventionCategory 加 citation_ids（默认空 → rule 模式
解析逐字不变）。墙三条仅在本段可见编号集传入时生效（rule 模式不传 = 现状逐字不变）：
①引用 ⊆ 本段可见闭集 ②有结论必有引用 ③无依据材料的系统不可下结论（只能 state=null）。
Prompt v2（模式无关）：依据只能引用上下文实际提供的编号；无依据取值写明。
"""
import pytest

from app.ai import prompts
from app.ai.contracts import (
    ContractError,
    DecisionOutput,
    EvidenceVisibility,
    InterventionCategory,
    RiskItem,
    StateItem,
    StateOutput,
    validate_decision,
    validate_state,
)

SYSTEMS = ("liver", "vascular", "gut", "metabolic", "immune",
           "endocrine", "nerve", "musculoskeletal")
RISK_WHITELIST = ["DLP", "HUA", "GLU"]

# 知识模式 State 段可见集：1-3 状态规则块（1 代谢专属，2/3 跨系统）、4-8 各系统文献；
# 9 = 风险规则块编号（存在于全局编号空间但 State 段不可见）；nerve 无任何依据
_VISIBLE = EvidenceVisibility(
    refs=frozenset({1, 2, 3, 4, 5, 6, 7, 8}),
    by_system={
        "liver": frozenset({2, 4}), "vascular": frozenset({2, 5}),
        "gut": frozenset({2, 6}), "metabolic": frozenset({1, 2, 3, 7}),
        "immune": frozenset({2, 8}), "endocrine": frozenset({2, 3}),
        "nerve": frozenset(), "musculoskeletal": frozenset({3}),
    },
)


def _state_out(**overrides) -> StateOutput:
    """八系统合法基线：有依据的系统下结论并引用，nerve 判无法评估；按 system 覆盖。"""
    base = {
        "liver": {"state": "stable", "citation_ids": [4]},
        "vascular": {"state": "stable", "citation_ids": [5]},
        "gut": {"state": "stable", "citation_ids": [6]},
        "metabolic": {"state": "subhealth", "citation_ids": [1, 7]},
        "immune": {"state": "stable", "citation_ids": [8]},
        "endocrine": {"state": "stable", "citation_ids": [2]},
        "nerve": {"state": None, "unassessed_reason": "no_rule_hit", "citation_ids": []},
        "musculoskeletal": {"state": "stable", "citation_ids": [3]},
    }
    base.update(overrides)
    return StateOutput.model_validate(
        {"systems": [{"system": s, **base[s]} for s in SYSTEMS]}
    )


def _decision_out(risk_cites: dict | None = None, iv_cites: dict | None = None) -> DecisionOutput:
    risk_cites = risk_cites or {c: [11] for c in RISK_WHITELIST}
    iv_cites = iv_cites or {c: [12] for c in
                            ("clinical", "lifestyle", "nutrition", "physical_recovery",
                             "precision_antiaging")}
    return DecisionOutput.model_validate({
        "risks": [
            {"risk_code": c, "status": "assessed", "level": "low", "explanation": "依据充分",
             "citation_ids": cites}
            for c, cites in risk_cites.items()
        ],
        "interventions": [
            {"category": c, "status": "recommended", "citation_ids": cites,
             "items": [{"title": "建议", "content": "内容", "reason": "理由", "priority": "recommended"}]}
            for c, cites in iv_cites.items()
        ],
    })


_DECISION_VISIBLE = EvidenceVisibility(
    refs=frozenset({11, 12, 13}), by_system={}
)


# ---------------------------------------------------------------- 契约字段


def test_items_accept_citation_ids_default_empty():
    assert StateItem(system="liver").citation_ids == []
    assert RiskItem(risk_code="DLP", status="assessed", level="low", explanation="x").citation_ids == []
    assert InterventionCategory(category="clinical", status="no_recommendation",
                                empty_reason="no_match").citation_ids == []
    assert StateItem(system="liver", citation_ids=[3, 1]).citation_ids == [3, 1]


# ---------------------------------------------------------------- rule 模式：不传可见集 = 逐字不变


def test_rule_mode_wall_ignores_citation_rules_without_visibility():
    out = StateOutput.model_validate({"systems": [
        {"system": s, "state": "stable"} for s in SYSTEMS  # 有结论零引用：rule 模式合法
    ]})
    validate_state(out, set())  # 不抛
    validate_decision(_decision_out(risk_cites={c: [] for c in RISK_WHITELIST},
                                    iv_cites={c: [] for c in
                                              ("clinical", "lifestyle", "nutrition",
                                               "physical_recovery", "precision_antiaging")}),
                      RISK_WHITELIST, set())  # 不抛


# ---------------------------------------------------------------- State 段墙三条


def test_state_valid_with_citations_passes():
    validate_state(_state_out(), set(), visible=_VISIBLE)  # 不抛


def test_state_rejects_citation_outside_visible_set():
    out = _state_out(metabolic={"state": "subhealth", "citation_ids": [1, 99]})
    with pytest.raises(ContractError) as exc:
        validate_state(out, set(), visible=_VISIBLE)
    assert any("99" in issue and "可见" in issue for issue in exc.value.issues)


def test_state_rejects_citing_stage_invisible_rule_block():
    """风险规则块（编号 9）在全局编号空间存在，但 State 段不可见 → 拒。"""
    out = _state_out(metabolic={"state": "subhealth", "citation_ids": [1, 9]})
    with pytest.raises(ContractError) as exc:
        validate_state(out, set(), visible=_VISIBLE)
    assert any("9" in issue for issue in exc.value.issues)
    assert not any("1" in issue.replace("9", "") for issue in exc.value.issues)  # 1 合法不报


def test_state_rejects_conclusion_without_citation():
    out = _state_out(liver={"state": "stable", "citation_ids": []})
    with pytest.raises(ContractError) as exc:
        validate_state(out, set(), visible=_VISIBLE)
    assert any("liver" in issue and "引用" in issue for issue in exc.value.issues)


def test_state_rejects_conclusion_for_system_without_evidence():
    """nerve 无任何可见依据，却引用了别的系统的文献下结论 → 拒（无依据系统不可下结论）。"""
    out = _state_out(nerve={"state": "stable", "citation_ids": [4]})
    with pytest.raises(ContractError) as exc:
        validate_state(out, set(), visible=_VISIBLE)
    assert any("nerve" in issue and "无法评估" in issue for issue in exc.value.issues)


def test_state_null_without_citation_passes_under_visibility():
    validate_state(_state_out(liver={"state": None, "unassessed_reason": "no_rule_hit",
                                     "citation_ids": []}),
                   set(), visible=_VISIBLE)  # 不抛


# ---------------------------------------------------------------- Decision 段墙


def test_decision_valid_with_citations_passes():
    validate_decision(_decision_out(), RISK_WHITELIST, set(), visible=_DECISION_VISIBLE)


def test_decision_rejects_assessed_risk_without_citation():
    with pytest.raises(ContractError) as exc:
        validate_decision(_decision_out(risk_cites={"DLP": [], "HUA": [11], "GLU": [11]}),
                          RISK_WHITELIST, set(), visible=_DECISION_VISIBLE)
    assert any("DLP" in issue and "引用" in issue for issue in exc.value.issues)


def test_decision_rejects_recommended_category_without_citation():
    with pytest.raises(ContractError) as exc:
        validate_decision(_decision_out(iv_cites={"clinical": [], "lifestyle": [12],
                                                  "nutrition": [12], "physical_recovery": [12],
                                                  "precision_antiaging": [12]}),
                          RISK_WHITELIST, set(), visible=_DECISION_VISIBLE)
    assert any("clinical" in issue and "引用" in issue for issue in exc.value.issues)


def test_decision_rejects_citation_outside_visible_set():
    with pytest.raises(ContractError):
        validate_decision(_decision_out(risk_cites={"DLP": [1], "HUA": [11], "GLU": [11]}),
                          RISK_WHITELIST, set(), visible=_DECISION_VISIBLE)


def test_decision_rejections_without_citation_pass_under_visibility():
    out = DecisionOutput.model_validate({
        "risks": [{"risk_code": c, "status": "evidence_insufficient", "level": None,
                   "explanation": "依据不足", "citation_ids": []} for c in RISK_WHITELIST],
        "interventions": [
            {"category": c, "status": "no_recommendation", "empty_reason": "no_match",
             "citation_ids": []}
            for c in ("clinical", "lifestyle", "nutrition", "physical_recovery",
                      "precision_antiaging")
        ],
    })
    validate_decision(out, RISK_WHITELIST, set(), visible=_DECISION_VISIBLE)  # 不抛


# ---------------------------------------------------------------- Prompt 文本（代码默认；卡 C 后为 v3）


def test_current_system_prompts_are_mode_agnostic_and_mention_citations():
    """代码默认三段 system（卡 C 起 v3）：模式无关且提及 citation_ids；
    v2 冻结文本与 v3 的差异约束见 test_prompt_v3。"""
    for text in (prompts.FULL_STATE_SYSTEM, prompts.FULL_DECISION_SYSTEM,
                 prompts.FULL_KNOWLEDGE_SYSTEM):
        assert "citation_ids" in text
        assert "装载规则码闭集" not in text  # 旧措辞（规则语料模式专属）不再出现
        assert "rule_corpus" not in text and "knowledge_only" not in text  # 模式无关
    assert "no_rule_hit" in prompts.FULL_STATE_SYSTEM
    assert "evidence_insufficient" in prompts.FULL_DECISION_SYSTEM
    assert "no_match" in prompts.FULL_DECISION_SYSTEM
    assert "依据材料" in prompts.FULL_KNOWLEDGE_SYSTEM


def test_v1_prompts_frozen_and_differ_from_current():
    """v1 冻结文本（迁移种子专用）与当前代码默认（v3）逐 key 不同；user 模板不变。"""
    for key in ("full_analysis_state_system", "full_analysis_decision_system",
                "full_analysis_knowledge_system"):
        assert prompts.FULL_PROMPTS_V1[key] != prompts.FULL_PROMPTS[key]
    for key in ("full_analysis_state_user", "full_analysis_decision_user",
                "full_analysis_knowledge_user"):
        assert prompts.FULL_PROMPTS_V1[key] == prompts.FULL_PROMPTS[key] == "{{context_json}}"
    assert prompts.FULL_SYSTEM_PROMPTS.keys() == {
        "full_analysis_state_system", "full_analysis_decision_system",
        "full_analysis_knowledge_system",
    }
