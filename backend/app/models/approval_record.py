from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# 实体类型（entity_code：规则 code / 文档 id / prompt key）
ENTITY_STATE_RULE = "state_rule"
ENTITY_RISK_RULE = "risk_rule"
ENTITY_INTERVENTION_RULE = "intervention_rule"
ENTITY_KNOWLEDGE_DOCUMENT = "knowledge_document"
ENTITY_PROMPT_TEMPLATE = "prompt_template"


class ApprovalRecord(Base):
    """转正台账（Admin-console）：演示态→正式态的唯一出口记录。

    每次转正 = 同一事务内翻实体 is_demo=false + 写本台账 + 审计事件；
    evidence_ref 必填（对应 D04/D05/D06 等审批凭证号）；单向不可逆
    （界面不提供正式→演示，误操作走运维）。
    """

    __tablename__ = "approval_records"
    __table_args__ = (
        Index("ix_approval_records_entity", "entity_type", "entity_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_code: Mapped[str] = mapped_column(String(100))
    # 实体版本（规则 version 字符串 / prompt version 数字转字符串；文档可空）
    entity_version: Mapped[str | None] = mapped_column(String(30), nullable=True)
    evidence_ref: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
