"""full_analysis 执行器抽象（AI-triple-engine）。

两条实现共用同一契约与校验墙（编排层统一，Provider 无关）：
- ScriptedDemoRunner（local_demo）：确定性脚本组装，离线零外发可复现，
  供测试基线与演示环境；支持脚本覆写钩子注入对抗输出（护栏/契约测试）。
- PydanticAIRunner（deepseek，见 pydantic_agent.py）：Pydantic AI 阶段 agent
  （D16 白名单框架），只读工具 + 结构化输出。

护栏（两实现一致）：单阶段轮次上限（超限抛 RunnerGuardError → 任务 failed）；
工具白名单见 contracts.ALLOWED_TOOLS，暴露面不得超出。
"""
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from app.ai.contracts import ALLOWED_TOOLS, EvidenceVisibility
from app.core.config import get_settings
from app.models.ai_analysis_task import EVIDENCE_KNOWLEDGE_ONLY, EVIDENCE_RULE_CORPUS
from app.ocr.field_check import parse_reference
from app.rules.fixtures import state_rules as _state_fixture

STAGE_STATE = "state"
STAGE_DECISION = "decision"
STAGE_KNOWLEDGE = "knowledge"
STAGES = (STAGE_STATE, STAGE_DECISION, STAGE_KNOWLEDGE)

# 演示脚本专用的系统→指标映射（Knowledge-evidence-mode 卡 A 默认取值第 1 项 ②）：
# 规则关闸后编排层不再提供 system_indicator_codes，脚本 runner（仅 local_demo，不进
# 正式链路）改用本映射；真实链路由 LLM 依据案例输入自行判断指标归属。由演示状态规则
# 夹具引用的指标码整理（liver / vascular / metabolic / immune / endocrine 各有其指标）。
DEMO_SYSTEM_INDICATORS: dict[str, frozenset[str]] = {}
for _entry in _state_fixture.ENTRIES:
    DEMO_SYSTEM_INDICATORS.setdefault(_entry["system"], set()).add(str(_entry["indicator"]))
DEMO_SYSTEM_INDICATORS = {k: frozenset(v) for k, v in DEMO_SYSTEM_INDICATORS.items()}


class RunnerGuardError(RuntimeError):
    """护栏拦截（轮次超限等）：任务 failed 如实记录，不静默截断。"""


class RunnerScriptError(RuntimeError):
    """脚本注入的显式失败（测试钩子/模拟 Provider 异常）。"""


@dataclass
class StageContext:
    """单段执行上下文：编排层组装（确定性），runner 只读。"""

    stage: str
    prompts: dict[str, str | None]  # {"system": str|None, "user": str|None}
    case_digest: dict[str, Any]     # 输入快照摘要（去标识）
    rule_payload: dict[str, Any]    # 规则语料（三类序列化块）
    risk_whitelist: list[str]
    knowledge_view: dict[str, list[dict[str, Any]]] = field(
        default_factory=dict
    )  # system → [{ref,title,section,content,is_demo}]（knowledge 段）
    supported_pairs: list[list[str]] = field(default_factory=list)
    prior_stages: dict[str, Any] = field(default_factory=dict)  # 已提交段输出
    # 派生视图（编排层预算好，演示脚本直接消费；在线 runner 亦可经工具取）
    system_indicator_codes: dict[str, set[str]] = field(default_factory=dict)
    category_indicator_codes: dict[str, set[str]] = field(default_factory=dict)
    refs_by_system: dict[str, list[int]] = field(default_factory=dict)
    # ---- Knowledge-evidence-mode（卡 A 批 4）----
    # 任务依据模式快照：rule_corpus（默认，上述字段语义不变）/ knowledge_only
    evidence_mode: str = EVIDENCE_RULE_CORPUS
    # 本段依据材料 [{ref, kind, title, section, content, is_demo}]（知识模式三段都给：
    # 规则型块按段分组 + 本段可见文献；rule 模式为空——走 rule_payload / knowledge_view）
    evidence_materials: list[dict[str, Any]] = field(default_factory=list)
    # 本段可见编号集（知识模式校验墙入参；rule 模式 None）
    visible: EvidenceVisibility | None = None
    # 干预文献材料（State 段之后检索追加；已含于 evidence_materials，单列供回读；State 段为空）
    intervention_refs: list[dict[str, Any]] = field(default_factory=list)
    # 风险类别 → 定义所属系统（知识模式脚本 runner 风险段的指标归属；rule 模式为空）
    category_systems: dict[str, str] = field(default_factory=dict)


