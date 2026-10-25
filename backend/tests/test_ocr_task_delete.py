"""OCR 校验列表任务级删除：级联文件与指标行，calculable 禁删（医学溯源红线）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.ocr_task import OcrTask
from app.models.report_file import ReportFile
from tests.conftest import auth_header
from tests.test_customers import _create_customer


def _setup_and_upload(client, token, filename="删除任务报告.pdf") -> tuple[int, int]:
    """建客户/案例并上传，返回 (task_id, file_id)。"""
    customer = _create_customer(client, token, name="任务删除客户")
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "任务删除案例"},
        headers=auth_header(token),
    )
    case_id = resp.json()["id"]
    resp = client.post(
        "/api/v1/reports/upload",
        data={"case_id": str(case_id)},
        files={"file": (filename, b"%PDF-1.4 task delete demo", "application/pdf")},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["ocr_task"]["id"], body["id"]


def _db_has(model, row_id: int) -> bool:
    with SessionLocal() as db:
        return db.get(model, row_id) is not None


def _audit_exists(event_type: str, entity_id) -> bool:
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(AuditLog.event_type == event_type, AuditLog.entity_id == str(entity_id))
            .limit(1)
        ).scalar()
    return row is not None


def test_delete_waiting_review_task_cascades(client, alice_token):
    """待校验任务删除：任务+文件+指标行元数据级联、存储字节清理、审计留痕。"""
    from app.storage import get_storage

    task_id, file_id = _setup_and_upload(client, alice_token)
    detail = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).json()
    assert detail["indicators"]  # mock 7 行
    with SessionLocal() as db:
        storage_key = db.get(ReportFile, file_id).storage_key
    assert get_storage().size(storage_key) > 0  # 字节在

    resp = client.delete(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted"] == "task_with_file"

    assert not _db_has(OcrTask, task_id)
    assert not _db_has(ReportFile, file_id)
    with SessionLocal() as db:
        rows = db.execute(
            sa.text("SELECT count(*) FROM hssm_test.ocr_indicators WHERE ocr_task_id = :tid"),
            {"tid": task_id},
        ).scalar()
    assert rows == 0
    # 存储字节已清理（size 不存在 → StorageError）
    from app.storage.base import StorageError

    try:
        get_storage().size(storage_key)
        raised = False
    except StorageError:
        raised = True
    assert raised
    assert _audit_exists("ocr_task_deleted", task_id)
    # 任务/文件端点 404
    assert client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).status_code == 404
    assert client.get(f"/api/v1/files/{file_id}", headers=auth_header(alice_token)).status_code == 404


def test_delete_failed_task_allowed(client, alice_token):
    """失败任务可删（清理无效上传）。"""
    task_id, _ = _setup_and_upload(client, alice_token, filename="失败件_fail.pdf")
    detail = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).json()
    assert detail["status"] == "failed"

    resp = client.delete(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    assert not _db_has(OcrTask, task_id)


def test_delete_calculable_task_blocked(client, alice_token):
    """calculable 任务已进入计算链路：删除破坏既有医学结论溯源 → 409。"""
    task_id, _ = _setup_and_upload(client, alice_token)
    detail = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)).json()
    for row in detail["indicators"]:
        client.put(
            f"/api/v1/ocr/tasks/{task_id}/indicators/{row['id']}",
            json={"reviewed": True},
            headers=auth_header(alice_token),
        )
    assert (
        client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token)).status_code
        == 200
    )

    resp = client.delete(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token))
    assert resp.status_code == 409, resp.text
    assert "计算" in resp.json()["message"]
    assert _db_has(OcrTask, task_id)  # 未删除


def test_cross_user_delete_task_404(client, alice_token, bob_token):
    task_id, _ = _setup_and_upload(client, alice_token)
    resp = client.delete(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(bob_token))
    assert resp.status_code == 404
    assert _db_has(OcrTask, task_id)
