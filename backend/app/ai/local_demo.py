"""本地演示 LLM（G6）：确定性模板组装，离线、零外发、可复现。

不做任何「生成」：内容全部来自规则引擎已产生的结构化事实（系统/状态/
命中规则码/标准化指标值）+ 知识库检索命中的演示资料标题，套固定句式。
文案不含医学阈值、确定性断言、风险或禁忌判断；无合格依据固定输出
「证据不足」。正式 Provider 接入前，本实现为生产唯一可用实现。
"""
from app.ai.provider import DIMENSIONS

# 四级状态中文标签（与前端 STATE_LEVEL_LABELS 保持一致）
STATE_LABELS = {
    "stable": "稳态",
    "subhealth": "亚健康",
    "risk": "风险",
    "imbalance": "失衡",
}

# G4 演示规则故意留空的系统：本演示 Provider 固定输出「证据不足」，
# 与知识库是否命中无关——端到端可复现 insufficient 路径
NERVE_SYSTEM = "nerve"

_INSUFFICIENT_COPY = (
    "当前知识库中针对{system_name}系统的可用证据不足，无法生成有依据的解释；"
    "请医生结合临床判断。（演示：「证据不足」路径固定文案，不构成医学结论。）"
)

_DRAFT_TEMPLATE = (
    "【演示话术草稿 · 仅供医生审核，未经发布门禁不得提供给客户】\n"
    "您好，本次健康报告分析已完成：{systems}相关评估结果建议由医生为您当面解读，"
    "并结合您的整体情况说明后续安排。\n"
    "本草稿由本地演示模型自动生成（model_version={model_version}），内容不构成"
    "医学建议，须经医生审核并经正式发布流程后方可使用。"
)

# 输出字段白名单（app/ai/provider.LLMProvider 约定；测试锁定）
_CITATION_FIELDS = (
    "source_id", "document_id", "chunk_id", "title", "source_type",
    "version", "page", "section", "quote", "evidence_level", "is_demo",
)


def _citation_snapshot(item: dict) -> dict:
    """检索素材 chunk → 引用快照（字段与 knowledge_citations 表一一对应）。"""
    return {
        "source_id": item["document_id"],  # 来源稳定标识；D05 后映射正式来源编号
        "document_id": item["document_id"],
        "chunk_id": item["chunk_id"],
        "title": item["title"],
        "source_type": item["source_type"],
        "version": item["version"],
        "page": item["page"],
        "section": item["section"],
        "quote": item["content"],
        "evidence_level": item["evidence_level"],
        "is_demo": item["is_demo"],
    }


def _indicator_text(info: dict) -> str:
    indicators = info.get("indicators") or []
    if not indicators:
        return "本次未纳入标准化指标"
    return "、".join(
        f"{i.get('standard_name') or i.get('code')}（{i.get('code')}）"
        f"{i.get('value')} {i.get('unit') or ''}".strip()
        for i in indicators
    )


def _rule_text(info: dict) -> str:
    rules = info.get("hit_rules") or []
    if not rules:
        return "无"
    return "、".join(str(r.get("code")) for r in rules)


class LocalDemoLLM:
    """本地演示实现：name/model_version 落库供追溯，同输入同输出。"""

    name = "local_demo"
    model_version = "local-demo-1"
    is_demo = True

    def generate(self, context: dict) -> dict:
        explanations: list[dict] = []
        assessed_names: list[str] = []
        for info in context.get("systems", []):
            system = info["system"]
            state = info.get("state")
            hits = context.get("retrieval", {}).get(system) or []
            supported = system != NERVE_SYSTEM and state is not None and len(hits) > 0
            if supported:
                assessed_names.append(str(info.get("system_name") or system))
            citations = [_citation_snapshot(h) for h in hits] if supported else []
            evidence_status = "supported" if supported else "insufficient"
            for dimension in DIMENSIONS:
                explanations.append(
                    {
                        "system": system,
                        "dimension": dimension,
                        "content": self._render(dimension, info, hits)
                        if supported
                        else _INSUFFICIENT_COPY.format(
                            system_name=info.get("system_name") or system
                        ),
                        "evidence_status": evidence_status,
                        "citations": citations if supported else [],
                    }
                )

        systems_text = (
            "、".join(assessed_names) + "等" if assessed_names else ""
        )
        return {
            "explanations": explanations,
            "customer_draft": _DRAFT_TEMPLATE.format(
                systems=systems_text,
                model_version=self.model_version,
            ),
        }

    # ---------------------------------------------------------------- 模板

    def _render(self, dimension: str, info: dict, hits: list[dict]) -> str:
        system_name = info.get("system_name") or info["system"]
        state_label = STATE_LABELS.get(str(info.get("state")), str(info.get("state")))
        titles = "》《".join(str(h.get("title")) for h in hits[:2])
        if dimension == "clinical":
            return (
                f"从临床医学视角：{system_name}系统经规则引擎评估为「{state_label}」"
                f"（命中演示规则：{_rule_text(info)}；规则阈值非医学依据）。"
                f"本次纳入的标准化指标：{_indicator_text(info)}。"
                "以下仅为基于知识库检索的一般性背景说明，具体临床意义需由医生结合"
                "完整病史与检查判断。（本地演示生成，须经医生审核）"
            )
        if dimension == "functional":
            return (
                f"从功能医学视角：结合检索命中的《{titles}》等演示资料，"
                f"可从指标与生活方式、系统功能关联的角度，对{system_name}系统的"
                "评估结果作背景补充；相关资料为演示合成文本，不构成医学依据。"
                "（本地演示生成，须经医生审核）"
            )
        return (
            f"从长寿医学视角：在演示知识库证据范围内，可就{system_name}系统状态与"
            "长期健康管理方向的关联作一般性背景说明，不含风险预测或确定性判断。"
            f"参考依据：《{titles}》。（本地演示生成，须经医生审核）"
        )
