from datetime import datetime
from typing import Final

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# 文档类型（Knowledge-evidence-mode 卡 A，迁移 0014）：literature=文献（按系统向量检索）；
# rule_* =规则型三子类（每次分析全量装载并按契约段投喂：State←状态 / Decision←风险+干预 /
# Knowledge←三类）。子类只用于分组投喂与展示标签，不做引用类型硬校验；引用依据类型同值域
DOC_KIND_LITERATURE = "literature"
DOC_KIND_RULE_STATE = "rule_state"
DOC_KIND_RULE_RISK = "rule_risk"
DOC_KIND_RULE_INTERVENTION = "rule_intervention"
DOC_KINDS: Final = (
    DOC_KIND_LITERATURE,
    DOC_KIND_RULE_STATE,
    DOC_KIND_RULE_RISK,
    DOC_KIND_RULE_INTERVENTION,
)


class KnowledgeDocument(Base):
    """知识文档（G5 证据素材源）。D05 未交付：仅 is_demo 合成演示文档。

    evidence_level 当前值域为演示占位（demo-a/demo-b）；正式知识源白名单、
    证据等级与冲突规则由 D05 交付后替换数据，表结构不变。
    content 为文档全文（Admin-console 导入写入；存量夹具文档迁移回填），
    支持后续换 embedding 时全量重分块。
    embedding_provider 记录本文档向量所属嵌入空间 = Provider.name
    （local_hash / openai_compatible:<模型名>）：检索只召回与当前 Provider 同名
    的文档（混嵌防护），不等者需全量重嵌入（Knowledge-embedding 卡 B，迁移 0013）。
    """

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(30), index=True)
    source_name: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(30), index=True)
    # 关联八大系统之一（可空：允许未来收录跨系统的综合文档）
    system: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    evidence_level: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True)
    embedding_provider: Mapped[str] = mapped_column(
        String(60), nullable=False, default="local_hash"
    )
    # 文档类型（迁移 0014）：存量全部回填 literature
    doc_kind: Mapped[str] = mapped_column(
        String(20), nullable=False, default=DOC_KIND_LITERATURE
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
