from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


# PRD 9.4 任务状态：expired 为枚举预留（超期策略待业务定义，本卡不实现自动转换）
STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
STATUS_EXPIRED = "expired"
# 进行中状态：同案例存在任一进行中任务时禁止再次 start
IN_FLIGHT_STATUSES = (STATUS_PENDING, STATUS_RUNNING)


class AiAnalysisTask(Base):
    """AI 异步分析任务（G6）：医生手动启动，一次分析 = 一条任务。

    记录触发人与模型版本（追溯）；rule_set_version / knowledge_version 为
    执行时点的规则与知识快照。演示 Provider（local_demo）下 is_demo=true，
    生产不可作为正式医学依据。
    """

    __tablename__ = "ai_analysis_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("analysis_cases.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING, index=True)
    model_version: Mapped[str] = mapped_column(String(60))
    triggered_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    rule_set_version: Mapped[str | None] = mapped_column(String(100))
    knowledge_version: Mapped[str | None] = mapped_column(String(200))
    # Admin-console：执行时点生效的 prompt 模板版本 {"system": int|None, "user": int|None}
    # （None=表无 active 行，Provider 回退代码内置模板）
    prompt_versions: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )
    is_demo: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
