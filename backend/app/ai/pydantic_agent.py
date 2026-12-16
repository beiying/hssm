"""Pydantic AI 阶段 agent 执行器（deepseek，D16 白名单框架）。

每阶段一个 Agent：output_type=命名 ToolOutput（submit_state/decision/
knowledge，分段提交语义）+ 只读工具（get_case_context/load_rules/
search_knowledge/compute_score）。重试分两层各司其职：框架内 retries=1
做「结构纠正」（Pydantic 校验错误回传模型重试一次）；编排层校验墙另做
一次「语义纠正」（闭集/互斥/禁词，框架不可见）。

轮次护栏：UsageLimits.request_limit = ai_agent_max_turns + 2（每轮 ≈ 一次模型
请求，终局输出再计一次）；超限抛 RunnerGuardError → 任务 failed。
轨迹：从 result.all_messages() 抽取 ToolCall/ToolReturn/Text 三类部件
（action/observation/thought），与脚本 runner 同一 AiAgentStep 形态。
"""
import json
from typing import Any

from pydantic_ai import Agent, ToolOutput
from pydantic_ai.messages import (
    ModelMessage,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.usage import UsageLimits

from app.ai import prompts as default_prompts
from app.ai.contracts import (
    DecisionOutput,
    KnowledgeOutput,
    StateOutput,
)
from app.ai.runner import (
    AgentStepRecord,
    RunnerGuardError,
    STAGE_DECISION,
    STAGE_KNOWLEDGE,
    STAGE_STATE,
    StageContext,
    StageResult,
)
from app.core.config import get_settings
from app.models.ai_analysis_task import EVIDENCE_KNOWLEDGE_ONLY
from app.rules.engine import SYSTEMS

_STAGE_MODELS = {
    STAGE_STATE: StateOutput,
    STAGE_DECISION: DecisionOutput,
    STAGE_KNOWLEDGE: KnowledgeOutput,
}

# 分段提交语义（设计拍板 ⑨：think → 只读工具 → submit_xxx）：命名输出工具
# 对模型显式可见；实测 DeepSeek 对匿名 final_result 输出工具会以文本收尾
# 导致结构校验失败，命名后稳定（2026-11-23 dev 实测）
_STAGE_SUBMIT_DESC = {
    STAGE_STATE: "提交八大系统状态结论（恰好 8 条、八系统不重不漏）",
    STAGE_DECISION: "提交疾病风险与干预决策结论（risks 白名单每类一条、interventions 五类各一条）",
    STAGE_KNOWLEDGE: "提交专业解读结论（覆盖全部待解释 system/dimension 组合）",
}


def _stage_system_default(stage: str) -> str:
    return {
        STAGE_STATE: default_prompts.FULL_STATE_SYSTEM,
        STAGE_DECISION: default_prompts.FULL_DECISION_SYSTEM,
        STAGE_KNOWLEDGE: default_prompts.FULL_KNOWLEDGE_SYSTEM,
    }[stage]


def _stage_user_default(stage: str) -> str:
    return default_prompts.PLACEHOLDER  # {{context_json}}


class PydanticAIRunner:
    """DeepSeek（OpenAI 兼容）阶段 agent 实现；工具全只读。"""

    name = "pydantic_ai_deepseek"

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.deepseek_api_key:
            raise RuntimeError(
                "DEEPSEEK_API_KEY 未配置（backend/.env），无法调用真实 LLM"
            )
        self.model_version = settings.deepseek_model

    @property
    def is_demo(self) -> bool:
        return False  # 任务级演示态由「知识/规则是否演示」OR 链兜底

    tool_names = (
        "get_case_context", "load_rules", "search_knowledge", "compute_score",
    )

    # ---------------------------------------------------------------- 入口

    def run_stage(
        self, stage: str, context: StageContext, feedback: str | None = None
    ) -> StageResult:
        settings = get_settings()
        system_prompt = context.prompts.get("system") or _stage_system_default(stage)
        agent = Agent(
            name=f"hssm-{stage}",
            instructions=system_prompt,
            model=OpenAIChatModel(
                settings.deepseek_model,
                provider=OpenAIProvider(
                    base_url=settings.deepseek_base_url,
                    api_key=settings.deepseek_api_key,
                ),
            ),
            output_type=ToolOutput(
                _STAGE_MODELS[stage],
                name=f"submit_{stage}",
                description=_STAGE_SUBMIT_DESC[stage],
            ),
            tools=[
                self._tool_get_case_context(context),
                # 知识模式不装载规则语料 → 不注册 load_rules（依据材料随 payload 直给；
                # search_knowledge 保留作回读）
                *([] if context.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY
                  else [self._tool_load_rules(context)]),
                self._tool_search_knowledge(context),
                self._tool_compute_score(context),
            ],
            # 框架内一次「结构纠正」重试（带校验错误回传模型）；编排层校验墙
            # 另做一次「语义纠正」（闭集/互斥/禁词，框架不可见）——两层各司其职
            retries=1,
        )
        user_template = context.prompts.get("user") or _stage_user_default(stage)
        user_content = user_template.replace(
            default_prompts.PLACEHOLDER, self._stage_payload(stage, context)
        )
        if feedback:
            user_content += (
                f"\n\n【上一次输出未通过服务端校验，问题清单】：{feedback}\n"
                "请严格按契约修正后重新输出。"
            )
        try:
            result = agent.run_sync(
                user_content,
                usage_limits=UsageLimits(
                    request_limit=settings.ai_agent_max_turns + 2
                ),
            )
        except Exception as exc:  # noqa: BLE001  UsageLimitExceeded/网络/解析统一上抛
            if "usage limit" in str(exc).lower() or "UsageLimit" in type(exc).__name__:
                raise RunnerGuardError(
                    f"阶段 {stage} 轮次超过上限 "
                    f"{settings.ai_agent_max_turns}（护栏拦截）"
                ) from exc
            raise

        usage = result.usage()
        usage_dict = {
            "requests": getattr(usage, "requests", 0) or 0,
            "input_tokens": getattr(usage, "input_tokens", 0) or 0,
            "output_tokens": getattr(usage, "output_tokens", 0) or 0,
            "total_tokens": getattr(usage, "total_tokens", 0) or 0,
        }
        steps = self._steps_from_messages(stage, result.all_messages())
        return StageResult(
            output=result.output.model_dump(),
            steps=steps,
            usage=usage_dict,
        )

    # ---------------------------------------------------------------- 只读工具

    def _tool_get_case_context(self, context: StageContext):
        def get_case_context() -> str:
            """读取本次分析输入摘要（指标/文字描述/性别年龄，已去标识）。"""
            return json.dumps(context.case_digest, ensure_ascii=False)[:20000]

        return get_case_context

    def _tool_load_rules(self, context: StageContext):
        def load_rules() -> str:
            """读取参考规则语料（active 全量序列化，引用规则码须取自此处）。"""
            return json.dumps(context.rule_payload, ensure_ascii=False)[:40000]

        return load_rules

    def _tool_search_knowledge(self, context: StageContext):
        def search_knowledge(system: str) -> str:
            """读取指定系统在本段可见的知识检索片段（citation_ids 只能取自上下文依据材料）。
            system 必须取枚举码：liver / vascular / gut / metabolic / immune /
            endocrine / nerve / musculoskeletal（不得用中文名）。"""
            if system not in SYSTEMS:
                # 未知系统（如中文名）：返回提示而非静默空数组，避免模型反复空查（卡 C）
                return json.dumps(
                    {
                        "error": f"未知系统「{system}」；system 须取枚举码："
                        + " / ".join(SYSTEMS)
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                context.knowledge_view.get(system, []), ensure_ascii=False
            )[:20000]

        return search_knowledge

    def _tool_compute_score(self, context: StageContext):
        def compute_score() -> str:
            """纯函数推导当前健康评分（参数服务端钉死，不接受传参）。"""
            from app.ai.contracts import DecisionOutput as D, StateOutput as S
            from app.ai.scoring import compute_score as _compute

            state = context.prior_stages.get("state")
            decision = context.prior_stages.get("decision")
            if not state or not decision:
                return json.dumps({"error": "结论尚未提交完整，暂不可评分"})
            result = _compute(S.model_validate(state), D.model_validate(decision))
            return json.dumps(
                {
                    "score": result.score,
                    "grade": result.grade,
                    "formula_version": result.formula_version,
                },
                ensure_ascii=False,
            )

        return compute_score

    # ---------------------------------------------------------------- 组装

    def _stage_payload(self, stage: str, context: StageContext) -> str:
        knowledge = context.evidence_mode == EVIDENCE_KNOWLEDGE_ONLY
        payload: dict[str, Any] = {"案例输入": context.case_digest}
        if knowledge:
            # 知识模式：依据材料已按本段可见集预算好（规则型块按段分组 + 本段可见文献），
            # 不再另给「知识检索片段」键（search_knowledge 工具保留作回读）
            payload[
                "依据材料（citation_ids 只能引用其中的 ref；kind 标注状态规则 / "
                "风险规则 / 干预规则 / 文献）"
            ] = context.evidence_materials
        else:
            payload["参考规则语料（rule_refs 只能引用其中的 code）"] = context.rule_payload
        if stage == STAGE_DECISION:
            payload["风险白名单（risks 每类恰好一条）"] = context.risk_whitelist
            payload["已提交的系统状态结论"] = context.prior_stages.get("state")
        if stage == STAGE_KNOWLEDGE:
            payload["已提交的系统状态结论"] = context.prior_stages.get("state")
            payload["已提交的风险与干预结论"] = context.prior_stages.get("decision")
            if not knowledge:
                payload["知识检索片段（citation_ids 只能引用其中的 ref）"] = (
                    context.knowledge_view
                )
            payload["待解释组合（恰好覆盖，system/dimension）"] = (
                context.supported_pairs
            )
        return json.dumps(payload, ensure_ascii=False)

    def _steps_from_messages(
        self, stage: str, messages: list[ModelMessage]
    ) -> list[AgentStepRecord]:
        """从消息历史抽取轨迹：ToolCall→action、ToolReturn→observation、
        Text→thought（编号为阶段内轮次序）。"""
        steps: list[AgentStepRecord] = []
        for message in messages:
            for part in getattr(message, "parts", []):
                if isinstance(part, ToolCallPart):
                    steps.append(
                        AgentStepRecord(
                            stage=stage,
                            turn=len(steps) + 1,
                            action=f"{part.tool_name}({part.args})"[:2000],
                            thought=None,
                            observation=None,
                        )
                    )
                elif isinstance(part, ToolReturnPart):
                    if steps:
                        steps[-1].observation = str(part.content)[:2000]
                elif isinstance(part, TextPart) and part.content.strip():
                    if steps and steps[-1].thought is None:
                        steps[-1].thought = part.content[:2000]
                    else:
                        steps.append(
                            AgentStepRecord(
                                stage=stage,
                                turn=len(steps) + 1,
                                thought=part.content[:2000],
                            )
                        )
        return steps
