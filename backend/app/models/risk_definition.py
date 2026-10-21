from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RiskDefinition(Base):
    """白名单风险类别（G7）。code 唯一；白名单外类别永不进入结果。

    D06 未交付：仅 is_demo 夹具（3 类），禁止正式启用。
    trend_policy 为 D06 趋势规则口径预留，当前恒空、不参与计算。
    """

    __tablename__ = "risk_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    system: Mapped[str] = mapped_column(String(20), index=True)
    description: Mapped[str] = mapped_column(String(500))
    version: Mapped[str] = mapped_column(String(30))
    # D06 预留：短/中期/长期趋势口径；本卡不实现计算
    trend_policy: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
