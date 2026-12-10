"""Integration tests for per-message delivery and read receipts."""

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


async def _direct(client, headers: dict, target_id: str) -> str:
    response = await client.post(
        f"{API}/conversations/direct", json={"user_id": target_id}, headers=headers
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]["id"]


async def _send(client, conversation_id: str, headers: dict) -> dict:
    response = await client.post(
        f"{API}/conversations/{conversation_id}/messages",
        json={"content": "track me"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def test_delivered_then_read_receipts(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message = await _send(api_client, conversation_id, alice_headers)

    delivered = await api_client.post(
        f"{API}/messages/{message['id']}/delivered", headers=bob_headers
    )
    assert delivered.status_code == 200, delivered.text
    payload = delivered.json()["data"]
    assert payload["user_id"] == bob_id
    assert payload["delivered_at"] is not None
    assert payload["read_at"] is None

    read = await api_client.post(f"{API}/messages/{message['id']}/read", headers=bob_headers)
    assert read.status_code == 200
    assert read.json()["data"]["read_at"] is not None

    listed = await api_client.get(f"{API}/messages/{message['id']}/receipts", headers=alice_headers)
    assert listed.status_code == 200
    receipts = listed.json()["data"]["receipts"]
    assert len(receipts) == 1
    assert receipts[0]["user_id"] == bob_id
    assert receipts[0]["username"].startswith("bob")
    assert receipts[0]["delivered_at"] is not None
    assert receipts[0]["read_at"] is not None

    repeated = await api_client.post(
        f"{API}/messages/{message['id']}/delivered", headers=bob_headers
    )
    assert repeated.status_code == 200
    assert repeated.json()["data"]["read_at"] is not None


async def test_receipts_require_membership(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message = await _send(api_client, conversation_id, alice_headers)
    _, intruder_headers = await _user(api_client, _unique("intruder"))

    delivered = await api_client.post(
        f"{API}/messages/{message['id']}/delivered", headers=intruder_headers
    )
    assert delivered.status_code == 404

    read = await api_client.post(f"{API}/messages/{message['id']}/read", headers=intruder_headers)
    assert read.status_code == 404

    listed = await api_client.get(
        f"{API}/messages/{message['id']}/receipts", headers=intruder_headers
    )
    assert listed.status_code == 404


async def test_receipt_for_unknown_message_is_404(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))

    response = await api_client.post(f"{API}/messages/{uuid.uuid4()}/read", headers=alice_headers)
    assert response.status_code == 404
