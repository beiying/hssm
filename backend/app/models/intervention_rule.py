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


class InterventionRule(Base):
    """干预规则（条件→推荐条目；禁忌命中→过滤）。沿 state/risk 规则模式。

    condition/contraindication 同构 JSONB（输入为结构化结论）：
    {"source":"state","system":…,"match_state":…} 或
    {"source":"risk","code":…,"match_status":…[,"match_level":…]}。
    priority_label ∈ priority/recommended/optional（业务命名，禁 P0/P1/P2）；
    conflicts 为条目互斥（引用条目 code 列表，高优先级抑制低优先级）。
    D07 未交付：仅 is_demo 夹具，条件纯编造，禁止正式启用。
    """

    __tablename__ = "intervention_rules"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_intervention_rules_code_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    definition_id: Mapped[int] = mapped_column(
        ForeignKey("intervention_definitions.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(60), index=True)
    name: Mapped[str] = mapped_column(String(200))
    condition: Mapped[dict[str, Any]] = mapped_column(JSON)
    contraindication: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    priority_label: Mapped[str] = mapped_column(String(20))
    require_review: Mapped[bool] = mapped_column(Boolean, default=False)
    conflicts: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    version: Mapped[str] = mapped_column(String(30))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    # Admin-console：界面新建版本时记录操作人（夹具行为 NULL）
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
