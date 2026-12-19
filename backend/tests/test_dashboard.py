"""工作台统计：只返回当前用户真实计数，禁止示例数字。"""
from datetime import datetime, timezone

from app.core.security import hash_password
from app.db.base import SessionLocal
from app.models.ai_analysis_task import (
    ANALYSIS_FULL,
    AiAnalysisTask,
    STATUS_FAILED as AI_FAILED,
    STATUS_SUCCEEDED as AI_SUCCEEDED,
)
from app.models.ocr_indicator import FLAG_LOW_CONFIDENCE, OcrIndicator
from app.models.report_version import STATUS_DRAFT, STATUS_PUBLISHED, ReportVersion
from app.models.user import User
from tests.conftest import auth_header, login_token
from tests.test_ocr_review import _setup_case, _task_detail, _upload


def _create_doctor(username: str, display_name: str) -> None:
    with SessionLocal() as db:
        db.add(
            User(
                username=username,
                display_name=display_name,
                password_hash=hash_password(f"{username}-Passw0rd"),
                role="doctor",
            )
        )
        db.commit()


def _dashboard(client, token) -> dict:
    resp = client.get("/api/v1/dashboard", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _confirm_all_rows(client, token, task_id: int) -> None:
    detail = _task_detail(client, token, task_id)
    for row in detail["indicators"]:
        if row["needs_review"]:
            resp = client.put(
                f"/api/v1/ocr/tasks/{task_id}/indicators/{row['id']}",
                json={"reviewed": True},
                headers=auth_header(token),
            )
            assert resp.status_code == 200, resp.text
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text


def test_dashboard_requires_login(client):
    resp = client.get("/api/v1/dashboard")
    assert resp.status_code == 401


def test_dashboard_empty_user_returns_zeros(client):
    _create_doctor("dash_empty", "空工作台医生")
    token = login_token(client, "dash_empty")
    body = _dashboard(client, token)

    assert body["customer_total"] == 0
    assert body["weekly_new"] == 0
    assert body["pending_reports"] == 0
    assert body["uploaded_today"] == 0
    assert body["ocr_waiting_review"] == 0
    assert body["ocr_low_confidence_rows"] == 0
    assert body["pending_report_review"] == 0
    assert body["published_reports"] == 0
    assert body["ocr_total"] == 0
    assert body["ocr_status_counts"]["waiting_review"] == 0
    assert len(body["ocr_daily"]) == 14
    assert all(item["count"] == 0 for item in body["ocr_daily"])
    assert body["ai_status_counts"]["succeeded"] == 0
    assert body["pending_tasks"] == []
    assert body["recent_customers"] == []


def test_dashboard_counts_follow_real_ocr_and_reports(client):
    _create_doctor("dash_owner", "看板医生")
    token = login_token(client, "dash_owner")
    customer_id, case_id = _setup_case(client, token, name="看板客户")
    uploaded = _upload(client, token, case_id, filename="看板血脂.pdf")
    task_id = uploaded["ocr_task"]["id"]

    with SessionLocal() as db:
        low_confidence = (
            db.query(OcrIndicator)
            .filter(
                OcrIndicator.ocr_task_id == task_id,
                OcrIndicator.flag == FLAG_LOW_CONFIDENCE,
            )
            .count()
        )
        owner_id = db.query(User).filter(User.username == "dash_owner").one().id

    body = _dashboard(client, token)
    assert body["customer_total"] == 1
    assert body["weekly_new"] == 1
    assert body["pending_reports"] == 1
    assert body["uploaded_today"] == 1
    assert body["ocr_waiting_review"] == 1
    assert body["ocr_low_confidence_rows"] == low_confidence
    assert low_confidence >= 1
    assert body["ocr_total"] == 1
    assert body["ocr_status_counts"]["waiting_review"] == 1
    assert body["ocr_daily"][-1]["count"] == 1
    assert body["recent_customers"][0]["id"] == customer_id
    assert body["recent_customers"][0]["latest_case"]["id"] == case_id
    assert any(
        item["kind"] == "ocr_review" and item["task_id"] == task_id
        for item in body["pending_tasks"]
    )

    _confirm_all_rows(client, token, task_id)
    after_confirm = _dashboard(client, token)
    assert after_confirm["ocr_waiting_review"] == 0
    assert after_confirm["pending_reports"] == 0
    assert after_confirm["ocr_status_counts"]["calculable"] == 1
    assert after_confirm["ocr_low_confidence_rows"] == 0

    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.add(
            ReportVersion(
                case_id=case_id,
                version_no=1,
                status=STATUS_DRAFT,
                content={"title": "看板草稿"},
                generated_by=owner_id,
                generated_at=now,
                is_demo=True,
            )
        )
        db.add(
            ReportVersion(
                case_id=case_id,
                version_no=2,
                status=STATUS_PUBLISHED,
                content={"title": "看板已发布"},
                generated_by=owner_id,
                generated_at=now,
                published_by=owner_id,
                published_at=now,
                is_demo=True,
            )
        )
        db.add(
            AiAnalysisTask(
                case_id=case_id,
                status=AI_SUCCEEDED,
                model_version="test",
                triggered_by=owner_id,
                analysis_type=ANALYSIS_FULL,
            )
        )
        db.add(
            AiAnalysisTask(
                case_id=case_id,
                status=AI_FAILED,
                model_version="test",
                triggered_by=owner_id,
                analysis_type=ANALYSIS_FULL,
            )
        )
        db.commit()

    after_reports = _dashboard(client, token)
    assert after_reports["pending_report_review"] == 1
    assert after_reports["published_reports"] == 1
    assert after_reports["ai_status_counts"]["succeeded"] == 1
    assert after_reports["ai_status_counts"]["failed"] == 1
    kinds = {item["kind"] for item in after_reports["pending_tasks"]}
    assert "report_review" in kinds
    assert "ai_failed" in kinds


def test_dashboard_scoped_to_owner(client, bob_token):
    _create_doctor("dash_isolated", "隔离看板医生")
    token = login_token(client, "dash_isolated")
    _, case_id = _setup_case(client, token, name="隔离看板客户")
    _upload(client, token, case_id)

    owner = _dashboard(client, token)
    other = _dashboard(client, bob_token)
    assert owner["ocr_waiting_review"] >= 1
    assert other["customer_total"] == 0
    assert other["ocr_waiting_review"] == 0
    assert other["pending_reports"] == 0
    assert other["pending_tasks"] == []
