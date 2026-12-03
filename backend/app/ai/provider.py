"""LLM 提供方抽象（G6）：可插拔 LLMProvider，业务代码不感知具体实现。

默认 LocalDemoLLM：本地确定性模板组装，离线、零客户数据外发、免费；
输出仅「解释 + 引用 + 话术草稿」，不含任何结构化医学结论字段。
正式 LLM API（OpenAI 兼容）需先完成密钥/费用/文本外发评估——届时仅在此
新增实现类与工厂分支（经 AI_PROVIDER 配置切换），解释组装业务代码不变。
"""
from typing import Protocol

from app.core.config import get_settings
from app.models.knowledge_document import DOC_KIND_LITERATURE

# 三维解释维度（PRD 9.1：临床医学 / 功能医学 / 长寿医学）
DIMENSIONS = ("clinical", "functional", "longevity")
DIMENSION_LABELS = {
    "clinical": "临床医学",
    "functional": "功能医学",
    "longevity": "长寿医学",
}


class LLMProvider(Protocol):
    """案例上下文 → 结构化解释输出。

    实现约定：本地实现必须同输入同输出（可复现）；在线实现以温度 0 尽力
    复现，输出必须经 schema 白名单与引用接地校验。输出 schema 仅含
    explanations[{system, dimension, content, evidence_status, citations}]
    与 customer_draft——新增字段属边界变更，需同步扩测试白名单。
    """

    name: str
    model_version: str
    is_demo: bool

    def generate(
        self,
        context: dict,
        system_prompt: str | None = None,
        user_template: str | None = None,
    ) -> dict: ...
    # system_prompt/user_template 为 Admin-console 运行时注入的 DB 模板；
    # None=使用实现内置默认。本地确定性实现（local_demo）可忽略注入参数。


def citation_snapshot(item: dict) -> dict:
    """检索素材 chunk → 引用快照（字段与 knowledge_citations 表一一对应）。

    引用元数据只能由服务端从检索结果构造（引用接地）——LLM 仅返回片段
    编号，无法编造标题/原文/证据等级。kind 取素材的 doc_kind（缺省 literature）。
    """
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
        # 依据类型（Knowledge-evidence-mode 卡 A）：文献 / 规则型三子类；检索项无 doc_kind
        # （旧夹具、rule 模式路径）时回填 literature
        "kind": item.get("doc_kind", DOC_KIND_LITERATURE),
        "is_demo": item["is_demo"],
    }


def get_llm_provider(name: str | None = None) -> LLMProvider:
    from app.ai.local_demo import LocalDemoLLM

    provider_name = name or get_settings().ai_provider
    if provider_name == "local_demo":
        return LocalDemoLLM()
    if provider_name == "deepseek":
        from app.ai.deepseek_provider import DeepSeekProvider

        return DeepSeekProvider()
    raise ValueError(
        f"未知 LLM 提供方：{provider_name}（可用：local_demo/deepseek；"
        "新增在线 Provider 需先完成密钥/费用/文本外发评估）"
    )
