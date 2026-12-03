"""报告层依据与 is_demo 真实传播（Knowledge-evidence-mode 卡 A 批 5）。

状态 / 干预段带 citations（含 kind）、医学依据章扩四来源（状态 / AI / 风险 / 干预）、
ReportVersion.is_demo = 任一段 is_demo ∨ 模板演示（TEMPLATE_IS_DEMO，D09 前恒 true）。
rule 模式：新增键为空、AI / 风险引用 kind 回填 literature；既有报告套件逐字不变。
离线端到端只能走脚本 runner（恒演示），段级 false 通过直接翻结果行 is_demo 模拟。
"""
import sqlalchemy as sa

from app.ai.runner import clear_script_overrides
from app.db.base import SessionLocal
from app.models.ai_analysis_task import AiAnalysisTask
from app.models.ai_analysis_version import AiAnalysisVersion
from app.models.ai_explanation import AiExplanation
from app.models.analysis_case import AnalysisCase
from app.models.intervention_result import InterventionResult
from app.models.knowledge_citation import KnowledgeCitation
from app.models.risk_citation import RiskCitation
from app.models.risk_result import RiskResult
from app.models.state_citation import StateCitation
from app.models.system_state_result import SystemStateResult
from app.reporting import templates
from app.services import report_service
from tests.conftest import auth_header
from tests.test_ai_evidence_orchestration import knowledge_mode, rule_docs  # noqa: F401 夹具
from tests.test_ai_full_analysis import _full_task
from tests.test_report_sections import FORBIDDEN_WORDS, _full_chain
from tests.test_state_api import _make_calculable, _setup_case

KINDS = {"literature", "rule_state", "rule_risk", "rule_intervention"}
CITE_KEYS = {"title", "source_type", "version", "quote", "evidence_level", "kind", "is_demo"}


