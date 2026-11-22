"""Risk 规则引擎（G7）：纯函数实现，与 State 引擎（G4）同构但语义独立。

Master Prompt Risk 章节：疾病/健康风险只能输出业务方确认支持的风险；
无正式规则时返回四态拒答（evidence_insufficient / unable_to_determine /
need_further_examination / need_doctor_review），禁止编造风险结论。
PRD 10 硬边界：不做疾病终态预测、不输出发生概率与时间窗。
本模块不依赖 DB/HTTP，可独立单测；规则内容与执行引擎完全分离，
D06 交付后仅替换规则与白名单数据。
"""
from dataclasses import dataclass, field
from typing import Any

from app.rules.engine import OPERATORS, SYSTEMS, Observation, _compare

# ---------------------------------------------------------------- 状态与等级

# 已评估（输出等级）+ 四态拒答（无等级）；每类必居其一，无中间态
STATUS_ASSESSED = "assessed"
STATUS_EVIDENCE_INSUFFICIENT = "evidence_insufficient"
STATUS_UNABLE_TO_DETERMINE = "unable_to_determine"
STATUS_NEED_FURTHER_EXAMINATION = "need_further_examination"
STATUS_NEED_DOCTOR_REVIEW = "need_doctor_review"
RISK_STATUSES = (
    STATUS_ASSESSED,
    STATUS_EVIDENCE_INSUFFICIENT,
    STATUS_UNABLE_TO_DETERMINE,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_NEED_DOCTOR_REVIEW,
)
REJECT_STATUSES = (
    STATUS_EVIDENCE_INSUFFICIENT,
    STATUS_UNABLE_TO_DETERMINE,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_NEED_DOCTOR_REVIEW,
)

# 等级值域（AI-triple-engine 2026-11-22 两级扩四级）：三级新增档 + 既有档；
# elevated 为存量规则/夹具的输入别名（归一为 high，DB 历史行由迁移 0012 映射）
LEVEL_HIGH = "high"
LEVEL_MODERATE = "moderate"
LEVEL_LOW = "low"
LEVEL_NO_ELEVATION = "no_elevation"
RISK_LEVELS = (LEVEL_HIGH, LEVEL_MODERATE, LEVEL_LOW, LEVEL_NO_ELEVATION)
LEVEL_ELEVATED = "elevated"  # noqa: 旧行动值别名（仅输入侧，输出恒归一）
_ACTION_ALIASES = {LEVEL_ELEVATED: LEVEL_HIGH}

# 规则动作：等级四档 + 规则驱动拒答两种（+ 旧别名输入）；
# evidence_insufficient / unable_to_determine 由引擎按数据与规则在场情况产生
RULE_ACTIONS = (
    *RISK_LEVELS,
    LEVEL_ELEVATED,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_NEED_DOCTOR_REVIEW,
)


def _normalize_action(action: str) -> str:
    """旧别名归一（elevated → high）；快照与聚合一律使用归一后动作。"""
    return _ACTION_ALIASES.get(action, action)


# 拒答原因：no_input=类别无可用指标；no_rule=类别无生效规则；no_rule_hit=有输入无命中
REASON_NO_INPUT = "no_input"
REASON_NO_RULE = "no_rule"
REASON_NO_RULE_HIT = "no_rule_hit"

# 类别级聚合优先级（survivors 存在多指标时，演示口径严重度排序）：
# high > moderate > low > 需进一步检查 > 需医生复核 > 未升高
_AGGREGATION_ORDER = (
    LEVEL_HIGH,
    LEVEL_MODERATE,
    LEVEL_LOW,
    STATUS_NEED_FURTHER_EXAMINATION,
    STATUS_NEED_DOCTOR_REVIEW,
    LEVEL_NO_ELEVATION,
)


@dataclass(frozen=True)
class RiskDefinition:
    """白名单风险类别（来自 risk_definitions 表或夹具）。"""

    code: str
    name: str
    system: str
    description: str
    version: str

    def __post_init__(self) -> None:
        if self.system not in SYSTEMS:
            raise ValueError(f"未知系统：{self.system}")


@dataclass(frozen=True)
class RiskRule:
    """一条待执行风险规则。priority 数值越小优先级越高。"""

    code: str
    definition_code: str
    name: str
    indicator: str
    operator: str
    threshold: float
    action: str
    priority: int
    exclusive_group: str | None
    version: str

    def __post_init__(self) -> None:
        if self.operator not in OPERATORS:
            raise ValueError(f"不支持的操作符：{self.operator}")
        if self.action not in RULE_ACTIONS:
            raise ValueError(f"未知规则动作：{self.action}")


@dataclass
class RiskEvaluation:
    """单类别裁决结果 + 完整追溯（输入→匹配→互斥裁决→状态/等级）。"""

    definition_code: str
    status: str | None = None
    level: str | None = None
    reject_reason: str | None = None
    inputs: list[dict[str, Any]] = field(default_factory=list)
    matched: list[dict[str, Any]] = field(default_factory=list)
    suppressed: list[dict[str, Any]] = field(default_factory=list)
    hit_rule_codes: list[str] = field(default_factory=list)


