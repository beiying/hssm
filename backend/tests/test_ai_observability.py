"""Langfuse LLM 可观测性接入测试（TDD）。

覆盖：
1. 配置默认值与关闭态零初始化（不触网、不开启 Agent 插桩）；
2. 开启态幂等初始化（Langfuse 参数 + Pydantic AI Agent.instrument_all(include_content)）；
3. full_analysis 完整 Trace 树：根 trace 属性（去标识、无姓名/手机号/密钥）、三段 attempt span、
   校验墙驳回事件、knowledge 回落事件、终态 outcome/score 与 flush；
4. 任务失败时记录 ERROR / task_succeeded=0 并如实落 failed（不吞业务异常）；
5. 故障隔离：Langfuse 任意环节抛异常（初始化 / span / event / score / flush）时，
   AI 分析照常 succeeded；
6. 旧版 DeepSeekProvider._chat 的 generation 包装与故障隔离。
"""
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from pydantic_ai import Agent
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.ai import observability as obs
from app.ai.deepseek_provider import DeepSeekProvider
from app.core.config import Settings, get_settings
from tests.test_ai_guardrails import _eight, _run, scripted  # noqa: F401


class _RecordingSpan:
    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record

    def update(self, **kwargs: Any) -> None:
        self.record.setdefault("updates", []).append(kwargs)


class _FakeLangfuse:
    """内存记录型 Langfuse 替身（不发起网络请求）。"""

    def __init__(self, **kwargs: Any) -> None:
        self.init_kwargs = kwargs
        self.observations: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.scores: list[dict[str, Any]] = []
        self.flushed = 0
        self.shutdown_called = 0

    @contextmanager
    def start_as_current_observation(self, **kwargs: Any):
        rec = dict(kwargs)
        self.observations.append(rec)
        yield _RecordingSpan(rec)

    def create_event(self, **kwargs: Any) -> None:
        self.events.append(dict(kwargs))

    def score_current_trace(self, **kwargs: Any) -> None:
        self.scores.append(dict(kwargs))

    def flush(self) -> None:
        self.flushed += 1

    def shutdown(self) -> None:
        self.shutdown_called += 1


class _BrokenLangfuse:
    """所有方法均抛异常的故障替身，用于验证观测旁路故障隔离。"""

    def __init__(self, **kwargs: Any) -> None:
        pass

    @contextmanager
    def start_as_current_observation(self, **kwargs: Any):
        raise RuntimeError("langfuse ingest down")
        yield  # pragma: no cover

    def create_event(self, **kwargs: Any) -> None:
        raise RuntimeError("langfuse event down")

    def score_current_trace(self, **kwargs: Any) -> None:
        raise RuntimeError("langfuse score down")

    def flush(self) -> None:
        raise RuntimeError("langfuse flush timeout")

    def shutdown(self) -> None:
        raise RuntimeError("langfuse shutdown error")


@pytest.fixture(autouse=True)
def _reset_observability():
    """每条用例前后复位观测状态与 Settings 缓存，避免跨用例污染。"""
    obs.reset_observability_for_tests()
    get_settings.cache_clear()
    yield
    obs.reset_observability_for_tests()
    get_settings.cache_clear()


def _enable_langfuse(
    monkeypatch,
    client_cls,
    *,
    capture_content: bool = True,
    propagated: list[dict[str, Any]] | None = None,
) -> list[Any]:
    created: list[Any] = []

    def _factory(**kwargs: Any):
        inst = client_cls(**kwargs)
        created.append(inst)
        return inst

    @contextmanager
    def _fake_propagate(**kwargs: Any):
        if propagated is not None:
            propagated.append(dict(kwargs))
        yield

    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test-placeholder")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test-placeholder")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://langfuse.local:3000")
    monkeypatch.setenv("LANGFUSE_CAPTURE_CONTENT", "true" if capture_content else "false")
    get_settings.cache_clear()

    monkeypatch.setattr(obs, "_create_langfuse_client", _factory)
    monkeypatch.setattr(obs, "_propagate_attributes", _fake_propagate)
    return created


# ---------------------------------------------------------------- 1. 配置与初始化


