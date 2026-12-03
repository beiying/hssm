"""知识检索相关 Pydantic 模型（G5）。

检索结果只包含证据素材字段（document/version/section/page/content/
evidence_level/is_demo/分数），不含任何医学结论或建议字段。
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.rules.engine import SYSTEMS
from app.schemas.citation import DocKind


class KnowledgeSearchIn(BaseModel):
    """检索入参：query 必填非空；top_k 1~20；system 可选（八大系统之一）。"""

    query: str = Field(min_length=1, max_length=200)
    top_k: int = Field(default=5, ge=1, le=20)
    system: Literal[SYSTEMS] | None = None

    @field_validator("query")
    @classmethod
    def _query_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("query 不能为空白")
        return value


class KnowledgeSearchItem(BaseModel):
    """单条证据素材 chunk（G6 据此组装引用；无结论字段）。"""

    chunk_id: int
    document_id: int
    title: str
    source_type: str
    version: str
    system: str | None
    section: str
    page: int
    content: str
    evidence_level: str
    # 文档类型（Knowledge-evidence-mode 卡 A）：文献 / 规则型三子类
    doc_kind: DocKind = "literature"
    is_demo: bool
    score: float


class KnowledgeSearchOut(BaseModel):
    query: str
    top_k: int
    system: str | None
    embedding_provider: str
    results: list[KnowledgeSearchItem]


class KnowledgeDocumentOut(BaseModel):
    """文档列表项：is_demo 全标，供核查演示数据边界。"""

    id: int
    title: str
    source_type: str
    source_name: str
    version: str
    system: str | None
    evidence_level: str
    status: str
    is_demo: bool
    # 向量所属嵌入空间（local_hash / openai_compatible:<模型名>）；与当前 Provider
    # 不一致 = 需重嵌入（Knowledge-embedding 卡 B）
    embedding_provider: str
    # 文档类型（迁移 0014）：literature / rule_state / rule_risk / rule_intervention
    doc_kind: DocKind = "literature"
    chunk_count: int
    created_at: datetime
