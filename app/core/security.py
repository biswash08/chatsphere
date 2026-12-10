"""Low-level security primitives: password hashing, tokens and JWTs.

Password hashing uses Argon2id through ``pwdlib``. Access tokens are signed
JWTs (HS256); refresh tokens are opaque random strings whose SHA-256 hashes are
stored in the database so a leaked database does not expose usable tokens.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.exceptions import UnauthenticatedError

ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"

_password_hash = PasswordHash.recommended()

# A valid Argon2 hash used to keep login timing roughly constant when a user
# does not exist (mitigates user enumeration through response timing).
_DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$3wAU1ff9pffAuikXbc7J/A"
    "$kVvYTL0TN+yrzaJG7RhnJygF0y27rhfLA4W3Tevfeik"
)


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored hash."""
    try:
        return _password_hash.verify(password, hashed_password)
    except Exception:  # noqa: BLE001 - malformed hashes must fail closed
        return False


def verify_dummy_password(password: str) -> None:
    """Perform a throwaway verification to equalise timing for unknown users."""
    with suppress(Exception):
        _password_hash.verify(password, _DUMMY_PASSWORD_HASH)


def generate_opaque_token(nbytes: int = 48) -> str:
    """Generate a URL-safe random token suitable for refresh/reset links."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest of a bearer token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID) -> tuple[str, int]:
    """Create a signed access token, returning it with its lifetime in seconds."""
    settings = get_settings()
    now = datetime.now(UTC)
    expires_in = settings.access_token_expire_minutes * 60
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an access token, raising on any problem."""
    settings = get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise UnauthenticatedError("Invalid or expired access token.") from exc

    if payload.get("type") != ACCESS_TOKEN_TYPE:
        raise UnauthenticatedError("Invalid access token.")
    return payload
