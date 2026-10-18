from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class AnalysisCase(Base):
    """分析案例：一次针对客户的健康数据分析。"""

    __tablename__ = "analysis_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("customers.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    case_date: Mapped[date] = mapped_column(Date)
    # G1 仅 created；后续关卡引入 ocr/state 等status流转
    status: Mapped[str] = mapped_column(String(20), default="created")
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    customer: Mapped["Customer"] = relationship(back_populates="cases")  # noqa: F821
