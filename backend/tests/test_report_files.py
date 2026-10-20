"""报告上传与 OCR 任务测试（inline 模式，不依赖 Redis/worker 进程）。"""
import hashlib
import sqlalchemy as sa

from app.core.config import get_settings
from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.storage import get_storage
from tests.conftest import auth_header
from tests.test_customers import _create_customer

_PDF_HEAD = b"%PDF-1.4 demo content for hssm g2 upload test"


def _make_customer_with_case(client, token) -> tuple[int, int]:
    """返回 (customer_id, case_id)。"""
    customer = _create_customer(client, token, name="上传测试客户")
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "上传测试案例"},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return customer["id"], resp.json()["id"]


def _upload(client, token, case_id, filename="demo_report.pdf", content=None, mime="application/pdf"):
    return client.post(
        "/api/v1/reports/upload",
        data={"case_id": str(case_id), "notes": None},
        files={"file": (filename, content or _PDF_HEAD, mime)},
        headers=auth_header(token),
    )


def test_upload_full_chain_persists_and_parses(client, alice_token):
    _, case_id = _make_customer_with_case(client, alice_token)
    resp = _upload(client, alice_token, case_id, filename="2026 体检报告.pdf")
    assert resp.status_code == 201, resp.text
    body = resp.json()

    # 元数据与校验和落库
    assert body["original_filename"] == "2026 体检报告.pdf"
    assert body["size"] == len(_PDF_HEAD)
    assert body["checksum"] == hashlib.sha256(_PDF_HEAD).hexdigest()
    # inline 模式下任务同步完成：waiting_review（G3 起解析完成即待校验）+ 演示标记
    task = body["ocr_task"]
    assert task["status"] == "waiting_review"
    assert task["is_demo"] is True
    assert task["engine"] == "mock"

    # 文件真实落盘（本地存储实现）
    with SessionLocal() as db:
        from app.models.report_file import ReportFile

        record = db.get(ReportFile, body["id"])
        storage = get_storage()
        assert storage.size(record.storage_key) == len(_PDF_HEAD)

    # 任务详情端点（含结果与时间戳）
    resp = client.get(f"/api/v1/ocr/tasks/{task['id']}", headers=auth_header(alice_token))
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["status"] == "waiting_review"
    assert detail["started_at"] and detail["finished_at"]
    assert detail["result"]["is_demo"] is True
    assert len(detail["result"]["items"]) == 7  # G3：Mock 固定 7 行样本

    # 刷新后重读（持久化 + 文件列表）
    resp = client.get(f"/api/v1/cases/{case_id}/files", headers=auth_header(alice_token))
    assert resp.json()["total"] == 1
    assert resp.json()["items"][0]["id"] == body["id"]

    # 审计：上传事件
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog).where(
                AuditLog.event_type == "file_uploaded", AuditLog.entity_id == str(body["id"])
            )
        ).scalar_one_or_none()
    assert row is not None


def test_upload_unauthenticated_401(client):
    resp = client.post(
        "/api/v1/reports/upload",
        data={"case_id": "1"},
        files={"file": ("a.pdf", _PDF_HEAD, "application/pdf")},
    )
    assert resp.status_code == 401


def test_upload_to_foreign_case_404(client, alice_token, bob_token):
    _, alice_case = _make_customer_with_case(client, alice_token)
    resp = _upload(client, bob_token, alice_case)
    assert resp.status_code == 404


def test_upload_rejects_bad_type(client, alice_token):
    _, case_id = _make_customer_with_case(client, alice_token)
    resp = _upload(
        client, alice_token, case_id,
        filename="malware.exe", content=b"MZ...", mime="application/x-msdownload",
    )
    assert resp.status_code == 422

    resp = _upload(
        client, alice_token, case_id,
        filename="photo.gif", content=b"GIF89a", mime="image/gif",
    )
    assert resp.status_code == 422


def test_upload_rejects_oversize(client, alice_token):
    _, case_id = _make_customer_with_case(client, alice_token)
    limit = get_settings().max_upload_mb
    big = b"x" * (limit * 1024 * 1024 + 1)
    resp = _upload(client, alice_token, case_id, filename="big.pdf", content=big)
    assert resp.status_code == 422


def test_upload_failure_path_marks_task_failed(client, alice_token):
    _, case_id = _make_customer_with_case(client, alice_token)
    resp = _upload(client, alice_token, case_id, filename="corrupt_fail.pdf")
    assert resp.status_code == 201
    task = resp.json()["ocr_task"]
    assert task["status"] == "failed"
    assert "格式待确认" in (task["error"] or "")

    detail = client.get(
        f"/api/v1/ocr/tasks/{task['id']}", headers=auth_header(alice_token)
    ).json()
    assert detail["status"] == "failed"
    assert detail["finished_at"] is not None


def test_cross_user_file_access_denied(client, alice_token, bob_token):
    _, case_id = _make_customer_with_case(client, alice_token)
    resp = _upload(client, alice_token, case_id)
    file_id = resp.json()["id"]
    assert client.get(f"/api/v1/files/{file_id}", headers=auth_header(bob_token)).status_code == 404

    task_id = resp.json()["ocr_task"]["id"]
    assert (
        client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(bob_token)).status_code
        == 404
    )
