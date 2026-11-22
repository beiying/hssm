"""三段输出契约与校验墙（AI-triple-engine）。

D13 已登记冲突（2026-11-22 拍板：LLM 自主推导结构化结论）——校验墙是
该路径的红线层，编排无关、Provider 无关：结构（枚举/条数/闭集/必填互斥）
全部机器校验，违规即拒；禁词校验为代码层，不随 Prompt 模板可改。

墙语义：违规 → 带纠正提示重试一次 → 仍败任务 failed（诚实失败不静默降级）。
契约枚举与规则引擎单一来源（rules.engine / risk_engine / intervention_engine）。
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from app.rules.engine import SYSTEMS
from app.rules.intervention_engine import CATEGORIES
from app.rules.risk_engine import (
    LEVEL_HIGH,
    LEVEL_LOW,
    LEVEL_MODERATE,
    LEVEL_NO_ELEVATION,
    RISK_STATUSES,
)

# 禁词（G6/G7 文案红线；医学结论字眼不得出现在 AI 输出）——deepseek_provider
# 自本模块导入，全链路单一来源
FORBIDDEN_WORDS = ("确诊", "概率", "治愈", "疗效保证", "必然")

DIMENSION_VALUES = ("clinical", "functional", "longevity")

# Agent 工具白名单（AI-triple-engine 拍板 ⑨）：全只读/纯函数——agent 无写库
# 能力，落库统一在全部校验后由流水线执行；两条 runner 的暴露面不得超出本集
ALLOWED_TOOLS = (
    "get_case_context",    # 读输入快照摘要
    "load_rules",          # 读规则语料（active 全量序列化）
    "search_knowledge",    # 读知识检索快照（编号化引用）
    "compute_score",       # 纯函数：从已提交结论确定性推导评分（参数服务端钉死）
    "submit_state",        # 分段提交（内存收集，非落库）
    "submit_decision",
    "submit_knowledge",
)


class ContractError(Exception):
    """契约违规：issues 为逐条人可读问题清单（纠正提示/错误留痕用）。"""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("；".join(issues))


# ---------------------------------------------------------------- 段 1：State


class StateItem(BaseModel):
    """八系统之一的状态结论：四级状态或无法评估（互斥留痕）。"""

    model_config = ConfigDict(extra="ignore")

    system: str
    state: Literal["stable", "subhealth", "risk", "imbalance"] | None = None
    rule_refs: list[str] = []
    unassessed_reason: Literal["no_input", "no_rule_hit"] | None = None

    @field_validator("system")
    @classmethod
    def _system_in_eight(cls, v: str) -> str:
        if v not in SYSTEMS:
            raise ValueError(f"未知系统：{v}（合法值：{','.join(SYSTEMS)}）")
        return v


class StateOutput(BaseModel):
    systems: list[StateItem]


# ---------------------------------------------------------------- 段 2：Decision


class RiskItem(BaseModel):
    """白名单风险类别之一：已评估（四级等级）或四态拒答。"""

    model_config = ConfigDict(extra="ignore")

    risk_code: str
    status: Literal["assessed", "evidence_insufficient", "unable_to_determine",
                    "need_further_examination", "need_doctor_review"]
    level: (
        Literal["no_elevation", "low", "moderate", "high"] | None
    ) = None
    explanation: str
    rule_refs: list[str] = []


class InterventionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    content: str
    reason: str
    priority: Literal["priority", "recommended", "optional"]


class InterventionCategory(BaseModel):
    """五类干预之一：推荐条目或合法空态（附原因）。"""

    model_config = ConfigDict(extra="ignore")

    category: Literal[CATEGORIES]  # type: ignore[valid-type]
    status: Literal["recommended", "no_recommendation"]
    empty_reason: (
        Literal["no_match", "contraindicated_all", "conflict_filtered_all",
                "whitelist_not_delivered"]
        | None
    ) = None
    items: list[InterventionItem] = []


class DecisionOutput(BaseModel):
    risks: list[RiskItem]
    interventions: list[InterventionCategory]


# ---------------------------------------------------------------- 段 3：Knowledge


class KnowledgeItem(BaseModel):
    """系统 × 维度解释：面向医生，引用知识片段编号（闭集）。"""

    model_config = ConfigDict(extra="ignore")

    system: str
    dimension: Literal[DIMENSION_VALUES]  # type: ignore[valid-type]
    content: str
    evidence_status: Literal["supported", "insufficient"] = "supported"
    citation_ids: list[int] = []

    @field_validator("system")
    @classmethod
    def _system_in_eight(cls, v: str) -> str:
        if v not in SYSTEMS:
            raise ValueError(f"未知系统：{v}（合法值：{','.join(SYSTEMS)}）")
        return v


class KnowledgeOutput(BaseModel):
    explanations: list[KnowledgeItem]


# ---------------------------------------------------------------- 校验墙


def _issues_for_rule_refs(refs: list[str], closed: set[str], label: str) -> list[str]:
    bad = [r for r in refs if r not in closed]
    return [f"{label} 引用了装载规则码闭集之外的规则：{'、'.join(bad)}"] if bad else []


def validate_state(out: StateOutput, rule_codes: set[str]) -> None:
    """恰好 8 条、八系统不重不漏；state 与 unassessed_reason 互斥必填。"""
    issues: list[str] = []
    items = out.systems
    if len(items) != len(SYSTEMS):
        issues.append(f"State 段必须恰好 {len(SYSTEMS)} 条，实际 {len(items)} 条")
    seen = [i.system for i in items]
    if len(set(seen)) != len(seen):
        issues.append(f"State 段系统重复：{seen}")
    missing = set(SYSTEMS) - set(seen)
    if missing:
        issues.append(f"State 段缺少系统：{','.join(sorted(missing))}")
    for i in items:
        if i.state is None and i.unassessed_reason is None:
            issues.append(f"{i.system}：state 为空时必须给出 unassessed_reason")
        if i.state is not None and i.unassessed_reason is not None:
            issues.append(f"{i.system}：state 非空时不得携带 unassessed_reason")
        issues += _issues_for_rule_refs(i.rule_refs, rule_codes, f"{i.system}")
    if issues:
        raise ContractError(issues)


def validate_decision(
    out: DecisionOutput, risk_whitelist: list[str], rule_codes: set[str]
) -> None:
    """risks 与白名单一一对应；干预五类恰好各一条；等级/空态互斥。"""
    issues: list[str] = []
    codes = [r.risk_code for r in out.risks]
    if sorted(codes) != sorted(risk_whitelist):
        issues.append(
            f"risks 必须与白名单一一对应（白名单：{','.join(risk_whitelist)}；"
            f"实际：{','.join(codes) or '空'}）"
        )
    for r in out.risks:
        if r.status == "assessed" and r.level is None:
            issues.append(f"{r.risk_code}：assessed 必须给出 level")
        if r.status != "assessed" and r.level is not None:
            issues.append(f"{r.risk_code}：拒答态不得携带 level")
        if not r.explanation.strip():
            issues.append(f"{r.risk_code}：explanation 不能为空")
        issues += _issues_for_rule_refs(r.rule_refs, rule_codes, f"{r.risk_code}")
    cats = [c.category for c in out.interventions]
    if sorted(cats) != sorted(CATEGORIES):
        issues.append(
            f"interventions 必须五类恰好各一条（{','.join(CATEGORIES)}；"
            f"实际：{','.join(cats) or '空'}）"
        )
    for c in out.interventions:
        if c.status == "recommended":
            if not c.items:
                issues.append(f"{c.category}：recommended 必须给出条目")
            if c.empty_reason is not None:
                issues.append(f"{c.category}：recommended 不得携带 empty_reason")
        else:
            if c.empty_reason is None:
                issues.append(f"{c.category}：no_recommendation 必须给出 empty_reason")
            if c.items:
                issues.append(f"{c.category}：no_recommendation 不得携带条目")
        for item in c.items:
            if not (item.title.strip() and item.content.strip()
                    and item.reason.strip()):
                issues.append(
                    f"{c.category}：条目 {item.title or '(无标题)'} 的"
                    " title/content/reason 均不能为空"
                )
    if issues:
        raise ContractError(issues)


def validate_knowledge(
    out: KnowledgeOutput,
    supported_pairs: set[tuple[str, str]],
    citation_refs: set[int],
) -> None:
    """覆盖且仅覆盖有检索依据的组合；supported 必须携带闭集内引用。

    无检索依据的组合由服务端固定输出 insufficient 文案（不经 LLM），
    出现在 LLM 输出中即为越权。
    """
    issues: list[str] = []
    got_pairs = [(e.system, e.dimension) for e in out.explanations]
    if len(set(got_pairs)) != len(got_pairs):
        issues.append(f"Knowledge 段存在重复 system/dimension：{got_pairs}")
    extra = [f"{s}/{d}" for s, d in got_pairs if (s, d) not in supported_pairs]
    if extra:
        issues.append(
            f"Knowledge 段输出了无检索依据的组合（应由服务端固定文案）："
            f"{'、'.join(extra)}"
        )
    missing = supported_pairs - set(got_pairs)
    if missing:
        issues.append(
            "Knowledge 段缺少必需组合："
            + "、".join(f"{s}/{d}" for s, d in sorted(missing))
        )
    for e in out.explanations:
        if e.evidence_status != "supported":
            issues.append(f"{e.system}/{e.dimension}：LLM 段只允许 supported")
        bad_refs = [c for c in e.citation_ids if c not in citation_refs]
        if bad_refs:
            issues.append(
                f"{e.system}/{e.dimension} 引用了快照闭集之外的片段编号：{bad_refs}"
            )
        if not e.citation_ids:
            issues.append(f"{e.system}/{e.dimension}：supported 必须携带引用")
        if not e.content.strip():
            issues.append(f"{e.system}/{e.dimension}：content 不能为空")
    if issues:
        raise ContractError(issues)


def check_forbidden_texts(*texts: str) -> None:
    """禁词后置校验（代码层红线，不随 Prompt 模板可改）。"""
    issues: list[str] = []
    for text in texts:
        for word in FORBIDDEN_WORDS:
            if word in (text or ""):
                issues.append(f"输出含禁词「{word}」，不得出现医学结论性表述")
    if issues:
        raise ContractError(issues)


# 校验墙读取的等级/状态值域再导出（评分与序列化复用单一来源）
RISK_LEVEL_VALUES = (LEVEL_NO_ELEVATION, LEVEL_LOW, LEVEL_MODERATE, LEVEL_HIGH)
RISK_STATUS_VALUES = RISK_STATUSES
CATEGORY_VALUES = CATEGORIES
