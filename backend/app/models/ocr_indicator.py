from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

# 数据层标记（非医学结论）：
# unrecognized=无法映射到字典；low_confidence=引擎置信度低；
# abnormal=超出报告原始参考范围的数据层比较；normal=无上述情况
FLAG_NORMAL = "normal"
FLAG_LOW_CONFIDENCE = "low_confidence"
FLAG_UNRECOGNIZED = "unrecognized"
FLAG_ABNORMAL = "abnormal"

# G9 医生标注三态（与算法派生分存；派生口径见 indicator_mark_service）
MARK_NORMAL = "normal"
MARK_BORDERLINE = "borderline"
MARK_ABNORMAL = "abnormal"


class OcrIndicator(Base):
    """OCR 指标行：raw_* 为现行值（医生可修正），ocr_original 为引擎原始输出不可变快照。

    原始值与标准化值并存（Master Prompt 八）：normalized_* 仅按字典规则生成，
    无法映射/无法换算/无法解析时保持为空，不得猜测。
    """

    __tablename__ = "ocr_indicators"

    id: Mapped[int] = mapped_column(primary_key=True)
    ocr_task_id: Mapped[int] = mapped_column(
        ForeignKey("ocr_tasks.id"), index=True
    )
    raw_name: Mapped[str] = mapped_column(String(200))
    raw_value: Mapped[str | None] = mapped_column(String(100))
    raw_unit: Mapped[str | None] = mapped_column(String(50))
    raw_reference_range: Mapped[str | None] = mapped_column(String(100))
    confidence: Mapped[float | None] = mapped_column(Float)
    flag: Mapped[str] = mapped_column(String(20), default=FLAG_NORMAL)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    normalized_indicator_id: Mapped[int | None] = mapped_column(
        ForeignKey("indicator_dictionary.id"), nullable=True
    )
    normalized_value: Mapped[float | None] = mapped_column(Float)
    normalized_unit: Mapped[str | None] = mapped_column(String(30))
    # 引擎原始输出快照（name/value/unit/reference_raw/confidence），写入后不可变
    ocr_original: Mapped[dict[str, Any]] = mapped_column(JSON)
    edited_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # G9 医生标注：三态覆盖 + 人工备注，与算法派生分存（人不改算法值，留痕 by/at）
    doctor_mark: Mapped[str | None] = mapped_column(String(20))
    doctor_note: Mapped[str | None] = mapped_column(String(1000))
    doctor_marked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    doctor_marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    dictionary: Mapped["IndicatorDictionary | None"] = relationship(  # noqa: F821
        lazy="joined"
    )
