from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

EVIDENCE_SUPPORTED = "supported"
EVIDENCE_INSUFFICIENT = "insufficient"


class AiExplanation(Base):
    """三维解释条目（G6）：一条解释 = 一个结论单元，引用绑定到这里。

    dimension ∈ clinical/functional/longevity；evidence_status ∈ supported/
    insufficient——无合格依据时固定输出 insufficient，不生成确定性医学结论。
    """

    __tablename__ = "ai_explanations"
    __table_args__ = (
        UniqueConstraint("version_id", "system", "dimension", name="uq_ai_explanations_ver_sys_dim"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ai_analysis_versions.id"), nullable=False, index=True
    )
    system: Mapped[str] = mapped_column(String(20))
    dimension: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    evidence_status: Mapped[str] = mapped_column(String(20))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
