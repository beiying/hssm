"""知识检索服务（G5）：查询向量化 → pgvector 余弦相似度 top-k → 证据素材组装。

仅做证据素材检索：不产生任何医学结论、不调用 LLM。
相似度低于阈值的 chunk 视为无匹配（返回空列表，不伪造结果）；阈值来自配置
KNOWLEDGE_MIN_SCORE（默认 0.1 按 local_hash 标定，真实 embedding 须重标）。
混嵌防护：只召回 embedding_provider == 当前 Provider 名的文档——切换 Provider /
模型后旧向量不参与召回，直至全量重嵌入（Knowledge-embedding 卡 B）。
"""
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.knowledge.provider import EMBEDDING_DIM, EmbeddingProvider, get_embedding_provider
from app.knowledge.vector_type import VectorColumn, vector_literal
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import DOC_KIND_LITERATURE, KnowledgeDocument
from app.schemas.knowledge import KnowledgeDocumentOut, KnowledgeSearchItem

DOC_STATUS_ACTIVE = "active"


def search_chunks(
    db: Session,
    query: str,
    top_k: int,
    system: str | None = None,
    provider: EmbeddingProvider | None = None,
    min_score: float | None = None,
    *,
    include_rule_kinds: bool = True,
) -> list[KnowledgeSearchItem]:
    """查询文本 → 向量 → 余弦距离 top-k → 组装携带来源元数据的素材 chunk。

    min_score=None 取配置 KNOWLEDGE_MIN_SCORE；显式传入（如 0.0）用于阈值标定
    时观察被阈值滤掉的低分分布。
    include_rule_kinds（Knowledge-evidence-mode 卡 A）：False 时排除规则型文档
    （doc_kind ∈ rule_*）——知识模式下规则型已全量装载并编号，向量检索只取文献，
    避免重复编号；默认 True 为 rule 模式现状零变化。
    """
    provider = provider or get_embedding_provider()
    if min_score is None:
        from app.services.runtime_settings import resolve_runtime_ai_settings

        threshold = resolve_runtime_ai_settings(db).knowledge_min_score
    else:
        threshold = min_score
    from app.ai.observability import record_embedding_result, trace_embedding

    with trace_embedding(query, provider.name) as embed_span:
        query_vector = provider.embed_texts([query])[0]
        record_embedding_result(embed_span, len(query_vector))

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
            KnowledgeDocument.embedding_provider == provider.name,
            score >= threshold,
        )
        .order_by(distance)
        .limit(top_k)
    )
    if system is not None:
        stmt = stmt.where(KnowledgeDocument.system == system)
    if not include_rule_kinds:
        stmt = stmt.where(KnowledgeDocument.doc_kind == DOC_KIND_LITERATURE)

    rows = db.execute(stmt).all()
    return [
        KnowledgeSearchItem(
            chunk_id=chunk.id,
            document_id=doc.id,
            title=doc.title,
            version=doc.version,
            system=doc.system,
            section=chunk.section,
            page=chunk.page,
            content=chunk.content,
            doc_kind=doc.doc_kind,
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
        .order_by(KnowledgeDocument.id.desc())  # 最新导入在前（管理列表）
    ).all()
    return [
        KnowledgeDocumentOut(
            id=doc.id,
            title=doc.title,
            source_name=doc.source_name,
            version=doc.version,
            system=doc.system,
            status=doc.status,
            is_demo=doc.is_demo,
            embedding_provider=doc.embedding_provider,
            doc_kind=doc.doc_kind,
            chunk_count=int(chunk_count),
            created_at=doc.created_at,
        )
        for doc, chunk_count in rows
    ]
