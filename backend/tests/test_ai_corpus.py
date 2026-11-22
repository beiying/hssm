"""语料装载单测（AI-triple-engine）：规则全量序列化 + 闭集 + 知识预检索快照。

规则资产转 RAG 参考语料（拍板 ③）：active 规则全量装载为文本块，引用规则码
经服务端闭集校验防编造；知识向量 RAG 原样复用（引用快照服务端构造）。
"""
from sqlalchemy.orm import Session

from app.ai.corpus import (
    build_ref_snapshots,
    load_risk_whitelist,
    load_rule_corpus,
)
from app.db.base import SessionLocal
from app.knowledge.search_service import search_chunks


def _db() -> Session:
    return SessionLocal()


# ---------------------------------------------------------------- 规则语料（DB 夹具已灌）


def test_load_rule_corpus_returns_active_rules_and_closed_set():
    with _db() as db:
        corpus = load_rule_corpus(db)
    assert corpus.state_blocks and corpus.risk_blocks and corpus.intervention_blocks
    # 闭集 = 三类 active 规则码并集；演示规则全部入演示码子集
    codes = {b["code"] for b in corpus.state_blocks}
    codes |= {b["code"] for b in corpus.risk_blocks}
    codes |= {b["code"] for b in corpus.intervention_blocks}
    assert corpus.rule_codes == codes
    assert corpus.demo_rule_codes <= corpus.rule_codes
    assert corpus.demo_rule_codes  # 当前全部演示态（D01~D07 未转正）


def test_rule_blocks_carry_traceability_fields():
    with _db() as db:
        corpus = load_rule_corpus(db)
    for block in corpus.state_blocks[:3]:
        assert set(block) >= {"code", "name", "condition", "action",
                              "version", "is_demo", "system"}
    for block in corpus.risk_blocks[:3]:
        assert set(block) >= {"code", "name", "condition", "action",
                              "version", "is_demo", "definition_code"}
    # 规则集版本串非空（任务 rule_set_version 追溯用）
    assert corpus.rule_set_version


def test_load_risk_whitelist_matches_active_definitions():
    with _db() as db:
        codes = load_risk_whitelist(db)
    assert codes  # 迁移夹具灌入 12 组白名单
    assert all(isinstance(c, str) for c in codes)


# ---------------------------------------------------------------- 知识预检索与引用快照


def test_build_ref_snapshots_deterministic_numbering():
    retrieval = {
        "liver": [{"document_id": 1, "chunk_id": 11, "title": "肝脏演示",
                   "source_type": "demo", "version": "v1", "page": 1,
                   "section": "1", "content": "内容", "evidence_level": "L",
                   "is_demo": True}],
        "metabolic": [
            {"document_id": 2, "chunk_id": 21, "title": "代谢演示一",
             "source_type": "demo", "version": "v1", "page": 2,
             "section": "2", "content": "内容一", "evidence_level": "L",
             "is_demo": True},
            {"document_id": 3, "chunk_id": 31, "title": "代谢演示二",
             "source_type": "demo", "version": "v1", "page": 3,
             "section": "3", "content": "内容二", "evidence_level": "L",
             "is_demo": True},
        ],
    }
    refs, by_system, ref_system = build_ref_snapshots(retrieval)
    # 编号确定性：按系统名排序后顺序编号，全集恰为 1..N
    assert sorted(refs) == [1, 2, 3]
    assert set(next(iter(refs.values()))) == {
        "source_id", "document_id", "chunk_id", "title", "source_type",
        "version", "page", "section", "quote", "evidence_level", "is_demo",
    }
    assert {s: len(items) for s, items in by_system.items()} == {
        "liver": 1, "metabolic": 2
    }
    assert ref_system == {1: "liver", 2: "metabolic", 3: "metabolic"}
    # 快照引用接地：quote 即检索原文
    assert refs[1]["title"] == "肝脏演示"


def test_knowledge_retrieval_hits_demo_library():
    """端到端小闭环：真实 pgvector 检索命中演示知识（夹具 12 篇）。"""
    with _db() as db:
        hits = search_chunks(db, "代谢 血糖", 3, "metabolic")
    assert hits, "演示知识库应能按代谢系统检索命中"
    refs, _, ref_system = build_ref_snapshots(
        {"metabolic": [h.model_dump() for h in hits]}
    )
    assert len(refs) == len(hits)
    assert set(ref_system.values()) == {"metabolic"}
