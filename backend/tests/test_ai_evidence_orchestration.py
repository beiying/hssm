"""编排投喂 / Runner / 落库（Knowledge-evidence-mode 卡 A 批 4）。

知识模式三段各见其可见依据（State：状态规则块 + 全部文献；Decision：风险 + 干预规则块 +
全部文献 + 干预文献；Knowledge：全部），墙按可见集校验；干预文献 State 段之后检索并追加
编号；脚本 runner 知识模式输出闭集内 citation_ids（内置演示映射）；PydanticAIRunner 知识模式
不注册 load_rules、payload 改「依据材料」键；_persist 写三引用、is_demo 取四段并集。
rule 模式路径逐字不变（既有套件回归）。
"""
import json

import pytest
import sqlalchemy as sa

from app.ai import orchestrator as orch
from app.ai import pydantic_agent
from app.ai.contracts import EvidenceVisibility
from app.ai.runner import (
    STAGE_DECISION,
    STAGE_KNOWLEDGE,
    STAGE_STATE,
    ScriptedDemoRunner,
    StageContext,
    clear_script_overrides,
    queue_stage_override,
)
from app.core.config import get_settings
from app.db.base import SessionLocal
from app.models.ai_agent_step import AiAgentStep
from app.models.intervention_result import InterventionResult
from app.models.knowledge_citation import KnowledgeCitation
from app.models.risk_citation import RiskCitation
from app.models.risk_result import RiskResult
from app.models.state_citation import StateCitation
from app.models.system_state_result import SystemStateResult
from app.schemas.knowledge import KnowledgeSearchItem
from tests.conftest import auth_header
from tests.test_ai_full_analysis import _full_task
from tests.test_knowledge_rule_kind_search import _make_doc, _purge
from tests.test_state_api import _make_calculable, _setup_case

SYSTEMS = ("liver", "vascular", "gut", "metabolic", "immune",
           "endocrine", "nerve", "musculoskeletal")


def _snap(kind, chunk, system=None, is_demo=False):
    return {"chunk_id": chunk, "kind": kind, "title": f"t{chunk}", "section": "1",
            "quote": f"q{chunk}", "is_demo": is_demo, "system": system,
            "document_id": chunk, "source_id": chunk, "source_type": "manual",
            "version": "1", "page": 1, "evidence_level": "demo-a"}


# 统一编号空间样例：1 跨系统状态块 / 2 代谢状态块 / 3 风险块 / 4 干预块 /
# 5 肝脏文献 / 6 代谢文献 / 7 干预文献（State 段之后追加）
_REFS = {i: _snap(k, c) for i, (k, c) in enumerate(
    [("rule_state", 11), ("rule_state", 12), ("rule_risk", 13), ("rule_intervention", 14),
     ("literature", 15), ("literature", 16), ("literature", 17)], start=1)}
_REF_SYSTEM = {1: None, 2: "metabolic", 3: None, 4: None, 5: "liver", 6: "metabolic", 7: "liver"}
_IV_LIT = {7}
_CATEGORY_SYSTEMS = {"DLP": "vascular", "HUA": "metabolic", "GLU": "metabolic"}


# ---------------------------------------------------------------- 可见集与投喂材料


def test_state_visibility_excludes_risk_intervention_blocks_and_intervention_literature():
    vis = orch._stage_visibility(STAGE_STATE, _REFS, _REF_SYSTEM, _IV_LIT, {})
    assert vis.refs == {1, 2, 5, 6}
    # 跨系统状态块（system=None）对每个系统可见；本系统状态块与文献计入
    assert vis.by_system["liver"] == {1, 5}
    assert vis.by_system["metabolic"] == {1, 2, 6}
    assert vis.by_system["gut"] == {1}


def test_decision_visibility_excludes_state_blocks_and_includes_intervention_literature():
    vis = orch._stage_visibility(STAGE_DECISION, _REFS, _REF_SYSTEM, _IV_LIT, _CATEGORY_SYSTEMS)
    assert vis.refs == {3, 4, 5, 6, 7}
    assert vis.by_system["HUA"] == {3, 6}   # 风险块 + 该类别的系统文献
    assert vis.by_system["DLP"] == {3}


