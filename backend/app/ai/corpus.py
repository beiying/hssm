"""语料装载（AI-triple-engine）：规则全量序列化 + 知识预检索引用快照。

拍板 ③：规则资产转为 AI 参考语料——三张规则表 active 行全量装载为结构化
文本块（不向量化，40 组量级可控；约 100 组或 token 成本显著时改定向选取），
AI 引用规则码经服务端闭集校验防编造，医生可按码回查 admin 规则原文。

知识语料沿 G5/G6：pgvector 检索 + citation_snapshot 服务端构造，LLM 只见
编号（引用接地）。编号确定性：系统名排序后顺序编号。
"""
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.ai.provider import citation_snapshot
from app.services.intervention_service import _load_rules as _load_iv_rules
from app.services.risk_service import _load_definitions, _load_rules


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


__all__ = [
    "RuleCorpus",
    "build_ref_snapshots",
    "load_risk_whitelist",
    "load_rule_corpus",
]