def test_settings_has_langfuse_defaults():
    """Settings 提供 Langfuse 配置字段，默认关闭、允许上报正文。"""
    s = Settings(_env_file=None)
    assert s.langfuse_enabled is False
    assert s.langfuse_public_key == ""
    assert s.langfuse_secret_key == ""
    assert s.langfuse_base_url == ""
    assert s.langfuse_capture_content is True


def test_disabled_observability_is_noop(monkeypatch):
    """LANGFUSE_ENABLED=false 时不创建客户端、不开启 Pydantic AI 全局插桩。"""
    created: list[Any] = []
    monkeypatch.setattr(obs, "_create_langfuse_client", lambda **kw: created.append(kw))
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    get_settings.cache_clear()

    assert obs.init_observability() is None
    assert created == []
    assert Agent._instrument_default is False


def test_enabled_without_keys_stays_disabled(monkeypatch):
    """开启但缺关键配置（public/secret/base_url 任一为空）时安全降级为禁用，不抛错。"""
    created: list[Any] = []
    monkeypatch.setattr(obs, "_create_langfuse_client", lambda **kw: created.append(kw))
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://langfuse.local:3000")
    get_settings.cache_clear()

    assert obs.init_observability() is None
    assert created == []


def test_enabled_initializes_langfuse_and_pydantic_ai_instrumentation(monkeypatch):
    """配置齐全时初始化 Langfuse 客户端并按 capture_content 配置 Pydantic AI 插桩。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse, capture_content=True)

    client = obs.init_observability()
    assert client is created[0]
    assert client.init_kwargs["public_key"] == "pk-lf-test-placeholder"
    assert client.init_kwargs["secret_key"] == "sk-lf-test-placeholder"
    assert client.init_kwargs["base_url"] == "http://langfuse.local:3000"
    assert client.init_kwargs["environment"] == "test"
    # FastAPI 0.143 自带 OTel 埋点（scope=fastapi），全局 provider 注册后每个
    # HTTP 请求都会被导成一条 trace——必须屏蔽，否则前端轮询把 Langfuse 刷屏
    assert "fastapi" in (client.init_kwargs.get("blocked_instrumentation_scopes") or [])
    assert isinstance(Agent._instrument_default, InstrumentationSettings)
    assert Agent._instrument_default.include_content is True

    # 幂等：同进程再次调用不重复创建客户端
    assert obs.init_observability() is client
    assert len(created) == 1


def test_capture_content_false_propagates_to_pydantic_ai(monkeypatch):
    """LANGFUSE_CAPTURE_CONTENT=false 时 Pydantic AI 插桩关闭正文上报。"""
    _enable_langfuse(monkeypatch, _FakeLangfuse, capture_content=False)
    obs.init_observability()
    assert isinstance(Agent._instrument_default, InstrumentationSettings)
    assert Agent._instrument_default.include_content is False


# ---------------------------------------------------------------- 2. full_analysis 全链路打点


def test_full_analysis_traces_root_stages_outcome_and_desensitizes(
    client, alice_token, scripted, monkeypatch
):
    """正常三段分析：创建根 trace + 三段 attempt_1 span + outcome score + flush，不含敏感信息。"""
    propagated: list[dict[str, Any]] = []
    created = _enable_langfuse(monkeypatch, _FakeLangfuse, propagated=propagated)

    task = _run(client, alice_token, "观测-正常全链路")
    assert task.status == "succeeded"

    assert len(created) == 1
    lf: _FakeLangfuse = created[0]
    names = [o["name"] for o in lf.observations]
    assert names[0] == "full_analysis"
    assert "stage.state.attempt_1" in names
    assert "stage.decision.attempt_1" in names
    assert "stage.knowledge.attempt_1" in names

    # 属性绑定与脱敏检查
    assert len(propagated) == 1
    attrs = propagated[0]
    assert attrs["session_id"] == f"case-{task.case_id}"
    assert attrs["user_id"] == f"user-{task.triggered_by}"
    assert "rule_corpus" in attrs["tags"]
    serialized = str(attrs) + str(lf.observations)
    assert "sk-lf-test-placeholder" not in serialized
    # 检索分数是浮点，可能碰巧含连续数字；脱敏按测试客户完整手机号核对
    assert "13800000000" not in serialized

    # 终态 score 与 flush
    score_names = {s["name"]: s["value"] for s in lf.scores}
    assert score_names["task_succeeded"] == 1
    assert "health_score" in score_names
    assert lf.flushed >= 1


def test_full_analysis_traces_per_system_retrieval_before_stages(
    client, alice_token, scripted, monkeypatch
):
    """八系统预检索必须进入同一条 full_analysis Trace，且早于状态段。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)

    task = _run(client, alice_token, "观测-系统检索")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    names = [o["name"] for o in lf.observations]
    assert names[0] == "full_analysis"
    assert "retrieval.systems" in names
    system_names = [f"retrieval.system.{code}" for code in (
        "liver", "vascular", "gut", "metabolic", "immune",
        "endocrine", "nerve", "musculoskeletal",
    )]
    for name in system_names:
        assert name in names
        obs_rec = next(o for o in lf.observations if o["name"] == name)
        assert obs_rec["as_type"] == "retriever"
        meta = obs_rec["metadata"]
        assert meta["top_k"] == 3
        assert meta["min_score"] == 0.1
        assert obs_rec.get("input", {}).get("query")
        updates = obs_rec.get("updates") or []
        output = next(u["output"] for u in updates if "output" in u)
        assert "hit_count" in output
        assert output["hit_count"] == len(output["hits"])

    first_stage = names.index("stage.state.attempt_1")
    assert names.index("retrieval.systems") < first_stage
    assert max(names.index(n) for n in system_names) < first_stage


