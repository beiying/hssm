"""DeepSeek LLM Provider（OpenAI 兼容）：结构化输出/引用接地/禁词校验/重试。

不发起真实网络请求：httpx.MockTransport 模拟 chat/completions 响应。
红线不变：输出仅「解释与表达」；引用快照由服务端从检索结果构造
（LLM 只返回片段编号，无法编造引用元数据）；无检索依据的系统性输出
固定「证据不足」文案，不经 LLM 推测。
"""
import json

import httpx
import pytest

from app.ai.deepseek_provider import DeepSeekProvider
from app.ai.local_demo import LocalDemoLLM
from app.ai.provider import DIMENSIONS, get_llm_provider

# 输出白名单（与 test_ai_provider 一致：新增字段必须显式扩集合）
_TOP_LEVEL_KEYS = {"explanations", "customer_draft"}
_EXPLANATION_KEYS = {"system", "dimension", "content", "evidence_status", "citations"}
_CITATION_KEYS = {
    "source_id", "document_id", "chunk_id", "title", "source_type",
    "version", "page", "section", "quote", "evidence_level",
    "kind",  # Knowledge-evidence-mode 卡 A 批 2：citation_snapshot 加依据类型
    "is_demo",
}


def _retrieval(system: str, n: int = 2) -> list[dict]:
    """G5 检索素材的最小仿真（字段与 KnowledgeSearchItem 一致）。"""
    return [
        {
            "chunk_id": i + 1,
            "document_id": 100 + i,
            "title": f"演示文档{system}-{i}",
            "source_type": "guideline",
            "version": "demo-knowledge-1",
            "system": system,
            "section": f"第{i + 1}节",
            "page": i + 1,
            "content": f"{system} 相关演示合成文本 {i}，不构成医学依据。",
            "evidence_level": "demo-a",
            "is_demo": True,
            "score": 0.25,
        }
        for i in range(n)
    ]


def _context() -> dict:
    """最小案例上下文：血管已评估（subhealth）+ 神经未评估（无 state）。"""
    return {
        "case_id": 3,
        "case_name": "演示案例",
        "rule_set_version": "demo-state-1",
        "systems": [
            {
                "system": "vascular",
                "system_name": "血管",
                "state": "subhealth",
                "state_label": "亚健康",
                "hit_rules": [{"code": "VASC-TC-ELEV", "name": "总胆固醇偏高（演示）"}],
                "indicators": [
                    {"code": "TC", "standard_name": "总胆固醇", "value": 5.2, "unit": "mmol/L"},
                ],
            },
            {
                "system": "nerve",
                "system_name": "神经",
                "state": None,
                "state_label": None,
                "hit_rules": [],
                "indicators": [],
            },
        ],
        "retrieval": {"vascular": _retrieval("vascular")},
    }


def _llm_payload(
    systems: tuple[str, ...] = ("vascular",),
    refs: tuple[int, ...] = (1, 2),
    content_prefix: str = "背景说明：可结合生活方式作一般性解读，不构成医学建议，须经医生审核。",
    draft: str = "您好，本次分析已完成，建议由医生为您当面解读整体结果。",
) -> str:
    """构造 LLM 的合法 JSON 输出（每系统×三维，引用片段编号）。"""
    explanations = [
        {
            "system": system,
            "dimension": dim,
            "content": f"{system}-{dim}：{content_prefix}",
            "citation_refs": list(refs),
        }
        for system in systems
        for dim in DIMENSIONS
    ]
    return json.dumps({"explanations": explanations, "customer_draft": draft}, ensure_ascii=False)


def _mock_client(responses: list) -> tuple[httpx.Client, list[httpx.Request]]:
    """responses：每次请求弹出一项（str=正常 content；Exception=请求失败）。"""
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if not responses:
            raise AssertionError("canned responses exhausted")
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return httpx.Response(
            200, json={"choices": [{"message": {"content": item}}]}
        )

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


@pytest.fixture
def ds_settings(monkeypatch):
    """钉住 Provider 读取的配置（不触发真实网络）。"""
    from app.core.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "deepseek_api_key", "sk-test-key", raising=False)
    monkeypatch.setattr(s, "deepseek_base_url", "https://api.deepseek.com", raising=False)
    monkeypatch.setattr(s, "deepseek_model", "deepseek-chat", raising=False)
    monkeypatch.setattr(s, "ai_llm_max_retries", 1, raising=False)
    monkeypatch.setattr(s, "ai_llm_timeout_seconds", 5, raising=False)
    return s


def _provider(client: httpx.Client) -> DeepSeekProvider:
    return DeepSeekProvider(client=client)


# ---------------------------------------------------------------- 元信息与工厂


def test_metadata(ds_settings):
    provider = DeepSeekProvider()
    assert provider.name == "deepseek"
    assert provider.model_version == "deepseek-chat"
    assert provider.is_demo is False


def test_factory_resolves_deepseek(ds_settings):
    provider = get_llm_provider("deepseek")
    assert isinstance(provider, DeepSeekProvider)
    assert provider.is_demo is False


def test_generate_requires_api_key(ds_settings, monkeypatch):
    monkeypatch.setattr(ds_settings, "deepseek_api_key", "", raising=False)
    provider = DeepSeekProvider(client=httpx.Client())
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        provider.generate(_context())


# ---------------------------------------------------------------- 正常路径与红线


