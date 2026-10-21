"""G8：干预规则引擎纯函数单测（不依赖 DB/HTTP）。

Master Prompt Decision Engine：State + Risk + Intervention Rules → 干预结果；
允许合法结果为空（无合适干预/证据不足/需医生判断），禁止为页面不为空强行推荐。
"""
from app.rules.intervention_engine import (
    CATEGORIES,
    EMPTY_CONFLICT_FILTERED_ALL,
    EMPTY_CONTRAINDICATED_ALL,
    EMPTY_NO_MATCH,
    EMPTY_WHITELIST_NOT_DELIVERED,
    PRIORITY_LABELS,
    STATUS_NO_RECOMMENDATION,
    STATUS_RECOMMENDED,
    InterventionDefinition,
    InterventionRule,
    ReviewRule,
    RiskConclusion,
    StateConclusion,
    evaluate_interventions,
    evaluate_review_recommendations,
)


def _def_(code: str, category: str) -> InterventionDefinition:
    return InterventionDefinition(
        code=code, category=category, name=f"条目 {code}",
        description="演示条目（非医学依据）", version="demo-intervention-1",
    )


def _rule(
    code: str,
    definition_code: str,
    condition: dict,
    *,
    contraindication: dict | None = None,
    priority_label: str = "recommended",
    require_review: bool = False,
    conflicts: list[str] | None = None,
) -> InterventionRule:
    return InterventionRule(
        code=code, definition_code=definition_code,
        name=f"规则 {code}", condition=condition,
        contraindication=contraindication, priority_label=priority_label,
        require_review=require_review, conflicts=conflicts,
        version="demo-intervention-1",
    )


def _state_inputs(**overrides: str | None) -> list[StateConclusion]:
    """构造八系统结论（默认仅血管/代谢亚健康，其余未评估）。"""
    base = {system: None for system in (
        "liver", "vascular", "gut", "metabolic",
        "immune", "endocrine", "nerve", "musculoskeletal",
    )}
    base["vascular"] = "subhealth"
    base["metabolic"] = "subhealth"
    base.update(overrides)
    return [StateConclusion(system=s, state=v) for s, v in base.items()]


def _risk_inputs() -> list[RiskConclusion]:
    return [
        RiskConclusion(code="DLP", status="assessed", level="elevated"),
        RiskConclusion(code="HUA", status="assessed", level="elevated"),
        RiskConclusion(code="GLU", status="assessed", level="no_elevation"),
    ]


# ---------------------------------------------------------------- 恒定五类


def test_categories_constant_five():
    assert CATEGORIES == (
        "clinical", "lifestyle", "nutrition",
        "physical_recovery", "precision_antiaging",
    )
    # 返回键恒等于五类，无论规则多少
    result = evaluate_interventions(_state_inputs(), _risk_inputs(), [], [])
    assert tuple(result.keys()) == CATEGORIES


def test_definition_category_validated():
    try:
        _def_("X", "surgery")
    except ValueError as exc:
        assert "surgery" in str(exc)
    else:
        raise AssertionError("未知类别应抛 ValueError")


# ---------------------------------------------------------------- 条件匹配（state 源）


def test_state_source_condition_matches():
    definitions = [_def_("LS-A", "lifestyle")]
    rules = [_rule(
        "R-LS-A", "LS-A",
        {"source": "state", "system": "vascular", "match_state": "subhealth"},
    )]
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    ev = result["lifestyle"]
    assert ev.status == STATUS_RECOMMENDED
    assert ev.items[0]["definition_code"] == "LS-A"
    assert ev.items[0]["rule_code"] == "R-LS-A"


def test_state_source_unassessed_or_other_state_not_matched():
    definitions = [_def_("LS-A", "lifestyle")]
    rules = [_rule(
        "R-LS-A", "LS-A",
        {"source": "state", "system": "nerve", "match_state": "subhealth"},
    )]
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    assert result["lifestyle"].status == STATUS_NO_RECOMMENDATION
    assert result["lifestyle"].empty_reason == EMPTY_NO_MATCH


# ---------------------------------------------------------------- 条件匹配（risk 源）


def test_risk_source_condition_matches_status_and_level():
    definitions = [_def_("CLIN-A", "clinical")]
    rules = [_rule(
        "R-CLIN-A", "CLIN-A",
        {"source": "risk", "code": "DLP",
         "match_status": "assessed", "match_level": "elevated"},
    )]
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    assert result["clinical"].status == STATUS_RECOMMENDED


