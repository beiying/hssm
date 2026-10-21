from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RiskRuleExecution(Base):
    """一次风险计算的全量留痕（不可变；重算新增行，历史全保留）。

    trace 按白名单 code 存逐类别输入/匹配/互斥裁决/状态（规则级追溯）；
    引用快照存 risk_citations（挂在最新结果行上）。
    """

    __tablename__ = "risk_rule_executions"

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
