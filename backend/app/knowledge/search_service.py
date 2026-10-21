"""知识检索服务（G5）：查询向量化 → pgvector 余弦相似度 top-k → 证据素材组装。

仅做证据素材检索：不产生任何医学结论、不调用 LLM、无外部网络调用。
相似度低于阈值的 chunk 视为无匹配（返回空列表，不伪造结果）。
"""
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.knowledge.provider import EMBEDDING_DIM, EmbeddingProvider, get_embedding_provider
from app.knowledge.vector_type import VectorColumn, vector_literal
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.schemas.knowledge import KnowledgeDocumentOut, KnowledgeSearchItem

# 演示检索最低余弦相似度：低于该值的命中不返回（避免「牵强命中」伪造相关性）
MIN_SCORE = 0.1

DOC_STATUS_ACTIVE = "active"


def search_chunks(
    db: Session,
    query: str,
    top_k: int,
    system: str | None = None,
    provider: EmbeddingProvider | None = None,
) -> list[KnowledgeSearchItem]:
    """查询文本 → 向量 → 余弦距离 top-k → 组装携带来源元数据的素材 chunk。"""
    provider = provider or get_embedding_provider()
    query_vector = provider.embed_texts([query])[0]

    # <=> 为 pgvector 余弦距离（0=同向，1=正交，2=反向）；return_type=Float 保证
    # 「1.0 - 距离」按浮点运算而非向量类型处理
    distance = KnowledgeChunk.embedding.op("<=>", return_type=sa.Float)(
        sa.bindparam(
            "qvec", vector_literal(query_vector), type_=VectorColumn(EMBEDDING_DIM)
        )
    )
    score = 1.0 - distance
    stmt = (
        sa.select(KnowledgeChunk, KnowledgeDocument, score.label("score"))
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(
            KnowledgeDocument.status == DOC_STATUS_ACTIVE,
            score >= MIN_SCORE,
        )
        .order_by(distance)
        .limit(top_k)
    )
    if system is not None:
        stmt = stmt.where(KnowledgeDocument.system == system)

    rows = db.execute(stmt).all()
    return [
        KnowledgeSearchItem(
            chunk_id=chunk.id,
            document_id=doc.id,
            title=doc.title,
            source_type=doc.source_type,
            version=doc.version,
            system=doc.system,
            section=chunk.section,
            page=chunk.page,
            content=chunk.content,
            evidence_level=doc.evidence_level,
            is_demo=doc.is_demo,
            score=float(result_score),
        )
        for chunk, doc, result_score in rows
    ]


def list_documents(db: Session) -> list[KnowledgeDocumentOut]:
    """全部知识文档（含 chunk 计数）；演示文档 is_demo=true 全标。"""
    counts = (
        sa.select(
            KnowledgeChunk.document_id.label("document_id"),
            sa.func.count().label("chunk_count"),
        )
        .group_by(KnowledgeChunk.document_id)
        .subquery()
    )
    rows = db.execute(
        sa.select(KnowledgeDocument, sa.func.coalesce(counts.c.chunk_count, 0))
        .outerjoin(counts, counts.c.document_id == KnowledgeDocument.id)
        .order_by(KnowledgeDocument.id)
    ).all()
    return [
        KnowledgeDocumentOut(
            id=doc.id,
            title=doc.title,
            source_type=doc.source_type,
            source_name=doc.source_name,
            version=doc.version,
            system=doc.system,
            evidence_level=doc.evidence_level,
            status=doc.status,
            is_demo=doc.is_demo,
            chunk_count=int(chunk_count),
            created_at=doc.created_at,
        )
        for doc, chunk_count in rows
    ]
