"""G5：嵌入 Provider 单测（本地确定性演示实现的约定）。"""
import math

import pytest

from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.provider import EMBEDDING_DIM, get_embedding_provider


def test_dimension_matches_vector_count():
    provider = LocalHashEmbedding()
    assert provider.dimension == EMBEDDING_DIM
    vec = provider.embed_texts(["体检指标"])[0]
    assert len(vec) == provider.dimension


def test_same_text_same_vector_deterministic():
    provider = LocalHashEmbedding()
    assert provider.embed_texts(["总胆固醇升高的机制"]) == provider.embed_texts(
        ["总胆固醇升高的机制"]
    )


def test_different_texts_differ():
    provider = LocalHashEmbedding()
    a, b = provider.embed_texts(["总胆固醇与血管健康", "尿酸代谢途径"])
    assert a != b


def test_nonempty_text_unit_norm():
    provider = LocalHashEmbedding()
    vec = provider.embed_texts(["肝脏是人体重要的代谢器官"])[0]
    norm = math.sqrt(sum(x * x for x in vec))
    assert abs(norm - 1.0) < 1e-6


def test_batch_equals_single_calls():
    provider = LocalHashEmbedding()
    texts = ["血糖", "尿酸", "肝功能指标的意义"]
    batch = provider.embed_texts(texts)
    assert len(batch) == len(texts)
    for text, vec in zip(texts, batch):
        assert vec == provider.embed_texts([text])[0]


def test_two_provider_instances_agree():
    assert LocalHashEmbedding().embed_texts(["演示文本"]) == LocalHashEmbedding().embed_texts(
        ["演示文本"]
    )


def test_factory_default_local_hash():
    provider = get_embedding_provider()
    assert isinstance(provider, LocalHashEmbedding)


def test_factory_unknown_provider_raises():
    with pytest.raises(ValueError):
        get_embedding_provider("openai_not_configured")