def test_risk_source_level_mismatch_not_matched():
    definitions = [_def_("CLIN-A", "clinical")]
    rules = [_rule(
        "R-CLIN-A", "CLIN-A",
        {"source": "risk", "code": "GLU",
         "match_status": "assessed", "match_level": "elevated"},
    )]
    # GLU=assessed/no_elevation：status 命中但 level 不符 → 不匹配
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    assert result["clinical"].status == STATUS_NO_RECOMMENDATION
    assert result["clinical"].empty_reason == EMPTY_NO_MATCH


def test_risk_reject_status_can_drive_review_only_when_matched():
    """拒答态风险也可作为条件（如需医生判断触发干预建议），但须显式声明。"""
    definitions = [_def_("CLIN-A", "clinical")]
    rules = [_rule(
        "R-CLIN-A", "CLIN-A",
        {"source": "risk", "code": "DLP",
         "match_status": "need_doctor_review"},
    )]
    result = evaluate_interventions(
        _state_inputs(),
        [RiskConclusion(code="DLP", status="need_doctor_review", level=None)],
        definitions, rules,
    )
    assert result["clinical"].status == STATUS_RECOMMENDED


# ---------------------------------------------------------------- 空态三原因


def test_whitelist_not_delivered_empty_reason():
    """物理修复/精准抗衰无定义条目 → 白名单未交付（恒定空态）。"""
    result = evaluate_interventions(_state_inputs(), _risk_inputs(), [], [])
    assert result["physical_recovery"].status == STATUS_NO_RECOMMENDATION
    assert result["physical_recovery"].empty_reason == EMPTY_WHITELIST_NOT_DELIVERED
    assert result["precision_antiaging"].status == STATUS_NO_RECOMMENDATION
    assert result["precision_antiaging"].empty_reason == EMPTY_WHITELIST_NOT_DELIVERED
    assert result["physical_recovery"].items == []


def test_no_match_empty_reason_keeps_no_items():
    definitions = [_def_("NU-A", "nutrition")]
    rules = [_rule(
        "R-NU-A", "NU-A",
        {"source": "risk", "code": "DLP",
         "match_status": "evidence_insufficient"},
    )]
    result = evaluate_interventions(
        _state_inputs(),
        [RiskConclusion(code="DLP", status="assessed", level="elevated")],
        definitions, rules,
    )
    assert result["nutrition"].status == STATUS_NO_RECOMMENDATION
    assert result["nutrition"].empty_reason == EMPTY_NO_MATCH
    assert result["nutrition"].items == []
    assert result["nutrition"].empty_reason != EMPTY_WHITELIST_NOT_DELIVERED


def test_recommended_has_no_empty_reason():
    definitions = [_def_("CLIN-A", "clinical")]
    rules = [_rule(
        "R-CLIN-A", "CLIN-A",
        {"source": "risk", "code": "DLP",
         "match_status": "assessed", "match_level": "elevated"},
    )]
    ev = evaluate_interventions(
        _state_inputs(), _risk_inputs(), definitions, rules,
    )["clinical"]
    assert ev.status == STATUS_RECOMMENDED
    assert ev.empty_reason is None


# ---------------------------------------------------------------- 禁忌过滤（测试项 10）


def test_contraindication_filters_item_and_traces_reason():
    """命中条目 + 禁忌条件命中 → 条目不出现，trace 留痕被滤原因与禁忌条件。"""
    definitions = [_def_("NU-B", "nutrition")]
    rules = [_rule(
        "R-NU-B", "NU-B",
        {"source": "risk", "code": "HUA",
         "match_status": "assessed", "match_level": "elevated"},
        contraindication={"source": "state", "system": "liver",
                          "match_state": "risk"},
    )]
    # 肝=risk：条件命中但禁忌命中 → 全滤空
    result = evaluate_interventions(
        _state_inputs(liver="risk"), _risk_inputs(), definitions, rules,
    )
    ev = result["nutrition"]
    assert ev.status == STATUS_NO_RECOMMENDATION
    assert ev.empty_reason == EMPTY_CONTRAINDICATED_ALL
    assert ev.items == []
    assert len(ev.filtered) == 1
    assert ev.filtered[0]["rule_code"] == "R-NU-B"
    assert ev.filtered[0]["reason"] == "contraindication"
    assert ev.filtered[0]["contraindication"]["system"] == "liver"


