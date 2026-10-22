"""G10：报告八章节快照组装与发布门禁（服务层，纯读消费 G1~G9 落库结果）。

组装不重算任何医学结论：State/Risk/干预引擎、LLM、知识检索零调用；
医生结论优先并列（未覆盖条目展示算法结论，来源字段如实标注）。
"""
import contextlib
import json

from app.db.base import SessionLocal
from app.models.analysis_case import AnalysisCase
from app.services import report_service
from tests.test_ai_analysis_api import _start
from tests.test_intervention_api import _calc as _calc_iv
from tests.test_risk_api import _calc_risk, _calc_state
from tests.test_state_api import _make_calculable, _setup_case

FORBIDDEN_WORDS = ["概率", "确诊", "治愈", "疗效保证", "一定", "必然"]

SECTION_KEYS = [
    "customer",
    "state_summary",
    "indicators",
    "ai_explanations",
    "risk",
    "interventions",
    "citations",
    "review",
]



@contextlib.contextmanager
def _case_ctx(case_id: int):
    """打开会话并加载案例（组装为纯读，用后关闭）。"""
    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        assert case is not None
        yield db, case


def _full_chain(client, token, name="报告章节客户") -> int:
    _, case_id = _setup_case(client, token, name=name)
    _make_calculable(client, token, case_id)
    _calc_state(client, token, case_id)
    _start(client, token, case_id)
    _calc_risk(client, token, case_id)
    _calc_iv(client, token, case_id)
    return case_id


# ---------------------------------------------------------------- 章节结构


def test_assemble_sections_structure(client, alice_token):
    case_id = _full_chain(client, alice_token)
    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    assert list(content.keys()) == SECTION_KEYS

    # 章节 1：客户信息 + 数据来源
    cust = content["customer"]
    assert cust["name"]
    assert cust["case_date"]
    assert any("体检报告" in s["file_name"] for s in cust["data_sources"])

    # 章节 2：八系统恒定（含未评估），算法/医生分存 + display 派生
    systems = {row["system"]: row for row in content["state_summary"]["systems"]}
    assert len(systems) == 8
    vascular = systems["vascular"]
    assert vascular["algorithm_state"] in ("stable", "subhealth", "risk", "imbalance")
    assert vascular["display_state"] == vascular["algorithm_state"]
    assert vascular["display_source"] == "algorithm"

    # 章节 3：指标行（mock 7 行）与三态汇总
    assert content["indicators"]["summary"]["total"] == 7
    names = [r["name"] for r in content["indicators"]["rows"]]
    assert "总胆固醇" in names

    # 章节 4：AI 三维解释 + 话术
    ai = content["ai_explanations"]
    assert ai["analyzed"] is True
    assert len(ai["explanations"]) == 9  # 3 系统 × 3 维
    assert ai["customer_draft"]

    # 章节 5：风险三类（医生未复核 → 算法侧展示）
    risk = content["risk"]
    assert risk["calculated"] is True
    assert {r["code"] for r in risk["results"]} == {"DLP", "HUA", "GLU"}

    # 章节 6：干预恒定五类 + 复查
    iv = content["interventions"]
    assert {c["category"] for c in iv["categories"]} == {
        "clinical", "lifestyle", "nutrition", "physical_recovery", "precision_antiaging"
    }
    assert len(iv["review_recommendations"]) == 2

    # 章节 7：引用（AI + 风险来源）
    assert content["citations"], "引用章节不应为空"
    for cite in content["citations"]:
        assert cite["title"]
        assert cite["quote"]
        assert "from" in cite

    # 章节 8：审核与版本信息（组装时未定版：version_no/日期由生成与发布回填）
    review = content["review"]
    assert review["version_no"] is None
    assert review["generated_at"] is None
    assert review["published_at"] is None
    assert review["is_demo"] is True
    assert review["disclaimer"]
    assert review["doctor_review_note"] is None


def test_state_section_doctor_priority(client, alice_token):
    case_id = _full_chain(client, alice_token, name="医生结论优先客户")
    with _case_ctx(case_id) as (db, case):
        before = report_service.assemble_sections(db, case)
    algo = next(
        r
        for r in before["state_summary"]["systems"]
        if r["system"] == "vascular"
    )["algorithm_state"]

    resp = client.put(
        f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"state": "subhealth", "reason": "结合临床复核，调整为亚健康"},
    )
    assert resp.status_code == 200, resp.text

    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    row = next(
        r for r in content["state_summary"]["systems"] if r["system"] == "vascular"
    )
    assert row["doctor_final_state"] == "subhealth"
    assert row["display_state"] == "subhealth"
    assert row["display_source"] == "doctor"
    assert row["algorithm_state"] == algo  # 算法侧并列保留（不因医生覆盖变化）


