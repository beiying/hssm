from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# G2 状态集；PRD 7.2 的「待校验/已确认/可计算」流转属 G3
STATUS_PENDING = "pending"
STATUS_PARSING = "parsing"
STATUS_PARSED = "parsed"
STATUS_FAILED = "failed"


class OcrTask(Base):
    """OCR 解析任务：与报告文件一一对应，状态与结果全程可追溯。"""

    __tablename__ = "ocr_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("report_files.id"), unique=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING, index=True)
    engine: Mapped[str] = mapped_column(String(50), default="mock")
    # Mock/演示结果必须显式标记，禁止进入正式报告链路
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    file: Mapped["ReportFile"] = relationship(back_populates="ocr_task")  # noqa: F821
