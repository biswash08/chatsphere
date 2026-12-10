"""Integration tests for blocking and unblocking users."""

from __future__ import annotations

import uuid

API = "/api/v1"
PASSWORD = "StrongPass123"


def _unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


async def _user(client, username: str) -> tuple[str, dict[str, str]]:
    registration = await client.post(
        f"{API}/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": PASSWORD,
        },
    )
    assert registration.status_code == 201, registration.text
    user_id = registration.json()["data"]["id"]

    login = await client.post(
        f"{API}/auth/login",
        json={"identifier": username, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return user_id, {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


async def test_block_list_unblock_flow(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))

    blocked = await api_client.post(f"{API}/blocks/{bob_id}", headers=alice_headers)
    assert blocked.status_code == 201, blocked.text
    assert blocked.json()["data"]["user_id"] == bob_id

    repeated = await api_client.post(f"{API}/blocks/{bob_id}", headers=alice_headers)
    assert repeated.status_code == 200

    listed = await api_client.get(f"{API}/blocks", headers=alice_headers)
    assert [item["user_id"] for item in listed.json()["data"]] == [bob_id]

    reverse = await api_client.get(f"{API}/blocks", headers=bob_headers)
    assert reverse.json()["data"] == []

    unblocked = await api_client.delete(f"{API}/blocks/{bob_id}", headers=alice_headers)
    assert unblocked.status_code == 204

    after = await api_client.get(f"{API}/blocks", headers=alice_headers)
    assert after.json()["data"] == []


async def test_cannot_block_self_or_unknown_user(api_client) -> None:
    alice_id, alice_headers = await _user(api_client, _unique("alice"))

    self_block = await api_client.post(f"{API}/blocks/{alice_id}", headers=alice_headers)
    assert self_block.status_code == 400

    missing = await api_client.post(f"{API}/blocks/{uuid.uuid4()}", headers=alice_headers)
    assert missing.status_code == 404


async def test_blocking_prevents_new_direct_conversations(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))

    await api_client.post(f"{API}/blocks/{bob_id}", headers=alice_headers)

    blocked = await api_client.post(
        f"{API}/conversations/direct", json={"user_id": bob_id}, headers=alice_headers
    )
    assert blocked.status_code == 403
