"""Integration tests for the authentication API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.core.exceptions import RateLimitedError
from app.core.security import hash_token
from app.modules.auth.models import RefreshSession
from app.modules.users.models import User
from app.redis.client import get_redis
from app.redis.rate_limit import enforce_rate_limit
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

AUTH = "/api/v1/auth"
PASSWORD = "StrongPass123"
NEW_PASSWORD = "EvenStronger456"


def _payload(
    username: str = "alice", *, email: str | None = None, password: str = PASSWORD
) -> dict:
    return {
        "username": username,
        "email": email or f"{username}@example.com",
        "password": password,
    }


async def _register(
    client: AsyncClient,
    username: str = "alice",
    *,
    email: str | None = None,
    password: str = PASSWORD,
):
    return await client.post(
        f"{AUTH}/register",
        json=_payload(username, email=email, password=password),
    )


async def _login(
    client: AsyncClient,
    identifier: str,
    *,
    password: str = PASSWORD,
    device_name: str = "pytest",
):
    return await client.post(
        f"{AUTH}/login",
        json={"identifier": identifier, "password": password, "device_name": device_name},
    )


async def _register_and_login(client: AsyncClient, username: str = "alice") -> dict:
    registration = await _register(client, username)
    assert registration.status_code == 201, registration.text
    login = await _login(client, username)
    assert login.status_code == 200, login.text
    return login.json()["data"]


def _bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


async def _set_user_tokens(
    engine,
    *,
    email: str,
    token_field: str,
    expires_field: str,
    raw_token: str,
    minutes: int,
) -> None:
    async with AsyncSession(engine) as session:
        user = await session.scalar(select(User).where(User.email == email))
        assert user is not None
        setattr(user, token_field, hash_token(raw_token))
        setattr(user, expires_field, datetime.now(UTC) + timedelta(minutes=minutes))
        await session.commit()


async def test_register_creates_unverified_user(api_client: AsyncClient) -> None:
    response = await _register(api_client)

    assert response.status_code == 201
    body = response.json()
    assert body["success"] is True
    data = body["data"]
    assert data["username"] == "alice"
    assert data["email"] == "alice@example.com"
    assert data["is_verified"] is False
    assert data["is_active"] is True
    assert "hashed_password" not in data
    assert "password" not in data


async def test_register_stores_hashed_password(api_client: AsyncClient, test_engine) -> None:
    await _register(api_client)

    async with AsyncSession(test_engine) as session:
        user = await session.scalar(select(User).where(User.username == "alice"))
        assert user is not None
        assert user.hashed_password != PASSWORD
        assert user.hashed_password.startswith("$argon2")


async def test_register_rejects_duplicate_username(api_client: AsyncClient) -> None:
    await _register(api_client)

    response = await _register(api_client, "alice", email="other@example.com")

    assert response.status_code == 409
    assert response.json()["error_code"] == "CONFLICT"


async def test_register_rejects_duplicate_email(api_client: AsyncClient) -> None:
    await _register(api_client, "alice", email="shared@example.com")

    response = await _register(api_client, "bob", email="shared@example.com")

    assert response.status_code == 409


async def test_register_rejects_short_password(api_client: AsyncClient) -> None:
    response = await api_client.post(
        f"{AUTH}/register",
        json={"username": "alice", "email": "alice@example.com", "password": "short"},
    )

    assert response.status_code == 422
    assert response.json()["error_code"] == "VALIDATION_ERROR"


async def test_login_accepts_username_and_email(api_client: AsyncClient) -> None:
    await _register(api_client, "alice", email="alice@example.com")

    for identifier in ("alice", "alice@example.com"):
        response = await _login(api_client, identifier)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["token_type"] == "bearer"
        assert data["access_token"]
        assert data["refresh_token"]
        assert data["expires_in"] > 0


async def test_login_does_not_reveal_whether_account_exists(api_client: AsyncClient) -> None:
    await _register(api_client)

    wrong_password = await _login(api_client, "alice", password="WrongPass123")
    unknown_user = await _login(api_client, "nobody", password="WrongPass123")

    assert wrong_password.status_code == 401
    assert unknown_user.status_code == 401
    assert wrong_password.json()["message"] == unknown_user.json()["message"]
    assert wrong_password.json()["error_code"] == "UNAUTHENTICATED"


async def test_inactive_user_cannot_login(api_client: AsyncClient, test_engine) -> None:
    await _register(api_client)

    async with AsyncSession(test_engine) as session:
        user = await session.scalar(select(User).where(User.username == "alice"))
        assert user is not None
        user.is_active = False
        await session.commit()

    response = await _login(api_client, "alice")

    assert response.status_code == 401


async def test_me_requires_and_accepts_access_token(api_client: AsyncClient) -> None:
    tokens = await _register_and_login(api_client)

    assert (await api_client.get(f"{AUTH}/me")).status_code == 401

    response = await api_client.get(f"{AUTH}/me", headers=_bearer(tokens["access_token"]))
    assert response.status_code == 200
    assert response.json()["data"]["username"] == "alice"

    bad = await api_client.get(f"{AUTH}/me", headers=_bearer("not-a-real-token"))
    assert bad.status_code == 401


async def test_refresh_rotates_and_detects_reuse(api_client: AsyncClient) -> None:
    tokens = await _register_and_login(api_client)
    first_refresh = tokens["refresh_token"]

    rotated = await api_client.post(f"{AUTH}/refresh", json={"refresh_token": first_refresh})
    assert rotated.status_code == 200
    second_refresh = rotated.json()["data"]["refresh_token"]
    assert second_refresh != first_refresh

    reuse = await api_client.post(f"{AUTH}/refresh", json={"refresh_token": first_refresh})
    assert reuse.status_code == 401

    after_reuse = await api_client.post(f"{AUTH}/refresh", json={"refresh_token": second_refresh})
    assert after_reuse.status_code == 401


async def test_expired_refresh_token_is_rejected(api_client: AsyncClient, test_engine) -> None:
    tokens = await _register_and_login(api_client)

    async with AsyncSession(test_engine) as session:
        refresh_session = await session.scalar(
            select(RefreshSession).where(
                RefreshSession.token_hash == hash_token(tokens["refresh_token"])
            )
        )
        assert refresh_session is not None
        refresh_session.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    response = await api_client.post(
        f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]}
    )

    assert response.status_code == 401


async def test_logout_revokes_single_session(api_client: AsyncClient) -> None:
    tokens = await _register_and_login(api_client)

    logout = await api_client.post(
        f"{AUTH}/logout", json={"refresh_token": tokens["refresh_token"]}
    )
    assert logout.status_code == 204

    refresh = await api_client.post(
        f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refresh.status_code == 401


async def test_logout_all_revokes_every_session(api_client: AsyncClient) -> None:
    tokens = await _register_and_login(api_client)
    second = (await _login(api_client, "alice", device_name="second-device")).json()["data"]

    response = await api_client.post(f"{AUTH}/logout-all", headers=_bearer(tokens["access_token"]))
    assert response.status_code == 204

    for token in (tokens["refresh_token"], second["refresh_token"]):
        refresh = await api_client.post(f"{AUTH}/refresh", json={"refresh_token": token})
        assert refresh.status_code == 401


async def test_forgot_password_is_enumeration_safe(api_client: AsyncClient) -> None:
    await _register(api_client)

    existing = await api_client.post(f"{AUTH}/password/forgot", json={"email": "alice@example.com"})
    missing = await api_client.post(f"{AUTH}/password/forgot", json={"email": "nobody@example.com"})

    assert existing.status_code == 200
    assert missing.status_code == 200
    assert existing.json()["message"] == missing.json()["message"]


async def test_password_reset_flow(api_client: AsyncClient, test_engine) -> None:
    await _register(api_client)
    raw_token = "reset-token-value"
    await _set_user_tokens(
        test_engine,
        email="alice@example.com",
        token_field="password_reset_token_hash",
        expires_field="password_reset_expires_at",
        raw_token=raw_token,
        minutes=30,
    )

    response = await api_client.post(
        f"{AUTH}/password/reset",
        json={"token": raw_token, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 200

    assert (await _login(api_client, "alice", password=PASSWORD)).status_code == 401
    assert (await _login(api_client, "alice", password=NEW_PASSWORD)).status_code == 200


async def test_expired_password_reset_token_is_rejected(
    api_client: AsyncClient, test_engine
) -> None:
    await _register(api_client)
    raw_token = "expired-reset-token"
    await _set_user_tokens(
        test_engine,
        email="alice@example.com",
        token_field="password_reset_token_hash",
        expires_field="password_reset_expires_at",
        raw_token=raw_token,
        minutes=-1,
    )

    response = await api_client.post(
        f"{AUTH}/password/reset",
        json={"token": raw_token, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 400


async def test_email_verification_flow(api_client: AsyncClient, test_engine) -> None:
    await _register(api_client)
    raw_token = "verify-email-token"
    await _set_user_tokens(
        test_engine,
        email="alice@example.com",
        token_field="email_verification_token_hash",
        expires_field="email_verification_expires_at",
        raw_token=raw_token,
        minutes=60,
    )

    response = await api_client.post(f"{AUTH}/verify-email", json={"token": raw_token})
    assert response.status_code == 200

    tokens = (await _login(api_client, "alice")).json()["data"]
    me = await api_client.get(f"{AUTH}/me", headers=_bearer(tokens["access_token"]))
    assert me.json()["data"]["is_verified"] is True


async def test_ws_ticket_is_single_use_redis_entry(api_client: AsyncClient) -> None:
    tokens = await _register_and_login(api_client)
    me = await api_client.get(f"{AUTH}/me", headers=_bearer(tokens["access_token"]))

    response = await api_client.post(f"{AUTH}/ws-ticket", headers=_bearer(tokens["access_token"]))
    assert response.status_code == 200
    ticket = response.json()["data"]["ticket"]

    value = await get_redis().get(f"ws_ticket:{ticket}")
    assert value == me.json()["data"]["id"]


async def test_rate_limiter_blocks_after_limit(api_client: AsyncClient) -> None:
    identifier = f"test-{uuid.uuid4()}"
    kwargs = {
        "scope": "unit-test",
        "identifier": identifier,
        "limit": 2,
        "window_seconds": 60,
    }

    await enforce_rate_limit(**kwargs)
    await enforce_rate_limit(**kwargs)

    with pytest.raises(RateLimitedError):
        await enforce_rate_limit(**kwargs)