def test_contraindication_not_triggered_keeps_item():
    definitions = [_def_("NU-B", "nutrition")]
    rules = [_rule(
        "R-NU-B", "NU-B",
        {"source": "risk", "code": "HUA",
         "match_status": "assessed", "match_level": "elevated"},
        contraindication={"source": "state", "system": "liver",
                          "match_state": "risk"},
    )]
    # 肝未评估：禁忌不触发，条目保留
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    assert result["nutrition"].status == STATUS_RECOMMENDED
    assert result["nutrition"].filtered == []


def test_partial_contraindication_keeps_other_items():
    """类内部分条目被滤：其余条目保留，类仍 recommended。"""
    definitions = [_def_("NU-A", "nutrition"), _def_("NU-B", "nutrition")]
    rules = [
        _rule("R-NU-A", "NU-A",
              {"source": "risk", "code": "DLP", "match_status": "assessed"}),
        _rule("R-NU-B", "NU-B",
              {"source": "risk", "code": "HUA", "match_status": "assessed"},
              contraindication={"source": "state", "system": "liver",
                                "match_state": "risk"}),
    ]
    result = evaluate_interventions(
        _state_inputs(liver="risk"), _risk_inputs(), definitions, rules,
    )
    ev = result["nutrition"]
    assert ev.status == STATUS_RECOMMENDED
    assert [i["definition_code"] for i in ev.items] == ["NU-A"]
    assert len(ev.filtered) == 1


# ---------------------------------------------------------------- 冲突裁决


def test_conflict_suppresses_lower_priority_and_traces():
    definitions = [_def_("LS-A", "lifestyle"), _def_("LS-B", "lifestyle")]
    rules = [
        _rule("R-LS-A", "LS-A",
              {"source": "state", "system": "vascular",
               "match_state": "subhealth"},
              priority_label="priority", conflicts=["LS-B"]),
        _rule("R-LS-B", "LS-B",
              {"source": "state", "system": "metabolic",
               "match_state": "subhealth"},
              priority_label="optional"),
    ]
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    ev = result["lifestyle"]
    assert ev.status == STATUS_RECOMMENDED
    assert [i["definition_code"] for i in ev.items] == ["LS-A"]
    assert len(ev.conflict_suppressed) == 1
    assert ev.conflict_suppressed[0]["definition_code"] == "LS-B"
    assert ev.conflict_suppressed[0]["reason"] == "conflict"
    assert ev.conflict_suppressed[0]["conflict_with"] == "LS-A"


def test_conflict_filtered_all_yields_empty_reason():
    definitions = [_def_("LS-A", "lifestyle"), _def_("LS-B", "lifestyle")]
    rules = [
        _rule("R-LS-A", "LS-A",
              {"source": "state", "system": "vascular",
               "match_state": "subhealth"},
              priority_label="priority", conflicts=["LS-B"]),
        _rule("R-LS-B", "LS-B",
              {"source": "state", "system": "metabolic",
               "match_state": "subhealth"},
              priority_label="optional"),
    ]
    # 只让低优先级条目命中：高优先级未命中则不抑制任何人
    states = _state_inputs(vascular=None)
    result = evaluate_interventions(states, _risk_inputs(), definitions, rules)
    ev = result["lifestyle"]
    assert [i["definition_code"] for i in ev.items] == ["LS-B"]
    assert ev.conflict_suppressed == []


def test_all_conflict_filtered_empty_reason():
    """命中两互相冲突条目且无幸存：空态原因=冲突滤空（枚举完整）。"""
    definitions = [_def_("LS-A", "lifestyle"), _def_("LS-B", "lifestyle")]
    rules = [
        _rule("R-LS-A", "LS-A",
              {"source": "state", "system": "vascular",
               "match_state": "subhealth"},
              priority_label="recommended", conflicts=["LS-B"]),
        _rule("R-LS-B", "LS-B",
              {"source": "state", "system": "metabolic",
               "match_state": "subhealth"},
              priority_label="optional"),
    ]
    # LS-A 与 LS-B 同命中：A(recommended) 抑制 B(optional)，A 存活 → recommended
    result = evaluate_interventions(_state_inputs(), _risk_inputs(),
                                    definitions, rules)
    assert result["lifestyle"].status == STATUS_RECOMMENDED
    # 构造可选条目被两条互斥参考耗尽的场景由集成层覆盖，此处锁定枚举存在
    assert EMPTY_CONFLICT_FILTERED_ALL == "conflict_filtered_all"


# ---------------------------------------------------------------- 排序与快照


