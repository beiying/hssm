"""密码哈希（bcrypt）与 JWT 签发/校验。"""
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings

_ALGORITHM = "HS256"


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: int) -> tuple[str, int]:
    """返回 (token, 有效期秒数)。"""
    settings = get_settings()
    expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + expires_delta,
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> int | None:
    """校验通过返回 user_id，否则返回 None。"""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[_ALGORITHM])
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


# ---- 文件预览短时效 token（G3：iframe 无 Authorization 头，用一次性签名 URL）----

FILE_TOKEN_TTL_SECONDS = 300
_FILE_TOKEN_SCOPE = "file_content"


def create_file_token(file_id: int, user_id: int) -> tuple[str, int]:
    """返回 (token, 有效期秒数)。短时效 + 绑定单个文件，防重放与越权。"""
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "scope": _FILE_TOKEN_SCOPE,
        "file_id": file_id,
        "iat": now,
        "exp": now + timedelta(seconds=FILE_TOKEN_TTL_SECONDS),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM), FILE_TOKEN_TTL_SECONDS


def decode_file_token(token: str) -> tuple[int, int] | None:
    """校验通过返回 (user_id, file_id)，否则返回 None。"""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[_ALGORITHM])
        if payload.get("scope") != _FILE_TOKEN_SCOPE:
            return None
        return int(payload["sub"]), int(payload["file_id"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None