def _knowledge_case(client, token, name) -> int:
    """知识模式端到端（脚本 runner + 合成规则型文档），返回 case_id。"""
    clear_script_overrides()
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    resp = client.post(f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    task = _full_task(case_id)
    assert task.status == "succeeded", task.error
    return case_id


def _assemble(case_id) -> dict:
    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        return report_service.assemble_sections(db, case)


def _flip_is_demo(case_id: int, value: bool, only: set[str] | None = None) -> None:
    """模拟非演示链路：本案例结果行 / 版本行 / 引用行的 is_demo 直接翻值。

    only 取段名子集时只翻该段（status / task / version / explanation / 引用随段）。
    """
    with SessionLocal() as db:
        task_ids = sa.select(AiAnalysisTask.id).where(AiAnalysisTask.case_id == case_id)
        version_ids = sa.select(AiAnalysisVersion.id).where(
            AiAnalysisVersion.task_id.in_(task_ids)
        )
        explanation_ids = sa.select(AiExplanation.id).where(
            AiExplanation.version_id.in_(version_ids)
        )
        state_result_ids = sa.select(SystemStateResult.id).where(
            SystemStateResult.case_id == case_id
        )
        risk_result_ids = sa.select(RiskResult.id).where(RiskResult.case_id == case_id)
        stmts = {
            "state": [
                sa.update(SystemStateResult).where(SystemStateResult.case_id == case_id),
                sa.update(StateCitation).where(
                    StateCitation.state_result_id.in_(state_result_ids)
                ),
            ],
            "ai": [
                sa.update(AiAnalysisTask).where(AiAnalysisTask.case_id == case_id),
                sa.update(AiAnalysisVersion).where(AiAnalysisVersion.id.in_(version_ids)),
                sa.update(AiExplanation).where(AiExplanation.id.in_(explanation_ids)),
                sa.update(KnowledgeCitation).where(
                    KnowledgeCitation.explanation_id.in_(explanation_ids)
                ),
            ],
            "risk": [
                sa.update(RiskResult).where(RiskResult.case_id == case_id),
                sa.update(RiskCitation).where(
                    RiskCitation.risk_result_id.in_(risk_result_ids)
                ),
            ],
            "intervention": [
                sa.update(InterventionResult).where(
                    InterventionResult.case_id == case_id
                ),
            ],
        }
        for section, targets in stmts.items():
            if only is not None and section not in only:
                continue
            for stmt in targets:
                db.execute(stmt.values(is_demo=value))
        db.commit()


# ---------------------------------------------------------------- 段引用（知识模式）


def test_state_and_intervention_sections_carry_citations_with_kind(
    client, alice_token, rule_docs, knowledge_mode
):
    case_id = _knowledge_case(client, alice_token, "知识模式报告段引用客户")
    content = _assemble(case_id)

    systems = content["state_summary"]["systems"]
    for s in systems:
        for c in s["citations"]:
            assert CITE_KEYS <= set(c) and c["kind"] in KINDS
        if s["algorithm_state"] is None:
            assert s["citations"] == []
        else:
            assert s["citations"], s["system"]  # 有结论必有引用

    cats = content["interventions"]["categories"]
    for cat in cats:
        for c in cat["citations"]:
            assert CITE_KEYS <= set(c) and c["kind"] in KINDS
        if cat["status"] == "recommended":
            assert cat["citations"], cat["category"]
        else:
            assert cat["citations"] == []


def test_citations_section_spans_four_sources_with_kind(
    client, alice_token, rule_docs, knowledge_mode
):
    case_id = _knowledge_case(client, alice_token, "知识模式依据章客户")
    content = _assemble(case_id)
    by_from: dict[str, list] = {}
    for c in content["citations"]:
        assert c["kind"] in KINDS
        by_from.setdefault(c["from"], []).append(c)
    assert set(by_from) == {"state", "ai", "risk", "intervention"}
    assert all(c["system"] for c in by_from["state"])
    assert all(c["category"] for c in by_from["intervention"])
    # 章节顺序：状态 → AI → 风险 → 干预
    order = [c["from"] for c in content["citations"]]
    first = {f: order.index(f) for f in set(order)}
    assert first["state"] < first["ai"] < first["risk"] < first["intervention"]


# ---------------------------------------------------------------- rule 模式特征化


def test_rule_mode_ai_citations_carry_literature_kind(client, alice_token):
    """rule 模式 AI 路径风险引用「只清不写」为既有行为（知识模式才写入），此处只验 AI 引用。"""
    case_id = _full_chain(client, alice_token, name="规则模式报告引用客户")
    content = _assemble(case_id)
    ai_cites = [c for e in content["ai_explanations"]["explanations"] for c in e["citations"]]
    assert ai_cites
    assert {c["kind"] for c in ai_cites} == {"literature"}


def test_rule_mode_state_and_intervention_citations_empty(client, alice_token):
    case_id = _full_chain(client, alice_token, name="规则模式报告空引用客户")
    content = _assemble(case_id)
    assert all(s["citations"] == [] for s in content["state_summary"]["systems"])
    assert all(c["citations"] == [] for c in content["interventions"]["categories"])
    assert {c["from"] for c in content["citations"]} <= {"ai", "risk"}
    for c in content["citations"]:
        assert c["kind"] == "literature"


# ---------------------------------------------------------------- is_demo 传播


def test_section_is_demo_follows_rows_not_hardcoded(
    client, alice_token, rule_docs, knowledge_mode
):
    case_id = _knowledge_case(client, alice_token, "段级演示标注客户")
    before = _assemble(case_id)
    assert before["state_summary"]["is_demo"] is True  # 脚本 runner + 演示文档
    assert before["ai_explanations"]["is_demo"] is True

    _flip_is_demo(case_id, False)  # 模拟：仅正式文档 + 非演示 Provider
    after = _assemble(case_id)
    assert after["state_summary"]["is_demo"] is False
    assert after["ai_explanations"]["is_demo"] is False
    assert after["risk"]["is_demo"] is False
    assert after["interventions"]["is_demo"] is False


def test_review_is_demo_or_of_sections_and_template(
    client, alice_token, monkeypatch, rule_docs, knowledge_mode
):
    case_id = _knowledge_case(client, alice_token, "报告级演示标注客户")
    assert _assemble(case_id)["review"]["is_demo"] is True  # 段级全演示
    _flip_is_demo(case_id, False)
    assert _assemble(case_id)["review"]["is_demo"] is True  # 段级全正式仍 true：模板演示（D09）

    monkeypatch.setattr(report_service, "TEMPLATE_IS_DEMO", False)
    assert _assemble(case_id)["review"]["is_demo"] is False  # 四段正式 + 模板正式
    _flip_is_demo(case_id, True, only={"risk"})
    assert _assemble(case_id)["review"]["is_demo"] is True  # 任一段演示 → true


def test_generate_report_persists_review_is_demo(
    client, alice_token, monkeypatch, rule_docs, knowledge_mode
):
    case_id = _knowledge_case(client, alice_token, "报告版本演示标注客户")

    def _generate():
        with SessionLocal() as db:
            case = db.get(AnalysisCase, case_id)
            user = type("U", (), {"id": case.created_by})()
            row = report_service.generate_report(db, user, case)
            return row.id, row.version_no, row.is_demo, row.content["review"]["is_demo"]

    row_id, version_no, row_demo, review_demo = _generate()
    assert row_demo is True and review_demo is True

    _flip_is_demo(case_id, False)
    monkeypatch.setattr(report_service, "TEMPLATE_IS_DEMO", False)
    rebuilt = _generate()
    assert rebuilt[:2] == (row_id, version_no)  # 草稿同版本号覆盖重建
    assert rebuilt[2] is False and rebuilt[3] is False  # 随内容刷新，非硬编码


def test_template_is_demo_bound_to_constant(client, alice_token, monkeypatch):
    _, case_id = _setup_case(client, alice_token, name="模板标注客户")
    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        assert report_service.get_case_report(db, case)["template"]["is_demo"] is True
        monkeypatch.setattr(report_service, "TEMPLATE_IS_DEMO", False)
        assert report_service.get_case_report(db, case)["template"]["is_demo"] is False


# ---------------------------------------------------------------- PDF 模板渲染


def _cite(kind: str, title: str) -> dict:
    return {
        "title": title, "source_type": "manual", "version": "v1", "quote": "原文片段",
        "evidence_level": "demo-a", "kind": kind, "is_demo": True,
    }


def _content_with_citations() -> dict:
    """合成八章节快照（键形同 assemble_sections）：状态 / 干预段各带两类依据。"""
    return {
        "customer": {
            "name": "合成客户", "gender": None, "birth_date": None, "case_name": "合成",
            "case_date": "2026-12-03",
            "data_sources": [{"file_name": "体检报告.pdf", "uploaded_at": None}],
        },
        "state_summary": {
            "calculated": True, "is_demo": True,
            "systems": [
                {
                    "system": "metabolic", "system_name": "代谢", "algorithm_state": "subhealth",
                    "unassessed_reason": None, "doctor_final_state": None, "hit_rule_codes": [],
                    "display_state": "subhealth", "display_source": "algorithm",
                    "citations": [_cite("rule_state", "状态阈值表"), _cite("literature", "代谢文献")],
                },
                {
                    "system": "liver", "system_name": "肝脏", "algorithm_state": None,
                    "unassessed_reason": "no_input", "doctor_final_state": None,
                    "hit_rule_codes": [], "display_state": None, "display_source": None,
                    "citations": [],
                },
            ],
        },
        "indicators": {
            "summary": {}, "rows": [],
            "borderline_rule": {"ratio": 0.1, "is_demo": True, "note": "临界为演示参数"},
        },
        "ai_explanations": {
            "analyzed": True, "model_version": "m", "version_id": 1, "doctor_status": None,
            "customer_draft": None, "is_demo": True, "explanations": [],
        },
        "risk": {"calculated": False, "is_demo": True, "results": []},
        "interventions": {
            "calculated": True, "is_demo": True, "review_recommendations": [],
            "categories": [
                {
                    "category": "lifestyle", "category_name": "生活方式", "status": "recommended",
                    "empty_reason": None, "empty_reason_text": None,
                    "items": [{"definition_code": "LS1", "name": "作息调整", "priority_label": "中",
                               "description": "", "reason": "理由", "require_review": False}],
                    "doctor_final_status": None, "display_status": "recommended",
                    "citations": [_cite("rule_intervention", "干预建议汇编"),
                                  _cite("literature", "干预文献")],
                },
                {
                    "category": "clinical", "category_name": "临床", "status": "no_recommendation",
                    "empty_reason": "no_match", "empty_reason_text": "暂无推荐", "items": [],
                    "doctor_final_status": None, "display_status": "no_recommendation",
                    "citations": [],
                },
            ],
        },
        "citations": [
            {**_cite("rule_state", "状态阈值表"), "from": "state", "system": "代谢"},
            {**_cite("literature", "解释文献"), "from": "ai", "system": "代谢", "dimension": "clinical"},
            {**_cite("rule_risk", "风险分级标准"), "from": "risk", "system": "代谢"},
            {**_cite("rule_intervention", "干预建议汇编"), "from": "intervention", "category": "生活方式"},
        ],
        "review": {
            "doctor_review_note": None, "generated_at": None, "published_at": None,
            "version_no": 1, "disclaimer": "演示免责文案", "is_demo": True,
        },
    }


def test_report_html_renders_section_citations_with_kind_labels():
    html = templates.build_report_html(_content_with_citations(), case_name="合成")
    tag = '<span class="tag">{}</span> {}（v1）'
    # 状态段：有依据的系统一行（系统名 + 类型标签 + 标题）；无依据系统不出依据行
    assert "<b>代谢</b> 依据：" in html and "；".join(
        [tag.format("状态规则", "状态阈值表"), tag.format("文献", "代谢文献")]
    ) in html
    assert "<b>肝脏</b> 依据" not in html
    # 干预段：类别块内依据行；空态类别不渲染
    assert "<b>生活方式</b>" in html and "；".join(
        [tag.format("干预规则", "干预建议汇编"), tag.format("文献", "干预文献")]
    ) in html
    assert "<b>临床</b>" in html and "暂无推荐" in html
    # 依据章：四来源前缀 + 依据类型
    for prefix, title, kind in [
        ("状态", "状态阈值表", "状态规则"), ("AI", "解释文献", "文献"),
        ("风险", "风险分级标准", "风险规则"), ("干预", "干预建议汇编", "干预规则"),
    ]:
        assert f"[{prefix}] {title}（v1，证据等级 demo-a · {kind}）" in html
    for word in FORBIDDEN_WORDS:
        assert word not in html, f"报告模板文案出现禁词：{word}"


def test_report_html_tolerates_legacy_snapshot_without_citations():
    """已发布旧快照无 citations 键 / 无 kind：PDF 模板渲染不崩（回退空 / 原值）。"""
    content = _content_with_citations()
    for s in content["state_summary"]["systems"]:
        s.pop("citations")
    for cat in content["interventions"]["categories"]:
        cat.pop("citations")
    content["citations"] = [
        {k: v for k, v in c.items() if k != "kind"}
        for c in content["citations"]
    ]
    html = templates.build_report_html(content, case_name="旧快照")
    assert "依据：" not in html
    assert "[状态] 状态阈值表（v1，证据等级 demo-a）" in html  # 无 kind：不加类型后缀