def test_retrieval_trace_omits_query_and_chunk_text_when_capture_disabled(
    client, alice_token, scripted, monkeypatch
):
    """关闭正文上报时，检索观测只留长度与命中标识，不含 query / chunk 正文。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse, capture_content=False)

    task = _run(client, alice_token, "观测-检索脱敏")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    retrievers = [o for o in lf.observations if o.get("as_type") == "retriever"]
    assert len(retrievers) >= 8
    for rec in retrievers:
        payload = rec.get("input") or {}
        assert "query" not in payload
        assert isinstance(payload.get("query_chars"), int)
        for update in rec.get("updates") or []:
            output = update.get("output") or {}
            for hit in output.get("hits") or []:
                assert "content" not in hit
                assert "chunk_id" in hit


def test_knowledge_mode_traces_intervention_retrieval(
    client, alice_token, scripted, monkeypatch
):
    """知识模式在状态段之后记录干预文献检索。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_only")
    get_settings.cache_clear()

    task = _run(client, alice_token, "观测-干预检索")
    assert task.status == "succeeded"
    assert task.evidence_mode == "knowledge_only"

    lf: _FakeLangfuse = created[0]
    names = [o["name"] for o in lf.observations]
    assert "retrieval.intervention" in names
    rec = next(o for o in lf.observations if o["name"] == "retrieval.intervention")
    assert rec["as_type"] == "retriever"
    assert rec["metadata"]["top_k"] == 6
    assert rec["metadata"]["system"] is None
    assert names.index("stage.state.attempt_1") < names.index("retrieval.intervention")
    assert names.index("retrieval.intervention") < names.index("stage.decision.attempt_1")