def test_knowledge_visibility_covers_everything():
    vis = orch._stage_visibility(STAGE_KNOWLEDGE, _REFS, _REF_SYSTEM, _IV_LIT, {})
    assert vis.refs == set(_REFS) and vis.by_system == {}


def test_evidence_materials_shape_sorted_and_truncated():
    refs = dict(_REFS)
    refs[9] = {**_snap("literature", 19), "quote": "长" * 600}
    materials = orch._evidence_materials(refs, {6, 9, 3})
    assert [m["ref"] for m in materials] == [3, 6, 9]
    assert set(materials[0]) == {"ref", "kind", "title", "section", "content", "is_demo"}
    assert materials[0]["kind"] == "rule_risk"
    assert len(materials[2]["content"]) == 400


def test_append_intervention_refs_numbers_after_existing_and_dedupes(monkeypatch):
    refs = {1: _snap("rule_state", 11), 2: _snap("literature", 12)}
    ref_system = {1: None, 2: "liver"}

    def _fake_search(db, systems):
        assert systems == ["metabolic"]
        return [
            KnowledgeSearchItem(chunk_id=12, document_id=2, title="重复", source_type="manual",
                                version="1", system="liver", section="1", page=1, content="已编号",
                                evidence_level="demo-a", is_demo=True, score=0.5),
            KnowledgeSearchItem(chunk_id=13, document_id=3, title="新文献", source_type="manual",
                                version="v3", system="metabolic", section="2", page=1,
                                content="干预文献", evidence_level="demo-a", is_demo=True, score=0.6),
        ]

    monkeypatch.setattr(orch, "search_intervention_literature", _fake_search)
    added = orch._append_intervention_refs(None, refs, ref_system, ["metabolic"])
    assert [m["ref"] for m in added] == [3]
    assert refs[3]["chunk_id"] == 13 and refs[3]["kind"] == "literature"
    assert added[0]["kind"] == "literature" and added[0]["title"] == "新文献"
    assert ref_system[3] == "metabolic"


# ---------------------------------------------------------------- 脚本 runner 分模式


def _digest():
    return {"indicators": [
        {"code": "UA", "standard_name": "尿酸", "value": 480, "unit": "μmol/L",
         "reference_range": "150-420"},
        {"code": "WBC", "standard_name": "白细胞", "value": 6, "unit": "10^9/L",
         "reference_range": "3.5-9.5"},
    ], "text_blocks": [], "basic_info": {}}


def test_scripted_state_knowledge_mode_cites_only_visible_refs():
    ctx = StageContext(
        stage=STAGE_STATE, prompts={}, case_digest=_digest(), rule_payload={},
        risk_whitelist=["DLP", "HUA", "GLU"],
        evidence_mode="knowledge_only",
        visible=EvidenceVisibility(
            refs=frozenset({1, 4, 5}),
            by_system={"metabolic": frozenset({1, 4}), "liver": frozenset({1})},
        ),
        evidence_materials=[{"ref": 1, "kind": "rule_state"}, {"ref": 4, "kind": "literature"}],
    )
    out = ScriptedDemoRunner()._demo_state(ctx)
    by = {s["system"]: s for s in out["systems"]}
    # 代谢：UA 超范围（内置演示映射）→ subhealth，引用 ⊆ 本系统可见集
    assert by["metabolic"]["state"] == "subhealth" and by["metabolic"]["rule_refs"] == []
    assert by["metabolic"]["citation_ids"] and set(by["metabolic"]["citation_ids"]) <= {1, 4}
    # 免疫：有指标但无可见依据 → 不得下结论
    assert by["immune"] == {"system": "immune", "state": None, "rule_refs": [],
                            "citation_ids": [], "unassessed_reason": "no_rule_hit"}
    # 肝脏：无相关指标
    assert by["liver"]["state"] is None and by["liver"]["unassessed_reason"] == "no_input"


