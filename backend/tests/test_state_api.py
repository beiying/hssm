"""G4：State 计算 / 查询 / 医生最终结论 API（inline 模式，走真实迁移库）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from tests.conftest import auth_header
from tests.test_customers import _create_customer

_PDF = b"%PDF-1.4 g4 demo report"

_SYSTEMS = {
    "liver", "vascular", "gut", "metabolic",
    "immune", "endocrine", "nerve", "musculoskeletal",
}


def _setup_case(client, token, name="状态测试客户") -> tuple[int, int]:
    customer = _create_customer(client, token, name=name)
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": "状态案例"},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return customer["id"], resp.json()["id"]


def _upload(client, token, case_id, filename="2026 体检报告.pdf") -> int:
    resp = client.post(
        "/api/v1/reports/upload",
        data={"case_id": str(case_id)},
        files={"file": (filename, _PDF, "application/pdf")},
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["ocr_task"]["id"]


def _make_calculable(client, token, case_id) -> int:
    """上传 → 全部行处置 → 确认，返回 calculable 任务 id。"""
    task_id = _upload(client, token, case_id)
    detail = client.get(
        f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(token)
    ).json()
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
    assert resp.json()["task"]["status"] == "calculable"
    return task_id


def _run_full(client, token, case_id) -> dict:
    """一次 full_analysis（AI-triple-engine 唯一分析入口，inline 同步完成）。"""
    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _get_state(client, token, case_id) -> dict:
    resp = client.get(
        f"/api/v1/cases/{case_id}/state", headers=auth_header(token)
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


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


def _system(body: dict, system: str) -> dict:
    return next(s for s in body["systems"] if s["system"] == system)


# ---------------------------------------------------------------- 门禁与空态


def test_calculate_endpoint_retired(client, alice_token):
    """分步 State 计算已退役：410 + 引导新入口（引擎保留供 admin 试算）。"""
    _, case_id = _setup_case(client, alice_token, name="退役客户")
    _make_calculable(client, alice_token, case_id)
    resp = client.post(
        f"/api/v1/cases/{case_id}/state/calculate", headers=auth_header(alice_token)
    )
    assert resp.status_code == 410, resp.text
    assert resp.json()["code"] == "gone"
    assert "AI 分析" in resp.json()["message"]


def test_full_analysis_rejected_when_confirmed_but_not_calculable(
    client, alice_token
):
    """全部映射被解除 → confirmed 非 calculable → AI 分析 409（数据不足不产生结论）。"""
    _, case_id = _setup_case(client, alice_token, name="无映射客户")
    task_id = _upload(client, alice_token, case_id)
    detail = client.get(
        f"/api/v1/ocr/tasks/{task_id}", headers=auth_header(alice_token)
    ).json()
    for row in detail["indicators"]:
        resp = client.put(
            f"/api/v1/ocr/tasks/{task_id}/indicators/{row['id']}",
            json={"reviewed": True, "normalized_indicator_id": None},
            headers=auth_header(alice_token),
        )
        assert resp.status_code == 200, resp.text
    resp = client.post(
        f"/api/v1/ocr/tasks/{task_id}/confirm", headers=auth_header(alice_token)
    )
    assert resp.json()["task"]["status"] == "confirmed"

    resp = client.post(
        f"/api/v1/cases/{case_id}/ai-analysis", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "校验" in resp.json()["message"]


def test_get_state_before_calculation_returns_explicit_empty(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="未计算客户")
    _make_calculable(client, alice_token, case_id)
    body = _get_state(client, alice_token, case_id)
    assert body["calculated"] is False
    assert body["latest_execution"] is None
    assert body["calculable_task_count"] == 1
    assert len(body["systems"]) == 8  # 恒定八系统空态
    assert all(s["algorithm_state"] is None for s in body["systems"])


# ---------------------------------------------------------------- 正常路径


def test_full_analysis_state_flow(client, alice_token):
    """full_analysis 后 GET state：AI 行（source='ai'）、演示标注、空态原因。"""
    _, case_id = _setup_case(client, alice_token)
    _make_calculable(client, alice_token, case_id)
    _run_full(client, alice_token, case_id)

    body = _get_state(client, alice_token, case_id)
    assert body["calculated"] is True
    assert body["is_demo"] is True
    systems = {s["system"]: s for s in body["systems"]}
    assert set(systems) == _SYSTEMS
    assert all(s["source"] == "ai" for s in body["systems"])

    # Mock 样本确定性：TC 5.2 在范围内 → 血管 stable；UA 480 超范围 → 代谢 subhealth
    assert systems["vascular"]["algorithm_state"] == "stable"
    assert systems["metabolic"]["algorithm_state"] == "subhealth"
    assert systems["metabolic"]["hit_rule_codes"]  # 引用规则码（闭集内）
    assert systems["vascular"]["hit_rule_codes"] == []

    # 无数据系统 → 未评估（≠稳态），且给出原因（拒答红线）
    for sys_key in ("liver", "immune", "endocrine", "gut", "nerve", "musculoskeletal"):
        assert systems[sys_key]["algorithm_state"] is None, sys_key
        assert systems[sys_key]["unassessed_reason"] == "no_input", sys_key
        assert systems[sys_key]["hit_rule_codes"] == []

    # 医生结论初始为空，与算法结论字段分存
    assert all(s["doctor_final_state"] is None for s in body["systems"])
    # AI 路径无规则执行留痕（execution_id=None，execution 语义归旧链路/admin 试算）
    assert body["latest_execution"] is None


def test_reanalysis_preserves_doctor_final(client, alice_token):
    """再次 AI 分析仅刷新 algorithm 侧；医生结论字段原样保留（医生流沿用）。"""
    _, case_id = _setup_case(client, alice_token, name="重析客户")
    _make_calculable(client, alice_token, case_id)
    _run_full(client, alice_token, case_id)

    resp = client.put(
        f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
        json={"state": "risk", "reason": "综合既往史下调（演示流程）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text

    _run_full(client, alice_token, case_id)
    vascular = _system(_get_state(client, alice_token, case_id), "vascular")
    assert vascular["algorithm_state"] == "stable"
    assert vascular["doctor_final_state"] == "risk"
    assert vascular["doctor_final_reason"] == "综合既往史下调（演示流程）"
    assert vascular["doctor_final_by"] is not None
    assert vascular["doctor_final_at"] is not None


# ---------------------------------------------------------------- 医生最终结论


def test_doctor_final_keeps_algorithm_result(client, alice_token, alice_id):
    _, case_id = _setup_case(client, alice_token, name="医生结论客户")
    _make_calculable(client, alice_token, case_id)
    _run_full(client, alice_token, case_id)

    resp = client.put(
        f"/api/v1/cases/{case_id}/state/metabolic/doctor-final",
        json={"state": "imbalance", "reason": "演示：医生复核后调整"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    # 算法结果与医生最终结论并存，互不覆盖
    assert row["algorithm_state"] == "subhealth"
    assert row["doctor_final_state"] == "imbalance"
    assert row["doctor_final_by"] == alice_id
    assert row["doctor_final_at"] is not None
    assert _audit_exists("state_doctor_override", case_id)

    # 再次读取仍并列展示
    got = _system(_get_state(client, alice_token, case_id), "metabolic")
    assert got["algorithm_state"] == "subhealth"
    assert got["doctor_final_state"] == "imbalance"


def test_doctor_final_validation_errors(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="校验客户")
    _make_calculable(client, alice_token, case_id)
    _run_full(client, alice_token, case_id)

    # 非法 system → 422
    resp = client.put(
        f"/api/v1/cases/{case_id}/state/notasystem/doctor-final",
        json={"state": "risk", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 非法 state → 422
    resp = client.put(
        f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
        json={"state": "critical", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422
    # 缺 reason → 422
    resp = client.put(
        f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
        json={"state": "risk"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422

    # 未计算过的案例 → 409（先有算法结果才谈医生结论）
    _, case2 = _setup_case(client, alice_token, name="未算案例")
    _make_calculable(client, alice_token, case2)
    resp = client.put(
        f"/api/v1/cases/{case2}/state/vascular/doctor-final",
        json={"state": "risk", "reason": "x"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------- 权限与审计


def test_state_endpoints_access_control(client, alice_token, bob_token):
    _, case_id = _setup_case(client, alice_token, name="越权客户")

    # 未登录 401
    assert (
        client.post(f"/api/v1/cases/{case_id}/state/calculate").status_code == 401
    )
    assert client.get(f"/api/v1/cases/{case_id}/state").status_code == 401
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
            json={"state": "risk", "reason": "x"},
        ).status_code
        == 401
    )

    # 他人案例一律 404
    assert (
        client.post(
            f"/api/v1/cases/{case_id}/state/calculate",
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/cases/{case_id}/state", headers=auth_header(bob_token)
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
            json={"state": "risk", "reason": "x"},
            headers=auth_header(bob_token),
        ).status_code
        == 404
    )

    # 不存在/他人案例路径校验
    assert (
        client.get(
            "/api/v1/cases/999999/state", headers=auth_header(alice_token)
        ).status_code
        == 404
    )
