from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.knowledge_document import DOC_KIND_LITERATURE


class KnowledgeCitation(Base):
    """结论级引用快照（G6）：一条解释 → 多条引用，全字段快照留痕。

    document_id / chunk_id / source_id 刻意不设外键——引用是生成时点的快照，
    知识库后续更新、替换或删除 chunk 不影响已生成引用（可追溯性优先）。
    source_id 为来源稳定标识，当前等于知识文档 id；D05 交付正式来源编号后
    仅替换取值逻辑，表结构不变。
    """

    __tablename__ = "knowledge_citations"

    id: Mapped[int] = mapped_column(primary_key=True)
    explanation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ai_explanations.id"), nullable=False, index=True
    )
    source_id: Mapped[int] = mapped_column(Integer)
    document_id: Mapped[int] = mapped_column(Integer)
    chunk_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    source_type: Mapped[str] = mapped_column(String(30))
    version: Mapped[str] = mapped_column(String(30))
    page: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(100))
    # 引用原文（或摘要）：取自检索命中 chunk 的内容快照
    quote: Mapped[str] = mapped_column(Text)
    # 演示占位值域（demo-a/demo-b）；正式证据等级随 D05 替换
    evidence_level: Mapped[str] = mapped_column(String(20))
    # 依据类型（Knowledge-evidence-mode 卡 A，迁移 0014）：literature / rule_state /
    # rule_risk / rule_intervention；存量引用全部回填 literature
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DOC_KIND_LITERATURE
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
