from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# 版本二值（PRD 13.3：不建复杂状态机，以发布门禁与审核记录实现）
STATUS_DRAFT = "draft"
STATUS_PUBLISHED = "published"


class ReportVersion(Base):
    """客户发布报告版本（G10）。

    draft 同版本号可覆盖重建；published 永久只读（服务层无内容更新路径，
    修改=重新生成新 version_no——PRD 13.3 已发布不可静默覆盖）。
    content 为八章节全量快照：发布后源数据（知识/规则/医生标注）变化
    不影响历史版本（PRD 14 业务快照，沿 G6/G7 引用快照语义）。
    PDF 字节落对象存储（pdf_storage_key），禁止 Base64 入库。
    """

    __tablename__ = "report_versions"
    __table_args__ = (
        UniqueConstraint("case_id", "version_no", name="uq_report_versions_case_no"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_cases.id"), index=True
    )
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default=STATUS_DRAFT)
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    doctor_review_note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    generated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 客户 H5 链接（无客户账号体系）：存 token 摘要供轮换失效校验，token 本体不落库
    h5_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    h5_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pdf_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
