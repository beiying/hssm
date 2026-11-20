from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# 版本流转：draft（新建草稿）→ active（生效，同 key 唯一）→ retired（被新版本替换）
STATUS_DRAFT = "draft"
STATUS_ACTIVE = "active"
STATUS_RETIRED = "retired"

# 模板 key：system=纯文本系统提示词；user=用户消息模板（须含占位符）
KEY_SYSTEM = "ai_explanation_system"
KEY_USER = "ai_explanation_user"
PLACEHOLDER = "{{context_json}}"
KEYS = (KEY_SYSTEM, KEY_USER)


class PromptTemplate(Base):
    """LLM Prompt 模板（Admin-console）：整段入库可编辑，带版本与回滚。

    同 key 任一时刻仅一行 active；无 active 行时 Provider 回退代码内置模板
    （管道不因数据问题中断）。用户消息模板渲染时以检索上下文 JSON 替换
    {{context_json}} 占位符。转正（is_demo=false）须挂 approval_records 台账。
    """

    __tablename__ = "prompt_templates"
    __table_args__ = (
        UniqueConstraint("key", "version", name="uq_prompt_templates_key_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), index=True)
    content: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default=STATUS_DRAFT, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    activated_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