def test_scripted_decision_knowledge_mode_cites_visible_and_steps_swap_tool():
    state_ctx = StageContext(
        stage=STAGE_STATE, prompts={}, case_digest=_digest(), rule_payload={},
        risk_whitelist=["DLP", "HUA", "GLU"], evidence_mode="knowledge_only",
        visible=EvidenceVisibility(refs=frozenset({1}), by_system={"metabolic": frozenset({1})}),
    )
    state = ScriptedDemoRunner()._demo_state(state_ctx)
    ctx = StageContext(
        stage=STAGE_DECISION, prompts={}, case_digest=_digest(), rule_payload={},
        risk_whitelist=["DLP", "HUA", "GLU"], prior_stages={"state": state},
        evidence_mode="knowledge_only",
        category_systems=_CATEGORY_SYSTEMS,
        visible=EvidenceVisibility(
            refs=frozenset({3, 6, 7}),
            by_system={"HUA": frozenset({3, 6}), "GLU": frozenset({3, 6}), "DLP": frozenset({3})},
        ),
        evidence_materials=[{"ref": 3, "kind": "rule_risk"}, {"ref": 6, "kind": "literature"},
                            {"ref": 7, "kind": "rule_intervention"}],
    )
    runner = ScriptedDemoRunner()
    out = runner._demo_decision(ctx)
    for risk in out["risks"]:
        if risk["status"] == "assessed":
            assert risk["rule_refs"] == [] and risk["citation_ids"]
            assert set(risk["citation_ids"]) <= {3, 6}
        else:
            assert risk["citation_ids"] == []
    for cat in out["interventions"]:
        if cat["status"] == "recommended":  # 代谢亚健康 → 生活方式推荐，须引干预依据
            assert cat["citation_ids"] and 7 in cat["citation_ids"]
        else:
            assert cat["citation_ids"] == []
    # 轨迹：知识模式 load_rules → search_knowledge
    actions = [s.action for s in runner._default_steps(STAGE_STATE, ctx)]
    assert "load_rules" not in actions and actions.count("search_knowledge") == 1
    assert actions[0] == "get_case_context" and actions[-1] == "submit_state"


def test_scripted_runner_rule_mode_unchanged():
    ctx = StageContext(
        stage=STAGE_STATE, prompts={}, case_digest=_digest(), rule_payload={"state_blocks": []},
        risk_whitelist=["DLP", "HUA", "GLU"],
        system_indicator_codes={"metabolic": {"UA"}, "immune": {"WBC"}},
    )
    runner = ScriptedDemoRunner()
    out = runner._demo_state(ctx)
    by = {s["system"]: s for s in out["systems"]}
    assert by["metabolic"]["state"] == "subhealth"
    assert by["metabolic"]["rule_refs"] == [] and by["metabolic"]["citation_ids"] == []
    assert by["liver"]["state"] is None and by["liver"]["unassessed_reason"] == "no_input"
    actions = [s.action for s in runner._default_steps(STAGE_STATE, ctx)]
    assert actions[1] == "load_rules" and "search_knowledge" not in actions


# ---------------------------------------------------------------- PydanticAIRunner 分模式


class _Stop(Exception):
    pass


def _agent_ctx(mode):
    return StageContext(
        stage=STAGE_KNOWLEDGE, prompts={}, case_digest=_digest(),
        rule_payload={"state_blocks": [{"code": "X"}]},
        risk_whitelist=["DLP"],
        knowledge_view={"liver": [{"ref": 1, "title": "文献"}]},
        supported_pairs=[["liver", "clinical"]],
        evidence_mode=mode,
        evidence_materials=[{"ref": 1, "kind": "rule_state", "title": "阈值表", "section": "1",
                             "content": "内容", "is_demo": True}],
    )


@pytest.fixture()
def deepseek_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-only")
    get_settings.cache_clear()
    try:
        yield pydantic_agent.PydanticAIRunner()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_pydantic_payload_keys_by_mode(deepseek_key):
    knowledge = json.loads(deepseek_key._stage_payload(
        STAGE_KNOWLEDGE, _agent_ctx("knowledge_only")))
    rule = json.loads(deepseek_key._stage_payload(STAGE_KNOWLEDGE, _agent_ctx("rule_corpus")))
    assert any(k.startswith("依据材料") for k in knowledge)
    assert not any(k.startswith("参考规则语料") or k.startswith("知识检索片段") for k in knowledge)
    assert "已提交的系统状态结论" in knowledge and "待解释组合（恰好覆盖，system/dimension）" in knowledge
    assert any(k.startswith("参考规则语料") for k in rule)
    assert any(k.startswith("知识检索片段") for k in rule)
    assert not any(k.startswith("依据材料") for k in rule)


