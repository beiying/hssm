"""管理台运行时分析依据配置：库覆盖环境默认，保存后无需清 Settings 缓存。"""
import sqlalchemy as sa

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.audit_log import AuditLog
from tests.conftest import auth_header
from tests.test_ai_full_analysis import _run_full

RUNTIME_PATH = "/api/v1/admin/ai-config/runtime"
RESET_PATH = "/api/v1/admin/ai-config/runtime/reset"


def _ai_config(client, admin_token) -> dict:
    resp = client.get("/api/v1/admin/ai-config", headers=auth_header(admin_token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _put_runtime(client, token, **payload):
    return client.put(RUNTIME_PATH, headers=auth_header(token), json=payload)


def _reset_runtime(client, token):
    return client.post(RESET_PATH, headers=auth_header(token))


def _clear_runtime_rows() -> None:
    with SessionLocal() as db:
        db.execute(sa.text("DELETE FROM runtime_settings"))
        db.commit()


def test_ai_config_runtime_fields_follow_env_when_no_override(client, admin_token):
    _clear_runtime_rows()
    body = _ai_config(client, admin_token)
    settings = get_settings()
    assert body["evidence_mode"] == settings.ai_evidence_mode
    assert body["knowledge_top_k"] == settings.ai_knowledge_top_k
    assert body["knowledge_min_score"] == settings.knowledge_min_score
    assert body["evidence_mode_source"] == "env"
    assert body["knowledge_top_k_source"] == "env"
    assert body["knowledge_min_score_source"] == "env"


def test_admin_put_runtime_settings_takes_effect_without_cache_clear(
    client, admin_token
):
    _clear_runtime_rows()
    try:
        resp = _put_runtime(
            client,
            admin_token,
            evidence_mode="knowledge_only",
            knowledge_top_k=8,
            knowledge_min_score=0.42,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["evidence_mode"] == "knowledge_only"
        assert body["knowledge_top_k"] == 8
        assert body["knowledge_min_score"] == 0.42
        assert body["evidence_mode_source"] == "admin"
        assert body["knowledge_top_k_source"] == "admin"
        assert body["knowledge_min_score_source"] == "admin"
        # 不调用 get_settings.cache_clear()：进程缓存仍是 env 默认
        assert get_settings().ai_evidence_mode == "rule_corpus"
        again = _ai_config(client, admin_token)
        assert again["evidence_mode"] == "knowledge_only"
        assert again["knowledge_top_k"] == 8
        assert again["knowledge_min_score"] == 0.42
    finally:
        _clear_runtime_rows()


def test_runtime_override_wins_over_later_env_change(
    client, admin_token, monkeypatch
):
    _clear_runtime_rows()
    try:
        saved = _put_runtime(
            client,
            admin_token,
            evidence_mode="knowledge_only",
            knowledge_top_k=5,
            knowledge_min_score=0.3,
        )
        assert saved.status_code == 200, saved.text
        monkeypatch.setenv("AI_EVIDENCE_MODE", "rule_corpus")
        monkeypatch.setenv("AI_KNOWLEDGE_TOP_K", "3")
        monkeypatch.setenv("KNOWLEDGE_MIN_SCORE", "0.1")
        get_settings.cache_clear()
        body = _ai_config(client, admin_token)
        assert body["evidence_mode"] == "knowledge_only"
        assert body["knowledge_top_k"] == 5
        assert body["knowledge_min_score"] == 0.3
        assert body["evidence_mode_source"] == "admin"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        _clear_runtime_rows()


def test_reset_runtime_settings_falls_back_to_env(client, admin_token):
    _clear_runtime_rows()
    try:
        saved = _put_runtime(
            client,
            admin_token,
            evidence_mode="knowledge_only",
            knowledge_top_k=7,
            knowledge_min_score=0.55,
        )
        assert saved.status_code == 200, saved.text
        reset = _reset_runtime(client, admin_token)
        assert reset.status_code == 200, reset.text
        body = reset.json()
        settings = get_settings()
        assert body["evidence_mode"] == settings.ai_evidence_mode
        assert body["knowledge_top_k"] == settings.ai_knowledge_top_k
        assert body["knowledge_min_score"] == settings.knowledge_min_score
        assert body["evidence_mode_source"] == "env"
        assert body["knowledge_top_k_source"] == "env"
        assert body["knowledge_min_score_source"] == "env"
    finally:
        _clear_runtime_rows()


def test_put_runtime_settings_rejects_doctor(client, alice_token):
    resp = _put_runtime(
        client,
        alice_token,
        evidence_mode="knowledge_only",
        knowledge_top_k=8,
        knowledge_min_score=0.4,
    )
    assert resp.status_code == 403


def test_put_runtime_settings_rejects_invalid_values(client, admin_token):
    bad_mode = _put_runtime(
        client,
        admin_token,
        evidence_mode="knowledge_and_rules",
        knowledge_top_k=3,
        knowledge_min_score=0.1,
    )
    assert bad_mode.status_code == 422
    bad_top_k = _put_runtime(
        client,
        admin_token,
        evidence_mode="rule_corpus",
        knowledge_top_k=0,
        knowledge_min_score=0.1,
    )
    assert bad_top_k.status_code == 422
    bad_score = _put_runtime(
        client,
        admin_token,
        evidence_mode="rule_corpus",
        knowledge_top_k=3,
        knowledge_min_score=1.5,
    )
    assert bad_score.status_code == 422


def test_next_analysis_uses_runtime_evidence_mode_and_snapshots_retrieval(
    client, admin_token, alice_token
):
    _clear_runtime_rows()
    try:
        saved = _put_runtime(
            client,
            admin_token,
            evidence_mode="knowledge_only",
            knowledge_top_k=6,
            knowledge_min_score=0.33,
        )
        assert saved.status_code == 200, saved.text
        assert get_settings().ai_evidence_mode == "rule_corpus"
        case_id, task = _run_full(client, alice_token, name="运行时依据模式客户")
        assert task.status == "succeeded", task.error
        assert task.evidence_mode == "knowledge_only"
        assert task.rule_set_version == "none"
        assert task.knowledge_top_k == 6
        assert task.knowledge_min_score == 0.33
        brief = client.get(
            f"/api/v1/cases/{case_id}/ai-analysis",
            headers=auth_header(alice_token),
        )
        assert brief.status_code == 200, brief.text
        latest = brief.json()["latest_task"]
        assert latest["evidence_mode"] == "knowledge_only"
        assert latest["knowledge_top_k"] == 6
        assert latest["knowledge_min_score"] == 0.33
    finally:
        _clear_runtime_rows()


def test_historical_task_snapshot_unchanged_after_runtime_switch(
    client, admin_token, alice_token
):
    _clear_runtime_rows()
    try:
        _, first = _run_full(client, alice_token, name="切换前规则模式客户")
        assert first.evidence_mode == "rule_corpus"
        first_id = first.id
        saved = _put_runtime(
            client,
            admin_token,
            evidence_mode="knowledge_only",
            knowledge_top_k=4,
            knowledge_min_score=0.2,
        )
        assert saved.status_code == 200, saved.text
        with SessionLocal() as db:
            row = db.get(AiAnalysisTask, first_id)
            assert row is not None
            assert row.evidence_mode == "rule_corpus"
            assert row.knowledge_top_k == get_settings().ai_knowledge_top_k
            assert row.knowledge_min_score == get_settings().knowledge_min_score
    finally:
        _clear_runtime_rows()


def test_runtime_settings_change_writes_audit(client, admin_token, admin_id):
    _clear_runtime_rows()
    try:
        saved = _put_runtime(
            client,
            admin_token,
            evidence_mode="knowledge_only",
            knowledge_top_k=8,
            knowledge_min_score=0.5,
        )
        assert saved.status_code == 200, saved.text
        with SessionLocal() as db:
            row = db.scalars(
                sa.select(AuditLog)
                .where(AuditLog.event_type == "runtime_ai_settings_changed")
                .order_by(AuditLog.id.desc())
            ).first()
            assert row is not None
            assert row.user_id == admin_id
            assert row.meta is not None
            assert row.meta["after"]["evidence_mode"] == "knowledge_only"
            assert row.meta["after"]["knowledge_top_k"] == 8
            assert row.meta["before"]["evidence_mode"] == "rule_corpus"
    finally:
        _clear_runtime_rows()
