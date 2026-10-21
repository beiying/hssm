from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProductServiceMapping(Base):
    """商品/服务 ↔ 医学建议映射（G8 建表空态，PRD 14）。

    仅可关联医生已确认（doctor_final_status=adopted）的干预结果行；
    D08 未交付：零数据，空态呈现。映射不得改变医学优先级——
    无映射即无影响。V1 只做推荐+关联，不做预约/支付/库存/排期。
    """

    __tablename__ = "product_service_mappings"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("product_services.id"), index=True
    )
    intervention_result_id: Mapped[int | None] = mapped_column(
        ForeignKey("intervention_results.id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="active")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
