from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class KnowledgeDocument(Base):
    """知识文档（G5 证据素材源）。D05 未交付：仅 is_demo 合成演示文档。

    evidence_level 当前值域为演示占位（demo-a/demo-b）；正式知识源白名单、
    证据等级与冲突规则由 D05 交付后替换数据，表结构不变。
    content 为文档全文（Admin-console 导入写入；存量夹具文档迁移回填），
    支持后续换 embedding 时全量重分块。
    """

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(30), index=True)
    source_name: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(30), index=True)
    # 关联八大系统之一（可空：允许未来收录跨系统的综合文档）
    system: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    evidence_level: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
