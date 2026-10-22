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


# ---- 客户报告 H5 链接 token（G10：客户无账号体系，医生转发签名链接）----

REPORT_TOKEN_TTL_SECONDS = 7 * 24 * 3600
_REPORT_TOKEN_SCOPE = "report_h5"


def create_report_token(
    report_version_id: int, ttl_seconds: int = REPORT_TOKEN_TTL_SECONDS
) -> tuple[str, int]:
    """返回 (token, 有效期秒数)。绑定单个报告版本；7 天内可重复访问。

    可重复访问是业务要求（客户反复查看），失效靠到期或医生重新生成
    链接（DB 侧哈希轮换，见 report_service）。ttl_seconds 仅测试造过期态用。
    """
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "scope": _REPORT_TOKEN_SCOPE,
        "rv": report_version_id,
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM), ttl_seconds


def decode_report_token(token: str) -> int | None:
    """校验通过返回 report_version_id，否则返回 None。"""
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[_ALGORITHM])
        if payload.get("scope") != _REPORT_TOKEN_SCOPE:
            return None
        return int(payload["rv"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None
