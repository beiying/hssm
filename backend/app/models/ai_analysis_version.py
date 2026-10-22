from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# 版本层次：generated=原始生成层（不可覆盖）；doctor_edited=医生编辑层（新版本快照）；
# published=报告发布快照层（G10 发布时全量复制当前层，仅作三级版本追溯，不改变既有层）
LAYER_GENERATED = "generated"
LAYER_DOCTOR_EDITED = "doctor_edited"
LAYER_PUBLISHED = "published"
# 医生审核态：pending=待处理；adopted=已采纳；queried=存疑
DOCTOR_STATUS_PENDING = "pending"
DOCTOR_STATUS_ADOPTED = "adopted"
DOCTOR_STATUS_QUERIED = "queried"


class AiAnalysisVersion(Base):
    """AI 分析结果版本层（G6；G10 增补 published 层）。

    一次任务至少一个 generated 层；医生编辑生成 doctor_edited 新层（parent 指针
    串成编辑链），原始层逐字保留；报告发布时复制当前层为 published 快照层
    （三级版本 original_generation / doctor_edited / published_version）。
    """

    __tablename__ = "ai_analysis_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ai_analysis_tasks.id"), nullable=False, index=True
    )
    layer: Mapped[str] = mapped_column(String(20))
    # 编辑链指针（指向前一版本层）；不设外键，语义为快照内指针
    parent_version_id: Mapped[int | None] = mapped_column(Integer)
    customer_draft: Mapped[str | None] = mapped_column(Text)
    doctor_status: Mapped[str] = mapped_column(String(20), default=DOCTOR_STATUS_PENDING)
    edited_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    edit_reason: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
