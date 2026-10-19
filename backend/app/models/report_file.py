from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ReportFile(Base):
    """上传的检测报告文件：元数据入库，内容存对象存储（storage_key）。"""

    __tablename__ = "report_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(BigInteger)
    checksum: Mapped[str] = mapped_column(String(64))  # sha256 hex
    notes: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    ocr_task: Mapped["OcrTask | None"] = relationship(  # noqa: F821
        back_populates="file", uselist=False
    )