def test_happy_path_whitelists_and_grounding(ds_settings):
    client, calls = _mock_client([_llm_payload()])
    out = _provider(client).generate(_context())

    assert set(out) == _TOP_LEVEL_KEYS
    vascular = [e for e in out["explanations"] if e["system"] == "vascular"]
    nerve = [e for e in out["explanations"] if e["system"] == "nerve"]
    assert len(vascular) == 3 and {e["dimension"] for e in vascular} == set(DIMENSIONS)

    for exp in vascular:
        assert set(exp) == _EXPLANATION_KEYS
        assert exp["evidence_status"] == "supported"
        assert len(exp["citations"]) == 2
        for cite in exp["citations"]:
            assert set(cite) == _CITATION_KEYS
            # 接地：引用快照逐字段取自检索素材，LLM 无法编造元数据
            assert cite["document_id"] in (100, 101)
            assert cite["title"].startswith("演示文档vascular-")
            assert cite["quote"].startswith("vascular 相关演示合成文本")
            assert cite["is_demo"] is True

    for exp in nerve:
        assert exp["evidence_status"] == "insufficient"
        assert exp["citations"] == []
        assert "证据不足" in exp["content"]

    # 话术草稿带医生审核横幅
    assert out["customer_draft"].startswith("【AI 生成话术草稿")
    assert "医生审核" in out["customer_draft"]

    # 请求体与鉴权
    assert len(calls) == 1
    request = calls[0]
    assert request.url == "https://api.deepseek.com/chat/completions"
    assert request.headers["Authorization"] == "Bearer sk-test-key"
    body = json.loads(request.content)
    assert body["model"] == "deepseek-chat"
    assert body["temperature"] == 0.0
    assert body["response_format"] == {"type": "json_object"}
    prompt = body["messages"][0]["content"] + body["messages"][1]["content"]
    assert "json" in prompt  # JSON 模式要求提示词含 json
    assert "总胆固醇" in prompt  # 上下文进入提示词


def test_bogus_citation_refs_dropped(ds_settings):
    client, _ = _mock_client([_llm_payload(refs=(1, 999))])
    out = _provider(client).generate(_context())
    vascular = [e for e in out["explanations"] if e["system"] == "vascular"]
    for exp in vascular:
        assert [c["chunk_id"] for c in exp["citations"]] == [1]

    # 全部引用非法 → 诚实降级 insufficient，不猜测
    client2, _ = _mock_client([_llm_payload(refs=(999,))])
    out2 = _provider(client2).generate(_context())
    for exp in [e for e in out2["explanations"] if e["system"] == "vascular"]:
        assert exp["citations"] == []
        assert exp["evidence_status"] == "insufficient"


def test_no_supported_systems_skips_api(ds_settings):
    """无任何「已评估且有检索」系统：不调用 API，全部固定证据不足文案。"""
    context = _context()
    context["retrieval"] = {}
    for info in context["systems"]:
        info["state"] = None
        info["state_label"] = None

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("不应发起 LLM 调用")

    provider = DeepSeekProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    out = provider.generate(context)
    assert set(out) == _TOP_LEVEL_KEYS
    assert len(out["explanations"]) == 6  # 两系统 × 三维，全部 insufficient
    for exp in out["explanations"]:
        assert exp["evidence_status"] == "insufficient"
        assert "证据不足" in exp["content"]
    assert "医生审核" in out["customer_draft"]


# ---------------------------------------------------------------- 校验失败与重试


def test_incomplete_output_retries_then_succeeds(ds_settings):
    """首次响应缺一个维度 → 校验失败重试一次 → 成功。"""
    incomplete = json.loads(_llm_payload())
    incomplete["explanations"] = incomplete["explanations"][:-1]
    client, calls = _mock_client([
        json.dumps(incomplete, ensure_ascii=False),
        _llm_payload(),
    ])
    out = _provider(client).generate(_context())
    assert len(calls) == 2
    vascular = [e for e in out["explanations"] if e["system"] == "vascular"]
    assert len(vascular) == 3


def test_forbidden_words_retry_then_fail(ds_settings):
    """禁词（确诊/概率/治愈等）→ 带纠正提示重试 → 仍违规则失败。"""
    bad = _llm_payload(content_prefix="该指标异常提示可能确诊某疾病，概率较高。")
    client, calls = _mock_client([bad, bad])
    with pytest.raises(RuntimeError, match="禁词"):
        _provider(client).generate(_context())
    assert len(calls) == 2
    # 重试请求携带纠正提示
    retry_body = json.loads(calls[1].content)
    assert "确诊" in retry_body["messages"][-1]["content"]


def test_non_json_response_retry_then_fail(ds_settings):
    client, calls = _mock_client(["这不是 JSON", "仍然不是"])
    with pytest.raises(RuntimeError):
        _provider(client).generate(_context())
    assert len(calls) == 2


def test_http_error_retried_then_raised(ds_settings):
    client, calls = _mock_client([
        httpx.ConnectError("boom"),
        httpx.ConnectError("boom again"),
    ])
    with pytest.raises(RuntimeError):
        _provider(client).generate(_context())
    assert len(calls) == 2


def test_max_retries_zero_single_attempt(ds_settings, monkeypatch):
    monkeypatch.setattr(ds_settings, "ai_llm_max_retries", 0, raising=False)
    client, calls = _mock_client(["不是 JSON"])
    with pytest.raises(RuntimeError):
        _provider(client).generate(_context())
    assert len(calls) == 1
