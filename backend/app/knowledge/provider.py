"""嵌入提供方抽象（G5）：可插拔 EmbeddingProvider，业务代码不感知具体实现。

默认 LocalHashEmbedding：本地确定性、离线、零外发，检索质量为演示级；
正式 embedding API（OpenAI 兼容，需密钥/费用/文本外发评估）待 D05 或
部署阶段接入——届时仅在此新增实现类与工厂分支，检索业务代码不变。
"""
from typing import Protocol

from app.core.config import get_settings
from app.knowledge.local_hash_embedding import LocalHashEmbedding

# 向量维度：与 knowledge_chunks.embedding 列绑定（唯一来源=默认实现）；
# 切换不同维度的正式 Provider 需要数据迁移
EMBEDDING_DIM = LocalHashEmbedding.dimension


class EmbeddingProvider(Protocol):
    """文本 → 向量。实现约定：同文本同向量（确定性）、维度恒等于 dimension。"""

    dimension: int
    name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


def get_embedding_provider(name: str | None = None) -> EmbeddingProvider:
    provider_name = name or get_settings().embedding_provider
    if provider_name == "local_hash":
        return LocalHashEmbedding()
    raise ValueError(f"未知嵌入提供方：{provider_name}（正式 API 接入待 D05/部署阶段）")
