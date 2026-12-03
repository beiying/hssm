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


class InterventionResult(Base):
    """案例 × 类别的最新干预结果：algorithm 侧与 doctor_final 侧分存。

    重算仅刷新 algorithm 侧（status/empty_reason/items 快照/execution_id），
    doctor_final_* 原样保留；items 为引擎条目快照列表（含理由文案）。
    医生复核 status ∈ adopted/adjusted/queried（reason 必填，人/时间留痕）。
    AI-triple-engine：AI 结论复用本表（source='ai' + ai_task_id）。
    """

    __tablename__ = "intervention_results"
    __table_args__ = (
        UniqueConstraint("case_id", "category", name="uq_intervention_results_case_category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    category: Mapped[str] = mapped_column(String(30))
    # 算法侧（recommended / no_recommendation + 空态原因）
    status: Mapped[str] = mapped_column(String(30))
    empty_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    execution_id: Mapped[int | None] = mapped_column(
        ForeignKey("intervention_rule_executions.id"), nullable=True
    )
    # ---- AI-triple-engine（迁移 0012）----
    source: Mapped[str] = mapped_column(String(20), default=SOURCE_RULE)
    ai_task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ai_analysis_tasks.id"), nullable=True
    )
    # ---- Knowledge-evidence-mode（迁移 0014）----
    # 类别级引用快照列表（知识模式下 recommended 类别 ≥1 条；规则期 / 无引用为空）
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    # 医生复核侧（分存留痕）
    doctor_final_status: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )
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
