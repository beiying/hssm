"""语料装载（AI-triple-engine）：规则全量序列化 + 知识预检索引用快照。

拍板 ③：规则资产转为 AI 参考语料——三张规则表 active 行全量装载为结构化
文本块（不向量化，40 组量级可控；约 100 组或 token 成本显著时改定向选取），
AI 引用规则码经服务端闭集校验防编造，医生可按码回查 admin 规则原文。

知识语料沿 G5/G6：pgvector 检索 + citation_snapshot 服务端构造，LLM 只见
编号（引用接地）。编号确定性：系统名排序后顺序编号。

Knowledge-evidence-mode（卡 A，2026-11-29 拍板 A「规则语料关闸不拆」）：
knowledge_only 模式不调 load_rule_corpus，改调 load_rule_documents——规则型
文档（doc_kind 三子类）全部块按子类分组全量装载，与各系统文献进同一编号空间
（build_knowledge_refs）；子类只用于分组投喂与展示标签，不做引用类型硬校验。
"""
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.ai.provider import citation_snapshot
from app.knowledge.search_service import DOC_STATUS_ACTIVE
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import (
    DOC_KIND_RULE_INTERVENTION,
    DOC_KIND_RULE_RISK,
    DOC_KIND_RULE_STATE,
    KnowledgeDocument,
)
from app.services.intervention_service import _load_rules as _load_iv_rules
from app.services.risk_service import _load_definitions, _load_rules

# 规则型三子类的分组与编号顺序：状态 → 风险 → 干预
RULE_DOC_KINDS: tuple[str, ...] = (
    DOC_KIND_RULE_STATE,
    DOC_KIND_RULE_RISK,
    DOC_KIND_RULE_INTERVENTION,
)
# 规则型块内容截断（与文献片段 knowledge_view 的 400 字同口径）
RULE_BLOCK_MAX_CHARS = 400


@dataclass
class RuleCorpus:
    """三类 active 规则的可序列化块 + 引用闭集 + 演示码子集。"""

    state_blocks: list[dict[str, Any]] = field(default_factory=list)
    risk_blocks: list[dict[str, Any]] = field(default_factory=list)
    intervention_blocks: list[dict[str, Any]] = field(default_factory=list)
    rule_codes: set[str] = field(default_factory=set)
    demo_rule_codes: set[str] = field(default_factory=set)
    rule_set_version: str = "none"

    @property
    def all_blocks(self) -> list[dict[str, Any]]:
        return [*self.state_blocks, *self.risk_blocks, *self.intervention_blocks]


def load_rule_corpus(db: Session) -> RuleCorpus:
    """全量装载三类 active 规则（复用 G4/G7/G8 服务的装载查询，零重复）。"""
    from app.services.state_service import _load_rule_rows  # 局部导入避免环

    corpus = RuleCorpus()
    versions: set[str] = set()

    for r in _load_rule_rows(db):
        cond = r.condition or {}
        corpus.state_blocks.append(
            {
                "kind": "state",
                "code": r.code,
                "system": r.system,
                "name": r.name,
                "condition": cond,
                "action": r.action,
                "priority": r.priority,
                "exclusive_group": r.exclusive_group,
                "version": r.version,
                "is_demo": r.is_demo,
            }
        )
        versions.add(str(r.version))

    for r, d in _load_rules(db):
        cond = r.condition or {}
        corpus.risk_blocks.append(
            {
                "kind": "risk",
                "code": r.code,
                "definition_code": d.code,
                "definition_name": d.name,
                "name": r.name,
                "condition": cond,
                "action": r.action,
                "priority": r.priority,
                "exclusive_group": r.exclusive_group,
                "version": r.version,
                "is_demo": r.is_demo,
            }
        )
        versions.add(str(r.version))

    for r, d in _load_iv_rules(db):
        corpus.intervention_blocks.append(
            {
                "kind": "intervention",
                "code": r.code,
                "definition_code": d.code,
                "definition_name": d.name,
                "category": d.category,
                "name": r.name,
                "condition": r.condition or {},
                "contraindication": r.contraindication,
                "priority_label": r.priority_label,
                "conflicts": r.conflicts,
                "version": r.version,
                "is_demo": r.is_demo,
            }
        )
        versions.add(str(r.version))

    for block in corpus.all_blocks:
        corpus.rule_codes.add(block["code"])
        if block["is_demo"]:
            corpus.demo_rule_codes.add(block["code"])
    corpus.rule_set_version = ",".join(sorted(versions)) if versions else "none"
    return corpus


def load_risk_whitelist(db: Session) -> list[str]:
    """白名单风险类别码（active 定义，id 序稳定；契约「每类恰好一条」依据）。"""
    return [d.code for d in _load_definitions(db)]


def load_category_systems(db: Session) -> dict[str, str]:
    """风险类别码 → 定义所属系统（知识模式：Decision 段按类别可见集与脚本 runner
    风险段指标归属的依据；白名单定义只是目录，不含阈值）。"""
    return {d.code: d.system for d in _load_definitions(db)}


