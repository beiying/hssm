"""Knowledge-embedding（卡 B）：文档行 embedding_provider + 混嵌过滤 + 阈值配置化。

- 导入即写入 Provider 名（默认 local_hash），API 返回该字段；
- search_chunks 只召回 embedding_provider == 当前 Provider 的文档（其他向量空间的
  陈旧向量不参与召回）；
- 嵌入失败整篇回滚、不留半成品（不回落 hash）；
- KNOWLEDGE_MIN_SCORE 由配置驱动；search_chunks 可覆盖 min_score（阈值标定用）。
"""
import json

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.openai_compatible_embedding import OpenAICompatibleEmbedding
from app.knowledge.provider import EMBEDDING_DIM
from app.knowledge.search_service import search_chunks
from app.main import app
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from tests.conftest import auth_header
from tests.test_admin_knowledge import META, TEXT, _delete_doc

RELATED_QUERY = "总胆固醇升高的机制与血管健康"
UNRELATED_QUERY = "量子纠缠与夸克碰撞实验"


def _search(client, token, query: str, top_k: int = 5) -> list[dict]:
    """不限系统检索（test_admin_knowledge._search 写死 metabolic，此处不复用）。"""
    resp = client.post(
        "/api/v1/knowledge/search",
        json={"query": query, "top_k": top_k},
        headers=auth_header(token),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["results"]


# ---------------------------------------------------------------- 导入写入 Provider


def test_import_records_embedding_provider(client, admin_token):
    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "title": "记录嵌入提供方", "text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["embedding_provider"] == "local_hash"  # conftest 默认
    with SessionLocal() as db:
        row = db.get(KnowledgeDocument, resp.json()["id"])
        assert row.embedding_provider == "local_hash"
    _delete_doc(resp.json()["id"])


# ---------------------------------------------------------------- 混嵌过滤


def test_search_excludes_documents_from_other_embedding_space(client, alice_token):
    doc_id = None
    with SessionLocal() as db:
        doc_id = db.scalar(
            sa.select(KnowledgeDocument.id).where(KnowledgeDocument.title == "总胆固醇与血管健康")
        )
    assert doc_id is not None
    assert any(i["document_id"] == doc_id for i in _search(client, alice_token, RELATED_QUERY))

    with SessionLocal() as db:  # 模拟：该文档向量来自另一向量空间（换 Provider/模型未重嵌入）
        db.get(KnowledgeDocument, doc_id).embedding_provider = "openai_compatible:other-model"
        db.commit()
    assert not any(
        i["document_id"] == doc_id for i in _search(client, alice_token, RELATED_QUERY)
    )

    with SessionLocal() as db:  # 复位后重新可见
        db.get(KnowledgeDocument, doc_id).embedding_provider = "local_hash"
        db.commit()
    assert any(i["document_id"] == doc_id for i in _search(client, alice_token, RELATED_QUERY))


# ---------------------------------------------------------------- 失败不回落、整篇回滚


class _ExplodingProvider:
    name = "openai_compatible:exploding"
    dimension = EMBEDDING_DIM

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("embedding 接口调用失败（模拟 3 次尝试）")


def test_import_embedding_failure_rolls_back_whole_document(client, admin_token, monkeypatch):
    monkeypatch.setattr(
        "app.services.admin_knowledge_service.get_embedding_provider",
        lambda: _ExplodingProvider(),
    )
    title = "嵌入失败回滚文档"
    # 独立 client：服务端异常转为 500 响应（默认 TestClient 会直接抛出）
    quiet = TestClient(app, raise_server_exceptions=False)
    resp = quiet.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "title": title, "text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 500
    assert resp.json()["code"] == "internal_error"
    with SessionLocal() as db:
        assert db.scalar(
            sa.select(KnowledgeDocument.id).where(KnowledgeDocument.title == title)
        ) is None
        orphans = db.execute(
            sa.text(
                "SELECT count(*) FROM knowledge_chunks c"
                " LEFT JOIN knowledge_documents d ON d.id = c.document_id"
                " WHERE d.id IS NULL"
            )
        ).scalar_one()
        assert orphans == 0  # 无半成品：块随文档一并回滚


# ---------------------------------------------------------------- 阈值配置化


def test_min_score_defaults_keep_hash_baseline(client, alice_token):
    results = _search(client, alice_token, RELATED_QUERY)
    assert results and all(r["score"] >= 0.1 for r in results)
    assert _search(client, alice_token, UNRELATED_QUERY) == []


def test_min_score_driven_by_settings(client, alice_token, monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_MIN_SCORE", "0.99")
    get_settings.cache_clear()
    try:
        assert _search(client, alice_token, RELATED_QUERY) == []
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert _search(client, alice_token, RELATED_QUERY)  # 恢复默认后再次命中


def test_search_chunks_min_score_override_exposes_low_scores():
    """阈值标定需要看到被阈值滤掉的低分命中：min_score 覆盖参数。"""
    with SessionLocal() as db:
        assert search_chunks(db, UNRELATED_QUERY, 5) == []
        low = search_chunks(db, UNRELATED_QUERY, 5, min_score=0.0)
    assert len(low) == 5
    assert all(r.score < 0.1 for r in low)


# ---------------------------------------------------------------- 验收 1：真实 Provider 类接线全链路


def _ones_embedding_api(request: httpx.Request) -> httpx.Response:
    """MockTransport 桩：所有输入返回同一全 1 向量（非零，余弦可用）。"""
    n = len(json.loads(request.read())["input"])
    return httpx.Response(
        200,
        json={"data": [{"index": i, "embedding": [1.0] * EMBEDDING_DIM} for i in range(n)]},
    )


def test_acceptance_real_provider_end_to_end(client, admin_token, alice_token, monkeypatch):
    """MockTransport 桩的 OpenAICompatibleEmbedding 接线：导入写 Provider → 块向量来自桩
    → 检索只命中同 Provider（local_hash 夹具被排除）→ 重嵌入翻回 hash 并恢复可见。"""
    real = OpenAICompatibleEmbedding(
        base_url="https://embed.test/v1",
        model="e2e-model",
        api_key="sk-e2e",
        client=httpx.Client(transport=httpx.MockTransport(_ones_embedding_api)),
        backoff_seconds=0.0,
    )
    monkeypatch.setattr("app.services.admin_knowledge_service.get_embedding_provider", lambda: real)
    monkeypatch.setattr("app.knowledge.search_service.get_embedding_provider", lambda: real)

    resp = client.post(
        "/api/v1/admin/knowledge/documents",
        json={**META, "title": "验收1真实Provider文档", "text": TEXT},
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    doc_id = resp.json()["id"]
    try:
        assert resp.json()["embedding_provider"] == "openai_compatible:e2e-model"
        with SessionLocal() as db:
            row = db.get(KnowledgeDocument, doc_id)
            assert row.embedding_provider == "openai_compatible:e2e-model"
            chunks = db.scalars(
                sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)
            ).all()
            assert chunks and all(c.embedding == [1.0] * EMBEDDING_DIM for c in chunks)

        # 混嵌过滤：查询命中夹具血管文档的话题，但夹具为 local_hash → 只返回新 Provider 文档
        results = _search(client, alice_token, RELATED_QUERY, top_k=10)
        assert results and {r["document_id"] for r in results} == {doc_id}
        assert all(r["score"] == 1.0 for r in results)  # 桩向量全 1：同向

        # 切回真实默认（local_hash）重嵌入：仅新文档翻回 hash，向量与 LocalHash 一致
        monkeypatch.undo()
        resp = client.post("/api/v1/admin/knowledge/re-embed", headers=auth_header(admin_token))
        assert resp.status_code == 200, resp.text
        assert resp.json() == {
            "embedding_provider": "local_hash", "documents": 1, "chunks": len(chunks), "failed": [],
        }
        hash_vectors = LocalHashEmbedding().embed_texts([c.content for c in chunks])
        with SessionLocal() as db:
            row = db.get(KnowledgeDocument, doc_id)
            assert row.embedding_provider == "local_hash"
            stored = db.scalars(
                sa.select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id).order_by(KnowledgeChunk.seq)
            ).all()
        # 列序列化保留 6 位小数，按 1e-5 容差比对
        assert all(
            max(abs(a - b) for a, b in zip(s.embedding, v)) < 1e-5
            for s, v in zip(stored, hash_vectors, strict=True)
        )
        ids = {r["document_id"] for r in _search(client, alice_token, RELATED_QUERY, top_k=10)}
        fixture_vascular = 1  # 夹具《总胆固醇与血管健康》恢复可见
        with SessionLocal() as db:
            fixture_vascular = db.scalar(
                sa.select(KnowledgeDocument.id).where(KnowledgeDocument.title == "总胆固醇与血管健康")
            )
        assert fixture_vascular in ids
    finally:
        _delete_doc(doc_id)
