from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProductService(Base):
    """机构商品/服务主数据（G8 建表空态，PRD 14）。

    D08 未交付：表结构就位、零数据（空态呈现）；主数据、上下架与维护
    规则由业务方后续提供。商品只能映射医生已确认的医学建议，
    不得反向改变医学优先级。
    """

    __tablename__ = "product_services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(30), index=True)
    description: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
