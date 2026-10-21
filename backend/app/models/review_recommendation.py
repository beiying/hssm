from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ReviewRecommendation(Base):
    """复查建议结果行（PRD 11.3）：随每次干预计算整体重建。

    period_demo 为演示示意文案（如「示意 3–6 个月，非正式标准」），
    复查规则库待 D07 交付；V1 不扩展为复查执行/依从性/效果闭环。
    """

    __tablename__ = "review_recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(200))
    priority_label: Mapped[str] = mapped_column(String(20))
    period_demo: Mapped[str] = mapped_column(String(200))
    related_ref: Mapped[str] = mapped_column(String(60))
    rule_version: Mapped[str] = mapped_column(String(30))
    execution_id: Mapped[int] = mapped_column(
        ForeignKey("intervention_rule_executions.id"), index=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
