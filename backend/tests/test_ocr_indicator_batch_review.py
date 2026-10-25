"""P06 指标校验批量确认：仅待校验态、原子校验属主、审计留痕、门禁联动。"""
from tests.conftest import auth_header
from tests.test_customers import _create_customer
from tests.test_ocr_indicator_delete import _audit_meta
from tests.test_ocr_review import _task_detail, _upload


def _setup(client, token) -> int:
    customer = _create_customer(client, token, name="批量确认客户")
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "批量确认案例"},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_batch_review_disposes_pending_rows(client, alice_token):
    """批量确认 = 逐条确认的批量形态：needs_review 清零、留痕人/时间、审计一条。"""
    task_id = _upload(client, alice_token, _setup(client, alice_token))["ocr_task"]["id"]
    detail = _task_detail(client, alice_token, task_id)
    pending_ids = [r["id"] for r in detail["indicators"] if r["needs_review"]]
    assert pending_ids  # Mock 样本 5 条待处置

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": pending_ids},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["reviewed"] == len(pending_ids)
    assert len(body["indicators"]) == len(pending_ids)

    after = _task_detail(client, alice_token, task_id)["indicators"]
    by_id = {r["id"]: r for r in after}
    for rid in pending_ids:
        assert by_id[rid]["needs_review"] is False, rid
        assert by_id[rid]["reviewed_by"] is not None
    # 正常行未被误动（未在提交清单内）
    normal = [r for r in after if r["id"] not in pending_ids]
    assert all(r["reviewed_by"] is None for r in normal)

    meta = _audit_meta("ocr_indicator_batch_reviewed", task_id)
    assert meta and meta["count"] == len(pending_ids)

    # 全部处置后确认门禁通过
    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["task"]["status"] == "calculable"


def test_batch_review_blocked_after_confirm(client, alice_token):
    task_id = _upload(client, alice_token, _setup(client, alice_token))["ocr_task"]["id"]
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": [1]},  # 属主校验在状态门禁之后，先触发 409
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200 or resp.status_code == 404  # id=1 属主未知，先确认门禁路径
    # 直接构造已确认态再试
    detail = _task_detail(client, alice_token, task_id)
    ids = [r["id"] for r in detail["indicators"]]
    client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": ids},
        headers=auth_header(alice_token),
    )
    assert client.post(
        f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token)
    ).status_code == 200
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": ids[:1]},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409
    assert "待校验" in resp.json()["message"]


def test_batch_review_atomic_on_unknown_id(client, alice_token):
    task_id = _upload(client, alice_token, _setup(client, alice_token))["ocr_task"]["id"]
    ids = [r["id"] for r in _task_detail(client, alice_token, task_id)["indicators"]]

    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": [ids[0], 99999999]},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 404
    # 原子性：未确认任何行
    after = _task_detail(client, alice_token, task_id)["indicators"]
    assert all(r["reviewed_by"] is None for r in after)


def test_batch_review_empty_or_duplicated_ids_422(client, alice_token):
    task_id = _upload(client, alice_token, _setup(client, alice_token))["ocr_task"]["id"]
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": []},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    ids = [r["id"] for r in _task_detail(client, alice_token, task_id)["indicators"]]
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": [ids[0], ids[0]]},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422


def test_cross_user_batch_review_404(client, alice_token, bob_token):
    task_id = _upload(client, alice_token, _setup(client, alice_token))["ocr_task"]["id"]
    ids = [r["id"] for r in _task_detail(client, alice_token, task_id)["indicators"]]
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/indicators/batch-review",
        json={"row_ids": ids[:1]},
        headers=auth_header(bob_token),
    )
    assert resp.status_code == 404
