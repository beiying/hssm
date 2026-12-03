from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.knowledge_document import DOC_KIND_LITERATURE


class RiskCitation(Base):
    """风险结论级引用快照（G7）：字段照搬 G6 knowledge_citations。

    document_id/chunk_id/source_id 刻意不设外键——知识库后续替换/删除
    不影响已生成引用（追溯优先）；重算时按新执行快照整体重建。
    """

    __tablename__ = "risk_citations"

    id: Mapped[int] = mapped_column(primary_key=True)
    risk_result_id: Mapped[int] = mapped_column(
        ForeignKey("risk_results.id"), index=True
    )
    # 以下为快照字段：对知识表不设外键
    source_id: Mapped[int] = mapped_column(Integer)
    document_id: Mapped[int] = mapped_column(Integer)
    chunk_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(30))
    version: Mapped[str] = mapped_column(String(30))
    page: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(100))
    quote: Mapped[str] = mapped_column(Text)
    evidence_level: Mapped[str] = mapped_column(String(20))
    # 依据类型（Knowledge-evidence-mode 卡 A，迁移 0014）：与 doc_kind 同值域
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DOC_KIND_LITERATURE
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
