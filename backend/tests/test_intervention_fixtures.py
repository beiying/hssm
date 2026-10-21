"""G8：干预演示夹具完整性（三类 2/4/2 + 两类零条目 + 1 条禁忌 + 复查 2 条）。"""
from app.rules.fixtures import intervention_rules as fixtures
from app.rules.intervention_engine import (
    EMPTY_WHITELIST_NOT_DELIVERED,
    STATUS_RECOMMENDED,
    InterventionDefinition,
    InterventionRule,
    PRIORITY_LABELS,
    ReviewRule,
    RiskConclusion,
    StateConclusion,
    evaluate_interventions,
    evaluate_review_recommendations,
)

RULE_SET_VERSION = fixtures.RULE_SET_VERSION


def _category_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for d in fixtures.DEFINITIONS:
        counts[d["category"]] = counts.get(d["category"], 0) + 1
    return counts


def test_three_demo_categories_with_confirmed_item_counts():
    """前置决定：临床 2 / 生活方式 4 / 营养 2；物理修复/精准抗衰零条目。"""
    counts = _category_counts()
    assert counts.get("clinical") == 2
    assert counts.get("lifestyle") == 4
    assert counts.get("nutrition") == 2
    assert "physical_recovery" not in counts
    assert "precision_antiaging" not in counts


def test_definitions_all_demo_and_versioned():
    for d in fixtures.DEFINITIONS:
        assert d["version"] == RULE_SET_VERSION
        assert "演示" in d["description"]


def test_rules_all_demo_with_business_priority_labels():
    for e in fixtures.ENTRIES:
        assert e["version"] == RULE_SET_VERSION
        assert e["priority_label"] in PRIORITY_LABELS
        assert not e["priority_label"].startswith("P")
        assert isinstance(e["require_review"], bool)


def test_fixture_entries_construct_engine_inputs_cleanly():
    """夹具数据可无损构造引擎输入（condition/contraindication 结构合法）。"""
    for e in fixtures.ENTRIES:
        InterventionRule(
            code=e["code"], definition_code=e["definition"],
            name=e["name"], condition=e["condition"],
            contraindication=e.get("contraindication"),
            priority_label=e["priority_label"],
            require_review=e["require_review"],
            conflicts=e.get("conflicts"),
            version=e["version"],
        )
    for d in fixtures.DEFINITIONS:
        InterventionDefinition(
            code=d["code"], category=d["category"], name=d["name"],
            description=d["description"], version=d["version"],
        )


def test_exactly_one_contraindication_demo():
    """演示禁忌规则恰好 1 条：肝系统=risk 时过滤某营养条目（测试项 10）。"""
    with_contra = [e for e in fixtures.ENTRIES if e.get("contraindication")]
    assert len(with_contra) == 1
    rule = with_contra[0]
    assert rule["definition"].startswith("NUT-")
    assert rule["contraindication"] == {
        "source": "state", "system": "liver", "match_state": "risk",
    }


def test_clinical_rules_require_doctor_review():
    """临床干预采用更严格规则：全部要求人工审核（PRD 11.1）。"""
    clinical_defs = {d["code"] for d in fixtures.DEFINITIONS
                     if d["category"] == "clinical"}
    clinical_rules = [e for e in fixtures.ENTRIES
                      if e["definition"] in clinical_defs]
    assert clinical_rules
    assert all(e["require_review"] for e in clinical_rules)


def test_review_entries_demo_periods_and_refs():
    assert len(fixtures.REVIEW_ENTRIES) == 2
    for e in fixtures.REVIEW_ENTRIES:
        assert "示意" in e["period_demo"]
        assert "非正式标准" in e["period_demo"]
        assert e["related_ref"].startswith(("risk:", "system:"))
        assert e["priority_label"] in PRIORITY_LABELS
        ReviewRule(
            code=e["code"], name=e["name"], priority_label=e["priority_label"],
            period_demo=e["period_demo"], condition=e["condition"],
            related_ref=e["related_ref"], version=e["version"],
        )


# ---------------------------------------------------------------- case 3 口径全链路


def _case3_states() -> list[StateConclusion]:
    base = {system: None for system in (
        "liver", "vascular", "gut", "metabolic",
        "immune", "endocrine", "nerve", "musculoskeletal",
    )}
    base["vascular"] = "subhealth"
    base["metabolic"] = "subhealth"
    return [StateConclusion(system=s, state=v) for s, v in base.items()]


def _case3_risks() -> list[RiskConclusion]:
    return [
        RiskConclusion(code="DLP", status="assessed", level="elevated"),
        RiskConclusion(code="HUA", status="assessed", level="elevated"),
        RiskConclusion(code="GLU", status="assessed", level="no_elevation"),
    ]


def test_case3_like_input_recommends_three_categories():
    """dev 库 case 3 口径（血管/代谢亚健康 + DLP/HUA 升高）：三类 recommended
    2/4/2 条，物理修复/精准抗衰恒空态（白名单未交付）。"""
    definitions = [
        InterventionDefinition(
            code=d["code"], category=d["category"], name=d["name"],
            description=d["description"], version=d["version"],
        )
        for d in fixtures.DEFINITIONS
    ]
    rules = [
        InterventionRule(
            code=e["code"], definition_code=e["definition"], name=e["name"],
            condition=e["condition"],
            contraindication=e.get("contraindication"),
            priority_label=e["priority_label"],
            require_review=e["require_review"], conflicts=e.get("conflicts"),
            version=e["version"],
        )
        for e in fixtures.ENTRIES
    ]
    result = evaluate_interventions(_case3_states(), _case3_risks(),
                                    definitions, rules)
    by_category = {
        ev.category: ev for ev in result.values()
    }
    assert by_category["clinical"].status == STATUS_RECOMMENDED
    assert len(by_category["clinical"].items) == 2
    assert by_category["lifestyle"].status == STATUS_RECOMMENDED
    assert len(by_category["lifestyle"].items) == 4
    assert by_category["nutrition"].status == STATUS_RECOMMENDED
    assert len(by_category["nutrition"].items) == 2
    assert by_category["nutrition"].filtered == []  # 肝未评估：禁忌不触发
    assert by_category["physical_recovery"].empty_reason == EMPTY_WHITELIST_NOT_DELIVERED
    assert by_category["precision_antiaging"].empty_reason == EMPTY_WHITELIST_NOT_DELIVERED


def test_case3_like_input_generates_two_review_recommendations():
    review_rules = [
        ReviewRule(
            code=e["code"], name=e["name"],
            priority_label=e["priority_label"], period_demo=e["period_demo"],
            condition=e["condition"], related_ref=e["related_ref"],
            version=e["version"],
        )
        for e in fixtures.REVIEW_ENTRIES
    ]
    out = evaluate_review_recommendations(
        _case3_states(), _case3_risks(), review_rules
    )
    assert len(out) == 2
    assert all(r["related_ref"] in ("risk:DLP", "risk:HUA") for r in out)
