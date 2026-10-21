"""Intervention 规则引擎（G8）：纯函数实现，与 State/Risk 引擎（G4/G7）同构。

Master Prompt Decision Engine：State + Risk + Intervention Rules → 干预结果，
规则优先、LLM 不参与；「无合适干预 / 证据不足 / 需医生判断」为合法输出，
禁止为页面不为空而强行推荐（PRD 11.2）。
输入为已批准链路产生的结构化结论（八系统状态 + 白名单风险），
本模块不依赖 DB/HTTP，可独立单测；规则内容与执行引擎完全分离，
D07 交付后仅替换规则数据。
"""
from dataclasses import dataclass, field
from typing import Any

from app.rules.engine import SYSTEMS

# ---------------------------------------------------------------- 恒定五类（PRD 11.1）

CATEGORIES = (
    "clinical",  # 临床干预
    "lifestyle",  # 生活方式
    "nutrition",  # 营养补充
    "physical_recovery",  # 物理修复
    "precision_antiaging",  # 精准抗衰
)

CATEGORY_LABELS = {
    "clinical": "临床干预",
    "lifestyle": "生活方式",
    "nutrition": "营养补充",
    "physical_recovery": "物理修复",
    "precision_antiaging": "精准抗衰",
}

# 优先级业务命名（优先/建议/可选），禁用 P0/P1/P2；序越小越高
PRIORITY_LABELS = ("priority", "recommended", "optional")
PRIORITY_DISPLAY = {
    "priority": "优先",
    "recommended": "建议",
    "optional": "可选",
}

# ---------------------------------------------------------------- 状态与空态原因

STATUS_RECOMMENDED = "recommended"  # ≥1 条目命中且未被禁忌/冲突滤空
STATUS_NO_RECOMMENDATION = "no_recommendation"  # 合法空态（附原因）

# 空态原因（文案固定）：无依据 / 禁忌全滤 / 冲突滤空 / 白名单未交付
EMPTY_NO_MATCH = "no_match"
EMPTY_CONTRAINDICATED_ALL = "contraindicated_all"
EMPTY_CONFLICT_FILTERED_ALL = "conflict_filtered_all"
EMPTY_WHITELIST_NOT_DELIVERED = "whitelist_not_delivered"
EMPTY_REASONS = (
    EMPTY_NO_MATCH,
    EMPTY_CONTRAINDICATED_ALL,
    EMPTY_CONFLICT_FILTERED_ALL,
    EMPTY_WHITELIST_NOT_DELIVERED,
)

_PRIORITY_ORDER = {label: index for index, label in enumerate(PRIORITY_LABELS)}

_CONDITION_SOURCES = ("state", "risk")


# ---------------------------------------------------------------- 引擎输入


@dataclass(frozen=True)
class StateConclusion:
    """单系统结构化结论（来自 SystemStateResult.algorithm_state；None=未评估）。"""

    system: str
    state: str | None

    def __post_init__(self) -> None:
        if self.system not in SYSTEMS:
            raise ValueError(f"未知系统：{self.system}")


@dataclass(frozen=True)
class RiskConclusion:
    """单类别风险结构化结论（来自 RiskResult；拒答态 level=None）。"""

    code: str
    status: str
    level: str | None


@dataclass(frozen=True)
class InterventionDefinition:
    """干预条目（五类之一；物理修复/精准抗衰无批准白名单时零条目）。"""

    code: str
    category: str
    name: str
    description: str
    version: str

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise ValueError(f"未知干预类别：{self.category}")


def _validate_condition(condition: dict[str, Any], where: str) -> None:
    source = condition.get("source")
    if source not in _CONDITION_SOURCES:
        raise ValueError(f"{where}：condition.source 必须为 state/risk")
    if source == "state":
        if condition.get("system") not in SYSTEMS:
            raise ValueError(f"{where}：condition.system 非法")
        if not condition.get("match_state"):
            raise ValueError(f"{where}：condition.match_state 必填")
    else:
        if not condition.get("code"):
            raise ValueError(f"{where}：condition.code 必填")
        if not condition.get("match_status"):
            raise ValueError(f"{where}：condition.match_status 必填")


