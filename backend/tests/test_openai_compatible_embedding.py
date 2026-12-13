"""Knowledge-embedding（卡 B）：OpenAI 兼容 embeddings Provider（httpx.MockTransport 离线）。

覆盖：请求形态（URL / Bearer / model+input+dimensions）、批 32、按 index 归位、
维度不符抛错不回落 hash、429/5xx/传输错误退避重试 2 次、其他 4xx 立即失败、
缺密钥调用时报错且零请求、密钥不出现在错误信息；工厂分支与维度≠1024 拒绝。
"""
import json

import httpx
import pytest

from app.core.config import get_settings
from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.openai_compatible_embedding import OpenAICompatibleEmbedding
from app.knowledge.provider import EMBEDDING_DIM, get_embedding_provider

BASE_URL = "https://embed.test/v1"
MODEL = "test-embedding"
KEY = "sk-secret-test-key"


def _vec(seed: int, dimension: int) -> list[float]:
    """确定性假向量：首位为 seed，其余 0（与 hash 嵌入无关，证明未回落）。"""
    return [float(seed)] + [0.0] * (dimension - 1)


class _FakeEmbeddingApi:
    """记录请求并按脚本应答的假 embeddings 接口（挂到 httpx.MockTransport）。

    script 每项：状态码 int（返回该错误）/ Exception（直接抛出）/ 缺省 None=200。
    """

    def __init__(self, dimension: int = EMBEDDING_DIM, script: list | None = None,
                 reverse: bool = False) -> None:
        self.requests: list[httpx.Request] = []
        self.dimension = dimension
        self.script = script or []
        self.reverse = reverse
        self.calls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        step = self.script[self.calls] if self.calls < len(self.script) else None
        self.calls += 1
        if isinstance(step, Exception):
            raise step
        if isinstance(step, int):
            return httpx.Response(step, json={"error": {"message": "fake error"}})
        n = len(json.loads(request.read())["input"])
        order = list(range(n))
        if self.reverse:
            order.reverse()
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {"object": "embedding", "index": i, "embedding": _vec(i, self.dimension)}
                    for i in order
                ],
            },
        )

    def bodies(self) -> list[dict]:
        return [json.loads(r.read()) for r in self.requests]


def _provider(api: _FakeEmbeddingApi, **overrides) -> OpenAICompatibleEmbedding:
    params = dict(
        base_url=BASE_URL, model=MODEL, api_key=KEY, dimension=EMBEDDING_DIM,
        client=httpx.Client(transport=httpx.MockTransport(api.handler)),
        backoff_seconds=0.0,
    )
    params.update(overrides)
    return OpenAICompatibleEmbedding(**params)


# ---------------------------------------------------------------- 请求形态与批处理


def test_request_shape_matches_openai_embeddings_api():
    api = _FakeEmbeddingApi()
    vectors = _provider(api).embed_texts(["血糖", "尿酸"])
    assert len(vectors) == 2
    req = api.requests[0]
    assert str(req.url) == f"{BASE_URL}/embeddings"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    body = api.bodies()[0]
    assert body["model"] == MODEL
    assert body["input"] == ["血糖", "尿酸"]
    assert body["dimensions"] == EMBEDDING_DIM


def test_batches_of_32_texts_per_request_in_order():
    api = _FakeEmbeddingApi()
    texts = [f"文本{i}" for i in range(70)]
    vectors = _provider(api).embed_texts(texts)
    assert len(vectors) == 70
    assert [len(b["input"]) for b in api.bodies()] == [32, 32, 6]
    assert api.bodies()[1]["input"] == texts[32:64]
    # 顺序与输入一致：第 i 个向量的首位 = 批内 index + 全局偏移由 index 决定
    assert vectors[0][0] == 0.0 and vectors[32][0] == 0.0 and vectors[69][0] == 5.0


def test_sorts_response_by_index():
    api = _FakeEmbeddingApi(reverse=True)
    vectors = _provider(api).embed_texts(["a", "b", "c"])
    assert [v[0] for v in vectors] == [0.0, 1.0, 2.0]


# ---------------------------------------------------------------- 维度与数量校验（不回落）


