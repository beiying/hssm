"""LLM 提供方抽象（G6）：可插拔 LLMProvider，业务代码不感知具体实现。

默认 LocalDemoLLM：本地确定性模板组装，离线、零客户数据外发、免费；
输出仅「解释 + 引用 + 话术草稿」，不含任何结构化医学结论字段。
正式 LLM API（OpenAI 兼容）需先完成密钥/费用/文本外发评估——届时仅在此
新增实现类与工厂分支（经 AI_PROVIDER 配置切换），解释组装业务代码不变。
"""
from typing import Protocol

from app.core.config import get_settings

# 三维解释维度（PRD 9.1：临床医学 / 功能医学 / 长寿医学）
DIMENSIONS = ("clinical", "functional", "longevity")
DIMENSION_LABELS = {
    "clinical": "临床医学",
    "functional": "功能医学",
    "longevity": "长寿医学",
}


class LLMProvider(Protocol):
    """案例上下文 → 结构化解释输出。

    实现约定：同输入同输出（可复现）；输出 schema 仅含
    explanations[{system, dimension, content, evidence_status, citations}]
    与 customer_draft——新增字段属边界变更，需同步扩测试白名单。
    """

    name: str
    model_version: str
    is_demo: bool

    def generate(self, context: dict) -> dict: ...


def get_llm_provider(name: str | None = None) -> LLMProvider:
    from app.ai.local_demo import LocalDemoLLM

    provider_name = name or get_settings().ai_provider
    if provider_name == "local_demo":
        return LocalDemoLLM()
    raise ValueError(
        f"未知 LLM 提供方：{provider_name}（正式 API 接入需先完成密钥/费用/文本外发评估）"
    )
