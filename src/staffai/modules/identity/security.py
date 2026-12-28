import asyncio
import hashlib
import secrets
import time
import uuid

import jwt
from pwdlib import PasswordHash

from staffai.core.config import get_settings


_password_hasher = PasswordHash.recommended()
_dummy_password_hash = _password_hasher.hash("staffai-dummy-password-not-for-authentication")


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


async def hash_password_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


def verify_password(password: str, password_hash: str | None) -> bool:
    candidate_hash = password_hash or _dummy_password_hash
    return _password_hasher.verify(password, candidate_hash) and password_hash is not None


async def verify_password_async(password: str, password_hash: str | None) -> bool:
    return await asyncio.to_thread(verify_password, password, password_hash)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_one_time_token() -> str:
    return secrets.token_urlsafe(32)


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def create_access_token(user_id: uuid.UUID) -> str:
    settings = get_settings()
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + settings.ACCESS_TOKEN_TTL_MINUTES * 60,
            "jti": str(uuid.uuid4()),
            "type": "access",
        },
        settings.JWT_SECRET.get_secret_value(),
        algorithm="HS256",
    )


def create_refresh_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    settings = get_settings()
    now = int(time.time())
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": now,
            "exp": now + settings.REFRESH_TOKEN_TTL_DAYS * 86400,
            "jti": str(uuid.uuid4()),
            "type": "refresh",
        },
        settings.JWT_SECRET.get_secret_value(),
        algorithm="HS256",
    )


def decode_token(token: str, expected_type: str) -> dict[str, object] | None:
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.JWT_SECRET.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "iat", "exp", "jti", "type"]},
        )
    except jwt.InvalidTokenError:
        return None
    if claims.get("type") != expected_type:
        return None
    return claims