def test_full_analysis_traces_snapshot_evidence_visibility_and_score(
    client, alice_token, scripted, monkeypatch
):
    """根 Trace 从输入快照开始，并记录依据装载、引用编号、各段可见依据与正式评分。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)

    task = _run(client, alice_token, "观测-主路径补齐")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    names = [o["name"] for o in lf.observations]
    assert names[0] == "full_analysis"
    for name in (
        "input.snapshot",
        "evidence.load",
        "evidence.refs",
        "evidence.stage.state",
        "evidence.stage.decision",
        "evidence.stage.knowledge",
        "scoring.compute",
    ):
        assert name in names

    assert names.index("input.snapshot") < names.index("retrieval.systems")
    assert names.index("evidence.load") < names.index("retrieval.systems")
    assert names.index("retrieval.systems") < names.index("evidence.refs")
    assert names.index("evidence.refs") < names.index("stage.state.attempt_1")
    assert names.index("stage.knowledge.attempt_1") < names.index("scoring.compute")

    root = lf.observations[0]
    assert root["metadata"]["knowledge_top_k"] == 3
    assert root["metadata"]["knowledge_min_score"] == 0.1

    snapshot = next(o for o in lf.observations if o["name"] == "input.snapshot")
    snap_out = next(u["output"] for u in snapshot.get("updates") or [] if "output" in u)
    assert snap_out["indicator_count"] >= 1
    assert "indicators" in snap_out

    refs = next(o for o in lf.observations if o["name"] == "evidence.refs")
    refs_out = next(u["output"] for u in refs.get("updates") or [] if "output" in u)
    assert refs_out["ref_count"] == len(refs_out["refs"])
    if refs_out["refs"]:
        assert {"ref", "chunk_id", "document_id", "kind"} <= set(refs_out["refs"][0])

    score = next(o for o in lf.observations if o["name"] == "scoring.compute")
    score_out = next(u["output"] for u in score.get("updates") or [] if "output" in u)
    assert score_out["score"] == task.score
    assert score_out["formula_version"]


def test_snapshot_and_refs_omit_content_when_capture_disabled(
    client, alice_token, scripted, monkeypatch
):
    """关闭正文时，输入快照与引用编号表不含指标值和 quote。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse, capture_content=False)

    task = _run(client, alice_token, "观测-主路径脱敏")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    snapshot = next(o for o in lf.observations if o["name"] == "input.snapshot")
    snap_out = next(u["output"] for u in snapshot.get("updates") or [] if "output" in u)
    assert "indicators" not in snap_out
    assert "text_blocks" not in snap_out
    assert snap_out["indicator_count"] >= 1

    refs = next(o for o in lf.observations if o["name"] == "evidence.refs")
    refs_out = next(u["output"] for u in refs.get("updates") or [] if "output" in u)
    for item in refs_out["refs"]:
        assert "quote" not in item


def test_retrieval_emits_embedding_observation(
    client, alice_token, scripted, monkeypatch
):
    """每次向量检索附带 embedding 观测，且不上传向量本身。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)

    task = _run(client, alice_token, "观测-embedding")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    embeddings = [o for o in lf.observations if o.get("as_type") == "embedding"]
    assert len(embeddings) >= 8
    for rec in embeddings:
        assert rec["name"] == "embedding.query"
        assert rec["metadata"]["provider"]
        output = next(u["output"] for u in rec.get("updates") or [] if "output" in u)
        assert output["dimension"] > 0
        assert "vector" not in output


def test_token_budget_records_guardrail_event(
    client, alice_token, scripted, monkeypatch
):
    """token 预算超限时记录 guardrail 事件，任务仍 failed。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    scripted.queue_stage_override(
        "state", {"output": _eight(), "usage": {"total_tokens": 99_999_999}}
    )

    task = _run(client, alice_token, "观测-预算超限")
    assert task.status == "failed"

    lf: _FakeLangfuse = created[0]
    events = [e for e in lf.events if e["name"] == "token_budget_exceeded"]
    assert len(events) == 1
    assert events[0]["metadata"]["token_total"] >= 99_999_999


def test_turn_limit_records_guardrail_event(
    client, alice_token, scripted, monkeypatch
):
    """单阶段轮次超限时记录 guardrail 事件，任务仍 failed。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    monkeypatch.setenv("AI_AGENT_MAX_TURNS", "1")
    get_settings.cache_clear()

    task = _run(client, alice_token, "观测-轮次超限")
    assert task.status == "failed"

    lf: _FakeLangfuse = created[0]
    events = [e for e in lf.events if e["name"] == "turn_limit_exceeded"]
    assert len(events) == 1
    assert events[0]["metadata"]["stage"] == "state"


def test_wall_rejection_and_retry_recorded_on_trace(
    client, alice_token, scripted, monkeypatch
):
    """校验墙驳回后重试成功：记录 attempt_1/attempt_2 两个 span 以及 wall_rejected 事件。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    scripted.queue_stage_override("state", {"systems": _eight()["systems"][:7]})
    scripted.queue_stage_override("state", _eight())

    task = _run(client, alice_token, "观测-墙驳回重试")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    names = [o["name"] for o in lf.observations]
    assert "stage.state.attempt_1" in names
    assert "stage.state.attempt_2" in names
    wall_events = [e for e in lf.events if e["name"] == "wall_rejected"]
    assert len(wall_events) == 1
    assert wall_events[0]["metadata"]["stage"] == "state"
    assert wall_events[0]["metadata"]["attempt"] == 1
    assert len(wall_events[0]["metadata"]["issues"]) == 2


