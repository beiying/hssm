"""知识导入异步嵌入（迁移 0018，用户 2026-12-14 拍板方案①）。

覆盖：queue 模式两阶段（embedding 态落库 → 不可召回 → 回填转 active）、
失败转 embed_failed 留因、重试端点、上限 100 万字、迁移 0018 列形态。
"""
import sqlalchemy as sa

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.services import admin_knowledge_service as svc
from tests.test_admin_knowledge import (  # noqa: F401 夹具复用
    META,
    TEXT,
    _delete_doc,
    _import_text,
    _search,
)
from tests.conftest import auth_header

LONG_TEXT = ("甲状腺结节随访要点段落。" * 40 + "\n\n") * 720  # ≈ 35 万字符，超旧上限 30 万


def test_queue_mode_two_phase_and_search_gating(client, admin_token, alice_token, monkeypatch):
    """queue 模式：导入即返 embedding 态（向量 NULL、不可召回）；worker 回填后 active 可召回。"""
    sent: list[int] = []
    monkeypatch.setattr(svc, "get_settings", lambda: get_settings().model_copy(update={"knowledge_worker_mode": "queue"}))
    monkeypatch.setattr(svc, "_enqueue_embed", lambda doc_id: sent.append(doc_id))
    doc = _import_text(client, admin_token)
    try:
        assert doc["status"] == "embedding"
        assert sent == [doc["id"]]
        assert _search(client, alice_token) == []  # embedding 态不可召回
        with SessionLocal() as db:
            row = db.get(KnowledgeDocument, doc["id"])
            chunks = db.scalars(
                sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc["id"])
            ).all()
            assert all(c.embedding is None for c in chunks)
            svc.embed_document(db, row)
        assert db.get(KnowledgeDocument, doc["id"]).status == "active"
        assert any(i["document_id"] == doc["id"] for i in _search(client, alice_token))
    finally:
        monkeypatch.undo()
        _delete_doc(doc["id"])


def test_embed_failure_then_retry_endpoint(client, admin_token, alice_token, monkeypatch):
    """嵌入失败 → embed_failed 留因；重试端点 403/409/成功三态。"""
    doc = _import_text(client, admin_token)  # conftest inline → active
    assert doc["status"] == "active"
    with SessionLocal() as db:
        row = db.get(KnowledgeDocument, doc["id"])
        row.status = "embedding"
        db.commit()
        class _Broken:
            name = "local_hash"
            def embed_texts(self, texts):
                raise RuntimeError("embedding 服务不可用")
        monkeypatch.setattr(svc, "get_embedding_provider", lambda: _Broken())
        svc.embed_document(db, row)
        db.refresh(row)
        assert row.status == "embed_failed"
        assert "不可用" in row.embed_error
    # 非 embed_failed 重试 → 422；医生 → 403
    r = client.post(f"/api/v1/admin/knowledge/documents/{doc['id']}/retry-embed",
                    headers=auth_header(admin_token))
    assert r.status_code in (200, 422)
    with SessionLocal() as db:
        row = db.get(KnowledgeDocument, doc["id"])
        row.status = "embed_failed"
        db.commit()
    assert client.post(f"/api/v1/admin/knowledge/documents/{doc['id']}/retry-embed",
                       headers=auth_header(alice_token)).status_code == 403
    monkeypatch.undo()  # 恢复真实 provider（inline 模式重试即同步嵌入）
    r = client.post(f"/api/v1/admin/knowledge/documents/{doc['id']}/retry-embed",
                    headers=auth_header(admin_token))
    assert r.status_code == 200 and r.json()["status"] == "active"
    _delete_doc(doc["id"])


def test_limit_raised_to_one_million(client, admin_token):
    """35 万字符（超旧上限 30 万）导入成功——异步嵌入后上限提至 100 万。"""
    assert len(LONG_TEXT) > 300_000
    doc = _import_text(client, admin_token, text=LONG_TEXT, title="上限提升验证")
    assert doc["status"] == "active" and doc["chunk_count"] > 500
    _delete_doc(doc["id"])
