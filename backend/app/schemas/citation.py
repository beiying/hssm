"""引用快照 Schema（Knowledge-evidence-mode 卡 A）：三结果 citations / 引用 kind 共用。

引用只含证据素材字段（文档 / 版本 / 章节 / 原文 / 证据等级 / 依据类型），不含任何
医学结论或建议字段；doc_kind 与引用依据类型同值域（DOC_KINDS）。
"""
from typing import Literal

from pydantic import BaseModel

from app.models.knowledge_document import DOC_KINDS

# 文档类型 = 引用依据类型：literature / rule_state / rule_risk / rule_intervention
DocKind = Literal[DOC_KINDS]
CitationKind = DocKind


class CitationSnapshotOut(BaseModel):
    """引用快照素材字段（无行 id）：干预类别级 JSON 引用直接用此形；
    状态 / 风险 / 解释的表行引用在此之上加 id 与外键。"""

    model_config = {"from_attributes": True}

    source_id: int
    document_id: int
    chunk_id: int
    title: str
    source_type: str
    version: str
    page: int
    section: str
    quote: str
    evidence_level: str
    # 依据类型（迁移 0014）：文献 / 状态规则 / 风险规则 / 干预规则
    kind: CitationKind = "literature"
    is_demo: bool
