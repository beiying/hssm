"""Admin-console ②：规则管理 API（三类参数化）+ 版本流转 + 纯函数试算。

验收：列表按 code 分组、新建版本（draft→active→retired 同 code 单 active、
回滚）、Pydantic/引擎双校验 422、引擎实测只加载 active 行、试算命中/不命中、
干预条件试算基于案例当前结论快照、审计全落。
"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.intervention_rule import InterventionRule
from app.models.risk_rule import RiskRule
from app.models.state_rule import StateRule
from tests.conftest import auth_header
from tests.test_admin_console import _audit_exists
from tests.test_ai_analysis_api import _prepared_case


def _state_payload(**overrides) -> dict:
    payload = {
        "code": "VASC-TC-ELEV",
        "system": "vascular",
        "name": "总胆固醇达演示升高标准（管理台修订）",
        "condition": {"indicator": "TC", "operator": ">=", "threshold": 5.18},
        "action": "subhealth",
        "priority": 10,
        "exclusive_group": "vasc_tc",
    }
    payload.update(overrides)
    return payload


def _active_rows(model, code: str) -> list:
    with SessionLocal() as db:
        return [
            r.id
            for r in db.scalars(
                sa.select(model).where(
                    model.code == code, model.status == "active"
                )
            ).all()
        ]


def _engine_loaded_codes(model) -> set[str]:
    """引擎视角：当前 status=active 的规则 code 集合。"""
    with SessionLocal() as db:
        return {
            r.code
            for r in db.scalars(
                sa.select(model).where(model.status == "active")
            ).all()
        }


# ---------------------------------------------------------------- 门禁与列表


def test_rules_forbidden_for_doctor(client, alice_token):
    resp = client.get("/api/v1/admin/rules/state", headers=auth_header(alice_token))
    assert resp.status_code == 403


def test_list_state_rules_grouped_by_code(client, admin_token):
    resp = client.get("/api/v1/admin/rules/state", headers=auth_header(admin_token))
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert len(items) > 0
    by_code = {r["code"]: r for r in items}
    assert "VASC-TC-ELEV" in by_code
    assert by_code["VASC-TC-ELEV"]["status"] == "active"
    assert by_code["VASC-TC-ELEV"]["is_demo"] is True
    assert by_code["VASC-TC-ELEV"]["system"] == "vascular"


def test_list_unknown_family_404(client, admin_token):
    resp = client.get("/api/v1/admin/rules/unknown", headers=auth_header(admin_token))
    assert resp.status_code == 404


def test_list_versions_of_code(client, admin_token):
    resp = client.get(
        "/api/v1/admin/rules/state/VASC-TC-ELEV/versions",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    versions = resp.json()
    assert len(versions) == 1  # 迁移夹具只灌了一个版本
    assert versions[0]["version"] == "demo-state-1"


# ---------------------------------------------------------------- 校验


def test_create_rule_validation(client, admin_token):
    base = _state_payload()
    cases = [
        {**base, "system": "nonexistent"},  # 未知系统
        {**base, "condition": {"indicator": "TC", "operator": "==", "threshold": 1}},
        {**base, "action": "critical"},  # 未知状态级别
        {**base, "condition": {"indicator": "NOT-IN-DICT", "operator": ">", "threshold": 1}},
        {**base, "name": ""},  # 空名称
    ]
    for payload in cases:
        resp = client.post(
            "/api/v1/admin/rules/state", json=payload, headers=auth_header(admin_token)
        )
        assert resp.status_code == 422, f"应拒绝：{payload}"
    # 风险规则：未知白名单类别 → 422
    resp = client.post(
        "/api/v1/admin/rules/risk",
        json={
            "code": "X-1",
            "definition": "NOPE",
            "name": "未知类别",
            "condition": {"indicator": "TC", "operator": ">=", "threshold": 1},
            "action": "elevated",
            "priority": 10,
        },
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422
    # 干预规则：condition 缺 match_state → 422
    resp = client.post(
        "/api/v1/admin/rules/intervention",
        json={
            "code": "X-2",
            "definition": "首先任意",
            "name": "坏条件",
            "condition": {"source": "state", "system": "vascular"},
        },
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------- 版本流转


def test_state_rule_version_flow_and_rollback(client, admin_token):
    # 新建同 code 新版本（draft）
    resp = client.post(
        "/api/v1/admin/rules/state",
        json=_state_payload(threshold=4.5),
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    new_row = resp.json()
    assert new_row["version"] == "admin-1"
    assert new_row["status"] == "draft"
    assert new_row["created_by"] is not None
    # 草稿不影响引擎：该 code 仍只有夹具行 active
    assert len(_active_rows(StateRule, "VASC-TC-ELEV")) == 1

    # 激活：同 code 单 active，旧版 retired
    resp = client.post(
        f"/api/v1/admin/rules/state/{new_row['id']}/activate",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    actives = _active_rows(StateRule, "VASC-TC-ELEV")
    assert actives == [new_row["id"]]
    with SessionLocal() as db:
        old = db.scalars(
            sa.select(StateRule).where(StateRule.code == "VASC-TC-ELEV")
        ).all()
    assert {r.status for r in old} == {"active", "retired"}
    assert _audit_exists("rule_created", new_row["id"])
    assert _audit_exists("rule_activated", new_row["id"])

    # 回滚 = 激活旧版本行
    old_active_id = next(r.id for r in old if r.status == "retired")
    resp = client.post(
        f"/api/v1/admin/rules/state/{old_active_id}/activate",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200
    assert _active_rows(StateRule, "VASC-TC-ELEV") == [old_active_id]


def test_new_rule_lifecycle_engine_visibility(client, admin_token):
    payload = _state_payload(
        code="ADMIN-TEST-MET-UA",
        system="metabolic",
        name="管理台新建尿酸规则（演示）",
        condition={"indicator": "UA", "operator": ">=", "threshold": 410},
        action="subhealth",
        priority=10,
        exclusive_group="admin_test_ua",
    )
    resp = client.post(
        "/api/v1/admin/rules/state", json=payload, headers=auth_header(admin_token)
    )
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert row["is_demo"] is True  # 新规则演示态起步
    assert "ADMIN-TEST-MET-UA" not in _engine_loaded_codes(StateRule)

    resp = client.post(
        f"/api/v1/admin/rules/state/{row['id']}/activate",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200
    assert "ADMIN-TEST-MET-UA" in _engine_loaded_codes(StateRule)

    # 整 code 下线
    resp = client.post(
        f"/api/v1/admin/rules/state/{row['id']}/retire",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200
    assert "ADMIN-TEST-MET-UA" not in _engine_loaded_codes(StateRule)
    assert _audit_exists("rule_retired", row["id"])


# ---------------------------------------------------------------- 试算（纯函数）


def _any_state_rule(code: str) -> dict:
    with SessionLocal() as db:
        row = db.scalars(
            sa.select(StateRule)
            .where(StateRule.code == code, StateRule.status == "active")
            .limit(1)
        ).first()
        return {"id": row.id}


def test_dry_run_state_rule_hit_and_miss(client, admin_token, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="规则试算客户")
    # 命中：测试夹具案例含 TC 指标，VASC-TC-ELEV（>=5.18）命中
    rule_id = _any_state_rule("VASC-TC-ELEV")["id"]
    resp = client.post(
        f"/api/v1/admin/rules/state/{rule_id}/dry-run?case_id={case_id}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["matched"] is True
    assert body["detail"]["system"] == "vascular"
    assert "VASC-TC-ELEV" in body["detail"]["hit_rule_codes"]

    # 不命中：阈值拉高到不可能
    resp = client.post(
        "/api/v1/admin/rules/state",
        json=_state_payload(
            code="ADMIN-TEST-MISS",
            condition={"indicator": "TC", "operator": ">=", "threshold": 99999},
        ),
        headers=auth_header(admin_token),
    )
    miss_id = resp.json()["id"]
    resp = client.post(
        f"/api/v1/admin/rules/state/{miss_id}/dry-run?case_id={case_id}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["matched"] is False
    assert _audit_exists("rule_dry_run", rule_id)


def test_dry_run_risk_rule(client, admin_token, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="风险试算客户")
    with SessionLocal() as db:
        row = db.scalars(
            sa.select(RiskRule).where(RiskRule.status == "active").limit(1)
        ).first()
        rule_id = row.id
    resp = client.post(
        f"/api/v1/admin/rules/risk/{rule_id}/dry-run?case_id={case_id}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body["matched"], bool)
    assert body["detail"]["definition_code"]


def test_dry_run_intervention_rule_against_conclusions(client, admin_token, alice_token):
    _, case_id = _prepared_case(client, alice_token, name="干预试算客户")
    with SessionLocal() as db:
        row = db.scalars(
            sa.select(InterventionRule)
            .where(InterventionRule.status == "active")
            .limit(1)
        ).first()
        rule_id = row.id
    resp = client.post(
        f"/api/v1/admin/rules/intervention/{rule_id}/dry-run?case_id={case_id}",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body["matched"], bool)
    assert "state" in body["detail"]["conclusions_snapshot"]


def test_dry_run_unknown_case_404(client, admin_token):
    resp = client.post(
        f"/api/v1/admin/rules/state/1/dry-run?case_id=999999",
        headers=auth_header(admin_token),
    )
    assert resp.status_code == 404
