from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AiAgentStep(Base):
    """full_analysis agent 逐轮轨迹（AI-triple-engine）：阶段内每轮
    thought / action / observation 全量留痕，独立表防任务行膨胀。

    追溯口径（D13 如实登记）：轨迹可回放、不可复算——LLM 非确定性引擎，
    历史轨迹不构成可重放执行，仅供医生审查与问题定位。
    """

    __tablename__ = "ai_agent_steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ai_analysis_tasks.id"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String(20))
    turn: Mapped[int] = mapped_column(Integer)
    thought: Mapped[str | None] = mapped_column(Text, nullable=True)
    action: Mapped[str | None] = mapped_column(Text, nullable=True)
    observation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
