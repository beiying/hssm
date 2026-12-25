"""编排层依据装载分支（Knowledge-evidence-mode 卡 A 批 2）。

AI_EVIDENCE_MODE=rule_corpus（默认）路径逐字不变；knowledge_only 不调 load_rule_corpus
（空 RuleCorpus、rule_set_version=none）、改调 load_rule_documents、向量检索排除规则型、
检索 query = 系统名 + 全部已确认指标「标准名:值 单位」不截断（用户 12-02 拍板）。
干预文献检索函数本批落地（query = 五类中文名 + State 段非 stable 系统名；接线归批 4）。
"""
import pytest

from app.ai import orchestrator as orch
from app.ai.corpus import RuleCorpus
from app.core.config import get_settings
from app.db.base import SessionLocal
from tests.test_ai_full_analysis import _run_full
from tests.conftest import auth_header


def _snapshot(n_indicators: int) -> dict:
    return {
        "indicators": [
            {
                "code": f"IND{i:03d}",
                "standard_name": f"指标{i:03d}标准名",
                "value": str(50 + i),
                "unit": "mg/L",
                "reference_range": "40-60",
                "source": {"task_id": 1, "row_id": i + 1},
            }
            for i in range(n_indicators)
        ],
        "text_blocks": [],
        "basic_info": {},
    }


class _Recorder:
    """替换 orchestrator.search_chunks，记录 (query, kwargs) 并返回空。"""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, db, query, top_k, system=None, **kwargs):
        self.calls.append((query, {"top_k": top_k, "system": system, **kwargs}))
        return []


def _call_by_system(rec: _Recorder) -> dict[str, tuple[str, dict]]:
    return {kw["system"]: (q, kw) for q, kw in rec.calls}


# ---------------------------------------------------------------- 检索 query：两模式


def test_build_retrieval_rule_mode_keeps_mapped_query_and_truncation(monkeypatch):
    """rule 模式基线：query = 系统名 + 规则推导的本系统指标名、截 200、不过滤类型、top_k=配置。"""
    rec = _Recorder()
    monkeypatch.setattr(orch, "search_chunks", rec)
    snapshot = _snapshot(40)
    system_codes = {"metabolic": {"IND001", "IND002"}}
    with SessionLocal() as db:
        orch._build_retrieval(
            db=db, snapshot=snapshot, system_codes=system_codes, knowledge_only=False
        )

    q, kw = _call_by_system(rec)["metabolic"]
    assert q.startswith("代谢 指标001标准名 指标002标准名")
    assert len(q) <= 200
    assert kw["top_k"] == 3  # conftest 钉 AI_KNOWLEDGE_TOP_K=3（= 原写死常量）
    assert "include_rule_kinds" not in kw  # 默认 True：规则型可召回（零变化）
    assert len(rec.calls) == 8  # 八系统各一次


def test_build_retrieval_knowledge_mode_uses_all_indicators_untruncated(monkeypatch):
    """知识模式：query = 系统名 + 全部已确认指标「标准名:值 单位」，不截断；排除规则型。"""
    rec = _Recorder()
    monkeypatch.setattr(orch, "search_chunks", rec)
    snapshot = _snapshot(80)  # 80 项远超 200 / 300 字
    with SessionLocal() as db:
        orch._build_retrieval(
            db=db, snapshot=snapshot, system_codes={}, knowledge_only=True
        )

    q, kw = _call_by_system(rec)["metabolic"]
    assert q.startswith("代谢 指标000标准名:50 mg/L 指标001标准名:51 mg/L")
    assert q.endswith("指标079标准名:129 mg/L")  # 最后一项未被截掉
    assert len(q) > 300
    assert kw["include_rule_kinds"] is False
    assert kw["system"] == "metabolic"


# ---------------------------------------------------------------- 装载分支


def test_load_evidence_knowledge_only_skips_rule_corpus(monkeypatch):
    """真实 DB：知识模式不调 load_rule_corpus、空语料、规则型分组三键齐（测试库无规则型 → 空）。"""
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_only")
    get_settings.cache_clear()
    try:
        def _boom(db):  # 知识模式不得装载规则语料
            raise AssertionError("load_rule_corpus 不应被调用")
        monkeypatch.setattr(orch, "load_rule_corpus", _boom)
        with SessionLocal() as db:
            loaded = orch._load_evidence(db)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert loaded.mode == "knowledge_only" and loaded.knowledge_only is True
    assert loaded.corpus == RuleCorpus()  # 空语料：无块、闭集空、版本 none
    assert loaded.rule_documents == {"rule_state": [], "rule_risk": [], "rule_intervention": []}


def test_load_evidence_rule_mode_loads_corpus_and_no_rule_documents(monkeypatch):
    """真实 DB：rule 模式装载三张规则表（夹具非空）、不调 load_rule_documents。"""
    monkeypatch.setenv("AI_EVIDENCE_MODE", "rule_corpus")
    get_settings.cache_clear()
    try:
        def _boom(db):  # rule 模式不装载规则型文档
            raise AssertionError("load_rule_documents 不应被调用")
        monkeypatch.setattr(orch, "load_rule_documents", _boom)
        with SessionLocal() as db:
            loaded = orch._load_evidence(db)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert loaded.mode == "rule_corpus" and loaded.knowledge_only is False
    assert loaded.corpus.state_blocks and loaded.corpus.rule_codes  # 夹具规则在
    assert loaded.rule_documents == {}


# ---------------------------------------------------------------- 干预文献检索（函数；接线归批 4）


def test_intervention_query_uses_category_labels_and_non_stable_systems():
    assert orch.build_intervention_query(["metabolic", "liver"]) == (
        "临床干预 生活方式 营养补充 物理修复 精准抗衰 代谢 肝脏"
    )
    assert orch.build_intervention_query([]) == "临床干预 生活方式 营养补充 物理修复 精准抗衰"


def test_intervention_literature_search_shape(monkeypatch):
    rec = _Recorder()
    monkeypatch.setattr(orch, "search_chunks", rec)
    orch.search_intervention_literature(db=None, state_systems=["metabolic"])
    (q, kw), = rec.calls
    assert q.endswith("代谢")
    assert kw == {"top_k": 6, "system": None, "include_rule_kinds": False}


# ---------------------------------------------------------------- 端到端：任务行记录依据模式


def test_full_analysis_records_evidence_mode_per_mode(client, alice_token, monkeypatch):
    """知识模式任务行 evidence_mode=knowledge_only / rule_set_version=none；rule 模式回填 rule_corpus。
    （批 2 中间态如实：脚本 runner 尚无指标映射，知识模式下系统全部 no_input，仍 succeeded；
    Runner 归批 4。）"""
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_only")
    get_settings.cache_clear()
    try:
        case_id, task = _run_full(client, alice_token, name="知识模式装载客户")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert task.status == "succeeded", task.error
    assert task.evidence_mode == "knowledge_only"
    assert task.rule_set_version == "none"
    resp = client.get(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token))
    assert resp.json()["latest_task"]["evidence_mode"] == "knowledge_only"

    case_id, task = _run_full(client, alice_token, name="规则模式装载客户")
    assert task.status == "succeeded", task.error
    assert task.evidence_mode == "rule_corpus"
    assert task.rule_set_version != "none"
