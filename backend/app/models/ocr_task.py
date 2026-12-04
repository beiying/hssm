from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# PRD 7.2 状态机：pending → parsing → waiting_review（G3 起，原 parsed 已迁移）
#   → confirmed（门禁通过：全部待校验行已处置）→ calculable（≥1 行有效映射，G4 计算资格）
STATUS_PENDING = "pending"
STATUS_PARSING = "parsing"
STATUS_WAITING_REVIEW = "waiting_review"
STATUS_CONFIRMED = "confirmed"
STATUS_CALCULABLE = "calculable"
STATUS_FAILED = "failed"
# 手动取消（仅 pending 可取消：与 AI 任务同语义，为队列消息丢失的僵尸任务提供出口）
STATUS_CANCELLED = "cancelled"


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
    # G3 校验留痕：谁在何时确认、何时取得可计算资格
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    calculated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 是否参与 AI 分析（用户 2026-12-04）：仅 calculable 任务有意义；取消勾选全链路不参与
    # （AI 输入 / 指标 Tab / 报告 / 门禁），重新勾选即恢复；修改只影响下一次分析
    selected_for_analysis: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    file: Mapped["ReportFile"] = relationship(back_populates="ocr_task")  # noqa: F821
    indicators: Mapped[list["OcrIndicator"]] = relationship(  # noqa: F821
        order_by="OcrIndicator.id", cascade="all, delete-orphan"
    )
