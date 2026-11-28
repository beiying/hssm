"""OCR 任务取消：pending（含僵尸遗留）→ cancelled，其余状态 409，越权 404。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.ocr_task import OcrTask
from tests.conftest import auth_header
from tests.test_customers import _create_customer


def _upload(client, token, filename="取消用报告.pdf") -> int:
    """上传并返回 task_id（测试管线内联解析，正常落 waiting_review）。"""
    customer = _create_customer(client, token, name="任务取消客户")
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "任务取消案例"},
        headers=auth_header(token),
    )
    case_id = resp.json()["id"]
    resp = client.post(
        "/api/v1/reports/upload",
        data={"case_id": str(case_id)},
        files={"file": (filename, b"%PDF-1.4 cancel demo", "application/pdf")},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["ocr_task"]["id"]


def _force_status(task_id: int, status: str) -> None:
    """直接改库模拟僵尸 pending（redis 队列消息丢失的遗留形态）。"""
    with SessionLocal() as db:
        db.get(OcrTask, task_id).status = status
        db.commit()


def _audit_exists(event_type: str, entity_id) -> bool:
    from app.models.audit_log import AuditLog

    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(AuditLog.event_type == event_type, AuditLog.entity_id == str(entity_id))
            .limit(1)
        ).scalar()
    return row is not None


def test_cancel_pending_task(client, alice_token):
    """僵尸 pending（队列消息丢失遗留）可取消：状态 cancelled + finished_at + 审计。"""
    task_id = _upload(client, alice_token)
    _force_status(task_id, "pending")

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/cancel", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "cancelled"
    with SessionLocal() as db:
        row = db.get(OcrTask, task_id)
        assert row.status == "cancelled"
        assert row.finished_at is not None
    assert _audit_exists("ocr_task_cancelled", task_id)


def test_cancel_non_pending_409(client, alice_token):
    """仅 pending 可取消：waiting_review（正常态）/ failed → 409。"""
    task_id = _upload(client, alice_token)
    detail = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).json()
    assert detail["status"] == "waiting_review"

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/cancel", headers=auth_header(alice_token))
    assert resp.status_code == 409, resp.text
    with SessionLocal() as db:
        assert db.get(OcrTask, task_id).status == "waiting_review"


def test_cancel_then_delete_allowed(client, alice_token):
    """cancelled 任务可删（仅 calculable 禁删）：取消后仍可清理全链。"""
    task_id = _upload(client, alice_token, filename="取消后删除_fail.pdf")
    detail = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).json()
    if detail["status"] != "pending":
        _force_status(task_id, "pending")
    assert (
        client.post(f"/api/v1/ocr/tasks/{task_id}/cancel", headers=auth_header(alice_token)).status_code
        == 200
    )
    resp = client.delete(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    with SessionLocal() as db:
        assert db.get(OcrTask, task_id) is None


def test_cancel_retry_blocked(client, alice_token):
    """cancelled 不可重试（重试仅 failed/历史空 waiting_review）。"""
    task_id = _upload(client, alice_token)
    _force_status(task_id, "pending")
    assert (
        client.post(f"/api/v1/ocr/tasks/{task_id}/cancel", headers=auth_header(alice_token)).status_code
        == 200
    )
    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/retry", headers=auth_header(alice_token))
    assert resp.status_code == 409, resp.text


def test_cross_user_cancel_404(client, alice_token, bob_token):
    task_id = _upload(client, alice_token)
    _force_status(task_id, "pending")
    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/cancel", headers=auth_header(bob_token))
    assert resp.status_code == 404
