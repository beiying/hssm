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

from app.ai.contracts import ALLOWED_TOOLS
from app.core.config import get_settings
from app.ocr.field_check import parse_reference

STAGE_STATE = "state"
STAGE_DECISION = "decision"
STAGE_KNOWLEDGE = "knowledge"
STAGES = (STAGE_STATE, STAGE_DECISION, STAGE_KNOWLEDGE)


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
    low, high = bounds
    value = ind.get("value")
    return isinstance(value, (int, float)) and not (low <= value <= high)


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
        codes = ctx.system_indicator_codes.get(key) \
            or ctx.category_indicator_codes.get(key, set())
        return [
            i for i in ctx.case_digest.get("indicators", [])
            if i.get("code") in codes
        ]

    def _demo_state(self, ctx: StageContext) -> dict[str, Any]:
        from app.rules.engine import SYSTEMS

        systems = []
        for system in SYSTEMS:
            inds = self._indicators_of(ctx, system)
            out_items = [i for i in inds if _indicator_out_of_range(i)]
            if not inds:
                systems.append(
                    {"system": system, "state": None, "rule_refs": [],
                     "unassessed_reason": "no_input"}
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
                    "unassessed_reason": None,
                }
            )
        return {"systems": systems}

    def _demo_decision(self, ctx: StageContext) -> dict[str, Any]:
        risks = []
        for code in ctx.risk_whitelist:
            inds = self._indicators_of(ctx, code)
            out_items = [i for i in inds if _indicator_out_of_range(i)]
            if not inds:
                risks.append(
                    {"risk_code": code, "status": "evidence_insufficient",
                     "level": None, "rule_refs": [],
                     "explanation": f"「{code}」类别缺少可用标准化指标，证据不足，"
                     "暂无法判断（演示固定文案，须经医生结合临床判断）。"}
                )
                continue
            level = "high" if len(out_items) >= 2 else "low"
            out_codes = {i["code"] for i in out_items}
            rules = [
                b["code"] for b in ctx.rule_payload.get("risk_blocks", [])
                if b.get("definition_code") == code
                and str((b.get("condition") or {}).get("indicator", "")) in out_codes
            ]
            risks.append(
                {
                    "risk_code": code, "status": "assessed", "level": level,
                    "rule_refs": sorted(rules)[:3],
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

        def _item(title: str, content: str, reason: str, priority: str) -> dict:
            return {"title": title, "content": content, "reason": reason,
                    "priority": priority}

        out = [
            {
                "category": "clinical",
                "status": "recommended" if high_like else "no_recommendation",
                "empty_reason": None if high_like else "no_match",
                "items": [
                    _item(
                        "专科随访评估（演示）",
                        "建议结合本次评估结果与病史，由医生评估是否需要专科随访"
                        "（演示条目，非医学建议，须经医生确认）。",
                        f"存在等级偏高的风险类别：{'、'.join(r['risk_code'] for r in high_like)}",
                        "priority",
                    )
                ] if high_like else [],
            },
            {
                "category": "lifestyle",
                "status": "recommended" if subhealth else "no_recommendation",
                "empty_reason": None if subhealth else "no_match",
                "items": [
                    _item(
                        "生活方式结构调整（演示）",
                        "围绕睡眠、饮食与运动节律作一般性调整建议（演示条目，"
                        "须经医生确认）。",
                        f"亚健康系统：{'、'.join(subhealth)}",
                        "recommended",
                    )
                ] if subhealth else [],
            },
            {
                "category": "nutrition",
                "status": "recommended" if any_out else "no_recommendation",
                "empty_reason": None if any_out else "no_match",
                "items": [
                    _item(
                        "营养摄入评估（演示）",
                        "结合参考范围外指标评估日常营养结构（演示条目，"
                        "须经医生确认）。",
                        "存在参考范围外指标，营养因素需评估",
                        "recommended",
                    )
                ] if any_out else [],
            },
            {
                "category": "physical_recovery",
                "status": "no_recommendation",
                "empty_reason": "no_match",
                "items": [],  # 物理修复无批准白名单前仅空态（D07）
            },
            {
                "category": "precision_antiaging",
                "status": "no_recommendation",
                "empty_reason": "whitelist_not_delivered",  # 无批准白名单不推荐
                "items": [],
            },
        ]
        return out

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