@dataclass
class AgentStepRecord:
    stage: str
    turn: int
    thought: str | None = None
    action: str | None = None
    observation: str | None = None


@dataclass
class StageResult:
    output: dict[str, Any]
    steps: list[AgentStepRecord] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)


@runtime_checkable
class FullAnalysisRunner(Protocol):
    name: str
    model_version: str
    is_demo: bool

    def run_stage(
        self, stage: str, context: StageContext, feedback: str | None = None
    ) -> StageResult: ...


def get_full_analysis_runner() -> FullAnalysisRunner:
    """沿 LLMProvider 工厂先例：按 AI_PROVIDER 选择执行器。"""
    if get_settings().ai_provider == "deepseek":
        from app.ai.pydantic_agent import PydanticAIRunner

        return PydanticAIRunner()
    return ScriptedDemoRunner()


# ---------------------------------------------------------------- 脚本覆写钩子
# 测试专用：按段排队注入输出/异常/超限轨迹；空队列回落默认确定性脚本。
# 覆写项形态：{"output": dict} | {"error": str} | {"output":…, "steps": […],
# "usage": {…}}；裸契约 dict（含 systems/risks/interventions/explanations 键）
# 视为纯输出。

_CONTROL_KEYS = {"output", "error", "steps", "usage"}
_SCRIPT_OVERRIDES: dict[str, deque[dict[str, Any]]] = {}


def queue_stage_override(stage: str, payload: dict[str, Any]) -> None:
    """排队一段覆写（先进先出，每轮尝试消费一条）。"""
    _SCRIPT_OVERRIDES.setdefault(stage, deque()).append(payload)


def clear_script_overrides() -> None:
    _SCRIPT_OVERRIDES.clear()


def _unwrap(payload: dict[str, Any]) -> dict[str, Any]:
    if set(payload) <= _CONTROL_KEYS:
        return payload
    return {"output": payload}


# ---------------------------------------------------------------- 演示脚本（确定性）


def _indicator_out_of_range(ind: dict[str, Any]) -> bool:
    bounds = parse_reference(ind.get("reference_range"))
    if bounds is None:
        return False
    value = ind.get("value")
    if not isinstance(value, (int, float)):
        return False
    from app.ocr.field_check import value_outside_reference

    return value_outside_reference(value, bounds)


_INSUFFICIENT_COPY = (
    "当前知识库中针对{system_name}系统的可用证据不足，无法生成有依据的解释；"
    "请医生结合临床判断。（无检索依据时不作推测，不构成医学结论。）"
)