@dataclass(frozen=True)
class InterventionRule:
    """一条干预规则：condition 命中→推荐条目；contraindication 命中→过滤。

    condition/contraindication 同构 JSONB：
    {"source":"state","system":系统,"match_state":状态} 或
    {"source":"risk","code":类别码,"match_status":状态[,"match_level":等级]}。
    conflicts 为条目互斥（引用条目 code 列表）：高优先级条目抑制低优先级条目。
    """

    code: str
    definition_code: str
    name: str
    condition: dict[str, Any]
    contraindication: dict[str, Any] | None = None
    priority_label: str = "recommended"
    require_review: bool = False
    conflicts: list[str] | None = None
    version: str = "1"

    def __post_init__(self) -> None:
        if self.priority_label not in PRIORITY_LABELS:
            raise ValueError(f"未知优先级：{self.priority_label}（业务命名，禁 P0/P1/P2）")
        _validate_condition(self.condition, f"规则 {self.code}")
        if self.contraindication is not None:
            _validate_condition(self.contraindication, f"规则 {self.code} 禁忌")


@dataclass(frozen=True)
class ReviewRule:
    """复查建议规则（PRD 11.3：周期数字为演示示意，规则库待 D07 交付）。"""

    code: str
    name: str
    priority_label: str
    period_demo: str
    condition: dict[str, Any]
    related_ref: str  # "risk:DLP" 或 "system:vascular"
    version: str = "1"

    def __post_init__(self) -> None:
        if self.priority_label not in PRIORITY_LABELS:
            raise ValueError(f"未知优先级：{self.priority_label}")
        _validate_condition(self.condition, f"复查规则 {self.code}")
        if not (self.related_ref.startswith("risk:")
                or self.related_ref.startswith("system:")):
            raise ValueError(f"复查规则 {self.code}：related_ref 须为 risk:/system: 前缀")


@dataclass
class CategoryEvaluation:
    """单类裁决结果 + 完整追溯（条件匹配→禁忌过滤→冲突裁决→空态原因）。"""

    category: str
    status: str | None = None
    empty_reason: str | None = None
    items: list[dict[str, Any]] = field(default_factory=list)
    filtered: list[dict[str, Any]] = field(default_factory=list)
    conflict_suppressed: list[dict[str, Any]] = field(default_factory=list)
    hit_rule_codes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 条件匹配


def _condition_matches(
    condition: dict[str, Any],
    states: dict[str, StateConclusion],
    risks: dict[str, RiskConclusion],
) -> bool:
    source = condition.get("source")
    if source == "state":
        conclusion = states.get(str(condition.get("system")))
        return (
            conclusion is not None
            and conclusion.state is not None
            and conclusion.state == condition.get("match_state")
        )
    if source == "risk":
        conclusion = risks.get(str(condition.get("code")))
        if conclusion is None or conclusion.status != condition.get("match_status"):
            return False
        expected_level = condition.get("match_level")
        return expected_level is None or conclusion.level == expected_level
    return False


def _condition_text(condition: dict[str, Any]) -> str:
    if condition.get("source") == "state":
        return f"{condition.get('system')} 系统状态 = {condition.get('match_state')}"
    level = condition.get("match_level")
    level_text = f" 且等级 = {level}" if level else ""
    return (f"风险 {condition.get('code')} 状态 = "
            f"{condition.get('match_status')}{level_text}")


# ---------------------------------------------------------------- 干预评估


def _item_snapshot(
    definition: InterventionDefinition, rule: InterventionRule
) -> dict[str, Any]:
    """条目快照：追溯链「条目 → 命中规则 → 规则版本」的最小完整单元。"""
    return {
        "definition_code": definition.code,
        "name": definition.name,
        "category": definition.category,
        "description": definition.description,
        "priority_label": rule.priority_label,
        "require_review": rule.require_review,
        "rule_code": rule.code,
        "rule_name": rule.name,
        "rule_version": rule.version,
        "matched_condition": dict(rule.condition),
        "matched_condition_text": _condition_text(rule.condition),
        "contraindication": (
            dict(rule.contraindication) if rule.contraindication else None
        ),
        "contraindication_text": (
            _condition_text(rule.contraindication)
            if rule.contraindication else None
        ),
    }


