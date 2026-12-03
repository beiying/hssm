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
    # 快照字段白名单（Knowledge-evidence-mode 卡 A：加 kind 依据类型，存量文献回填 literature）
    assert set(next(iter(refs.values()))) == {
        "source_id", "document_id", "chunk_id", "title", "source_type",
        "version", "page", "section", "quote", "evidence_level", "kind", "is_demo",
    }
    assert refs[1]["kind"] == "literature"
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


# ---------------------------------------------------------------- Knowledge-evidence-mode（卡 A 批 2）
# 规则型文档全量装载（按子类分组）+ 统一编号空间 + citation_snapshot.kind


def test_citation_snapshot_kind_defaults_literature_and_reads_doc_kind():
    from app.ai.provider import citation_snapshot

    base = {"document_id": 1, "chunk_id": 1, "title": "t", "source_type": "manual",
            "version": "1", "page": 1, "section": "1", "content": "原文",
            "evidence_level": "demo-a", "is_demo": True}
    assert citation_snapshot(base)["kind"] == "literature"  # 旧检索项无 doc_kind → 回填
    assert citation_snapshot({**base, "doc_kind": "rule_risk"})["kind"] == "rule_risk"


def test_load_rule_documents_groups_by_subclass_in_order_and_truncates():
    """active ∧ rule_* 文档全部块按子类分组（状态→风险→干预），文献与软下线不装，块截 400 字。"""
    from app.ai.corpus import load_rule_documents
    from tests.test_knowledge_rule_kind_search import _make_doc, _purge

    long_text = "尿酸阈值表。" * 100  # 600 字 → 截 400
    with _db() as db:
        state_id = _make_doc(db, title="验证用·状态阈值表", doc_kind="rule_state",
                             system="metabolic", chunks=["状态块一", long_text])
        risk_id = _make_doc(db, title="验证用·风险分级", doc_kind="rule_risk",
                            system=None, chunks=["风险块一"])
        iv_id = _make_doc(db, title="验证用·干预建议", doc_kind="rule_intervention",
                          system=None, chunks=["干预块一"])
        lit_id = _make_doc(db, title="验证用·不装文献", doc_kind="literature",
                           system="metabolic", chunks=["文献块"])
        off_id = _make_doc(db, title="验证用·软下线规则", doc_kind="rule_state",
                           status="retired", system="metabolic", chunks=["下线块"])
    try:
        with _db() as db:
            groups = load_rule_documents(db)
    finally:
        with _db() as db:
            _purge(db, state_id, risk_id, iv_id, lit_id, off_id)

    assert list(groups) == ["rule_state", "rule_risk", "rule_intervention"]
    assert [b["document_id"] for b in groups["rule_state"]] == [state_id, state_id]
    assert [b["document_id"] for b in groups["rule_risk"]] == [risk_id]
    assert [b["document_id"] for b in groups["rule_intervention"]] == [iv_id]
    loaded_ids = {b["document_id"] for bs in groups.values() for b in bs}
    assert lit_id not in loaded_ids and off_id not in loaded_ids
    # 块形状 = KnowledgeSearchItem 同形（含 doc_kind=子类、system、来源元数据），内容截 400
    first, truncated = groups["rule_state"]
    assert first["doc_kind"] == "rule_state" and first["system"] == "metabolic"
    assert first["content"] == "状态块一"
    assert len(truncated["content"]) == 400
    for key in ("chunk_id", "title", "source_type", "version", "section", "page",
                "evidence_level", "is_demo"):
        assert key in first, key


def test_build_knowledge_refs_numbers_rules_first_then_literature():
    """统一编号空间：规则型 状态→风险→干预 → 各系统文献（系统名排序）；返回 编号→kind。"""
    from app.ai.corpus import build_knowledge_refs

    def _item(doc, chunk, system=None, kind="literature"):
        return {"document_id": doc, "chunk_id": chunk, "title": f"d{doc}",
                "source_type": "manual", "version": "1", "page": 1, "section": "1",
                "content": f"c{chunk}", "evidence_level": "demo-a", "is_demo": True,
                "system": system, "doc_kind": kind}

    rule_documents = {
        "rule_state": [_item(1, 11, "metabolic", "rule_state")],
        "rule_risk": [_item(2, 21, None, "rule_risk"), _item(2, 22, None, "rule_risk")],
        "rule_intervention": [_item(3, 31, None, "rule_intervention")],
    }
    retrieval = {
        "metabolic": [_item(4, 41, "metabolic")],
        "liver": [_item(5, 51, "liver")],
    }
    refs, by_system, ref_system, ref_kind = build_knowledge_refs(rule_documents, retrieval)

    assert sorted(refs) == [1, 2, 3, 4, 5, 6]
    assert [refs[r]["chunk_id"] for r in sorted(refs)] == [11, 21, 22, 31, 51, 41]
    assert ref_kind == {1: "rule_state", 2: "rule_risk", 3: "rule_risk",
                        4: "rule_intervention", 5: "literature", 6: "literature"}
    assert refs[2]["kind"] == "rule_risk" and refs[6]["kind"] == "literature"
    assert ref_system[1] == "metabolic" and ref_system[2] is None
    # by_system 语义不变：仅承载各系统文献（规则型块经分组投喂，不混入系统视图）
    assert {s: [x["chunk_id"] for x in xs] for s, xs in by_system.items()} == {
        "liver": [51], "metabolic": [41]
    }


def test_build_knowledge_refs_dedupes_repeated_chunk_id():
    """同一 chunk 重复出现（如干预文献与系统文献重叠）只编号一次。"""
    from app.ai.corpus import build_knowledge_refs

    item = {"document_id": 9, "chunk_id": 91, "title": "d", "source_type": "manual",
            "version": "1", "page": 1, "section": "1", "content": "c",
            "evidence_level": "demo-a", "is_demo": True, "system": "liver"}
    refs, _, _, _ = build_knowledge_refs(
        {}, {"liver": [item, dict(item)], "metabolic": [dict(item)]}
    )
    assert sorted(refs) == [1]
    assert refs[1]["chunk_id"] == 91
