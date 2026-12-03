"""G5：知识检索 API（真实迁移库：排序/一致性/空态/校验/审计/无结论字段）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.knowledge.fixtures import knowledge_documents as fixtures
from app.models.audit_log import AuditLog
from tests.conftest import auth_header

QUERY = "总胆固醇升高的机制与血管健康"

# 白名单断言：检索结果只允许证据素材字段，禁止任何医学结论/建议类字段
_ITEM_KEYS = {
    "chunk_id",
    "document_id",
    "title",
    "source_type",
    "version",
    "system",
    "section",
    "page",
    "content",
    "evidence_level",
    "doc_kind",  # Knowledge-evidence-mode 卡 A：文献 / 规则型三子类（迁移 0014）
    "is_demo",
    "score",
}


def _search(client, token, **body):
    return client.post(
        "/api/v1/knowledge/search", json=body, headers=auth_header(token)
    )


def test_search_requires_auth(client):
    resp = client.post("/api/v1/knowledge/search", json={"query": "总胆固醇"})
    assert resp.status_code == 401


def test_search_query_required_and_nonblank(client, alice_token):
    assert _search(client, alice_token).status_code == 422
    assert _search(client, alice_token, query="   ").status_code == 422


def test_search_top_k_bounds(client, alice_token):
    assert _search(client, alice_token, query="尿酸", top_k=0).status_code == 422
    assert _search(client, alice_token, query="尿酸", top_k=21).status_code == 422
    assert _search(client, alice_token, query="尿酸", top_k=20).status_code == 200


def test_search_invalid_system_422(client, alice_token):
    resp = _search(client, alice_token, query="尿酸", system="cardio")
    assert resp.status_code == 422


def test_search_returns_ranked_demo_chunks(client, alice_token):
    resp = _search(client, alice_token, query=QUERY, top_k=5)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["embedding_provider"] == "local_hash"
    results = data["results"]
    assert results, "演示库应命中总胆固醇相关 chunk"
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)
    for item in results:
        assert set(item.keys()) == _ITEM_KEYS
        assert item["is_demo"] is True
        assert item["evidence_level"] in ("demo-a", "demo-b")
        assert item["version"] == fixtures.KNOWLEDGE_VERSION
        assert -1.0 <= item["score"] <= 1.0
        assert item["content"].strip()
    # 相关性抽查：首位命中应与胆固醇话题相关
    top = results[0]
    assert "胆固醇" in top["title"] + top["content"]


def test_search_deterministic_repeat(client, alice_token):
    first = _search(client, alice_token, query=QUERY).json()
    second = _search(client, alice_token, query=QUERY).json()
    assert first == second


def test_search_unmatched_topic_returns_empty(client, alice_token):
    resp = _search(client, alice_token, query="量子纠缠与夸克碰撞实验")
    assert resp.status_code == 200
    assert resp.json()["results"] == []


def test_search_system_filter(client, alice_token):
    # 过滤后：要么为空，要么全部来自所筛选系统（不伪造、不越界）
    resp = _search(client, alice_token, query="胆固醇 脂蛋白 血脂", system="gut")
    assert resp.status_code == 200
    assert all(r["system"] == "gut" for r in resp.json()["results"])

    resp2 = _search(client, alice_token, query="总胆固醇升高的机制", system="vascular")
    assert resp2.status_code == 200
    results2 = resp2.json()["results"]
    assert results2, "血管系统应命中总胆固醇文档"
    assert all(r["system"] == "vascular" for r in results2)


def test_documents_listed_all_demo(client, alice_token):
    resp = client.get("/api/v1/knowledge/documents", headers=auth_header(alice_token))
    assert resp.status_code == 200
    docs = resp.json()
    assert 8 <= len(docs) <= 12
    for doc in docs:
        assert doc["is_demo"] is True
        assert doc["version"] == fixtures.KNOWLEDGE_VERSION
        assert doc["status"] == "active"
        assert doc["chunk_count"] >= 1
        assert "合成" in doc["source_name"]


def test_chunks_traceable_to_documents():
    with SessionLocal() as db:
        orphans = db.execute(
            sa.text(
                "SELECT count(*) FROM knowledge_chunks c "
                "LEFT JOIN knowledge_documents d ON d.id = c.document_id "
                "WHERE d.id IS NULL"
            )
        ).scalar_one()
        assert orphans == 0
        versions = db.execute(
            sa.text("SELECT count(DISTINCT version) FROM knowledge_documents")
        ).scalar_one()
        assert versions == 1


def test_audit_knowledge_searched(client, alice_token):
    resp = _search(client, alice_token, query="尿酸代谢途径", top_k=3)
    assert resp.status_code == 200
    with SessionLocal() as db:
        row = (
            db.execute(
                sa.select(AuditLog)
                .where(AuditLog.event_type == "knowledge_searched")
                .order_by(AuditLog.id.desc())
            )
            .scalars()
            .first()
        )
        assert row is not None
        assert row.meta["query"] == "尿酸代谢途径"
        assert row.meta["top_k"] == 3
        assert row.meta["result_count"] == len(resp.json()["results"])


def test_audit_knowledge_documents_listed(client, alice_token):
    resp = client.get("/api/v1/knowledge/documents", headers=auth_header(alice_token))
    assert resp.status_code == 200
    with SessionLocal() as db:
        row = (
            db.execute(
                sa.select(AuditLog)
                .where(AuditLog.event_type == "knowledge_documents_listed")
                .order_by(AuditLog.id.desc())
            )
            .scalars()
            .first()
        )
        assert row is not None