def _evaluate_category(
    category: str,
    definitions: list[InterventionDefinition],
    rules: list[InterventionRule],
    states: dict[str, StateConclusion],
    risks: dict[str, RiskConclusion],
) -> CategoryEvaluation:
    ev = CategoryEvaluation(category=category)
    defs_in_cat = [d for d in definitions if d.category == category]
    if not defs_in_cat:
        # 无批准条目（白名单未交付）→ 合法空态，不编造推荐
        ev.status = STATUS_NO_RECOMMENDATION
        ev.empty_reason = EMPTY_WHITELIST_NOT_DELIVERED
        return ev

    def_by_code = {d.code: d for d in defs_in_cat}
    rules_by_def: dict[str, list[InterventionRule]] = {}
    for rule in rules:
        if rule.definition_code in def_by_code:
            rules_by_def.setdefault(rule.definition_code, []).append(rule)

    matched: list[InterventionRule] = []
    for definition in defs_in_cat:
        for rule in rules_by_def.get(definition.code, []):
            if _condition_matches(rule.condition, states, risks):
                matched.append((definition, rule))

    if not matched:
        ev.status = STATUS_NO_RECOMMENDATION
        ev.empty_reason = EMPTY_NO_MATCH  # 无依据不强行推荐
        return ev

    # 禁忌过滤：命中条件但禁忌命中 → 不推荐，trace 留痕（测试项 10）
    survivors: list[tuple[InterventionDefinition, InterventionRule]] = []
    for definition, rule in matched:
        if rule.contraindication is not None and _condition_matches(
            rule.contraindication, states, risks
        ):
            ev.filtered.append({
                "definition_code": definition.code,
                "name": definition.name,
                "priority_label": rule.priority_label,
                "rule_code": rule.code,
                "rule_version": rule.version,
                "reason": "contraindication",
                "contraindication": dict(rule.contraindication),
                "contraindication_text": _condition_text(rule.contraindication),
            })
        else:
            survivors.append((definition, rule))

    # 冲突裁决：按 (优先级, 规则码) 排序，高优先级条目的 conflicts 抑制低优先级条目
    survivors.sort(key=lambda pair: (
        _PRIORITY_ORDER[pair[1].priority_label], pair[1].code
    ))
    kept: list[tuple[InterventionDefinition, InterventionRule]] = []
    suppressed_defs: dict[str, str] = {}  # 被抑制条目 code → 抑制它的条目 code
    for definition, rule in survivors:
        if definition.code in suppressed_defs:
            ev.conflict_suppressed.append({
                "definition_code": definition.code,
                "name": definition.name,
                "priority_label": rule.priority_label,
                "rule_code": rule.code,
                "rule_version": rule.version,
                "reason": "conflict",
                "conflict_with": suppressed_defs[definition.code],
            })
            continue
        kept.append((definition, rule))
        for conflict_code in rule.conflicts or []:
            suppressed_defs.setdefault(conflict_code, definition.code)

    if not kept:
        ev.status = STATUS_NO_RECOMMENDATION
        ev.empty_reason = (
            EMPTY_CONTRAINDICATED_ALL if ev.filtered
            else EMPTY_CONFLICT_FILTERED_ALL
        )
        return ev

    ev.status = STATUS_RECOMMENDED
    ev.items = [_item_snapshot(d, r) for d, r in kept]
    ev.hit_rule_codes = [r.code for _, r in kept]
    return ev


def evaluate_interventions(
    state_conclusions: list[StateConclusion],
    risk_conclusions: list[RiskConclusion],
    definitions: list[InterventionDefinition],
    rules: list[InterventionRule],
) -> dict[str, CategoryEvaluation]:
    """对恒定五类执行规则集。返回键恒等于五类，第五类永不缺席。"""
    states = {c.system: c for c in state_conclusions}
    risks = {c.code: c for c in risk_conclusions}
    return {
        category: _evaluate_category(category, definitions, rules, states, risks)
        for category in CATEGORIES
    }


def summarize(result: dict[str, CategoryEvaluation], review_count: int = 0) -> dict[str, Any]:
    """结果摘要（写入 result_summary）：推荐/空态计数、条目数、复查条数。"""
    recommended = sum(1 for ev in result.values() if ev.status == STATUS_RECOMMENDED)
    return {
        "recommended": recommended,
        "no_recommendation": len(result) - recommended,
        "item_count": sum(len(ev.items) for ev in result.values()),
        "review_count": review_count,
        "by_category": {
            ev.category: {
                "status": ev.status,
                "empty_reason": ev.empty_reason,
                "items": len(ev.items),
            }
            for ev in result.values()
        },
    }


# ---------------------------------------------------------------- 复查建议


def evaluate_review_recommendations(
    state_conclusions: list[StateConclusion],
    risk_conclusions: list[RiskConclusion],
    review_rules: list[ReviewRule],
) -> list[dict[str, Any]]:
    """复查建议：条件命中才生成；未命中不输出（无依据不编造复查项）。"""
    states = {c.system: c for c in state_conclusions}
    risks = {c.code: c for c in risk_conclusions}
    matched = [
        rule for rule in review_rules
        if _condition_matches(rule.condition, states, risks)
    ]
    matched.sort(key=lambda r: (_PRIORITY_ORDER[r.priority_label], r.code))
    return [
        {
            "code": rule.code,
            "name": rule.name,
            "priority_label": rule.priority_label,
            "period_demo": rule.period_demo,
            "related_ref": rule.related_ref,
            "matched_condition_text": _condition_text(rule.condition),
            "rule_version": rule.version,
        }
        for rule in matched
    ]