def _condition_text(rule: RiskRule, unit: str) -> str:
    return f"{rule.indicator} {rule.operator} {rule.threshold} {unit}".strip()


def _snapshot(rule: RiskRule, value: float, unit: str) -> dict[str, Any]:
    """命中规则快照：追溯链「命中规则 → 规则版本」的最小完整单元。"""
    return {
        "code": rule.code,
        "name": rule.name,
        "version": rule.version,
        "condition_text": _condition_text(rule, unit),
        "action": _normalize_action(rule.action),
        "priority": rule.priority,
        "exclusive_group": rule.exclusive_group,
        "value": value,
        "unit": unit,
    }


def _aggregate(actions: list[str]) -> tuple[str, str | None]:
    """多指标 survivors 聚合为类别级单一结论（等级或拒答态）。"""
    for action in _AGGREGATION_ORDER:
        if action in actions:
            if action in RISK_LEVELS:
                return STATUS_ASSESSED, action
            return action, None
    return STATUS_UNABLE_TO_DETERMINE, None  # 理论不可达（动作值域受限）


def _evaluate_definition(
    definition: RiskDefinition,
    observations_by_code: dict[str, list[Observation]],
    rules: list[RiskRule],
) -> RiskEvaluation:
    ev = RiskEvaluation(definition_code=definition.code)
    def_rules = sorted(
        (r for r in rules if r.definition_code == definition.code),
        key=lambda r: (r.priority, r.code),
    )

    if not def_rules:
        ev.status = STATUS_UNABLE_TO_DETERMINE  # 无生效规则 → 暂无法判断
        ev.reject_reason = REASON_NO_RULE
        return ev

    # 输入快照：本类别规则引用的全部指标观测值（标准化值，含来源追溯）
    needed_codes = sorted({r.indicator for r in def_rules})
    ev.inputs = [
        {
            "code": obs.code,
            "standard_name": obs.standard_name,
            "value": obs.value,
            "unit": obs.unit,
            "source": obs.source,
        }
        for code in needed_codes
        for obs in observations_by_code.get(code, [])
    ]
    if not ev.inputs:
        ev.status = STATUS_EVIDENCE_INSUFFICIENT  # 无可用数据 → 证据不足
        ev.reject_reason = REASON_NO_INPUT
        return ev

    # 规则匹配（沿 G4 语义：任一观测值满足条件即命中；同码多观测值逐条评估）
    matched: list[dict[str, Any]] = []
    for rule in def_rules:
        for obs in observations_by_code.get(rule.indicator, []):
            if _compare(obs.value, rule.operator, rule.threshold):
                matched.append(_snapshot(rule, obs.value, obs.unit))
                break

    if not matched:
        ev.status = STATUS_UNABLE_TO_DETERMINE  # 有输入无命中：不编造等级
        ev.reject_reason = REASON_NO_RULE_HIT
        return ev

    # 互斥组裁决：matched 已按 (priority, code) 排序，同组仅首个存活
    survivors: list[dict[str, Any]] = []
    taken_groups: set[str] = set()
    for snap in matched:
        group = snap["exclusive_group"]
        if group is None or group not in taken_groups:
            if group is not None:
                taken_groups.add(group)
            survivors.append(snap)
        else:
            suppressed = dict(snap)
            suppressed["reason"] = "exclusive_group"
            ev.suppressed.append(suppressed)

    ev.matched = survivors
    ev.hit_rule_codes = [snap["code"] for snap in survivors]
    ev.status, ev.level = _aggregate([snap["action"] for snap in survivors])
    return ev


def evaluate_risk(
    observations: list[Observation],
    definitions: list[RiskDefinition],
    rules: list[RiskRule],
) -> dict[str, RiskEvaluation]:
    """对白名单全部类别执行规则集。返回键恒等于白名单，白名单外永不出现。"""
    by_code: dict[str, list[Observation]] = {}
    for obs in observations:
        by_code.setdefault(obs.code, []).append(obs)
    return {
        definition.code: _evaluate_definition(definition, by_code, rules)
        for definition in definitions
    }


def summarize(result: dict[str, RiskEvaluation]) -> dict[str, Any]:
    """结果摘要：已评估/拒答计数、状态与等级分布（写入 result_summary）。"""
    by_status: dict[str, int] = {}
    by_level: dict[str, int] = {}
    assessed = 0
    for ev in result.values():
        by_status[ev.status] = by_status.get(ev.status, 0) + 1
        if ev.status == STATUS_ASSESSED:
            assessed += 1
            by_level[ev.level] = by_level.get(ev.level, 0) + 1
    return {
        "assessed": assessed,
        "rejected": len(result) - assessed,
        "by_status": by_status,
        "by_level": by_level,
    }