def test_dimension_mismatch_raises_without_hash_fallback():
    api = _FakeEmbeddingApi(dimension=3)
    with pytest.raises(RuntimeError, match="维度"):
        _provider(api).embed_texts(["总胆固醇升高的机制"])
    assert isinstance(get_embedding_provider(), LocalHashEmbedding)  # 默认工厂不受影响


def test_count_mismatch_raises():
    def short_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"data": [{"index": 0, "embedding": _vec(0, EMBEDDING_DIM)}]}
        )

    provider = OpenAICompatibleEmbedding(
        base_url=BASE_URL, model=MODEL, api_key=KEY,
        client=httpx.Client(transport=httpx.MockTransport(short_handler)),
    )
    with pytest.raises(RuntimeError, match="数量"):
        provider.embed_texts(["a", "b"])


# ---------------------------------------------------------------- 重试策略


def test_retries_on_429_then_succeeds():
    api = _FakeEmbeddingApi(script=[429])
    vectors = _provider(api).embed_texts(["x"])
    assert vectors[0][0] == 0.0
    assert len(api.requests) == 2


def test_retries_on_5xx_twice_then_fails():
    api = _FakeEmbeddingApi(script=[500, 503, 500])
    with pytest.raises(RuntimeError, match="3 次尝试"):
        _provider(api).embed_texts(["x"])
    assert len(api.requests) == 3


def test_retries_on_transport_error_then_succeeds():
    api = _FakeEmbeddingApi(script=[httpx.ConnectError("boom"), httpx.ReadTimeout("slow")])
    vectors = _provider(api).embed_texts(["x"])
    assert len(vectors) == 1
    assert len(api.requests) == 3


def test_other_4xx_fails_immediately_without_retry():
    api = _FakeEmbeddingApi(script=[401])
    with pytest.raises(RuntimeError, match="401"):
        _provider(api).embed_texts(["x"])
    assert len(api.requests) == 1


# ---------------------------------------------------------------- 密钥边界


def test_missing_api_key_raises_at_call_without_request():
    api = _FakeEmbeddingApi()
    with pytest.raises(RuntimeError, match="EMBEDDING_API_KEY"):
        _provider(api, api_key="").embed_texts(["x"])
    assert api.requests == []


def test_api_key_never_appears_in_error_message():
    api = _FakeEmbeddingApi(script=[401])
    with pytest.raises(RuntimeError) as exc_info:
        _provider(api).embed_texts(["x"])
    assert KEY not in str(exc_info.value)


# ---------------------------------------------------------------- 工厂


@pytest.fixture()
def real_embedding_env(monkeypatch):
    """经真实配置路径（环境变量 → Settings → 工厂）切换到 openai_compatible。"""
    for key, value in (
        ("EMBEDDING_PROVIDER", "openai_compatible"),
        ("EMBEDDING_BASE_URL", BASE_URL),
        ("EMBEDDING_MODEL", MODEL),
        ("EMBEDDING_API_KEY", KEY),
        ("EMBEDDING_DIMENSION", str(EMBEDDING_DIM)),
    ):
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        yield
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_factory_builds_openai_compatible_from_settings(real_embedding_env):
    provider = get_embedding_provider()
    assert isinstance(provider, OpenAICompatibleEmbedding)
    assert provider.dimension == EMBEDDING_DIM
    # 混嵌防护键 = 提供方:模型（换模型即视为不同向量空间，需重嵌入）
    assert provider.name == f"openai_compatible:{MODEL}"


def test_factory_rejects_dimension_not_matching_vector_column(
    real_embedding_env, monkeypatch
):
    monkeypatch.setenv("EMBEDDING_DIMENSION", "768")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match=str(EMBEDDING_DIM)):
        get_embedding_provider()


def test_factory_batch_size_from_settings(real_embedding_env, monkeypatch):
    """厂商单次条数上限不同（百炼 text-embedding-v4 ≤10），批大小须可配置；默认沿设计 32。"""
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "10")
    get_settings.cache_clear()
    assert get_embedding_provider().batch_size == 10
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "0")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="EMBEDDING_BATCH_SIZE"):
        get_embedding_provider()


def test_factory_default_stays_local_hash():
    assert isinstance(get_embedding_provider(), LocalHashEmbedding)