def test_knowledge_fallback_recorded_on_trace(
    client, alice_token, scripted, monkeypatch
):
    """专业解读段触发证据不足回落时，在 trace 中记录 knowledge_fallback 事件。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    # 整格缺失 → 触发 knowledge_fallback（仍首投通过）
    scripted.queue_stage_override("knowledge", {"explanations": []})

    task = _run(client, alice_token, "观测-解读回落")
    assert task.status == "succeeded"

    lf: _FakeLangfuse = created[0]
    fb_events = [e for e in lf.events if e["name"] == "knowledge_fallback"]
    assert len(fb_events) == 1
    assert fb_events[0]["metadata"]["fallback_count"] > 0


def test_failed_analysis_records_error_and_does_not_swallow_exception(
    client, alice_token, scripted, monkeypatch
):
    """两投均败：任务仍如实落 failed，根 trace 记录 ERROR 与 task_succeeded=0 并 flush。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    bad = {"systems": _eight()["systems"][:7]}
    scripted.queue_stage_override("state", bad)
    scripted.queue_stage_override("state", bad)

    task = _run(client, alice_token, "观测-校验失败")
    assert task.status == "failed"

    lf: _FakeLangfuse = created[0]
    root = lf.observations[0]
    updates = root.get("updates", [])
    assert any(u.get("level") == "ERROR" for u in updates)
    score_names = {s["name"]: s["value"] for s in lf.scores}
    assert score_names["task_succeeded"] == 0
    assert lf.flushed >= 1


# ---------------------------------------------------------------- 3. 故障隔离


def test_langfuse_init_failure_does_not_break_analysis(
    client, alice_token, scripted, monkeypatch
):
    """Langfuse 客户端初始化抛异常时，AI 分析照常 succeeded。"""
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test-placeholder")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test-placeholder")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://langfuse.local:3000")
    get_settings.cache_clear()

    def _boom(**kwargs: Any):
        raise RuntimeError("cannot connect langfuse")

    monkeypatch.setattr(obs, "_create_langfuse_client", _boom)

    task = _run(client, alice_token, "观测-初始化故障隔离")
    assert task.status == "succeeded"


def test_langfuse_runtime_errors_do_not_break_analysis(
    client, alice_token, scripted, monkeypatch
):
    """Langfuse span / event / score / flush 全部抛错时，AI 分析照常 succeeded。"""
    _enable_langfuse(monkeypatch, _BrokenLangfuse)

    task = _run(client, alice_token, "观测-运行时故障隔离")
    assert task.status == "succeeded"


# ---------------------------------------------------------------- 4. 旧版 DeepSeekProvider


def test_legacy_deepseek_chat_records_generation_and_isolates_errors(monkeypatch):
    """旧版 DeepSeekProvider._chat 接入 generation 观测且在 Langfuse 故障时照常返回。"""
    created = _enable_langfuse(monkeypatch, _FakeLangfuse)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds-test")
    get_settings.cache_clear()

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                },
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(_handler))
    provider = DeepSeekProvider(client=http_client)
    out = provider._chat(
        get_settings(), [{"role": "user", "content": "ping"}]
    )
    assert out == '{"ok": true}'
    lf: _FakeLangfuse = created[0]
    gens = [o for o in lf.observations if o.get("as_type") == "generation"]
    assert len(gens) == 1
    assert gens[0]["model"] == get_settings().deepseek_model

    # 故障隔离
    obs.reset_observability_for_tests()
    _enable_langfuse(monkeypatch, _BrokenLangfuse)
    out2 = provider._chat(
        get_settings(), [{"role": "user", "content": "ping"}]
    )
    assert out2 == '{"ok": true}'
    http_client.close()