def test_pydantic_tools_by_mode(deepseek_key, monkeypatch):
    captured = {}

    class _FakeAgent:
        def __init__(self, *args, tools=None, **kwargs):
            captured["tools"] = [t.__name__ for t in tools]
            raise _Stop()

    monkeypatch.setattr(pydantic_agent, "Agent", _FakeAgent)
    with pytest.raises(_Stop):
        deepseek_key.run_stage(STAGE_STATE, _agent_ctx("knowledge_only"))
    assert "load_rules" not in captured["tools"]
    assert {"get_case_context", "search_knowledge", "compute_score"} <= set(captured["tools"])
    with pytest.raises(_Stop):
        deepseek_key.run_stage(STAGE_STATE, _agent_ctx("rule_corpus"))
    assert "load_rules" in captured["tools"]


# ---------------------------------------------------------------- is_demo 四段并集


def test_is_demo_chain_unions_four_segments():
    refs = {1: {"is_demo": False}, 2: {"is_demo": True}}
    chain = orch._is_demo_or_chain
    assert chain(False, refs, {2}, set(), set()) is True       # 任一段引演示片段 → 演示
    assert chain(False, refs, {1}, set(), set()) is False      # 四段全正式 → 正式
    assert chain(True, refs, set(), set(), set()) is True      # Provider 演示
    assert chain(False, refs, set(), {"R1"}, {"R1"}) is True   # 规则码命中演示子集（rule 模式）
    assert chain(False, refs, set(), set(), set()) is False


# ---------------------------------------------------------------- 端到端（知识模式）


@pytest.fixture()
def rule_docs():
    """三子类合成规则型文档各一篇（版本 verify-rules-1）；收尾硬删。"""
    with SessionLocal() as db:
        ids = [
            _make_doc(db, title="验证用·合成·系统状态阈值表", doc_kind="rule_state",
                      system="metabolic", version="verify-rules-1",
                      chunks=["尿酸高于参考上限提示代谢系统状态需关注（验证用合成）"]),
            _make_doc(db, title="验证用·合成·风险分级标准", doc_kind="rule_risk",
                      system=None, version="verify-rules-1",
                      chunks=["尿酸持续升高提示高尿酸风险分级依据（验证用合成）"]),
            _make_doc(db, title="验证用·合成·干预建议", doc_kind="rule_intervention",
                      system=None, version="verify-rules-1",
                      chunks=["生活方式结构调整适用于亚健康系统（验证用合成）"]),
        ]
    try:
        yield ids
    finally:
        with SessionLocal() as db:
            _purge(db, *ids)


@pytest.fixture()
def knowledge_mode(monkeypatch):
    monkeypatch.setenv("AI_EVIDENCE_MODE", "knowledge_only")
    get_settings.cache_clear()
    try:
        yield
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


