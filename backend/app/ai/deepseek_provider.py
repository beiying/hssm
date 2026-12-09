"""DeepSeek LLM Provider（OpenAI 兼容 /chat/completions）。

真实在线 LLM：温度 0 + JSON 模式 + Pydantic 白名单校验 + 引用接地。
边界与演示实现一致——输出仅「检索后的解释与表达」：
- 引用快照由本模块从检索素材构造，LLM 只返回片段编号，无法编造引用元数据；
- 无检索依据的系统性输出固定「证据不足」文案，不经 LLM 推测；
- 禁词（确诊/概率/治愈等）后置校验：带纠正提示重试，仍违规则抛错 → 任务 failed。
文本外发内容=系统名/状态/指标标准名与数值/规则码/知识片段（无姓名等 PHI）；
正式使用前须完成 D11 法域与外发评估。密钥仅经 backend/.env 注入，不入库不入日志。
"""
import json
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, field_validator

from app.ai import observability as obs
from app.ai.contracts import FORBIDDEN_WORDS
from app.ai.provider import DIMENSIONS, citation_snapshot
from app.core.config import get_settings

STATE_LABELS = {
    "stable": "稳态",
    "subhealth": "亚健康",
    "risk": "风险",
    "imbalance": "失衡",
}

# 禁词后置校验（G6/G7 文案红线）——单一来源移至 app.ai.contracts，本模块再导出
__all__ = ["DeepSeekProvider", "FORBIDDEN_WORDS"]

_INSUFFICIENT_COPY = (
    "当前知识库中针对{system_name}系统的可用证据不足，无法生成有依据的解释；"
    "请医生结合临床判断。（无检索依据时不作推测，不构成医学结论。）"
)

_NO_EVIDENCE_DRAFT = (
    "本次分析未检索到可依据的知识资料，建议由医生结合规则引擎结论当面解读；"
    "本消息不构成医学建议。"
)

_DRAFT_BANNER = "【AI 生成话术草稿 · 仅供医生审核，未经发布门禁不得提供给客户】\n"

_SYSTEM_PROMPT = (
    "你是健康管理系统的解释文案助手，只负责「检索后的解释与表达」，"
    "不产生任何结构化医学结论。硬性约束：\n"
    "1. 不得给出诊断、疾病概率、风险预测、治疗建议、药物剂量或确定性医学结论；"
    "状态判定只能转述为「经规则引擎评估为某状态」，不得自行推断或更改。\n"
    "2. 只能依据提供的检索片段作一般性背景说明，不得编造未提供的资料或数据。\n"
    "3. 每条解释只能通过 citation_refs 引用提供的片段编号，不得引用未提供的内容。\n"
    "4. 语气克制；每条解释结尾注明须经医生审核；片段若标注为演示资料，"
    "说明其不构成医学依据。\n"
    "5. 以 json 格式输出（合法 JSON，仅含 explanations 与 customer_draft 两个字段），"
    "格式：{\"explanations\": [{\"system\": str, \"dimension\": "
    "\"clinical|functional|longevity\", \"content\": str, \"citation_refs\": [int]}], "
    "\"customer_draft\": str}；为上下文中列出的每个系统生成三个维度的解释；"
    "不输出 JSON 以外的任何文字。"
)

# 默认用户消息模板 = 纯上下文 JSON（与历史行为逐字一致）。
# Admin-console 入库后：DB active 行优先，代码模板降级为兜底（表空不断管道）。
_USER_PROMPT_TEMPLATE = "{{context_json}}"


class _LLMExplanation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    system: str
    dimension: str
    content: str
    citation_refs: list[int] = []

    @field_validator("content")
    @classmethod
    def _content_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("content 为空")
        return v.strip()


class _LLMOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    explanations: list[_LLMExplanation]
    customer_draft: str


