from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.knowledge.provider import EMBEDDING_DIM
from app.knowledge.vector_type import VectorColumn


class KnowledgeChunk(Base):
    """知识分块（G5 检索最小单元）。

    携带 section/page 等来源元数据，与所属文档的 title/version
    一起构成 G6 结论级引用（conclusion-level citation）的素材字段。
    """

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "seq", name="uq_knowledge_chunks_doc_seq"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("knowledge_documents.id"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    section: Mapped[str] = mapped_column(String(100))
    page: Mapped[int] = mapped_column(Integer)
    # pgvector 向量列（维度随 Provider 固定；psycopg 经 VectorColumn 文本互转）
    # 异步嵌入（迁移 0018）：导入同步落库时为 NULL，worker 嵌入后回填；
    # 文档 status=embedding 期间检索不召回（search 只认 active）
    embedding: Mapped[list[float] | None] = mapped_column(VectorColumn(EMBEDDING_DIM))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
