"""G10：报告八章节快照组装与发布门禁（服务层，纯读消费 G1~G9 落库结果）。

组装不重算任何医学结论：State/Risk/干预引擎、LLM、知识检索零调用；
医生结论优先并列（未覆盖条目展示算法结论，来源字段如实标注）。
"""
import contextlib
import json

from app.db.base import SessionLocal
from app.models.analysis_case import AnalysisCase
from app.services import report_service, state_service
from tests.full_analysis_utils import run_full_analysis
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
    """AI-triple-engine 后的全链路 = 一次 full_analysis（旧三步 calculate 已退役）。"""
    return run_full_analysis(client, token, name=name)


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

    # 章节 4：AI 三维解释 + 话术（full_analysis：8 系统 × 3 维 = 24 条）
    ai = content["ai_explanations"]
    assert ai["analyzed"] is True
    assert len(ai["explanations"]) == 24
    assert ai["customer_draft"]

    # 章节 5：风险三类（医生未复核 → 算法侧展示）
    risk = content["risk"]
    assert risk["calculated"] is True
    assert {r["code"] for r in risk["results"]} == {"DLP", "HUA", "GLU"}

    # 章节 6：干预恒定五类；复查建议为规则引擎期产物，AI 路径不产出
    iv = content["interventions"]
    assert {c["category"] for c in iv["categories"]} == {
        "clinical", "lifestyle", "nutrition", "physical_recovery", "precision_antiaging"
    }
    assert iv["review_recommendations"] == []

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
    """仅规则引擎 State（服务层直调，引擎保留）：AI/风险/干预章节显式空态。"""
    _, case_id = _setup_case(client, alice_token, name="仅状态客户")
    _make_calculable(client, alice_token, case_id)
    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        state_service.calculate_case_state(
            db, type("U", (), {"id": case.created_by})(), case
        )
        content = report_service.assemble_sections(db, case)
    assert content["ai_explanations"]["analyzed"] is False
    assert content["ai_explanations"]["explanations"] == []
    assert content["risk"]["calculated"] is False
    assert content["risk"]["results"] == []
    assert content["interventions"]["calculated"] is False
    assert content["interventions"]["categories"] == []
    assert content["citations"] == []


def test_intervention_empty_categories_keep_reason(client, alice_token):
    """空态原因入快照，不编造条目（演示 runner 确定性：仅尿酸超范围）。"""
    case_id = _full_chain(client, alice_token, name="空态干预客户")
    with _case_ctx(case_id) as (db, case):
        content = report_service.assemble_sections(db, case)
    cats = {c["category"]: c for c in content["interventions"]["categories"]}
    assert cats["physical_recovery"]["status"] == "no_recommendation"
    assert cats["physical_recovery"]["empty_reason"] == "no_match"
    assert cats["physical_recovery"]["items"] == []
    # 精准抗衰：无批准白名单不推荐（D07 前置）
    assert cats["precision_antiaging"]["status"] == "no_recommendation"
    assert cats["precision_antiaging"]["empty_reason"] == "whitelist_not_delivered"
    # 尿酸超范围 → 营养类有条目；无等级偏高风险 → 临床类空态附原因
    assert cats["nutrition"]["status"] == "recommended"
    assert cats["nutrition"]["items"]
    assert cats["clinical"]["status"] == "no_recommendation"
    assert cats["clinical"]["empty_reason"] == "no_match"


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
    """新判据两项：指标校验完成 + full_analysis 成功（报告级审核在发布环节）。"""
    case_id = _full_chain(client, alice_token, name="门禁全过客户")
    with _case_ctx(case_id) as (db, case):
        items = report_service.check_gate(db, case)
    assert [i["key"] for i in items] == [
        "indicators_confirmed",
        "full_analysis_succeeded",
    ]
    assert all(i["passed"] for i in items)
    assert all(i["target"] for i in items)


def test_gate_fails_before_ai_analysis(client, alice_token):
    """指标已确认但未做 AI 分析：门禁不通过（旧「AI 解读须处置」项已退役）。"""
    _, case_id = _setup_case(client, alice_token, name="未分析客户")
    _make_calculable(client, alice_token, case_id)
    with _case_ctx(case_id) as (db, case):
        items = {i["key"]: i for i in report_service.check_gate(db, case)}
    assert items["full_analysis_succeeded"]["passed"] is False
    assert items["full_analysis_succeeded"]["target"] == "/ai-analysis"
    assert items["indicators_confirmed"]["passed"] is True


def test_gate_fails_without_confirmed_indicators(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="无指标客户")
    with _case_ctx(case_id) as (db, case):
        items = {i["key"]: i for i in report_service.check_gate(db, case)}
    assert items["indicators_confirmed"]["passed"] is False
    assert items["full_analysis_succeeded"]["passed"] is False