class ScriptedDemoRunner:
    """本地演示执行器：同输入同输出（可复现），轨迹固定四类工具形态。"""

    name = "local_demo"
    model_version = "local-demo-1"
    is_demo = True
    tool_names = (
        "get_case_context", "load_rules", "search_knowledge",
        "submit_state", "submit_decision", "submit_knowledge",
    )

    def run_stage(
        self, stage: str, context: StageContext, feedback: str | None = None
    ) -> StageResult:
        queue = _SCRIPT_OVERRIDES.get(stage)
        if queue:
            return self._from_override(stage, queue.popleft(), feedback)
        builder = {
            STAGE_STATE: self._demo_state,
            STAGE_DECISION: self._demo_decision,
            STAGE_KNOWLEDGE: self._demo_knowledge,
        }[stage]
        steps = self._default_steps(stage, context)
        output = builder(context)
        return StageResult(
            output=output, steps=steps, usage={"total_tokens": 3_000}
        )

    # ---- 覆写消费（护栏在脚本路径同样生效）

    def _from_override(
        self, stage: str, payload: dict[str, Any], feedback: str | None
    ) -> StageResult:
        wrapped = _unwrap(payload)
        if "error" in wrapped:
            raise RunnerScriptError(str(wrapped["error"]))
        steps = [
            AgentStepRecord(
                stage=stage,
                turn=i + 1,
                thought=(s.get("thought") if isinstance(s, dict) else None)
                or ("按上轮校验反馈修正后重新提交" if feedback else "分析并提交"),
                action=(s.get("action") if isinstance(s, dict) else None)
                or f"submit_{stage}",
                observation=(s.get("observation") if isinstance(s, dict) else None)
                or "ok",
            )
            for i, s in enumerate(wrapped.get("steps") or [])
        ] or [
            AgentStepRecord(
                stage=stage, turn=1,
                thought="按校验反馈修正后重新提交" if feedback else "分析并提交",
                action=f"submit_{stage}", observation="ok",
            )
        ]
        self._guard_turns(len(steps))
        return StageResult(
            output=wrapped.get("output") or {},
            steps=steps,
            usage=wrapped.get("usage") or {"total_tokens": 3_000},
        )

    def _guard_turns(self, turn_count: int) -> None:
        limit = get_settings().ai_agent_max_turns
        if turn_count > limit:
            raise RunnerGuardError(
                f"单阶段轮次 {turn_count} 超过上限 {limit}（护栏拦截，任务如实失败）"
            )

    # ---- 默认轨迹与三段确定性脚本

    def _default_steps(self, stage: str, ctx: StageContext) -> list[AgentStepRecord]:
        actions = ["get_case_context", "load_rules"]
        if ctx.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY:
            actions[1] = "search_knowledge"  # 知识模式不装载规则语料
        if stage == STAGE_KNOWLEDGE:
            actions.insert(1, "search_knowledge")
        if stage == STAGE_DECISION:
            actions.insert(2, "compute_score")
        actions.append(f"submit_{stage}")
        steps = [
            AgentStepRecord(
                stage=stage, turn=i + 1,
                thought=f"演示轨迹：{a}", action=a, observation="演示数据 ok",
            )
            for i, a in enumerate(actions)
        ]
        self._guard_turns(len(steps))
        return steps

    def _indicators_of(self, ctx: StageContext, key: str) -> list[dict[str, Any]]:
        codes = ctx.system_indicator_codes.get(key)
        if not codes and ctx.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY:
            # 知识模式：规则推导映射为空 → 内置演示映射（仅 local_demo）；风险类别经
            # 定义所属系统折算
            system = key if key in DEMO_SYSTEM_INDICATORS else ctx.category_systems.get(key)
            codes = DEMO_SYSTEM_INDICATORS.get(system or "", set())
        codes = codes or ctx.category_indicator_codes.get(key, set())
        return [
            i for i in ctx.case_digest.get("indicators", [])
            if i.get("code") in codes
        ]

    @staticmethod
    def _visible_here(ctx: StageContext, key: str) -> list[int]:
        """本段内 key（系统 / 风险类别）可见的编号（升序）；rule 模式恒空。"""
        if ctx.visible is None:
            return []
        return sorted(ctx.visible.by_system.get(key, ()))

    def _demo_state(self, ctx: StageContext) -> dict[str, Any]:
        from app.rules.engine import SYSTEMS

        knowledge = ctx.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY
        systems = []
        for system in SYSTEMS:
            inds = self._indicators_of(ctx, system)
            out_items = [i for i in inds if _indicator_out_of_range(i)]
            if not inds:
                systems.append(
                    {"system": system, "state": None, "rule_refs": [],
                     "citation_ids": [], "unassessed_reason": "no_input"}
                )
                continue
            if knowledge:
                # 知识模式：无规则码可引，引用取本系统可见依据；无可见依据不得下结论
                cites = self._visible_here(ctx, system)[:3]
                if not cites:
                    systems.append(
                        {"system": system, "state": None, "rule_refs": [],
                         "citation_ids": [], "unassessed_reason": "no_rule_hit"}
                    )
                    continue
                systems.append(
                    {"system": system, "state": "subhealth" if out_items else "stable",
                     "rule_refs": [], "citation_ids": cites, "unassessed_reason": None}
                )
                continue
            state = "subhealth" if out_items else "stable"
            # 演示脚本只引用与超范围指标相关的规则（诚实引用，非系统全量）
            out_codes = {i["code"] for i in out_items}
            state_rules = [
                b["code"] for b in ctx.rule_payload.get("state_blocks", [])
                if b.get("system") == system
                and str((b.get("condition") or {}).get("indicator", "")) in out_codes
            ]
            systems.append(
                {
                    "system": system,
                    "state": state,
                    "rule_refs": sorted(state_rules)[:3],
                    "citation_ids": [],
                    "unassessed_reason": None,
                }
            )
        return {"systems": systems}

    def _demo_decision(self, ctx: StageContext) -> dict[str, Any]:
        knowledge = ctx.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY
        risks = []
        for code in ctx.risk_whitelist:
            inds = self._indicators_of(ctx, code)
            out_items = [i for i in inds if _indicator_out_of_range(i)]
            if not inds:
                risks.append(
                    {"risk_code": code, "status": "evidence_insufficient",
                     "level": None, "rule_refs": [], "citation_ids": [],
                     "explanation": f"「{code}」类别缺少可用标准化指标，证据不足，"
                     "暂无法判断（演示固定文案，须经医生结合临床判断）。"}
                )
                continue
            level = "high" if len(out_items) >= 2 else "low"
            if knowledge:
                # 知识模式：引用取该类别可见依据（风险规则块 / 所属系统文献）；
                # 无可见依据 → 拒答（墙：assessed 必引）
                cites = self._visible_here(ctx, code)[:2]
                if not cites:
                    risks.append(
                        {"risk_code": code, "status": "evidence_insufficient",
                         "level": None, "rule_refs": [], "citation_ids": [],
                         "explanation": f"「{code}」类别在本次依据材料中无可用依据，"
                         "证据不足，暂无法判断（演示固定文案，须经医生结合临床判断）。"}
                    )
                    continue
                risks.append(
                    {
                        "risk_code": code, "status": "assessed", "level": level,
                        "rule_refs": [], "citation_ids": cites,
                        "explanation": (
                            f"「{code}」类别经 AI 结合依据材料评估为四级等级中的"
                            f"「{level}」；本次纳入指标 {len(inds)} 项、参考范围外 "
                            f"{len(out_items)} 项。（演示脚本推导，须经医生审核，"
                            "不构成医学结论。）"
                        ),
                    }
                )
                continue
            out_codes = {i["code"] for i in out_items}
            rules = [
                b["code"] for b in ctx.rule_payload.get("risk_blocks", [])
                if b.get("definition_code") == code
                and str((b.get("condition") or {}).get("indicator", "")) in out_codes
            ]
            risks.append(
                {
                    "risk_code": code, "status": "assessed", "level": level,
                    "rule_refs": sorted(rules)[:3], "citation_ids": [],
                    "explanation": (
                        f"「{code}」类别经 AI 结合参考语料评估为四级等级中的"
                        f"「{level}」；本次纳入指标 {len(inds)} 项、参考范围外 "
                        f"{len(out_items)} 项。（演示脚本推导，须经医生审核，"
                        "不构成医学结论。）"
                    ),
                }
            )
        return {
            "risks": risks,
            "interventions": self._demo_interventions(ctx, risks),
        }

    def _demo_interventions(
        self, ctx: StageContext, risks: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        assessed = [r for r in risks if r["status"] == "assessed"]
        high_like = [
            r for r in assessed if r.get("level") in ("high", "moderate")
        ]
        state_items = ctx.prior_stages.get("state", {}).get("systems", [])
        subhealth = [
            s["system"] for s in state_items if s.get("state") == "subhealth"
        ]
        any_out = any(
            _indicator_out_of_range(i)
            for i in ctx.case_digest.get("indicators", [])
        )
        knowledge = ctx.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY

        def _cites(*kinds: str) -> list[int]:
            """知识模式类别级引用：按 kind 优先序取本段依据材料前 2 条；rule 模式恒空。"""
            if not knowledge:
                return []
            for kind in kinds:
                refs = [m["ref"] for m in ctx.evidence_materials if m.get("kind") == kind]
                if refs:
                    return refs[:2]
            return []

        def _item(title: str, content: str, reason: str, priority: str) -> dict:
            return {"title": title, "content": content, "reason": reason,
                    "priority": priority}

        def _category(name: str, recommended: bool, empty_reason: str, items: list,
                      *kinds: str) -> dict:
            # 知识模式下 recommended 必须带类别级引用（墙），无可见依据则退为空态
            cites = _cites(*kinds) if recommended else []
            if recommended and knowledge and not cites:
                recommended, empty_reason, items = False, "no_match", []
            return {
                "category": name,
                "status": "recommended" if recommended else "no_recommendation",
                "empty_reason": None if recommended else empty_reason,
                "citation_ids": cites,
                "items": items if recommended else [],
            }

        return [
            _category(
                "clinical", bool(high_like), "no_match",
                [_item(
                    "专科随访评估（演示）",
                    "建议结合本次评估结果与病史，由医生评估是否需要专科随访"
                    "（演示条目，非医学建议，须经医生确认）。",
                    f"存在等级偏高的风险类别：{'、'.join(r['risk_code'] for r in high_like)}",
                    "priority",
                )],
                "rule_intervention", "literature",
            ),
            _category(
                "lifestyle", bool(subhealth), "no_match",
                [_item(
                    "生活方式结构调整（演示）",
                    "围绕睡眠、饮食与运动节律作一般性调整建议（演示条目，"
                    "须经医生确认）。",
                    f"亚健康系统：{'、'.join(subhealth)}",
                    "recommended",
                )],
                "rule_intervention", "literature",
            ),
            _category(
                "nutrition", bool(any_out), "no_match",
                [_item(
                    "营养摄入评估（演示）",
                    "结合参考范围外指标评估日常营养结构（演示条目，"
                    "须经医生确认）。",
                    "存在参考范围外指标，营养因素需评估",
                    "recommended",
                )],
                "rule_intervention", "literature",
            ),
            {
                "category": "physical_recovery",
                "status": "no_recommendation",
                "empty_reason": "no_match",
                "citation_ids": [],
                "items": [],  # 物理修复无批准白名单前仅空态（D07）
            },
            {
                "category": "precision_antiaging",
                "status": "no_recommendation",
                "empty_reason": "whitelist_not_delivered",  # 无批准白名单不推荐
                "citation_ids": [],
                "items": [],
            },
        ]

    def _demo_knowledge(self, ctx: StageContext) -> dict[str, Any]:
        from app.rules.engine import SYSTEM_LABELS

        explanations = []
        for pair in ctx.supported_pairs:  # [system, dimension]
            system, dimension = pair[0], pair[1]
            refs = ctx.refs_by_system.get(system, [])
            view = ctx.knowledge_view.get(system, [])
            titles = "》、《".join(str(v.get("title")) for v in view[:2]) or "演示资料"
            dim_label = {
                "clinical": "临床医学", "functional": "功能医学",
                "longevity": "长寿医学",
            }[dimension]
            explanations.append(
                {
                    "system": system,
                    "dimension": dimension,
                    "evidence_status": "supported",
                    "citation_ids": refs[:2],
                    "content": (
                        f"从{dim_label}视角：结合检索命中的《{titles}》等资料，"
                        f"对{SYSTEM_LABELS.get(system, system)}系统本次结论的依据"
                        "与机制背景作说明；相关资料为演示合成文本，不构成医学依据，"
                        "具体临床意义须由医生结合完整病史与检查判断。"
                        "（本地演示生成，须经医生审核）"
                    ),
                }
            )
        return {"explanations": explanations}


INSUFFICIENT_COPY = _INSUFFICIENT_COPY  # 编排层服务端固定文案复用（同一口径）

__all__ = [
    "ALLOWED_TOOLS",
    "AgentStepRecord",
    "FullAnalysisRunner",
    "INSUFFICIENT_COPY",
    "RunnerGuardError",
    "RunnerScriptError",
    "STAGES",
    "STAGE_DECISION",
    "STAGE_KNOWLEDGE",
    "STAGE_STATE",
    "ScriptedDemoRunner",
    "StageContext",
    "StageResult",
    "clear_script_overrides",
    "get_full_analysis_runner",
    "queue_stage_override",
]
