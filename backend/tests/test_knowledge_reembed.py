"""Knowledge-embedding（卡 B）：全量重嵌入端点 + ai-config 扩展（桩 Provider，离线）。

- 重嵌入只处理 embedding_provider != 当前 Provider 的文档，原地更新块向量
  （chunk id / seq 不变——历史引用不断链），翻新文档行，审计 knowledge_reembedded；
- 单文档失败如实进失败清单、其余继续；
- 医生 403；ai-config 暴露 embedding 模型 / 维度 / 密钥掩码 / 阈值 / 需重嵌入数。
会话共享库：重嵌入会波及夹具 12 篇，用例收尾按 LocalHashEmbedding 全量复位。
"""
import sqlalchemy as sa

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.provider import EMBEDDING_DIM
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from tests.conftest import auth_header
from tests.test_admin_console import _audit_exists
from tests.test_admin_knowledge import META, TEXT, _delete_doc

STUB_KEY = "openai_compatible:stub-model"


class _StubProvider:
    """桩：向量首位 = 文本长度（与 hash 无关，可辨识已被重嵌入）；含 fail_on 文本即失败。"""

    name = STUB_KEY
    dimension = EMBEDDING_DIM

    def __init__(self, fail_on: str | None = None) -> None:
        self.fail_on = fail_on
        self.calls = 0

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail_on and any(self.fail_on in t for t in texts):
            raise RuntimeError("embedding 接口调用失败（3 次尝试）：HTTP 500")
        return [[float(len(t))] + [0.0] * (self.dimension - 1) for t in texts]


def _restore_hash_embeddings() -> None:
    """会话共享库复位：全部文档 provider 回 local_hash，块向量按 hash 重算。"""
    with SessionLocal() as db:
        for doc in db.scalars(sa.select(KnowledgeDocument)).all():
            doc.embedding_provider = "local_hash"
        chunks = db.scalars(sa.select(KnowledgeChunk)).all()
        vectors = LocalHashEmbedding().embed_texts([c.content for c in chunks])
        for chunk, vector in zip(chunks, vectors, strict=True):
            chunk.embedding = vector
        db.commit()


def _reembed(client, token) -> dict:
    resp = client.post(
        "/api/v1/admin/knowledge/re-embed", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _use_stub(monkeypatch, provider: _StubProvider) -> None:
    monkeypatch.setattr(
        "app.services.admin_knowledge_service.get_embedding_provider",
        lambda: provider,
    )


# ---------------------------------------------------------------- 重嵌入


def test_reembed_with_nothing_pending_is_noop(client, admin_token, monkeypatch):
    _restore_hash_embeddings()
    _use_stub(monkeypatch, LocalHashEmbedding())  # 当前 = local_hash，与全库一致
    body = _reembed(client, admin_token)
    assert body == {
        "embedding_provider": "local_hash",
        "documents": 0,
        "chunks": 0,
        "failed": [],
    }


def test_reembed_updates_stale_documents_in_place_and_audits(
    client, admin_token, monkeypatch
):
    doc = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "title": "待重嵌入文档", "text": TEXT},
        headers=auth_header(admin_token),
    ).json()
    try:
        with SessionLocal() as db:  # 模拟：向量来自旧模型（陈旧空间）
            db.get(KnowledgeDocument, doc["id"]).embedding_provider = "openai_compatible:old"
            db.commit()
            before = {
                c.id: (c.seq, c.content) for c in db.scalars(
                    sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc["id"])
                )
            }
        pending = client.get(
            "/api/v1/admin/ai-config", headers=auth_header(admin_token)
        ).json()["pending_reembed_count"]
        assert pending >= 1
        # admin 列表按「向量空间 != 当前 Provider」逐篇标注（规则只在服务端）
        listed = {
            d["id"]: d["needs_reembed"]
            for d in client.get(
                "/api/v1/admin/knowledge/documents", headers=auth_header(admin_token)
            ).json()
        }
        assert listed[doc["id"]] is True
        assert all(v is False for i, v in listed.items() if i != doc["id"])

        stub = _StubProvider()
        _use_stub(monkeypatch, stub)
        body = _reembed(client, admin_token)
        assert body["embedding_provider"] == STUB_KEY
        assert body["failed"] == []
        assert body["documents"] >= 1
        assert body["chunks"] >= len(before)

        with SessionLocal() as db:
            row = db.get(KnowledgeDocument, doc["id"])
            assert row.embedding_provider == STUB_KEY
            chunks = db.scalars(
                sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc["id"])
            ).all()
            # 原地更新：chunk id / seq / content 不变（历史引用不断链），仅向量翻新
            assert {c.id: (c.seq, c.content) for c in chunks} == before
            assert all(c.embedding[0] == float(len(c.content)) for c in chunks)
        assert _audit_exists("knowledge_reembedded", doc["id"]) is False  # 事件挂全库不挂单文档
        with SessionLocal() as db:
            from app.models.audit_log import AuditLog

            meta = db.execute(
                sa.select(AuditLog.meta).where(
                    AuditLog.event_type == "knowledge_reembedded"
                ).order_by(AuditLog.id.desc()).limit(1)
            ).scalar_one()
        assert meta["embedding_provider"] == STUB_KEY
        assert meta["documents"] == body["documents"]
        assert meta["chunks"] == body["chunks"]
        assert meta["failed"] == 0
    finally:
        _delete_doc(doc["id"])
        _restore_hash_embeddings()


