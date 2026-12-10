"""Integration tests for message reactions."""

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


async def _message(client, conversation_id: str, headers: dict) -> str:
    response = await client.post(
        f"{API}/conversations/{conversation_id}/messages",
        json={"content": "react to me"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


async def test_add_list_and_remove_reaction(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message_id = await _message(api_client, conversation_id, alice_headers)

    first = await api_client.post(
        f"{API}/messages/{message_id}/reactions",
        json={"emoji": "👍"},
        headers=alice_headers,
    )
    assert first.status_code == 201, first.text
    assert first.json()["data"] == {"emoji": "👍", "count": 1, "reacted_by_me": True}

    repeated = await api_client.post(
        f"{API}/messages/{message_id}/reactions",
        json={"emoji": "👍"},
        headers=alice_headers,
    )
    assert repeated.status_code == 200
    assert repeated.json()["data"]["count"] == 1

    other = await api_client.post(
        f"{API}/messages/{message_id}/reactions",
        json={"emoji": "👍"},
        headers=bob_headers,
    )
    assert other.status_code == 201
    assert other.json()["data"]["count"] == 2

    listed = await api_client.get(f"{API}/messages/{message_id}/reactions", headers=alice_headers)
    assert listed.status_code == 200
    assert listed.json()["data"] == [{"emoji": "👍", "count": 2, "reacted_by_me": True}]

    removed = await api_client.delete(
        f"{API}/messages/{message_id}/reactions",
        params={"emoji": "👍"},
        headers=alice_headers,
    )
    assert removed.status_code == 204

    after = await api_client.get(f"{API}/messages/{message_id}/reactions", headers=alice_headers)
    assert after.json()["data"] == [{"emoji": "👍", "count": 1, "reacted_by_me": False}]


async def test_reactions_appear_in_message_history(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message_id = await _message(api_client, conversation_id, alice_headers)

    await api_client.post(
        f"{API}/messages/{message_id}/reactions",
        json={"emoji": "🎉"},
        headers=bob_headers,
    )

    history = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages", headers=alice_headers
    )
    item = history.json()["data"]["items"][0]
    assert item["reactions"] == [{"emoji": "🎉", "count": 1, "reacted_by_me": False}]


async def test_non_member_cannot_react(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message_id = await _message(api_client, conversation_id, alice_headers)
    _, intruder_headers = await _user(api_client, _unique("intruder"))

    response = await api_client.post(
        f"{API}/messages/{message_id}/reactions",
        json={"emoji": "👀"},
        headers=intruder_headers,
    )
    assert response.status_code == 404
