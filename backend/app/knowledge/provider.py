"""嵌入提供方抽象（G5）：可插拔 EmbeddingProvider，业务代码不感知具体实现。

- local_hash（默认）：本地确定性、离线、零外发，检索质量为演示级（词面重叠近似）；
- openai_compatible（Knowledge-embedding 卡 B）：真实语义 embedding（国内
  OpenAI 兼容接口，D11 登记外发）——文档行 embedding_provider 记录 Provider
  的 name（含模型名），search_chunks 只召回同 name 的文档，防混嵌。
"""
from typing import Protocol

from app.core.config import get_settings
from app.knowledge.local_hash_embedding import LocalHashEmbedding

# 向量维度：与 knowledge_chunks.embedding 列绑定（唯一来源=默认实现）；
# 切换不同维度的正式 Provider 需要数据迁移
EMBEDDING_DIM = LocalHashEmbedding.dimension

PROVIDER_LOCAL_HASH = "local_hash"
PROVIDER_OPENAI_COMPATIBLE = "openai_compatible"


class EmbeddingProvider(Protocol):
    """文本 → 向量。实现约定：维度恒等于 dimension；name 为混嵌防护键
    （文档行 embedding_provider 与之不等即不参与召回）；embed_texts([]) 返回
    空列表、不调用外部接口但校验配置（供批处理前做配置预检）。"""

    dimension: int
    name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


def get_embedding_provider(name: str | None = None) -> EmbeddingProvider:
    settings = get_settings()
    provider_name = name or settings.embedding_provider
    if provider_name == PROVIDER_LOCAL_HASH:
        return LocalHashEmbedding()
    if provider_name == PROVIDER_OPENAI_COMPATIBLE:
        # 延迟导入：实现模块反向引用 EMBEDDING_DIM，避免循环依赖
        from app.knowledge.openai_compatible_embedding import OpenAICompatibleEmbedding

        if settings.embedding_dimension != EMBEDDING_DIM:
            raise ValueError(
                f"EMBEDDING_DIMENSION={settings.embedding_dimension} 与向量列维度 "
                f"{EMBEDDING_DIM} 不符（非 {EMBEDDING_DIM} 维模型须另立迁移重建向量列）"
            )
        if settings.embedding_batch_size < 1:
            raise ValueError(
                f"EMBEDDING_BATCH_SIZE={settings.embedding_batch_size} 无效（须 ≥ 1）"
            )
        return OpenAICompatibleEmbedding(
            base_url=settings.embedding_base_url,
            model=settings.embedding_model,
            api_key=settings.embedding_api_key,
            dimension=settings.embedding_dimension,
            batch_size=settings.embedding_batch_size,
            timeout_seconds=settings.ai_llm_timeout_seconds,
        )
    raise ValueError(
        f"未知嵌入提供方：{provider_name}"
        f"（可选 {PROVIDER_LOCAL_HASH} / {PROVIDER_OPENAI_COMPATIBLE}）"
    )
