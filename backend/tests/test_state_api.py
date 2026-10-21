"""G4：State 计算 / 查询 / 医生最终结论 API（inline 模式，走真实迁移库）。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from app.models.state_rule_execution import StateRuleExecution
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


def _calculate(client, token, case_id) -> dict:
    resp = client.post(
        f"/api/v1/cases/{case_id}/state/calculate", headers=auth_header(token)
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


def test_calculate_rejected_without_any_task(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="无报告客户")
    resp = client.post(
        f"/api/v1/cases/{case_id}/state/calculate", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "校验" in resp.json()["message"]


def test_calculate_rejected_when_confirmed_but_not_calculable(client, alice_token):
    """全部映射被解除 → confirmed 非 calculable → 拒绝计算（数据不足不产生结论）。"""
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
        f"/api/v1/cases/{case_id}/state/calculate", headers=auth_header(alice_token)
    )
    assert resp.status_code == 409, resp.text
    assert "校验" in resp.json()["message"] or "映射" in resp.json()["message"]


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


def test_calculate_full_flow_with_trace(client, alice_token):
    _, case_id = _setup_case(client, alice_token)
    _make_calculable(client, alice_token, case_id)
    body = _calculate(client, alice_token, case_id)

    # 演示标注全链路可见
    assert body["execution"]["is_demo"] is True
    assert body["execution"]["rule_set_version"] == "demo-state-1"
    assert body["summary"] == {
        "assessed": 2, "unassessed": 6, "by_state": {"subhealth": 2},
    }

    systems = {s["system"]: s for s in body["systems"]}
    assert set(systems) == _SYSTEMS

    # Mock 样本：TC 5.2 命中血管、UA 480 命中代谢（演示规则，阈值非医学依据）
    vascular = systems["vascular"]
    assert vascular["algorithm_state"] == "subhealth"
    assert vascular["hit_rule_codes"] == ["VASC-TC-ELEV"]
    met = systems["metabolic"]
    assert met["algorithm_state"] == "subhealth"
    assert met["hit_rule_codes"] == ["MET-UA-ELEV"]

    # 追溯链：输入值（含来源行/任务）→ 标准化值 → 命中规则 → 规则版本
    tc_input = next(i for i in vascular["inputs"] if i["code"] == "TC")
    assert tc_input["value"] == 5.2 and tc_input["unit"] == "mmol/L"
    assert tc_input["source"]["row_id"] > 0 and tc_input["source"]["task_id"] > 0
    hit = next(m for m in vascular["matched"] if m["code"] == "VASC-TC-ELEV")
    assert hit["version"] == "demo-state-1"
    assert hit["condition_text"] == "TC >= 5.18 mmol/L"
    assert hit["value"] == 5.2

    # 同码多观测值（空腹血糖 + 血葡萄糖换算）都在输入快照
    fpg_inputs = [i for i in systems["metabolic"]["inputs"] if i["code"] == "FPG"]
    assert len(fpg_inputs) == 2

    # 无数据系统 → 未评估（≠稳态），且给出原因
    for sys_key in ("liver", "immune", "endocrine", "gut", "nerve", "musculoskeletal"):
        assert systems[sys_key]["algorithm_state"] is None, sys_key
        assert systems[sys_key]["unassessed_reason"] == "no_input", sys_key

    # 医生结论初始为空，与算法结论字段分存
    assert all(s["doctor_final_state"] is None for s in body["systems"])

    # GET 与计算结果一致且刷新后仍在（持久化）
    got = _get_state(client, alice_token, case_id)
    assert got["calculated"] is True
    assert got["latest_execution"]["id"] == body["execution"]["id"]
    assert _system(got, "vascular")["algorithm_state"] == "subhealth"
    assert _system(got, "gut")["unassessed_reason"] == "no_input"
    assert _audit_exists("state_calculated", case_id)


def test_recalculate_keeps_history_and_preserves_doctor_final(client, alice_token):
    _, case_id = _setup_case(client, alice_token, name="重算客户")
    _make_calculable(client, alice_token, case_id)
    first = _calculate(client, alice_token, case_id)

    # 医生最终结论（先于重算写入）
    resp = client.put(
        f"/api/v1/cases/{case_id}/state/vascular/doctor-final",
        json={"state": "risk", "reason": "综合既往史下调（演示流程）"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 200, resp.text

    second = _calculate(client, alice_token, case_id)
    assert second["execution"]["id"] != first["execution"]["id"]

    with SessionLocal() as db:
        executions = db.scalars(
            sa.select(StateRuleExecution).where(
                StateRuleExecution.case_id == case_id
            )
        ).all()
    assert len(executions) == 2  # 历史 execution 全保留（版本追溯）

    # 重算仅覆盖 algorithm 侧；医生结论字段原样保留
    vascular = _system(second, "vascular")
    assert vascular["algorithm_state"] == "subhealth"
    assert vascular["doctor_final_state"] == "risk"
    assert vascular["doctor_final_reason"] == "综合既往史下调（演示流程）"
    assert vascular["doctor_final_by"] is not None
    assert vascular["doctor_final_at"] is not None


# ---------------------------------------------------------------- 医生最终结论


def test_doctor_final_keeps_algorithm_result(client, alice_token, alice_id):
    _, case_id = _setup_case(client, alice_token, name="医生结论客户")
    _make_calculable(client, alice_token, case_id)
    _calculate(client, alice_token, case_id)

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
    _calculate(client, alice_token, case_id)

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
