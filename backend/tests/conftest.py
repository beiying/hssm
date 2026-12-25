"""pytest 配置：测试使用独立 schema（hssm_test），先真实执行 Alembic 迁移。"""
import os
import tempfile
from pathlib import Path


def _load_dotenv(path: Path) -> dict[str, str]:
    """轻量解析 backend/.env（环境变量优先于文件值）。"""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, val = line.partition("=")
            values[key.strip()] = val.strip()
    return values


_dotenv = _load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _env_or_dotenv(key: str) -> str | None:
    return os.environ.get(key) or _dotenv.get(key)


# 必须在导入 app 之前完成环境变量设置（app 模块导入期创建引擎）
_test_db = _env_or_dotenv("HSSM_TEST_DATABASE_URL") or _env_or_dotenv("DATABASE_URL")
if not _test_db:
    raise RuntimeError(
        "缺少测试数据库：请设置 HSSM_TEST_DATABASE_URL 或 DATABASE_URL，或在 backend/.env 提供 DATABASE_URL"
    )
os.environ["DATABASE_URL"] = _test_db
os.environ["DB_SCHEMA"] = "hssm_test"
os.environ["ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789abcdef"
os.environ.setdefault("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
os.environ["OCR_WORKER_MODE"] = "inline"  # 测试不依赖 Redis/worker 进程
os.environ["OCR_PROVIDER"] = "mock"  # 测试基线固定 mock（与 backend/.env 的引擎选择解耦；rapidocr 用例内 monkeypatch 覆盖）
os.environ["AI_WORKER_MODE"] = "inline"  # G6：AI 任务同样 inline 执行
os.environ["KNOWLEDGE_WORKER_MODE"] = "inline"  # 知识导入嵌入 inline（与 dev 的 queue 解耦）
os.environ["AI_PROVIDER"] = "local_demo"  # 测试基线固定演示 Provider（与 backend/.env 的 deepseek 解耦；deepseek 用例 mock httpx）
# Knowledge-embedding（卡 B）：嵌入基线固定 local_hash 且清空真实密钥——与 backend/.env
# 的 EMBEDDING_* 解耦，防止 dev 配置真实 Provider 后测试套件触网（真实用例用 MockTransport）
os.environ["EMBEDDING_PROVIDER"] = "local_hash"
os.environ["EMBEDDING_BASE_URL"] = ""
os.environ["EMBEDDING_MODEL"] = ""
os.environ["EMBEDDING_API_KEY"] = ""
os.environ["EMBEDDING_DIMENSION"] = "1024"
os.environ["EMBEDDING_BATCH_SIZE"] = "32"
os.environ["KNOWLEDGE_MIN_SCORE"] = "0.1"
# Knowledge-evidence-mode（卡 A）：依据模式基线固定 rule_corpus + top_k 3——与 backend/.env
# 的 AI_EVIDENCE_MODE 解耦，防止 dev 切知识模式后测试套件行为漂移（知识模式用例内 monkeypatch）
os.environ["AI_EVIDENCE_MODE"] = "rule_corpus"
os.environ["AI_KNOWLEDGE_TOP_K"] = "3"
# Langfuse 观测基线固定关闭且清空密钥——与 backend/.env 解耦，防止 pytest 触网
os.environ["LANGFUSE_ENABLED"] = "false"
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["LANGFUSE_BASE_URL"] = ""
os.environ["LANGFUSE_CAPTURE_CONTENT"] = "true"
os.environ["STORAGE_LOCAL_ROOT"] = tempfile.mkdtemp(prefix="hssm-test-storage-")

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.base import SessionLocal, engine
from app.main import app
from app.models.user import User

TEST_SCHEMA = "hssm_test"
_BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated_test_schema():
    """干净测试库验收：重建 schema 后执行真实 alembic upgrade head。"""
    with engine.connect() as conn:
        conn.execute(sa.text(f"DROP SCHEMA IF EXISTS {TEST_SCHEMA} CASCADE"))
        conn.execute(sa.text(f"CREATE SCHEMA {TEST_SCHEMA}"))
        conn.commit()
    cfg = AlembicConfig(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "migrations"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_runtime_ai_settings(migrated_test_schema):
    """运行时覆盖行会压过 conftest 钉死的 env 基线；每例结束后清空。"""
    yield
    with SessionLocal() as db:
        db.execute(sa.text("DELETE FROM runtime_settings"))
        db.commit()


def _create_user(username: str, display_name: str) -> int:
    with SessionLocal() as db:
        user = User(
            username=username,
            display_name=display_name,
            password_hash=hash_password(_password_of(username)),
            role="doctor",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def _password_of(username: str) -> str:
    return f"{username}-Passw0rd"


@pytest.fixture(scope="session")
def alice_id() -> int:
    return _create_user("alice", "安医生")


@pytest.fixture(scope="session")
def bob_id() -> int:
    return _create_user("bob", "卜管理师")


def login_token(client: TestClient, username: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": _password_of(username)},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.fixture(scope="session")
def alice_token(client, alice_id) -> str:
    return login_token(client, "alice")


@pytest.fixture(scope="session")
def bob_token(client, bob_id) -> str:
    return login_token(client, "bob")


@pytest.fixture(scope="session")
def admin_id(client) -> int:
    """Admin-console 管理员账号（role=admin，最小管理台非 RBAC）。"""
    with SessionLocal() as db:
        user = User(
            username="root_admin",
            display_name="管理员",
            password_hash=hash_password(_password_of("root_admin")),
            role="admin",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


@pytest.fixture(scope="session")
def admin_token(client, admin_id) -> str:
    return login_token(client, "root_admin")


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
