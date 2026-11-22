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

# 结论来源（AI-triple-engine）：rule=规则引擎（历史/G10 前主链路，现 admin 试算）；
# ai=full_analysis 任务产出（AI 结论等位落库，医生覆盖机制不变）
SOURCE_RULE = "rule"
SOURCE_AI = "ai"


class SystemStateResult(Base):
    """案例 × 系统的最新结果：algorithm 侧与 doctor_final 侧分存、互不覆盖。

    重算仅刷新 algorithm 侧字段与 execution_id，doctor_final_* 原样保留；
    历史版本全部留在 state_rule_executions。
    AI-triple-engine：AI 结论复用本表（source='ai' + ai_task_id 回指任务，
    is_demo 随任务传播；execution_id 为空——规则执行留痕不适用于 AI 路径）。
    """

    __tablename__ = "system_state_results"
    __table_args__ = (
        UniqueConstraint("case_id", "system", name="uq_system_state_case_system"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    system: Mapped[str] = mapped_column(String(20))
    # 算法结果（可随重算更新；与医生结论字段互不覆盖）
    algorithm_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unassessed_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    hit_rule_codes: Mapped[list[str]] = mapped_column(JSON)
    execution_id: Mapped[int | None] = mapped_column(
        ForeignKey("state_rule_executions.id"), nullable=True
    )
    # ---- AI-triple-engine（迁移 0012）----
    source: Mapped[str] = mapped_column(String(20), default=SOURCE_RULE)
    ai_task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ai_analysis_tasks.id"), nullable=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    # 医生最终结论（分存留痕；reason 必填，人/时间可查）
    doctor_final_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    doctor_final_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    doctor_final_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    doctor_final_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