def test_knowledge_mode_end_to_end_writes_three_citations(client, alice_token, monkeypatch,
                                                          rule_docs, knowledge_mode):
    clear_script_overrides()
    _, case_id = _setup_case(client, alice_token, name="知识模式落库客户")
    _make_calculable(client, alice_token, case_id)
    resp = client.post(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    task = _full_task(case_id)
    assert task.status == "succeeded", task.error
    assert task.evidence_mode == "knowledge_only" and task.rule_set_version == "none"
    assert "verify-rules-1" in (task.knowledge_version or "")  # 规则型文档版本入追溯

    # ---- State：state_citations（含 kind）、hit_rule_codes 恒空
    state = client.get(f"/api/v1/cases/{case_id}/state", headers=auth_header(alice_token)).json()
    cited_systems = 0
    for s in state["systems"]:
        assert s["hit_rule_codes"] == []
        if s["algorithm_state"] is not None:
            assert s["citations"], s["system"]
            assert {c["kind"] for c in s["citations"]} <= {"rule_state", "literature"}
            cited_systems += 1
        else:
            assert s["citations"] == []
    assert cited_systems >= 1
    with SessionLocal() as db:
        kinds = {r[0] for r in db.execute(
            sa.select(StateCitation.kind).join(
                SystemStateResult, StateCitation.state_result_id == SystemStateResult.id
            ).where(SystemStateResult.case_id == case_id))}
        assert kinds and kinds <= {"rule_state", "literature"}

    # ---- Risk：assessed 类别带引用（含 kind）
    risk = client.get(f"/api/v1/cases/{case_id}/risk", headers=auth_header(alice_token)).json()
    assessed = [r for r in risk["results"] if r["status"] == "assessed"]
    assert assessed
    for r in assessed:
        assert r["hit_rule_codes"] == []
        assert r["citations"] and {c["kind"] for c in r["citations"]} <= {"rule_risk", "literature"}
    with SessionLocal() as db:
        rk = {r[0] for r in db.execute(
            sa.select(RiskCitation.kind).join(
                RiskResult, RiskCitation.risk_result_id == RiskResult.id
            ).where(RiskResult.case_id == case_id))}
        assert rk and rk <= {"rule_risk", "literature"}

    # ---- Intervention：recommended 类别级 citations JSON
    iv = client.get(f"/api/v1/cases/{case_id}/interventions", headers=auth_header(alice_token)).json()
    recommended = [c for c in iv["categories"] if c["status"] == "recommended"]
    assert recommended
    for c in recommended:
        assert c["citations"] and {x["kind"] for x in c["citations"]} <= {"rule_intervention", "literature"}
        assert c["hit_rule_codes"] == []
    with SessionLocal() as db:
        rows = db.scalars(sa.select(InterventionResult).where(
            InterventionResult.case_id == case_id,
            InterventionResult.status == "recommended")).all()
        assert rows and all(r.citations for r in rows)

    # ---- Knowledge：解释引用（Knowledge 段三类规则块与文献全可见；脚本取系统视图前两条）
    ai = client.get(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token)).json()
    cites = [c for e in ai["current_version"]["explanations"] for c in e["citations"]]
    assert cites and {c["kind"] for c in cites} <= {
        "literature", "rule_state", "rule_risk", "rule_intervention"}
    with SessionLocal() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(KnowledgeCitation).where(
            KnowledgeCitation.explanation_id.in_(
                [e["id"] for e in ai["current_version"]["explanations"]]))) >= 1

    # ---- 轨迹：知识模式不含 load_rules、含 search_knowledge
    with SessionLocal() as db:
        actions = {r[0] for r in db.execute(
            sa.select(AiAgentStep.action).where(AiAgentStep.task_id == task.id))}
    assert "load_rules" not in actions and "search_knowledge" in actions
    assert task.is_demo is True  # 引用的均为演示文档


def test_knowledge_mode_wall_rejects_stage_invisible_citation(client, alice_token, monkeypatch,
                                                              rule_docs, knowledge_mode):
    """State 段引用风险规则块编号（本段不可见）→ 带纠正重试一次 → 仍败 failed。"""
    clear_script_overrides()
    _, case_id = _setup_case(client, alice_token, name="知识模式墙对抗客户")
    _make_calculable(client, alice_token, case_id)
    # 编号：状态块=1、风险块=2、干预块=3（夹具三篇各一块，按文档 id 序）
    bad = {"systems": [
        {"system": s, "state": "stable" if s == "liver" else None,
         "rule_refs": [], "citation_ids": [2] if s == "liver" else [],
         "unassessed_reason": None if s == "liver" else "no_input"}
        for s in SYSTEMS
    ]}
    queue_stage_override("state", bad)
    queue_stage_override("state", bad)
    resp = client.post(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    task = _full_task(case_id)
    assert task.status == "failed"
    assert "不可见" in (task.error or "")
    with SessionLocal() as db:
        # 失败任务不落任何引用（本案例）
        assert db.scalar(
            sa.select(sa.func.count()).select_from(StateCitation).join(
                SystemStateResult, StateCitation.state_result_id == SystemStateResult.id
            ).where(SystemStateResult.case_id == case_id)
        ) == 0
