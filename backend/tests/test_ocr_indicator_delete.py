"""P06 指标校验列表删除（单行 + 批量）：仅待校验态可删、审计留痕、门禁联动。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from tests.conftest import auth_header
from tests.test_customers import _create_customer
from tests.test_ocr_review import _setup_case, _task_detail, _upload

_MOCK_ROWS = 7


def _row_ids(client, token, task_id) -> list[int]:
    return [r["id"] for r in _task_detail(client, token, task_id)["indicators"]]


def _audit_meta(event_type: str, entity_id) -> dict | None:
    # ORM 属性为 meta（DB 列名 metadata，与 SQLAlchemy 保留属性同名故改属性名）
    with SessionLocal() as db:
        meta = db.execute(
            sa.select(AuditLog.meta)
            .where(
                AuditLog.event_type == event_type, AuditLog.entity_id == str(entity_id)
            )
            .limit(1)
        ).scalar()
    return meta


def test_delete_single_row_in_waiting_review(client, alice_token):
    task_id = _upload(client, alice_token, _setup_case(client, alice_token)[1])["ocr_task"]["id"]
    detail = _task_detail(client, alice_token, task_id)
    ua = next(r for r in detail["indicators"] if r["raw_name"] == "尿酸")
    before = len(detail["indicators"])

    resp = client.delete(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{ua['id']}", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted"] == 1

    after = _task_detail(client, alice_token, task_id)["indicators"]
    assert len(after) == before - 1
    assert all(r["raw_name"] != "尿酸" for r in after)
    # 审计留痕：行内容摘要入 meta
    meta = _audit_meta("ocr_indicator_deleted", ua["id"])
    assert meta and meta["raw_name"] == "尿酸" and meta["task_id"] == task_id


def test_delete_disposes_needs_review_and_gate_passes(client, alice_token):
    """删除是合法处置：删掉全部待校验行后确认门禁通过（无需逐条确认）。"""
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]
    detail = _task_detail(client, alice_token, task_id)
    pending_ids = [r["id"] for r in detail["indicators"] if r["needs_review"]]
    assert pending_ids  # Mock 样本含 5 条待处置行

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-delete",
        json={"row_ids": pending_ids},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted"] == len(pending_ids)
    assert _audit_meta("ocr_indicator_deleted", task_id) is not None  # 批量事件挂任务

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["task"]["status"] == "calculable"


def test_delete_blocked_after_confirm(client, alice_token):
    """已确认/可计算任务锁定指标行：删除 409（变更走重新解析）。"""
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]
    detail = _task_detail(client, alice_token, task_id)
    for row in detail["indicators"]:
        if row["needs_review"]:
            client.put(
                f"/api/v1/ocr/tasks/{task_id}/indicators/{row['id']}",
                json={"reviewed": True},
                headers=auth_header(alice_token),
            )
    assert client.post(
        f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token)
    ).status_code == 200

    resp = client.delete(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{detail['indicators'][0]['id']}",
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409
    assert "待校验" in resp.json()["message"]


def test_delete_row_of_other_task_404(client, alice_token):
    _, case1 = _setup_case(client, alice_token, name="删除客户甲")
    _, case2 = _setup_case(client, alice_token, name="删除客户乙")
    t1 = _upload(client, alice_token, case1, filename="甲.pdf")["ocr_task"]["id"]
    t2 = _upload(client, alice_token, case2, filename="乙.pdf")["ocr_task"]["id"]
    other_row = _task_detail(client, alice_token, t2)["indicators"][0]["id"]

    resp = client.delete(
        f"/api/v1/ocr/tasks/{t1}/indicators/{other_row}", headers=auth_header(alice_token)
    )
    assert resp.status_code == 404


def test_cross_user_delete_404(client, alice_token, bob_token):
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]
    row_id = _task_detail(client, alice_token, task_id)["indicators"][0]["id"]

    assert (
        client.delete(
            f"/api/v1/ocr/tasks/{task_id}/indicators/{row_id}",
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )


def test_batch_delete_atomic_on_unknown_id(client, alice_token):
    """批量含未知行 id → 整体 404 不删任何行（原子）。"""
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]
    ids = _row_ids(client, alice_token, task_id)
    before = len(_task_detail(client, alice_token, task_id)["indicators"])

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-delete",
        json={"row_ids": [ids[0], 99999999]},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 404
    assert len(_task_detail(client, alice_token, task_id)["indicators"]) == before


def test_batch_delete_empty_ids_422(client, alice_token):
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-delete",
        json={"row_ids": []},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422


def test_delete_all_rows_then_confirm_blocked_retry_rebuilds(client, alice_token):
    """删光全部行 → 确认 409 引导重新解析；retry 重建全部行。"""
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]
    ids = _row_ids(client, alice_token, task_id)

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-delete",
        json={"row_ids": ids},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200
    assert _task_detail(client, alice_token, task_id)["indicators"] == []

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409
    assert "重新解析" in resp.json()["message"]

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/retry", headers=auth_header(alice_token))
    assert resp.status_code == 200
    assert len(resp.json()["indicators"]) == _MOCK_ROWS
