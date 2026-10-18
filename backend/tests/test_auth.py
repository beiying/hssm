"""登录与鉴权测试。"""
import sqlalchemy as sa

from app.db.base import SessionLocal
from app.models.audit_log import AuditLog
from tests.conftest import auth_header, login_token


def test_login_success(client, alice_id):
    resp = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "alice-Passw0rd"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert body["user"]["username"] == "alice"
    assert "password" not in body["user"]


def test_login_wrong_password(client, alice_id):
    resp = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "wrong-password"}
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "unauthorized"


def test_login_unknown_user(client):
    resp = client.post(
        "/api/v1/auth/login", json={"username": "nobody", "password": "whatever"}
    )
    assert resp.status_code == 401


def test_login_records_audit(client, alice_id):
    client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "alice-Passw0rd"}
    )
    with SessionLocal() as db:
        row = db.execute(
            sa.select(AuditLog)
            .where(AuditLog.event_type == "login", AuditLog.user_id == alice_id)
            .limit(1)
        ).scalar_one_or_none()
    assert row is not None
    assert row.entity_type == "user"


def test_me_without_token(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


def test_me_with_invalid_token(client):
    resp = client.get("/api/v1/auth/me", headers=auth_header("not-a-jwt"))
    assert resp.status_code == 401


def test_me_with_valid_token(client, alice_token):
    resp = client.get("/api/v1/auth/me", headers=auth_header(alice_token))
    assert resp.status_code == 200
    assert resp.json()["username"] == "alice"


def test_login_token_actually_works(client, alice_id):
    token = login_token(client, "alice")
    resp = client.get("/api/v1/auth/me", headers=auth_header(token))
    assert resp.status_code == 200
