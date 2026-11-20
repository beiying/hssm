from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RiskRule(Base):
    """风险规则（条件→等级或拒答态）。沿 state_rules 模式。

    condition JSONB 结构：{"indicator": 字典code, "operator": >/>=/</<=,
    "threshold": 数值}；action ∈ elevated/no_elevation/
    need_further_examination/need_doctor_review（后两种为规则驱动拒答）。
    priority 数值越小优先级越高；exclusive_group 同组仅最高优先级命中存活。
    D06 未交付：仅 is_demo 夹具，阈值数字纯编造，禁止正式启用。
    """

    __tablename__ = "risk_rules"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_risk_rules_code_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    definition_id: Mapped[int] = mapped_column(
        ForeignKey("risk_definitions.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(60), index=True)
    name: Mapped[str] = mapped_column(String(200))
    condition: Mapped[dict[str, Any]] = mapped_column(JSON)
    priority: Mapped[int] = mapped_column(Integer)
    exclusive_group: Mapped[str | None] = mapped_column(String(60), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(30))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    # Admin-console：界面新建版本时记录操作人（夹具行为 NULL）
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