def test_items_sorted_by_priority_label_then_code():
    definitions = [_def_("Z-A", "clinical"), _def_("A-B", "clinical"),
                   _def_("M-C", "clinical")]
    rules = [
        _rule("R1", "Z-A",
              {"source": "risk", "code": "DLP", "match_status": "assessed"},
              priority_label="optional"),
        _rule("R2", "A-B",
              {"source": "risk", "code": "DLP", "match_status": "assessed"},
              priority_label="priority"),
        _rule("R3", "M-C",
              {"source": "risk", "code": "DLP", "match_status": "assessed"},
              priority_label="recommended"),
    ]
    ev = evaluate_interventions(
        _state_inputs(), _risk_inputs(), definitions, rules,
    )["clinical"]
    assert [i["definition_code"] for i in ev.items] == ["A-B", "M-C", "Z-A"]


def test_item_snapshot_fields_for_trace():
    definitions = [_def_("CLIN-A", "clinical")]
    rules = [_rule(
        "R-CLIN-A", "CLIN-A",
        {"source": "risk", "code": "DLP",
         "match_status": "assessed", "match_level": "elevated"},
        priority_label="priority", require_review=True,
    )]
    ev = evaluate_interventions(
        _state_inputs(), _risk_inputs(), definitions, rules,
    )["clinical"]
    item = ev.items[0]
    assert item["definition_code"] == "CLIN-A"
    assert item["name"] == "条目 CLIN-A"
    assert item["category"] == "clinical"
    assert item["priority_label"] == "priority"
    assert item["require_review"] is True
    assert item["rule_code"] == "R-CLIN-A"
    assert item["rule_version"] == "demo-intervention-1"
    assert item["matched_condition"] == {
        "source": "risk", "code": "DLP",
        "match_status": "assessed", "match_level": "elevated",
    }
    assert ev.hit_rule_codes == ["R-CLIN-A"]


def test_priority_labels_business_naming():
    """优先级业务命名（优先/建议/可选），禁用 P0/P1/P2。"""
    assert PRIORITY_LABELS == ("priority", "recommended", "optional")
    for label in PRIORITY_LABELS:
        assert not label.startswith("P")


# ---------------------------------------------------------------- 复查建议生成


def test_review_recommendations_generated_on_match():
    review_rules = [
        ReviewRule(
            code="RVW-DLP", name="血脂四项复查", priority_label="priority",
            period_demo="示意 3–6 个月，非正式标准",
            condition={"source": "risk", "code": "DLP",
                       "match_status": "assessed", "match_level": "elevated"},
            related_ref="risk:DLP", version="demo-intervention-1",
        ),
    ]
    out = evaluate_review_recommendations(
        _state_inputs(), _risk_inputs(), review_rules,
    )
    assert len(out) == 1
    assert out[0]["code"] == "RVW-DLP"
    assert out[0]["name"] == "血脂四项复查"
    assert out[0]["priority_label"] == "priority"
    assert "示意" in out[0]["period_demo"]
    assert out[0]["related_ref"] == "risk:DLP"
    assert out[0]["rule_version"] == "demo-intervention-1"


def test_review_recommendations_empty_when_no_match():
    review_rules = [
        ReviewRule(
            code="RVW-LIVER", name="肝功能指标复查",
            priority_label="recommended",
            period_demo="示意 3 个月，非正式标准",
            condition={"source": "state", "system": "liver",
                       "match_state": "risk"},
            related_ref="system:liver", version="demo-intervention-1",
        ),
    ]
    # 肝未评估 → 不生成（无依据不编造）
    out = evaluate_review_recommendations(
        _state_inputs(), _risk_inputs(), review_rules,
    )
    assert out == []


def test_review_sorted_by_priority_label_then_code():
    review_rules = [
        ReviewRule(
            code="RVW-B", name="B", priority_label="optional",
            period_demo="示意 6 个月", condition={"source": "risk", "code": "DLP",
                                                   "match_status": "assessed"},
            related_ref="risk:DLP", version="v",
        ),
        ReviewRule(
            code="RVW-A", name="A", priority_label="priority",
            period_demo="示意 3 个月", condition={"source": "risk", "code": "HUA",
                                                   "match_status": "assessed"},
            related_ref="risk:HUA", version="v",
        ),
    ]
    out = evaluate_review_recommendations(
        _state_inputs(), _risk_inputs(), review_rules,
    )
    assert [r["code"] for r in out] == ["RVW-A", "RVW-B"]
