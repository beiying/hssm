"""G9：异常指标标记 API（案例级汇总 GET / 医生标注 PUT，走真实迁移库）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.ocr_indicator import OcrIndicator
from tests.conftest import auth_header
from tests.test_state_api import _make_calculable, _setup_case, _upload

_EXPECTED_MARKS = {
    "总胆固醇": "low_confidence",  # conf 0.52 透传（值本身居中）
    "低密度脂蛋白胆固醇": "low_confidence",  # conf 0.48 透传（值贴边但低置信优先）
    "空腹血糖": "low_confidence",  # conf 0.55 透传
    "血红蛋白": "normal",  # 135 居中于 115-150
    "尿酸": "abnormal",  # 480 > 428
    "血葡萄糖": "borderline",  # 99 == 上界 99（区间内贴边）
    "血清视黄醇结合蛋白": "unrecognized",  # 未映射透传
}


def _get_indicators(client, token, case_id) -> dict:
    resp = client.get(
        f"/api/v1/cases/{case_id}/indicators", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row(rows: list[dict], raw_name: str) -> dict:
    return next(r for r in rows if r["raw_name"] == raw_name)


def _audit_exists(event_type: str, entity_id) -> bool:
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(
                AuditLog.event_type == event_type,
                AuditLog.entity_id == str(entity_id),
            )
            .limit(1)
        ).scalar()
    return row is not None


# ---------------------------------------------------------------- 空态


def test_get_indicators_empty_case(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="空案例客户")
    body = _get_indicators(client, alice_token, case_id)
    assert body["rows"] == []
    assert body["summary"]["total"] == 0
    assert body["calculable_task_count"] == 0
    assert body["pending_review_task_count"] == 0
    assert body["state_calculated"] is False


# ---------------------------------------------------------------- 派生与汇总


def test_get_indicators_derived_marks_and_summary(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="标记客户")
    task_id = _make_calculable(client, alice_token, case_id)
    body = _get_indicators(client, alice_token, case_id)

    assert body["calculable_task_count"] == 1
    assert len(body["rows"]) == 7
    for name, mark in _EXPECTED_MARKS.items():
        assert _row(body["rows"], name)["derived_mark"] == mark, name

    assert body["summary"] == {
        "total": 7,
        "normal": 1,
        "borderline": 1,
        "abnormal": 1,
        "low_confidence": 3,
        "unrecognized": 1,
        "not_comparable": 0,
        "doctor_marked": 0,
    }

    # 临界规则演示标注：比例常量 + is_demo + 边界口径说明
    rule = body["borderline_rule"]
    assert rule["ratio"] == 0.1 and rule["is_demo"] is True
    assert "非医学结论" in rule["note"] and "演示" in rule["note"]

    # 行结构：raw 与标准化并存、flag 透传、来源可追溯、未算 State 无联动
    ua = _row(body["rows"], "尿酸")
    assert ua["flag"] == "abnormal" and ua["code"] == "UA"
    assert ua["reference_range"] == "208 - 428"
    assert ua["source_task_id"] == task_id
    assert ua["source_file_name"] == "2026 体检报告.pdf"
    assert ua["doctor_mark"] is None

    glu = _row(body["rows"], "血葡萄糖")
    assert glu["code"] == "FPG"  # 别名映射
    assert glu["normalized_value"] == 5.4945  # mg/dL → mmol/L 字典换算
    assert glu["raw_value"] == "99" and glu["raw_unit"] == "mg/dL"

    unrec = _row(body["rows"], "血清视黄醇结合蛋白")
    assert unrec["code"] is None and unrec["normalized_value"] is None

    assert all(r["state_usage"] == [] for r in body["rows"])


def test_state_usage_links_to_latest_execution(client, alice_token):
    """与 State 追溯联动：命中行带规则码、参与未命中行带空码、未引用行无联动。

    G9 联动消费规则引擎 execution trace（引擎保留，admin 试算同源）；主链路
    已由 AI 分析取代，此处经服务层直调铺数锁定联动语义。
    """
    from app.models.analysis_case import AnalysisCase
    from app.services import state_service

    _, case_id = _setup_case(client, alice_token, name="联动客户")
    _make_calculable(client, alice_token, case_id)
    with SessionLocal() as db:
        case = db.get(AnalysisCase, case_id)
        state_service.calculate_case_state(
            db, type("U", (), {"id": case.created_by})(), case
        )
    rows = _get_indicators(client, alice_token, case_id)["rows"]

    tc = _row(rows, "总胆固醇")
    assert tc["state_usage"] == [
        {"system": "vascular", "rule_codes": ["VASC-TC-ELEV"]}
    ]
    ua = _row(rows, "尿酸")
    assert ua["state_usage"] == [
        {"system": "metabolic", "rule_codes": ["MET-UA-ELEV"]}
    ]
    # 血葡萄糖（FPG 5.4945）：作为代谢系统输入参与，但未命中任何规则
    glu = _row(rows, "血葡萄糖")
    assert glu["state_usage"] == [{"system": "metabolic", "rule_codes": []}]
    # 血红蛋白未被任何演示规则引用 → 无联动（不编造）
    assert _row(rows, "血红蛋白")["state_usage"] == []


def test_pending_review_task_counted_but_not_listed(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="待校验客户")
    _make_calculable(client, alice_token, case_id)
    _upload(client, alice_token, case_id, filename="第二份报告.pdf")  # waiting_review
    body = _get_indicators(client, alice_token, case_id)
    assert body["pending_review_task_count"] == 1
    assert len(body["rows"]) == 7  # 仅 calculable 任务行进入列表


# ---------------------------------------------------------------- 医生标注


def test_doctor_mark_persist_audit_and_algorithm_untouched(
    client, alice_token, alice_id
):
    _, case_id = _setup_case(client, alice_token, name="标注客户")
    _make_calculable(client, alice_token, case_id)
    ua_id = _row(_get_indicators(client, alice_token, case_id)["rows"], "尿酸")["id"]

    resp = client.put(
        f"/api/v1/cases/{case_id}/indicators/{ua_id}/doctor-mark",
        json={"mark": "borderline", "note": "接近上限，结合既往复查趋势（演示）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert row["doctor_mark"] == "borderline"
    assert row["doctor_marked_by"] == alice_id
    assert row["doctor_marked_by_name"]  # 医生署名可见
    assert row["doctor_marked_at"] is not None
    # 算法侧派生不受医生标注影响（分存）
    assert row["derived_mark"] == "abnormal" and row["flag"] == "abnormal"

    body = _get_indicators(client, alice_token, case_id)
    assert _row(body["rows"], "尿酸")["doctor_mark"] == "borderline"
    assert body["summary"]["doctor_marked"] == 1
    assert _audit_exists("indicator_doctor_marked", case_id)

    # DB 直查：flag 原值未动，医生标注字段分存
    with SessionLocal() as db:
        raw = db.get(OcrIndicator, ua_id)
        assert raw.flag == "abnormal"
        assert raw.doctor_mark == "borderline"


def test_doctor_mark_overwrite_updates_latest(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="改标客户")
    _make_calculable(client, alice_token, case_id)
    ua_id = _row(_get_indicators(client, alice_token, case_id)["rows"], "尿酸")["id"]

    client.put(
        f"/api/v1/cases/{case_id}/indicators/{ua_id}/doctor-mark",
        json={"mark": "abnormal"},
        headers=auth_header(alice_token),
    )
    resp = client.put(
        f"/api/v1/cases/{case_id}/indicators/{ua_id}/doctor-mark",
        json={"mark": "normal", "note": "复核后维持正常（演示）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200
    assert resp.json()["doctor_mark"] == "normal"
    assert _row(_get_indicators(client, alice_token, case_id)["rows"], "尿酸")[
        "doctor_mark"
    ] == "normal"


def test_doctor_mark_validation_errors(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="校验标注客户")
    _make_calculable(client, alice_token, case_id)
    row_id = _row(_get_indicators(client, alice_token, case_id)["rows"], "尿酸")["id"]
    url = f"/api/v1/cases/{case_id}/indicators/{row_id}/doctor-mark"

    # 非法 mark → 422
    assert (
        client.put(url, json={"mark": "critical"}, headers=auth_header(alice_token)).status_code
        == 422
    )
    # 缺 mark → 422
    assert (
        client.put(url, json={"note": "x"}, headers=auth_header(alice_token)).status_code
        == 422
    )
    # note 超长（>1000）→ 422
    assert (
        client.put(
            url,
            json={"mark": "borderline", "note": "字" * 1001},
            headers=auth_header(alice_token),
        ).status_code
        == 422
    )


def test_doctor_mark_row_scope_errors(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="行归属客户")
    _make_calculable(client, alice_token, case_id)

    # 不存在的行 → 404
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/indicators/999999/doctor-mark",
            json={"mark": "borderline"},
            headers=auth_header(alice_token),
        ).status_code
        == 404
    )

    # 他案例的行 → 404（行与案例属主绑定，防止跨案例串写）
    _, other_case = _setup_case(client, alice_token, name="他案例客户")
    _make_calculable(client, alice_token, other_case)
    other_row = _row(
        _get_indicators(client, alice_token, other_case)["rows"], "尿酸"
    )["id"]
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/indicators/{other_row}/doctor-mark",
            json={"mark": "borderline"},
            headers=auth_header(alice_token),
        ).status_code
        == 404
    )


def test_doctor_mark_requires_calculable_task(client, alice_token):
    """标注发生在确认后的医学侧：待校验任务的行不可标注。"""
    _, case_id = _setup_case(client, alice_token, name="门禁客户")
    task_id = _upload(client, alice_token, case_id)  # waiting_review
    detail = client.get(
        f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)
    ).json()
    row_id = detail["indicators"][0]["id"]
    resp = client.put(
        f"/api/v1/cases/{case_id}/indicators/{row_id}/doctor-mark",
        json={"mark": "borderline"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409
    assert "校验" in resp.json()["message"]


# ---------------------------------------------------------------- 权限


def test_indicator_endpoints_access_control(client, alice_token, bob_token):
    _, case_id = _setup_case(client, alice_token, name="越权标记客户")

    # 未登录 401
    assert client.get(f"/api/v1/cases/{case_id}/indicators").status_code == 401
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/indicators/1/doctor-mark",
            json={"mark": "borderline"},
        ).status_code
        == 401
    )

    # 他人案例一律 404
    assert (
        client.get(
            f"/api/v1/cases/{case_id}/indicators", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/indicators/1/doctor-mark",
            json={"mark": "borderline"},
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )

    # 不存在的案例 → 404
    assert (
        client.get(
            "/api/v1/cases/999999/indicators", headers=auth_header(alice_token)
        ).status_code
        == 404
    )
