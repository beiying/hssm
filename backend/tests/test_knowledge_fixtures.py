"""G5：知识演示夹具结构校验（数量/字段/八系统覆盖/合成标注/嵌入确定性）。"""
from app.knowledge.fixtures import knowledge_documents as fixtures
from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.rules.engine import SYSTEMS


def test_document_count_in_range():
    assert 8 <= len(fixtures.DOCUMENTS) <= 12


def test_document_codes_unique():
    codes = [d["code"] for d in fixtures.DOCUMENTS]
    assert len(codes) == len(set(codes))


def test_all_documents_demo_and_synthetic():
    docs, _ = fixtures.build_fixture_rows(LocalHashEmbedding())
    for row in docs:
        assert row["is_demo"] is True
        assert row["source_type"] == "demo_synthetic"
        assert "合成" in row["source_name"]
        assert row["status"] == "active"
        assert row["version"] == fixtures.KNOWLEDGE_VERSION
        assert row["system"] in SYSTEMS
        assert row["evidence_level"] in ("demo-a", "demo-b")
        assert row["title"].strip()


def test_all_eight_systems_covered():
    assert {d["system"] for d in fixtures.DOCUMENTS} == set(SYSTEMS)


def test_chunk_count_in_range():
    total = sum(len(d["chunks"]) for d in fixtures.DOCUMENTS)
    assert 30 <= total <= 60


def test_chunk_fields_and_seq_ordering():
    for doc in fixtures.DOCUMENTS:
        seqs = [c["seq"] for c in doc["chunks"]]
        assert seqs == list(range(len(seqs))), f"{doc['code']} seq 应从 0 连续编号"
        for chunk in doc["chunks"]:
            assert len(chunk["content"].strip()) >= 20
            assert chunk["section"].strip()
            assert isinstance(chunk["page"], int) and chunk["page"] >= 1


def test_build_fixture_rows_deterministic():
    docs_a, chunks_a = fixtures.build_fixture_rows(LocalHashEmbedding())
    docs_b, chunks_b = fixtures.build_fixture_rows(LocalHashEmbedding())
    assert docs_a == docs_b
    assert chunks_a == chunks_b


def test_build_fixture_rows_embedding_shape_and_fk():
    provider = LocalHashEmbedding()
    docs, chunks = fixtures.build_fixture_rows(provider)
    doc_ids = {d["id"] for d in docs}
    assert doc_ids == set(range(1, len(docs) + 1))
    assert all(c["document_id"] in doc_ids for c in chunks)
    assert all(len(c["embedding"]) == provider.dimension for c in chunks)
    assert all(isinstance(c["embedding"][0], float) for c in chunks)
