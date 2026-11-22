from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

SOURCE_RULE = "rule"
SOURCE_AI = "ai"


class RiskResult(Base):
    """案例 × 白名单类别的最新结果：algorithm 侧与 doctor_final 侧分存。

    重算仅刷新 algorithm 侧字段（status/level/reject_reason/explanation/
    hit_rule_codes/execution_id），doctor_final_* 原样保留；
    历史版本全部留在 risk_rule_executions。
    AI-triple-engine：AI 结论复用本表（source='ai' + ai_task_id；四级等级
    no_elevation/low/moderate/high，旧 elevated 由迁移 0012 映射 high）。
    """

    __tablename__ = "risk_results"
    __table_args__ = (
        UniqueConstraint("case_id", "definition_id", name="uq_risk_results_case_def"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    definition_id: Mapped[int] = mapped_column(
        ForeignKey("risk_definitions.id"), index=True
    )
    # 算法结果（assessed + 四态拒答；assessed 时 level 非空）
    status: Mapped[str] = mapped_column(String(40))
    level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    hit_rule_codes: Mapped[list[str]] = mapped_column(JSON)
    execution_id: Mapped[int | None] = mapped_column(
        ForeignKey("risk_rule_executions.id"), nullable=True
    )
    # ---- AI-triple-engine（迁移 0012）----
    source: Mapped[str] = mapped_column(String(20), default=SOURCE_RULE)
    ai_task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ai_analysis_tasks.id"), nullable=True
    )
    # 医生复核结论（分存留痕；reason 必填，人/时间可查）
    doctor_final_status: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )
    doctor_final_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    doctor_final_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    doctor_final_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    doctor_final_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