def build_ref_snapshots(
    retrieval: dict[str, list[dict[str, Any]]],
) -> tuple[
    dict[int, dict[str, Any]], dict[str, list[dict[str, Any]]], dict[int, str]
]:
    """预检索结果 → 编号化引用快照（引用接地：元数据只能由服务端构造）。

    编号确定性：按系统名排序、系统内按给定顺序连续编号 1..N；LLM 输出的
    citation_ids 经闭集校验后按编号还原完整引用。返回
    (编号→快照, 系统→快照列表, 编号→系统)。
    """
    refs: dict[int, dict[str, Any]] = {}
    by_system: dict[str, list[dict[str, Any]]] = {}
    ref_system: dict[int, str] = {}
    ref = 0
    for system in sorted(retrieval):
        snaps = []
        for item in retrieval[system]:
            ref += 1
            snap = citation_snapshot(item)
            refs[ref] = snap
            ref_system[ref] = system
            snaps.append(snap)
        by_system[system] = snaps
    return refs, by_system, ref_system


# ---------------------------------------------------------------- Knowledge-evidence-mode


def load_rule_documents(db: Session) -> dict[str, list[dict[str, Any]]]:
    """规则型文档全量装载（Knowledge-evidence-mode）：active ∧ doc_kind ∈ rule_* 的
    文档及其全部块，按子类分组 {rule_state, rule_risk, rule_intervention}。

    块 = KnowledgeSearchItem 同形字典（doc_kind=子类、content 截 RULE_BLOCK_MAX_CHARS、
    无 score）；确定性：文档 id 序 → 块 id 序。文献与软下线文档不装。
    """
    rows = db.execute(
        sa.select(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .where(
            KnowledgeDocument.status == DOC_STATUS_ACTIVE,
            KnowledgeDocument.doc_kind.in_(RULE_DOC_KINDS),
        )
        .order_by(KnowledgeDocument.id, KnowledgeChunk.id)
    ).all()
    groups: dict[str, list[dict[str, Any]]] = {kind: [] for kind in RULE_DOC_KINDS}
    for chunk, doc in rows:
        groups[doc.doc_kind].append(
            {
                "chunk_id": chunk.id,
                "document_id": doc.id,
                "title": doc.title,
                "source_type": doc.source_type,
                "version": doc.version,
                "system": doc.system,
                "section": chunk.section,
                "page": chunk.page,
                "content": chunk.content[:RULE_BLOCK_MAX_CHARS],
                "evidence_level": doc.evidence_level,
                "doc_kind": doc.doc_kind,
                "is_demo": doc.is_demo,
            }
        )
    return groups


def build_knowledge_refs(
    rule_documents: dict[str, list[dict[str, Any]]],
    retrieval: dict[str, list[dict[str, Any]]],
) -> tuple[
    dict[int, dict[str, Any]], dict[str, list[dict[str, Any]]],
    dict[int, str | None], dict[int, str],
]:
    """知识模式统一编号空间（引用接地）：规则型（状态→风险→干预）→ 各系统文献
    （系统名排序），同一编号空间连续编号；chunk_id 去重（同一片段重复出现只编号一次）。

    返回 (编号→快照, 系统→文献快照, 编号→系统, 编号→kind)。规则型块的系统取文档
    系统标签（跨系统文档为 None）；by_system 语义与 build_ref_snapshots 一致——
    只承载各系统文献，规则型块经分组投喂不混入系统视图。
    """
    refs: dict[int, dict[str, Any]] = {}
    by_system: dict[str, list[dict[str, Any]]] = {}
    ref_system: dict[int, str | None] = {}
    ref_kind: dict[int, str] = {}
    seen_chunks: set[int] = set()
    ref = 0
    for kind in RULE_DOC_KINDS:
        for item in rule_documents.get(kind, []):
            if item["chunk_id"] in seen_chunks:
                continue
            seen_chunks.add(item["chunk_id"])
            ref += 1
            refs[ref] = citation_snapshot(item)
            ref_system[ref] = item.get("system")
            ref_kind[ref] = kind
    for system in sorted(retrieval):
        snaps = []
        for item in retrieval[system]:
            if item["chunk_id"] in seen_chunks:
                continue
            seen_chunks.add(item["chunk_id"])
            ref += 1
            snap = citation_snapshot(item)
            refs[ref] = snap
            ref_system[ref] = system
            ref_kind[ref] = str(snap["kind"])
            snaps.append(snap)
        by_system[system] = snaps
    return refs, by_system, ref_system, ref_kind


__all__ = [
    "RULE_BLOCK_MAX_CHARS",
    "RULE_DOC_KINDS",
    "RuleCorpus",
    "build_knowledge_refs",
    "build_ref_snapshots",
    "load_category_systems",
    "load_risk_whitelist",
    "load_rule_corpus",
    "load_rule_documents",
]

