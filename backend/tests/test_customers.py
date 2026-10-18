"""客户 CRUD 与数据隔离测试。"""
from tests.conftest import auth_header


def _create_customer(client, token, **overrides) -> dict:
    payload = {"name": "测试客户", "gender": "female", "phone": "13800000000"}
    payload.update(overrides)
    resp = client.post(
        "/api/v1/customers", json=payload, headers=auth_header(token)
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_and_get_customer(client, alice_token):
    created = _create_customer(client, alice_token, name="王女士")
    assert created["name"] == "王女士"
    assert created["gender"] == "female"
    assert created["case_count"] == 0

    resp = client.get(
        f"/api/v1/customers/{created['id']}", headers=auth_header(alice_token)
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "王女士"
    assert resp.json()["id"] == created["id"]


def test_create_customer_requires_name(client, alice_token):
    resp = client.post(
        "/api/v1/customers", json={"gender": "male"}, headers=auth_header(alice_token)
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "validation_error"
    assert body["details"][0]["field"] == "name"


def test_create_customer_invalid_gender(client, alice_token):
    resp = client.post(
        "/api/v1/customers",
        json={"name": "某人", "gender": "unknown-gender"},
        headers=auth_header(alice_token),
    )
    assert resp.status_code == 422


def test_unauthenticated_cannot_create_customer(client):
    resp = client.post("/api/v1/customers", json={"name": "未登录"})
    assert resp.status_code == 401


def test_list_scoped_to_owner(client, alice_token, bob_token):
    _create_customer(client, alice_token, name="安医生的客户")
    resp = client.get("/api/v1/customers", headers=auth_header(bob_token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 0
    assert body["items"] == []


def test_cross_user_customer_access_denied(client, alice_token, bob_token):
    created = _create_customer(client, alice_token, name="隔离验证客户")
    resp = client.get(
        f"/api/v1/customers/{created['id']}", headers=auth_header(bob_token)
    )
    assert resp.status_code == 404


def test_list_search_by_name(client, alice_token):
    _create_customer(client, alice_token, name="张三丰")
    _create_customer(client, alice_token, name="李四")
    resp = client.get(
        "/api/v1/customers", params={"search": "张三"}, headers=auth_header(alice_token)
    )
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "张三丰"
