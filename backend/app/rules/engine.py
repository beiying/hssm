"""State 规则引擎（G4）：纯函数实现，规则内容与执行引擎完全分离。

Master Prompt 五/六：结构化结论只能由「结构化数据 + 规则 + 引擎」产生，
LLM 不参与；D04 未交付前引擎仅由 is_demo 夹具规则驱动。
本模块不依赖 DB/HTTP，可独立单测。
"""
from dataclasses import dataclass, field
from typing import Any

# 八大系统（PRD 2.2 术语）
SYSTEMS = (
    "liver",  # 肝脏
    "vascular",  # 血管
    "gut",  # 肠道
    "metabolic",  # 代谢
    "immune",  # 免疫
    "endocrine",  # 内分泌
    "nerve",  # 神经
    "musculoskeletal",  # 骨骼肌肉
)

SYSTEM_LABELS = {
    "liver": "肝脏",
    "vascular": "血管",
    "gut": "肠道",
    "metabolic": "代谢",
    "immune": "免疫",
    "endocrine": "内分泌",
    "nerve": "神经",
    "musculoskeletal": "骨骼肌肉",
}

# 四级一级状态（PRD 8.1）；数值越大越严重
STATE_STABLE = "stable"
STATE_SUBHEALTH = "subhealth"
STATE_RISK = "risk"
STATE_IMBALANCE = "imbalance"
STATE_LEVELS = {
    STATE_STABLE: 0,
    STATE_SUBHEALTH: 1,
    STATE_RISK: 2,
    STATE_IMBALANCE: 3,
}

OPERATORS = (">", ">=", "<", "<=")

# 未评估原因：no_input=系统无可用指标；no_rule_hit=有输入但无命中（证据不足）
REASON_NO_INPUT = "no_input"
REASON_NO_RULE_HIT = "no_rule_hit"


@dataclass(frozen=True)
class Observation:
    """一条标准化指标观测值（含输入追溯来源）。"""

    code: str
    standard_name: str
    value: float
    unit: str
    source: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuleInput:
    """一条待执行规则（来自 state_rules 表或夹具）。priority 数值越小优先级越高。"""

    code: str
    system: str
    name: str
    indicator: str
    operator: str
    threshold: float
    action: str
    priority: int
    exclusive_group: str | None
    version: str

    def __post_init__(self) -> None:
        if self.system not in SYSTEMS:
            raise ValueError(f"未知系统：{self.system}")
        if self.operator not in OPERATORS:
            raise ValueError(f"不支持的操作符：{self.operator}")
        if self.action not in STATE_LEVELS:
            raise ValueError(f"未知状态级别：{self.action}")


@dataclass
class SystemEvaluation:
    """单系统裁决结果 + 完整追溯（输入→匹配→互斥裁决→状态）。"""

    system: str
    inputs: list[dict[str, Any]] = field(default_factory=list)
    matched: list[dict[str, Any]] = field(default_factory=list)
    suppressed: list[dict[str, Any]] = field(default_factory=list)
    hit_rule_codes: list[str] = field(default_factory=list)
    state: str | None = None
    unassessed_reason: str | None = None


def _compare(value: float, operator: str, threshold: float) -> bool:
    if operator == ">":
        return value > threshold
    if operator == ">=":
        return value >= threshold
    if operator == "<":
        return value < threshold
    if operator == "<=":
        return value <= threshold
    raise ValueError(f"不支持的操作符：{operator}")


def _condition_text(rule: RuleInput, unit: str) -> str:
    return f"{rule.indicator} {rule.operator} {rule.threshold} {unit}".strip()


def _snapshot(rule: RuleInput, value: float, unit: str) -> dict[str, Any]:
    """命中规则快照：追溯链「命中规则 → 规则版本」的最小完整单元。"""
    return {
        "code": rule.code,
        "name": rule.name,
        "version": rule.version,
        "condition_text": _condition_text(rule, unit),
        "action": rule.action,
        "priority": rule.priority,
        "exclusive_group": rule.exclusive_group,
        "value": value,
        "unit": unit,
    }


def _evaluate_system(
    system: str,
    observations_by_code: dict[str, list[Observation]],
    rules: list[RuleInput],
) -> SystemEvaluation:
    ev = SystemEvaluation(system=system)
    sys_rules = sorted(
        (r for r in rules if r.system == system), key=lambda r: (r.priority, r.code)
    )

    # 输入快照：本系统规则引用的全部指标观测值（标准化值，含来源追溯）
    needed_codes = sorted({r.indicator for r in sys_rules})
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
        ev.unassessed_reason = REASON_NO_INPUT  # 无可用数据 → 未评估（≠稳态）
        return ev

    # 规则匹配：任一观测值满足条件即命中（同码多观测值逐条评估）
    matched: list[dict[str, Any]] = []
    for rule in sys_rules:
        for obs in observations_by_code.get(rule.indicator, []):
            if _compare(obs.value, rule.operator, rule.threshold):
                matched.append(_snapshot(rule, obs.value, obs.unit))
                break

    if not matched:
        ev.unassessed_reason = REASON_NO_RULE_HIT  # 有输入但无命中：证据不足，不产生结论
        return ev

    # 互斥组裁决：matched 已按 (priority, code) 排序，同组仅首个（最高优先级）存活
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
    ev.state = max((snap["action"] for snap in survivors), key=STATE_LEVELS.__getitem__)
    return ev


def evaluate(
    observations: list[Observation], rules: list[RuleInput]
) -> dict[str, SystemEvaluation]:
    """对全部八大系统执行规则集，返回逐系统裁决与追溯。纯函数，无副作用。"""
    by_code: dict[str, list[Observation]] = {}
    for obs in observations:
        by_code.setdefault(obs.code, []).append(obs)
    return {
        system: _evaluate_system(system, by_code, rules) for system in SYSTEMS
    }


def summarize(result: dict[str, SystemEvaluation]) -> dict[str, Any]:
    """结果摘要：已评估/未评估计数与状态分布（写入 result_summary）。"""
    assessed = [ev for ev in result.values() if ev.state is not None]
    by_state: dict[str, int] = {}
    for ev in assessed:
        by_state[ev.state] = by_state.get(ev.state, 0) + 1
    return {
        "assessed": len(assessed),
        "unassessed": len(result) - len(assessed),
        "by_state": by_state,
    }
