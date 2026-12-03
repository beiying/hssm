"""系统状态结论级引用快照（Knowledge-evidence-mode 卡 A，迁移 0014）。"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.knowledge_document import DOC_KIND_LITERATURE


class StateCitation(Base):
    """字段照搬 knowledge_citations（外加 kind 依据类型）；外键指向 system_state_results。

    document_id / chunk_id / source_id 刻意不设外键——引用是生成时点的快照，
    知识库后续替换 / 删除 chunk 不影响已生成引用（追溯优先）；重算时按新任务
    整体重建（AI 行随 system_state_results 的 ai_task_id 刷新）。
    """

    __tablename__ = "state_citations"

    id: Mapped[int] = mapped_column(primary_key=True)
    state_result_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("system_state_results.id"), nullable=False, index=True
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
    # 演示占位值域（demo-a/demo-b）；正式证据等级随 D05 替换
    evidence_level: Mapped[str] = mapped_column(String(20))
    # 依据类型：literature / rule_state / rule_risk / rule_intervention
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DOC_KIND_LITERATURE
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
