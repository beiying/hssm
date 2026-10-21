from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class InterventionRuleExecution(Base):
    """一次干预计算的全留痕（G8，沿 G7 模式：不可变，重算新增）。

    input_snapshot = State + Risk 结构化结论摘要（Decision Engine 输入）；
    trace = 逐类条件匹配 / 禁忌过滤 / 冲突裁决 / 空态原因；
    result_summary = 推荐与空态计数 + 复查条数。
    """

    __tablename__ = "intervention_rule_executions"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    rule_set_version: Mapped[str] = mapped_column(String(100))
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    trace: Mapped[dict[str, Any]] = mapped_column(JSON)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    calculated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