def test_indicator_section_doctor_mark_priority(client, alice_token):
    case_id = _full_chain(client, alice_token, name="指标标注优先客户")
    body = client.get(
        f"/api/v1/cases/{case_id}/indicators",
        headers={"Authorization": f"Bearer {alice_token}"},
    ).json()
    row = next(r for r in body["rows"] if r["raw_name"] == "尿酸")
    resp = client.put(
        f"/api/v1/cases/{case_id}/indicators/{row['id']}/doctor-mark",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"mark": "borderline", "note": "贴近上限，结合临床判定临界"},
    )
    assert resp.status_code == 200, resp.text

    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    target = next(
        r for r in content["indicators"]["rows"] if r["name"] == "尿酸"
    )
    assert target["derived_mark"] == "abnormal"  # 算法派生并列保留
    assert target["doctor_mark"] == "borderline"
    assert target["display_mark"] == "borderline"  # 医生优先
    assert target["doctor_note"] == "贴近上限，结合临床判定临界"


def test_sections_empty_when_only_state(client, alice_token):
    """仅计算 State：AI/风险/干预章节显式空态，不编造。"""
    _, case_id = _setup_case(client, alice_token, name="仅状态客户")
    _make_calculable(client, alice_token, case_id)
    _calc_state(client, alice_token, case_id)

    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    assert content["ai_explanations"]["analyzed"] is False
    assert content["ai_explanations"]["explanations"] == []
    assert content["risk"]["calculated"] is False
    assert content["risk"]["results"] == []
    assert content["interventions"]["calculated"] is False
    assert content["interventions"]["categories"] == []
    assert content["citations"] == []


def test_intervention_empty_categories_keep_reason(client, alice_token):
    """物理修复/精准抗衰恒空态：空态原因入快照，不编造条目。"""
    case_id = _full_chain(client, alice_token, name="空态干预客户")
    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    cats = {c["category"]: c for c in content["interventions"]["categories"]}
    assert cats["physical_recovery"]["status"] == "no_recommendation"
    assert cats["physical_recovery"]["empty_reason"] == "whitelist_not_delivered"
    assert cats["physical_recovery"]["items"] == []
    assert cats["clinical"]["status"] == "recommended"
    assert cats["clinical"]["items"]


def test_forbidden_words_not_in_template_text(client, alice_token):
    """模板文案禁词锁定（解释/理由文案由 G6~G8 各自测试锁定，这里全量兜底）。"""
    case_id = _full_chain(client, alice_token, name="禁词客户")
    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    blob = json.dumps(content, ensure_ascii=False)
    for word in FORBIDDEN_WORDS:
        assert word not in blob, f"报告文案出现禁词：{word}"


# ---------------------------------------------------------------- 发布门禁


def test_gate_all_passed_on_full_chain(client, alice_token):
    case_id = _full_chain(client, alice_token, name="门禁全过客户")
    # AI 未审核 → 先补审核
    task_id = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis",
        headers={"Authorization": f"Bearer {alice_token}"},
    ).json()["latest_task"]["id"]
    client.post(
        f"/api/v1/ai-analysis/tasks/{task_id}/doctor-review",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"action": "adopt", "reason": "逐条核对通过"},
    )
    with _case_ctx(case_id) as (db, case):
        items = report_service.check_gate(db, case)
    assert [i["key"] for i in items] == [
        "state_calculated",
        "ai_reviewed",
        "risk_calculated",
        "interventions_calculated",
    ]
    assert all(i["passed"] for i in items)
    assert all(i["target"] for i in items)


def test_gate_fails_before_ai_review(client, alice_token):
    """AI 已分析但未医生审核：对外 AI 内容必须医生审核（PRD 13.3）。"""
    case_id = _full_chain(client, alice_token, name="AI未审核客户")
    with _case_ctx(case_id) as (db, case):
        items = {i["key"]: i for i in report_service.check_gate(db, case)}
    assert items["ai_reviewed"]["passed"] is False
    assert items["ai_reviewed"]["target"] == "/ai-analysis"
    assert items["state_calculated"]["passed"] is True


def test_gate_fails_without_risk_and_interventions(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="缺风险干预客户")
    _make_calculable(client, alice_token, case_id)
    _calc_state(client, alice_token, case_id)
    _start(client, alice_token, case_id)
    task_id = client.get(
        f"/api/v1/cases/{case_id}/ai-analysis",
        headers={"Authorization": f"Bearer {alice_token}"},
    ).json()["latest_task"]["id"]
    client.post(
        f"/api/v1/ai-analysis/tasks/{task_id}/doctor-review",
        headers={"Authorization": f"Bearer {alice_token}"},
        json={"action": "adopt", "reason": "核对通过"},
    )
    with _case_ctx(case_id) as (db, case):
        items = {i["key"]: i for i in report_service.check_gate(db, case)}
    assert items["risk_calculated"]["passed"] is False
    assert items["interventions_calculated"]["passed"] is False