def test_reembed_single_document_failure_continues_others(
    client, admin_token, monkeypatch
):
    doc = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "title": "重嵌入失败文档", "text": TEXT},
        headers=auth_header(admin_token),
    ).json()
    try:
        with SessionLocal() as db:
            db.get(KnowledgeDocument, doc["id"]).embedding_provider = "openai_compatible:old"
            db.commit()
            fixture_ids = db.scalars(
                sa.select(KnowledgeDocument.id).where(KnowledgeDocument.id != doc["id"])
            ).all()
        # 夹具也已翻新（上个用例收尾复位后为 local_hash），桩只对含 uric acid 的文档失败
        _use_stub(monkeypatch, _StubProvider(fail_on="uric acid"))
        body = _reembed(client, admin_token)
        assert [f["document_id"] for f in body["failed"]] == [doc["id"]]
        assert body["failed"][0]["title"] == "重嵌入失败文档"
        assert "HTTP 500" in body["failed"][0]["error"]
        assert body["documents"] == len(fixture_ids)
        with SessionLocal() as db:
            # 失败文档保持原 provider 与原向量（不被半改）；其余已翻新
            assert db.get(KnowledgeDocument, doc["id"]).embedding_provider == "openai_compatible:old"
            assert all(
                db.get(KnowledgeDocument, i).embedding_provider == STUB_KEY
                for i in fixture_ids
            )
    finally:
        _delete_doc(doc["id"])
        _restore_hash_embeddings()


def test_reembed_forbidden_for_doctor(client, alice_token):
    resp = client.post("/api/v1/admin/knowledge/re-embed", headers=auth_header(alice_token))
    assert resp.status_code == 403


class _UnconfiguredProvider(_StubProvider):
    """模拟真实 Provider 缺配置：任何输入（含空列表预检）都报错。"""

    name = "openai_compatible:unconfigured"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("EMBEDDING_API_KEY 未配置（backend/.env），无法调用真实 embedding")


def test_reembed_with_missing_config_fails_fast(client, admin_token, monkeypatch):
    """配置错误不是逐篇失败：预检即 503 + 明确信息，不写审计、不改任何文档。"""
    _restore_hash_embeddings()
    with SessionLocal() as db:
        db.get(KnowledgeDocument, 1).embedding_provider = "openai_compatible:old"
        db.commit()
    try:
        _use_stub(monkeypatch, _UnconfiguredProvider())
        resp = client.post("/api/v1/admin/knowledge/re-embed", headers=auth_header(admin_token))
        assert resp.status_code == 503
        body = resp.json()
        assert body["code"] == "embedding_unavailable"
        assert "EMBEDDING_API_KEY" in body["message"]
        with SessionLocal() as db:
            assert db.get(KnowledgeDocument, 1).embedding_provider == "openai_compatible:old"
    finally:
        _restore_hash_embeddings()


# ---------------------------------------------------------------- ai-config 扩展


def test_ai_config_exposes_embedding_fields(client, admin_token):
    _restore_hash_embeddings()
    body = client.get("/api/v1/admin/ai-config", headers=auth_header(admin_token)).json()
    assert body["embedding_provider"] == "local_hash"
    assert body["embedding_model"] == ""
    assert body["embedding_dimension"] == EMBEDDING_DIM
    assert body["embedding_key_configured"] is False
    assert body["embedding_key_masked"] is None
    assert body["knowledge_min_score"] == 0.1
    assert body["pending_reembed_count"] == 0


def test_ai_config_masks_embedding_key(client, admin_token, monkeypatch):
    secret = "sk-embedding-secret-123456"
    for key, value in (
        ("EMBEDDING_PROVIDER", "openai_compatible"),
        ("EMBEDDING_BASE_URL", "https://embed.test/v1"),
        ("EMBEDDING_MODEL", "test-embedding"),
        ("EMBEDDING_API_KEY", secret),
    ):
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        resp = client.get("/api/v1/admin/ai-config", headers=auth_header(admin_token))
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    body = resp.json()
    assert body["embedding_provider"] == "openai_compatible"
    assert body["embedding_model"] == "test-embedding"
    assert body["embedding_key_configured"] is True
    assert body["embedding_key_masked"] == "sk-em***"
    assert secret not in resp.text
    # 混嵌防护键含模型名：全库（local_hash）均需重嵌入
    assert body["pending_reembed_count"] >= 12


def test_ai_config_survives_invalid_embedding_dimension(client, admin_token, monkeypatch):
    """维度≠1024 时工厂拒绝，但配置页仍须可读（需重嵌入数按未知返回）。"""
    for key, value in (
        ("EMBEDDING_PROVIDER", "openai_compatible"),
        ("EMBEDDING_BASE_URL", "https://embed.test/v1"),
        ("EMBEDDING_MODEL", "test-embedding"),
        ("EMBEDDING_API_KEY", "sk-x"),
        ("EMBEDDING_DIMENSION", "768"),
    ):
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        resp = client.get("/api/v1/admin/ai-config", headers=auth_header(admin_token))
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert resp.status_code == 200
    assert resp.json()["embedding_dimension"] == 768
    assert resp.json()["pending_reembed_count"] is None