class DeepSeekProvider:
    """DeepSeek（OpenAI 兼容）实现；在线模型温度 0 尽力复现，不承诺逐字确定。"""

    name = "deepseek"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client
        self.model_version = get_settings().deepseek_model

    @property
    def is_demo(self) -> bool:
        return False  # 真实在线 LLM；任务级演示态由「知识是否演示」OR 规则兜底

    # ---------------------------------------------------------------- 入口

    def generate(
        self,
        context: dict,
        system_prompt: str | None = None,
        user_template: str | None = None,
    ) -> dict:
        settings = get_settings()
        if not settings.deepseek_api_key:
            raise RuntimeError("DEEPSEEK_API_KEY 未配置（backend/.env），无法调用真实 LLM")

        systems = context.get("systems", [])
        retrieval = context.get("retrieval", {})
        supported = [
            info for info in systems
            if info.get("state") is not None and retrieval.get(info["system"])
        ]
        insufficient = [info for info in systems if info not in supported]

        if not supported:  # 无依据不推测：不调用 API，全部固定证据不足
            return self._assemble_without_evidence(insufficient)

        chunk_map = self._chunk_map(retrieval)
        context_json = self._user_prompt(context, supported, retrieval)
        user_content = (user_template or _USER_PROMPT_TEMPLATE).replace(
            "{{context_json}}", context_json
        )
        messages = [
            {"role": "system", "content": system_prompt or _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        attempts = max(1, settings.ai_llm_max_retries + 1)
        last_error: Exception | None = None
        for _ in range(attempts):
            try:
                content = self._chat(settings, messages)
                parsed = self._parse_and_validate(content, supported)
                self._check_forbidden(parsed)
                return self._assemble(parsed, chunk_map, insufficient)
            except Exception as exc:  # noqa: BLE001  校验/网络失败统一走重试
                last_error = exc
                messages = [
                    *messages[:2],
                    {
                        "role": "user",
                        "content": f"上一次输出未通过校验：{exc}。请严格按系统提示"
                        "的 JSON 格式与约束重新输出，修正上述问题。",
                    },
                ]
        raise RuntimeError(
            f"DeepSeek 输出校验失败（{attempts} 次尝试）：{last_error}"
        ) from last_error

    # ---------------------------------------------------------------- HTTP

    def _chat(self, settings, messages: list[dict]) -> str:
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=settings.ai_llm_timeout_seconds)
        try:
            with obs.trace_legacy_generation(
                model=settings.deepseek_model,
                messages=messages,
                temperature=0.0,
            ) as gen:
                resp = client.post(
                    f"{settings.deepseek_base_url.rstrip('/')}/chat/completions",
                    headers={"Authorization": f"Bearer {settings.deepseek_api_key}"},
                    json={
                        "model": settings.deepseek_model,
                        "messages": messages,
                        "temperature": 0.0,
                        "response_format": {"type": "json_object"},
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                obs.finish_legacy_generation(
                    gen, content=content, usage=data.get("usage")
                )
                return content
        finally:
            if own_client:
                client.close()

    # ---------------------------------------------------------------- 提示词

    def _chunk_map(self, retrieval: dict) -> dict[int, dict]:
        """检索素材 → 片段编号 → 引用快照（编号仅存在于本次请求，接地锚点）。"""
        chunk_map: dict[int, dict] = {}
        ref = 0
        for system in sorted(retrieval):
            for item in retrieval[system]:
                ref += 1
                chunk_map[ref] = citation_snapshot(item)
        return chunk_map

    def _user_prompt(
        self, context: dict, supported: list[dict], retrieval: dict
    ) -> str:
        systems_digest = []
        for info in supported:
            indicators = "、".join(
                f"{i.get('standard_name') or i.get('code')}"
                f"{i.get('value')} {i.get('unit') or ''}".strip()
                for i in info.get("indicators") or []
            ) or "无"
            rules = "、".join(
                str(r.get("code")) for r in info.get("hit_rules") or []
            ) or "无"
            systems_digest.append(
                {"system": info["system"], "system_name": info.get("system_name"),
                 "state_label": info.get("state_label"),
                 "hit_rules": rules, "indicators": indicators}
            )
        flat_chunks = [
            (system, item)
            for system in sorted(retrieval)
            for item in retrieval[system]
        ]
        chunks_digest = [
            {"ref": ref, "system": system, "title": item["title"],
             "section": item["section"], "content": item["content"],
             "is_demo": item["is_demo"]}
            for ref, (system, item) in enumerate(flat_chunks, start=1)
        ]
        return json.dumps(
            {
                "案例名": context.get("case_name", ""),
                "待解释系统": systems_digest,
                "可引用的检索片段（citation_refs 只能使用这里的 ref）": chunks_digest,
                "要求": "为「待解释系统」中的每个 system 生成 clinical/functional/"
                        "longevity 三个维度的解释，并给出话术草稿 customer_draft",
            },
            ensure_ascii=False,
        )

    # ---------------------------------------------------------------- 校验

    def _parse_and_validate(
        self, content: str, supported: list[dict]
    ) -> _LLMOutput:
        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")  # 容错：剥离代码围栏
            if text.startswith("json"):
                text = text[4:]
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"输出不是合法 JSON：{exc}") from exc
        parsed = _LLMOutput.model_validate(data)

        allowed_systems = {info["system"] for info in supported}
        seen: set[tuple[str, str]] = set()
        for exp in parsed.explanations:
            if exp.system not in allowed_systems:
                raise ValueError(f"输出了未请求的系统：{exp.system}")
            if exp.dimension not in DIMENSIONS:
                raise ValueError(f"未知维度：{exp.dimension}")
            if (exp.system, exp.dimension) in seen:
                raise ValueError(f"重复解释：{exp.system}/{exp.dimension}")
            seen.add((exp.system, exp.dimension))
        missing = [
            f"{info['system']}/{dim}"
            for info in supported
            for dim in DIMENSIONS
            if (info["system"], dim) not in seen
        ]
        if missing:
            raise ValueError(f"缺少必需解释：{'、'.join(missing)}")
        if not parsed.customer_draft.strip():
            raise ValueError("customer_draft 为空")
        return parsed

    def _check_forbidden(self, parsed: _LLMOutput) -> None:
        texts = [e.content for e in parsed.explanations] + [parsed.customer_draft]
        for text in texts:
            for word in FORBIDDEN_WORDS:
                if word in text:
                    raise ValueError(f"输出含禁词「{word}」，不得出现医学结论性表述")

    # ---------------------------------------------------------------- 组装

    def _assemble(
        self,
        parsed: _LLMOutput,
        chunk_map: dict[int, dict],
        insufficient: list[dict],
    ) -> dict:
        explanations: list[dict[str, Any]] = []
        for exp in parsed.explanations:
            seen_chunks: set[int] = set()
            citations = []
            for ref in exp.citation_refs:
                snap = chunk_map.get(ref)
                if snap is not None and snap["chunk_id"] not in seen_chunks:
                    seen_chunks.add(snap["chunk_id"])
                    citations.append(snap)
            explanations.append(
                {
                    "system": exp.system,
                    "dimension": exp.dimension,
                    "content": exp.content,
                    "evidence_status": "supported" if citations else "insufficient",
                    "citations": citations,
                }
            )
        explanations.extend(self._insufficient_explanations(insufficient))
        return {
            "explanations": explanations,
            "customer_draft": _DRAFT_BANNER + parsed.customer_draft.strip(),
        }

    def _assemble_without_evidence(self, insufficient: list[dict]) -> dict:
        return {
            "explanations": self._insufficient_explanations(insufficient),
            "customer_draft": _DRAFT_BANNER + _NO_EVIDENCE_DRAFT,
        }

    def _insufficient_explanations(self, insufficient: list[dict]) -> list[dict]:
        return [
            {
                "system": info["system"],
                "dimension": dim,
                "content": _INSUFFICIENT_COPY.format(
                    system_name=info.get("system_name") or info["system"]
                ),
                "evidence_status": "insufficient",
                "citations": [],
            }
            for info in insufficient
            for dim in DIMENSIONS
        ]
