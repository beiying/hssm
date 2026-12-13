"""OpenAI 兼容 embeddings Provider（Knowledge-embedding 卡 B）：真实语义 embedding。

- POST {base_url}/embeddings，请求体 {model, input[], dimensions}；分批请求（默认 32 条，
  可按厂商上限配置 EMBEDDING_BATCH_SIZE；阿里百炼 text-embedding-v4 单次 ≤10 条）；
- 429 / 5xx / 网络传输错误 → 指数退避重试 2 次，仍败抛错（**不静默回落 hash**）；
- 校验返回维度 == dimension、条数 == 批大小、按 index 归位，不符即抛错；
- name = "openai_compatible:<model>"：混嵌防护键——文档行 embedding_provider
  与之不等的文档不参与召回（换模型 = 换向量空间 = 需重嵌入）；
- 密钥仅经构造注入，不入日志；错误信息只含状态码与截断的响应体。
文本外发范围见 blockers D11（知识分块 + 检索 query 发往国内服务商）。
"""
import time

import httpx

from app.knowledge.provider import EMBEDDING_DIM

BATCH_SIZE = 32
MAX_RETRIES = 2
BACKOFF_SECONDS = 0.5
_TIMEOUT_SECONDS = 60.0


class _TransientHttpError(Exception):
    """429 / 5xx / 传输错误：可退避重试的一时性故障。"""


def _brief(text: str, limit: int = 200) -> str:
    text = " ".join(text.split())
    return text[:limit] + ("…" if len(text) > limit else "")


class OpenAICompatibleEmbedding:
    """真实语义 embedding（国内 OpenAI 兼容接口；厂商 / 模型由部署配置决定）。

    配置缺项（base_url / model / api_key）在调用时报错而非构造时——应用可正常
    启动、管理台可展示「未配置」；实现约定同 LocalHashEmbedding：维度恒等于
    dimension、同批输入顺序与输出顺序一致。
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        dimension: int = EMBEDDING_DIM,
        *,
        client: httpx.Client | None = None,
        batch_size: int = BATCH_SIZE,
        max_retries: int = MAX_RETRIES,
        backoff_seconds: float = BACKOFF_SECONDS,
        timeout_seconds: float = _TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = base_url
        self.model = model
        self._api_key = api_key
        self.dimension = dimension
        self.name = f"openai_compatible:{model}"
        self._client = client
        if batch_size < 1:
            raise ValueError("batch_size 须 ≥ 1")
        self.batch_size = batch_size
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._timeout_seconds = timeout_seconds

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self._require_config()
        if not texts:
            return []
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout_seconds)
        try:
            vectors: list[list[float]] = []
            for start in range(0, len(texts), self.batch_size):
                vectors.extend(
                    self._embed_batch(client, texts[start : start + self.batch_size])
                )
            return vectors
        finally:
            if own_client:
                client.close()

    # ---------------------------------------------------------------- 内部

    def _require_config(self) -> None:
        missing = [
            key
            for key, value in (
                ("EMBEDDING_BASE_URL", self.base_url),
                ("EMBEDDING_MODEL", self.model),
                ("EMBEDDING_API_KEY", self._api_key),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(
                f"{' / '.join(missing)} 未配置（backend/.env），无法调用真实 embedding"
            )

    def _embed_batch(self, client: httpx.Client, batch: list[str]) -> list[list[float]]:
        attempts = self._max_retries + 1
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                return self._request_batch(client, batch)
            except httpx.TransportError as exc:
                last_error = _TransientHttpError(
                    f"网络错误 {type(exc).__name__}: {_brief(str(exc))}"
                )
            except _TransientHttpError as exc:
                last_error = exc
            if attempt < attempts:
                time.sleep(self._backoff * (2 ** (attempt - 1)))
        raise RuntimeError(
            f"embedding 接口调用失败（{attempts} 次尝试）：{last_error}"
        ) from last_error

    def _request_batch(
        self, client: httpx.Client, batch: list[str]
    ) -> list[list[float]]:
        resp = client.post(
            f"{self.base_url.rstrip('/')}/embeddings",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self.model,
                "input": batch,
                "dimensions": self.dimension,
            },
        )
        if resp.status_code == 429 or resp.status_code >= 500:
            raise _TransientHttpError(f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise RuntimeError(
                f"embedding 接口返回 HTTP {resp.status_code}：{_brief(resp.text)}"
            )
        return self._parse(resp.json(), len(batch))

    def _parse(self, payload: dict, expected: int) -> list[list[float]]:
        data = payload.get("data")
        if not isinstance(data, list) or len(data) != expected:
            got = len(data) if isinstance(data, list) else type(data).__name__
            raise RuntimeError(
                f"embedding 接口返回数量不符（期望 {expected}，实得 {got}）"
            )
        by_index: dict[int, list[float]] = {}
        for item in data:
            index = item.get("index")
            vector = item.get("embedding")
            if not isinstance(index, int) or not isinstance(vector, list):
                raise RuntimeError("embedding 接口返回结构异常（缺 index / embedding）")
            if len(vector) != self.dimension:
                raise RuntimeError(
                    f"embedding 接口返回维度 {len(vector)} ≠ 配置维度 "
                    f"{self.dimension}（向量列为 {EMBEDDING_DIM} 维，不回落 hash）"
                )
            by_index[index] = [float(x) for x in vector]
        if sorted(by_index) != list(range(expected)):
            raise RuntimeError("embedding 接口返回 index 不连续或重复")
        return [by_index[i] for i in range(expected)]
