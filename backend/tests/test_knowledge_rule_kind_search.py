"""知识检索按文档类型过滤（Knowledge-evidence-mode 卡 A 批 2）。

search_chunks 新增 include_rule_kinds（默认 True = rule 模式零变化）；知识模式传
False 排除规则型文档（已全量装载，避免重复编号）。检索结果 / 文档列表携带真实 doc_kind。
"""
import pytest
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.search_service import list_documents, search_chunks
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument


def _make_doc(db, *, title, doc_kind, status="active", system, chunks, version="1") -> int:
    """直插文档 + local_hash 向量块（绕开导入管道，确定性）。"""
    emb = LocalHashEmbedding()
    doc = KnowledgeDocument(
        title=title, source_type="manual", source_name="检索测试", version=version,
        system=system, evidence_level="demo-a", status=status, is_demo=True,
        embedding_provider=emb.name, doc_kind=doc_kind,
    )
    db.add(doc)
    db.flush()
    for seq, content in enumerate(chunks):
        db.add(
            KnowledgeChunk(
                document_id=doc.id, seq=seq, content=content,
                section=f"{seq + 1}", page=seq + 1,
                embedding=emb.embed_texts([content])[0],
            )
        )
    db.commit()
    return doc.id


def _purge(db, *doc_ids: int) -> None:
    """测试收尾硬删（测试 schema 全会话共享，沿 Admin-console 先例）。"""
    for doc_id in doc_ids:
        db.execute(sa.delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id))
        db.execute(sa.delete(KnowledgeDocument).where(KnowledgeDocument.id == doc_id))
    db.commit()


@pytest.fixture()
def rule_and_literature_docs():
    """同主题各一篇：规则型 rule_state 与文献。"""
    with SessionLocal() as db:
        rule_id = _make_doc(
            db, title="验证用·规则型检索测试", doc_kind="rule_state", system="metabolic",
            chunks=["尿酸升高属于代谢系统状态阈值表的验证段落"],
        )
        lit_id = _make_doc(
            db, title="验证用·文献检索测试", doc_kind="literature", system="metabolic",
            chunks=["尿酸升高与代谢健康关系的文献验证段落"],
        )
    try:
        yield rule_id, lit_id
    finally:
        with SessionLocal() as db:
            _purge(db, rule_id, lit_id)


def _hit_doc_ids(hits) -> set[int]:
    return {h.document_id for h in hits}


def test_default_search_includes_rule_kind_documents(rule_and_literature_docs):
    """默认 include_rule_kinds=True：规则型与文献同等可召回（rule 模式零变化基线）。"""
    rule_id, lit_id = rule_and_literature_docs
    with SessionLocal() as db:
        hits = search_chunks(db, "尿酸 升高 代谢", 20, "metabolic")
    assert rule_id in _hit_doc_ids(hits), "规则型文档在默认模式下应可召回"
    assert lit_id in _hit_doc_ids(hits)
    kinds = {h.document_id: h.doc_kind for h in hits}
    assert kinds[rule_id] == "rule_state"
    assert kinds[lit_id] == "literature"


def test_search_excludes_rule_kind_documents_when_disabled(rule_and_literature_docs):
    """知识模式：include_rule_kinds=False 时规则型文档不进向量检索结果。"""
    rule_id, lit_id = rule_and_literature_docs
    with SessionLocal() as db:
        hits = search_chunks(db, "尿酸 升高 代谢", 20, "metabolic", include_rule_kinds=False)
    assert rule_id not in _hit_doc_ids(hits)
    assert lit_id in _hit_doc_ids(hits), "文献不受过滤影响"


def test_list_documents_carries_real_doc_kind(rule_and_literature_docs):
    rule_id, lit_id = rule_and_literature_docs
    with SessionLocal() as db:
        by_id = {d.id: d for d in list_documents(db)}
    assert by_id[rule_id].doc_kind == "rule_state"
    assert by_id[lit_id].doc_kind == "literature"
