from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StateRuleExecution(Base):
    """一次 State 计算的完整留痕（不可变，重算新增不覆盖）。

    input_snapshot：参与计算的全部标准化观测值（含来源行/任务追溯）；
    trace：逐系统裁决过程（输入→匹配→互斥裁决→状态）；
    result_summary：assessed/unassessed/by_state 计数。
    """

    __tablename__ = "state_rule_executions"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    rule_set_version: Mapped[str] = mapped_column(String(100))
    input_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    trace: Mapped[dict[str, Any]] = mapped_column(JSON)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    calculated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
