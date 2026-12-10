"""Integration tests for conversation message search."""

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


async def _send(client, conversation_id: str, headers: dict, content: str) -> dict:
    response = await client.post(
        f"{API}/conversations/{conversation_id}/messages",
        json={"content": content},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def test_search_matches_content_case_insensitively(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    await _send(api_client, conversation_id, alice_headers, "Hello World")
    await _send(api_client, conversation_id, alice_headers, "unrelated")
    third = await _send(api_client, conversation_id, bob_headers, "hello again")

    found = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages/search",
        params={"q": "HELLO"},
        headers=bob_headers,
    )
    assert found.status_code == 200, found.text
    body = found.json()["data"]
    assert [item["content"] for item in body["items"]] == ["hello again", "Hello World"]
    assert body["items"][0]["id"] == third["id"]
    assert body["next_cursor"] is None
    assert body["has_more"] is False

    empty = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages/search",
        params={"q": "no-such-text"},
        headers=bob_headers,
    )
    assert empty.json()["data"]["items"] == []

    first_page = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages/search",
        params={"q": "hello", "limit": 1},
        headers=bob_headers,
    )
    page = first_page.json()["data"]
    assert [item["content"] for item in page["items"]] == ["hello again"]
    assert page["has_more"] is True
    assert page["next_cursor"] == third["id"]

    second_page = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages/search",
        params={"q": "hello", "limit": 1, "before": page["next_cursor"]},
        headers=bob_headers,
    )
    older = second_page.json()["data"]
    assert [item["content"] for item in older["items"]] == ["Hello World"]
    assert older["has_more"] is False


async def test_search_ignores_deleted_messages(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message = await _send(api_client, conversation_id, alice_headers, "temporary note")

    await api_client.delete(f"{API}/messages/{message['id']}", headers=alice_headers)

    found = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages/search",
        params={"q": "temporary"},
        headers=bob_headers,
    )
    assert found.json()["data"]["items"] == []


async def test_search_requires_membership(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    await _send(api_client, conversation_id, alice_headers, "secret plan")
    _, intruder_headers = await _user(api_client, _unique("intruder"))

    response = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages/search",
        params={"q": "secret"},
        headers=intruder_headers,
    )
    assert response.status_code == 404
