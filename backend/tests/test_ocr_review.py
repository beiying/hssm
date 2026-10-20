"""G3：OCR 人工校验 + 指标标准化（inline 模式，不依赖 Redis/worker 进程）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.ocr_task import OcrTask
from tests.conftest import auth_header
from tests.test_customers import _create_customer

_PDF = b"%PDF-1.4 g3 demo report"

# Mock 引擎固定 7 行样本：3 低置信 + 1 正常高置信 + 1 异常 + 1 别名换算 + 1 无法映射
_MOCK_ROWS = 7


def _setup_case(client, token, name="校验测试客户") -> tuple[int, int]:
    customer = _create_customer(client, token, name=name)
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "校验案例"},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return customer["id"], resp.json()["id"]


def _upload(client, token, case_id, filename="2026 体检报告.pdf", content=None) -> dict:
    resp = client.post(
        "/api/v1/reports/upload",
        data={"case_id": str(case_id)},
        files={"file": (filename, content or _PDF, "application/pdf")},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _task_detail(client, token, task_id) -> dict:
    resp = client.get(f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row_by_name(client, token, task_id, raw_name) -> dict:
    detail = _task_detail(client, token, task_id)
    return next(r for r in detail["indicators"] if r["raw_name"] == raw_name)


def _audit_exists(event_type: str, entity_id) -> bool:
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(
                AuditLog.event_type == event_type, AuditLog.entity_id == str(entity_id)
            )
            .limit(1)
        ).scalar()
    return row is not None


def test_parse_creates_waiting_review_with_indicator_rows(client, alice_token):
    _, case_id = _setup_case(client, alice_token)
    body = _upload(client, alice_token, case_id)
    task = body["ocr_task"]
    assert task["status"] == "waiting_review"
    assert task["is_demo"] is True

    detail = _task_detail(client, alice_token, task["id"])
    rows = detail["indicators"]
    assert len(rows) == _MOCK_ROWS
    by_name = {r["raw_name"]: r for r in rows}

    # 低置信样本必须进入人工校验（映射成功、单位一致、值直接标准化）
    for name in ("总胆固醇", "低密度脂蛋白胆固醇", "空腹血糖"):
        row = by_name[name]
        assert row["flag"] == "low_confidence", name
        assert row["needs_review"] is True, name
        assert row["normalized_indicator_id"] is not None, name
        assert row["normalized_unit"] == row["raw_unit"], name
        assert row["normalized_value"] is not None, name

    # 高置信正常行无需校验
    hb = by_name["血红蛋白"]
    assert hb["flag"] == "normal" and hb["needs_review"] is False
    assert hb["normalized_value"] == 135.0 and hb["normalized_unit"] == "g/L"

    # 异常 = 超出报告原始参考范围的数据层比较（非医学结论）
    ua = by_name["尿酸"]
    assert ua["flag"] == "abnormal" and ua["needs_review"] is True
    assert ua["normalized_indicator_id"] is not None

    # 别名匹配 + 字典内单位换算：血葡萄糖 mg/dL → 空腹血糖 mmol/L
    glu = by_name["血葡萄糖"]
    assert glu["needs_review"] is False
    assert glu["normalized_unit"] == "mmol/L"
    assert abs(glu["normalized_value"] - 5.4945) < 1e-6

    # 无法映射：标准化留空，不得猜测
    rbp = by_name["血清视黄醇结合蛋白"]
    assert rbp["flag"] == "unrecognized" and rbp["needs_review"] is True
    assert rbp["normalized_indicator_id"] is None
    assert rbp["normalized_value"] is None and rbp["normalized_unit"] is None

    # 引擎原始输出不可变快照 + 任务层结果留痕（演示标注）
    assert all(r["ocr_original"].get("value") for r in rows)
    assert detail["result"]["is_demo"] is True
    assert detail["result"]["disclaimer"]

    # 演示数据在 UI/API 双侧可见的标记
    assert detail["is_demo"] is True


def test_dictionary_endpoint_lists_demo_fixtures(client, alice_token):
    resp = client.get("/api/v1/indicator-dictionary", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) >= 20
    assert all(i["is_demo"] is True for i in items)  # D02 未交付，全部为演示夹具
    glu = next(i for i in items if i["code"] == "FPG")
    assert glu["standard_name"] == "空腹血糖"
    assert "血葡萄糖" in glu["aliases"]
    assert glu["standard_unit"] == "mmol/L"
    assert glu["unit_conversion"]  # 含 mg/dL 换算规则

    # 未登录 401
    assert client.get("/api/v1/indicator-dictionary").status_code == 401


def test_update_indicator_correction_keeps_original_and_recomputes(client, alice_token):
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]

    # 修正异常值并确认 → 数据层 flag 回到 normal、行处置完成
    ua = _row_by_name(client, alice_token, task_id, "尿酸")
    resp = client.put(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{ua['id']}",
        json={"raw_value": "420", "reviewed": True},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert row["raw_value"] == "420"
    assert row["flag"] == "normal" and row["needs_review"] is False
    assert row["reviewed_by"] is not None and row["edited_by"] is not None
    # 原始 OCR 输出不可变
    assert row["ocr_original"]["value"] == "480"
    assert _audit_exists("ocr_indicator_edited", ua["id"])

    # 映射更换与解除：解除映射后标准化清空，重指后恢复
    tc = _row_by_name(client, alice_token, task_id, "总胆固醇")
    tc_dict_id = tc["normalized_indicator_id"]
    resp = client.put(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{tc['id']}",
        json={"normalized_indicator_id": None, "reviewed": True},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200
    assert resp.json()["normalized_indicator_id"] is None
    assert resp.json()["normalized_value"] is None
    resp = client.put(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{tc['id']}",
        json={"normalized_indicator_id": tc_dict_id},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200
    assert resp.json()["normalized_indicator_id"] == tc_dict_id
    assert resp.json()["normalized_value"] == 5.2

    # 非法映射 id 422
    resp = client.put(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{tc['id']}",
        json={"normalized_indicator_id": 999999},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422

    # 数值无法解析时不产生标准化值，且未确认行保持待校验
    hb = _row_by_name(client, alice_token, task_id, "血红蛋白")
    resp = client.put(
        f"/api/v1/ocr/tasks/{task_id}/indicators/{hb['id']}",
        json={"raw_value": "5.4x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200
    assert resp.json()["normalized_value"] is None
    assert resp.json()["needs_review"] is True


def test_confirm_gate_blocks_until_all_rows_reviewed(client, alice_token, alice_id):
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]

    # 存在未处置的低置信/异常/未映射行 → 拒绝确认
    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token))
    assert resp.status_code == 409, resp.text
    assert "未处置" in resp.json()["message"]

    # 逐条处置全部 needs_review 行
    detail = _task_detail(client, alice_token, task_id)
    for row in detail["indicators"]:
        if row["needs_review"]:
            resp = client.put(
                f"/api/v1/ocr/tasks/{task_id}/indicators/{row['id']}",
                json={"reviewed": True},
                headers=auth_header(alice_token),
            )
            assert resp.status_code == 200, resp.text

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["task"]["status"] == "calculable"
    assert body["task"]["confirmed_by"] == alice_id
    assert body["task"]["confirmed_at"] is not None
    assert body["task"]["calculated_at"] is not None
    assert body["note"] is None
    assert _audit_exists("ocr_confirmed", task_id)

    # 已确认任务重复 confirm → 409
    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token))
    assert resp.status_code == 409


def test_confirm_without_any_mapping_stays_confirmed_not_calculable(client, alice_token):
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]

    # 处置全部行并解除全部映射 → 可确认但无有效映射，不可计算（证据不足不给结论）
    detail = _task_detail(client, alice_token, task_id)
    for row in detail["indicators"]:
        resp = client.put(
            f"/api/v1/ocr/tasks/{task_id}/indicators/{row['id']}",
            json={"reviewed": True, "normalized_indicator_id": None},
            headers=auth_header(alice_token),
        )
        assert resp.status_code == 200, resp.text

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["task"]["status"] == "confirmed"
    assert body["task"]["calculated_at"] is None
    assert "映射" in (body["note"] or "")


def test_confirm_empty_legacy_task_rejected_and_retry_reparses(client, alice_token):
    """G2 迁移遗留（waiting_review 但无指标行）：confirm 拒绝、retry 重新解析生成行。"""
    from app.models.ocr_indicator import OcrIndicator

    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]

    with SessionLocal() as db:
        db.execute(sa.delete(OcrIndicator).where(OcrIndicator.ocr_task_id == task_id))
        db.commit()

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token))
    assert resp.status_code == 409, resp.text
    assert "重新解析" in resp.json()["message"]

    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/retry", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    assert detail["status"] == "waiting_review"
    assert len(detail["indicators"]) == _MOCK_ROWS


def test_retry_failed_task_reparses(client, alice_token):
    _, case_id = _setup_case(client, alice_token)
    task_id = _upload(client, alice_token, case_id)["ocr_task"]["id"]

    # 构造失败态（好文件被置为 failed）
    with SessionLocal() as db:
        task = db.get(OcrTask, task_id)
        task.status = "failed"
        task.error = "注入失败（测试重试路径）"
        db.commit()

    # 非 failed 状态拒绝重试：waiting_review 的任务先建一个
    _, case2 = _setup_case(client, alice_token, name="重试对照客户")
    ok_task_id = _upload(client, alice_token, case2)["ocr_task"]["id"]
    resp = client.post(f"/api/v1/ocr/tasks/{ok_task_id}/retry", headers=auth_header(alice_token))
    assert resp.status_code == 409

    # failed 任务重试 → 重新解析回 waiting_review，指标行重建
    resp = client.post(f"/api/v1/ocr/tasks/{task_id}/retry", headers=auth_header(alice_token))
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    assert detail["status"] == "waiting_review"
    assert detail["error"] is None
    assert len(detail["indicators"]) == _MOCK_ROWS
    assert _audit_exists("ocr_task_retried", task_id)


def test_file_content_token_and_stream(client, alice_token, bob_token):
    _, case_id = _setup_case(client, alice_token)
    file_id = _upload(client, alice_token, case_id)["id"]

    # 无任何凭据 401
    assert client.get(f"/api/v1/files/{file_id}/content").status_code == 401

    # Bearer 直取（程序化访问）
    resp = client.get(f"/api/v1/files/{file_id}/content", headers=auth_header(alice_token))
    assert resp.status_code == 200
    assert resp.content == _PDF
    assert resp.headers["content-type"].startswith("application/pdf")

    # 短时效签名 token（iframe 预览用）
    resp = client.post(
        f"/api/v1/files/{file_id}/content-token", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    token_body = resp.json()
    assert 0 < token_body["expires_in"] <= 300
    resp = client.get(token_body["url"], follow_redirects=False)
    assert resp.status_code == 200
    assert resp.content == _PDF

    # token 与文件绑定：用于其他文件无效
    other = _upload(client, alice_token, case_id, filename="第二份.pdf", content=b"%PDF-1.4 b")
    resp = client.get(f"/api/v1/files/{other['id']}/content?token={token_body['token']}")
    assert resp.status_code == 401

    # 他人文件：签发 404、直取 404
    assert (
        client.post(
            f"/api/v1/files/{file_id}/content-token", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/files/{file_id}/content", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert _audit_exists("file_viewed", file_id)


def test_cross_user_review_access_denied(client, alice_token, bob_token):
    _, case_id = _setup_case(client, alice_token)
    body = _upload(client, alice_token, case_id)
    task_id = body["ocr_task"]["id"]

    detail = _task_detail(client, alice_token, task_id)
    row_id = detail["indicators"][0]["id"]

    assert (
        client.put(
            f"/api/v1/ocr/tasks/{task_id}/indicators/{row_id}",
            json={"reviewed": True},
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/ocr/tasks/{task_id}/retry", headers=auth_header(bob_token)
        ).status_code
        == 404
    )


def test_list_my_ocr_tasks_with_context(client, alice_token, bob_token):
    _, case_id = _setup_case(client, alice_token, name="列表客户甲")
    task_id = _upload(client, alice_token, case_id, filename="甲报告.pdf")["ocr_task"]["id"]
    _, bob_case = _setup_case(client, bob_token, name="列表客户乙")
    _upload(client, bob_token, bob_case, filename="乙报告.pdf")

    resp = client.get(
        "/api/v1/ocr/tasks?status=waiting_review", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    ids = [t["id"] for t in body["items"]]
    assert task_id in ids
    assert all(t["status"] == "waiting_review" for t in body["items"])
    mine = next(t for t in body["items"] if t["id"] == task_id)
    assert mine["file"]["original_filename"] == "甲报告.pdf"
    assert mine["case"]["name"] == "校验案例"
    assert mine["customer"]["name"] == "列表客户甲"
