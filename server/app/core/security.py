import secrets
from datetime import timedelta
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.utils.time import utc_now

_settings = get_settings()
_pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _pwd_context.verify(password, hashed)


def _create_token(subject: str, expires_delta: timedelta, token_type: str) -> str:
    now = utc_now()
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    # Add a random jti for refresh tokens to guarantee uniqueness even if iat timestamps match
    if token_type == "refresh":  # pragma: no cover - trivial branch
        payload["jti"] = secrets.token_hex(8)
    return jwt.encode(payload, _settings.jwt_secret_key, algorithm=_settings.jwt_algorithm)


def create_access_token(subject: str) -> str:
    expires_delta = timedelta(minutes=_settings.jwt_access_token_expires_minutes)
    return _create_token(subject, expires_delta, "access")


def create_refresh_token(subject: str) -> str:
    expires_delta = timedelta(days=_settings.jwt_refresh_token_expires_days)
    return _create_token(subject, expires_delta, "refresh")


def decode_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, _settings.jwt_secret_key, algorithms=[_settings.jwt_algorithm])
    except JWTError as exc:  # pragma: no cover - jose raises various subclasses
        raise ValueError("Invalid token") from exc
