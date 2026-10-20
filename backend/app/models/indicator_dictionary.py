from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IndicatorDictionary(Base):
    """标准指标字典。D02 未交付：仅 is_demo 夹具，禁止用于正式结论。"""

    __tablename__ = "indicator_dictionary"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    standard_name: Mapped[str] = mapped_column(String(100))
    aliases: Mapped[list[str]] = mapped_column(JSON)  # 报告常见别名，用于映射
    category: Mapped[str] = mapped_column(String(50))
    standard_unit: Mapped[str] = mapped_column(String(30))
    # [{"from_unit": "mg/dL", "factor": 0.0555}]：仅按字典规则换算，无规则不换算
    unit_conversion: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
