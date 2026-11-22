"""报告门禁新判据（AI-triple-engine）：指标校验完成 + full_analysis 成功。

原四项（分步计算 + AI 解读已处置）退役；报告级审核发布流程（审核意见
必填、发布人留痕）原样保留——「报告发布必经医生审核」硬红线不动。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.analysis_case import AnalysisCase
from app.models.state_rule_execution import StateRuleExecution
from app.services import state_service
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case


def _report(client, token, case_id) -> dict:
    resp = client.get(
        f"/api/v1/cases/{case_id}/report", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _full_analysis(client, token, case_id) -> None:
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text


def test_gate_two_items_new_criteria(client, alice_token):
    """门禁两项：indicators_confirmed + full_analysis_succeeded。"""
    _, case_id = _setup_case(client, alice_token, name="门禁客户")
    body = _report(client, alice_token, case_id)
    keys = {g["key"] for g in body["gate"]}
    assert keys == {"indicators_confirmed", "full_analysis_succeeded"}
    assert body["publishable"] is False

    _make_calculable(client, alice_token, case_id)
    body = _report(client, alice_token, case_id)
    flags = {g["key"]: g["passed"] for g in body["gate"]}
    assert flags == {"indicators_confirmed": True,
                     "full_analysis_succeeded": False}

    _full_analysis(client, alice_token, case_id)
    body = _report(client, alice_token, case_id)
    assert body["publishable"] is True


def test_old_rule_path_no_longer_passes_gate(client, alice_token):
    """旧判据路径不再放行：仅有规则计算结果（无 full_analysis）门禁不通过。"""
    _, case_id = _setup_case(client, alice_token, name="旧路径客户")
    _make_calculable(client, alice_token, case_id)
    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        state_service.calculate_case_state(
            db, type("U", (), {"id": case.created_by})(), case
        )
        assert (
            db.scalar(
                sa.select(StateRuleExecution.id)
                .where(StateRuleExecution.case_id == case_id)
                .limit(1)
            )
            is not None
        )
    body = _report(client, alice_token, case_id)
    flags = {g["key"]: g["passed"] for g in body["gate"]}
    assert flags["full_analysis_succeeded"] is False
    assert body["publishable"] is False


def test_report_generates_and_publishes_after_full_analysis(
    client, alice_token
):
    """full_analysis 后：草稿生成成功、章节取自 AI 行；发布审核红线原样。"""
    _, case_id = _setup_case(client, alice_token, name="报告客户")
    _make_calculable(client, alice_token, case_id)
    _full_analysis(client, alice_token, case_id)

    resp = client.post(
        f"/api/v1/cases/{case_id}/report/generate",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    content = resp.json()["latest"]["content"]
    assert content["state_summary"]["calculated"] is True
    assert content["risk"]["calculated"] is True
    assert content["interventions"]["calculated"] is True
    assert len(content["ai_explanations"]["explanations"]) == 24

    # 审核意见必填红线原样（空意见 422）
    resp_pub = client.post(
        f"/api/v1/cases/{case_id}/report/publish",
        json={"doctor_review_note": ""},
        headers=auth_header(alice_token),
    )
    assert resp_pub.status_code == 422, resp_pub.text

    resp_pub2 = client.post(
        f"/api/v1/cases/{case_id}/report/publish",
        json={"doctor_review_note": "经医生审核，同意发布"},
        headers=auth_header(alice_token),
    )
    assert resp_pub2.status_code == 200, resp_pub2.text
