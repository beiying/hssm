"""分析案例 CRUD 与越权测试。"""
from datetime import date

from tests.conftest import auth_header
from tests.test_customers import _create_customer


def _create_case(client, token, customer_id: int, **overrides) -> dict:
    payload = {"customer_id": customer_id, "name": "2026 年度体检分析"}
    payload.update(overrides)
    resp = client.post("/api/v1/cases", json=payload, headers=auth_header(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_case_and_read_back(client, alice_token):
    customer = _create_customer(client, alice_token, name="案例客户甲")
    case = _create_case(client, alice_token, customer["id"], name="首次分析")

    assert case["customer_id"] == customer["id"]
    assert case["status"] == "created"
    assert case["case_date"] == date.today().isoformat()

    resp = client.get(f"/api/v1/cases/{case['id']}", headers=auth_header(alice_token))
    assert resp.status_code == 200
    assert resp.json()["name"] == "首次分析"

    # 客户案例数联动 + 按客户过滤列表
    resp = client.get(
        "/api/v1/customers", headers=auth_header(alice_token)
    )
    target = [c for c in resp.json()["items"] if c["id"] == customer["id"]]
    assert target and target[0]["case_count"] == 1

    resp = client.get(
        "/api/v1/cases",
        params={"customer_id": customer["id"]},
        headers=auth_header(alice_token),
    )
    assert resp.json()["total"] == 1


def test_case_date_defaults_to_today(client, alice_token):
    customer = _create_customer(client, alice_token, name="默认日期客户")
    case = _create_case(client, alice_token, customer["id"])
    assert case["case_date"] == date.today().isoformat()


def test_case_requires_name(client, alice_token):
    customer = _create_customer(client, alice_token, name="校验客户")
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": customer["id"], "name": ""},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422


def test_create_case_for_foreign_customer_denied(client, alice_token, bob_token):
    alice_customer = _create_customer(client, alice_token, name="安医生的私有客户")
    resp = client.post(
        "/api/v1/cases",
        json={"customer_id": alice_customer["id"], "name": "越权案例"},
        headers=auth_header(bob_token),
    )
    assert resp.status_code == 404


def test_cross_user_case_access_denied(client, alice_token, bob_token):
    customer = _create_customer(client, alice_token, name="案例隔离客户")
    case = _create_case(client, alice_token, customer["id"], name="安医生的案例")
    resp = client.get(f"/api/v1/cases/{case['id']}", headers=auth_header(bob_token))
    assert resp.status_code == 404


def test_unauthenticated_cannot_list_cases(client):
    resp = client.get("/api/v1/cases")
    assert resp.status_code == 401
