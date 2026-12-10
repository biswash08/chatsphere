"""Integration tests for messages, pagination and read state."""

from __future__ import annotations

import asyncio
import uuid
from uuid import UUID

from app.modules.blocks.models import UserBlock
from app.modules.messages.models import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    return user_id, headers


async def _direct(client, headers: dict, target_id: str) -> str:
    response = await client.post(
        f"{API}/conversations/direct", json={"user_id": target_id}, headers=headers
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]["id"]


async def _send(client, conversation_id: str, headers: dict, content: str, **extra):
    return await client.post(
        f"{API}/conversations/{conversation_id}/messages",
        json={"content": content, **extra},
        headers=headers,
    )


async def _pair(client) -> tuple[dict, dict, str]:
    _, alice_headers = await _user(client, _unique("alice"))
    bob_id, bob_headers = await _user(client, _unique("bob"))
    conversation_id = await _direct(client, alice_headers, bob_id)
    return alice_headers, bob_headers, conversation_id


async def test_send_and_paginate_messages(api_client) -> None:
    alice_headers, bob_headers, conversation_id = await _pair(api_client)

    first = await _send(api_client, conversation_id, alice_headers, "hello one")
    second = await _send(api_client, conversation_id, alice_headers, "hello two")
    third = await _send(api_client, conversation_id, bob_headers, "reply")
    assert first.status_code == 201
    assert second.status_code == 201
    assert third.status_code == 201

    page_one = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages",
        params={"limit": 2},
        headers=bob_headers,
    )
    assert page_one.status_code == 200
    body = page_one.json()["data"]
    assert [item["content"] for item in body["items"]] == ["reply", "hello two"]
    assert body["has_more"] is True
    assert body["next_cursor"] == second.json()["data"]["id"]

    page_two = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages",
        params={"limit": 2, "before": body["next_cursor"]},
        headers=bob_headers,
    )
    assert page_two.status_code == 200
    body_two = page_two.json()["data"]
    assert [item["content"] for item in body_two["items"]] == ["hello one"]
    assert body_two["has_more"] is False
    assert body_two["next_cursor"] is None


async def test_send_requires_membership(api_client) -> None:
    alice_headers, _, conversation_id = await _pair(api_client)
    _, intruder_headers = await _user(api_client, _unique("intruder"))

    response = await _send(api_client, conversation_id, intruder_headers, "sneaky")

    assert response.status_code == 404


async def test_blocked_user_cannot_send_direct_message(api_client, test_engine) -> None:
    alice_id, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    async with AsyncSession(test_engine) as session:
        session.add(UserBlock(blocker_id=UUID(alice_id), blocked_id=UUID(bob_id)))
        await session.commit()

    response = await _send(api_client, conversation_id, bob_headers, "hello?")

    assert response.status_code == 403


async def test_edit_own_message_only(api_client) -> None:
    alice_headers, bob_headers, conversation_id = await _pair(api_client)
    sent = await _send(api_client, conversation_id, alice_headers, "original")
    message_id = sent.json()["data"]["id"]

    edited = await api_client.patch(
        f"{API}/messages/{message_id}",
        json={"content": "edited"},
        headers=alice_headers,
    )
    assert edited.status_code == 200
    assert edited.json()["data"]["content"] == "edited"
    assert edited.json()["data"]["edited_at"] is not None

    forbidden = await api_client.patch(
        f"{API}/messages/{message_id}",
        json={"content": "hijacked"},
        headers=bob_headers,
    )
    assert forbidden.status_code == 403


async def test_delete_soft_deletes_message(api_client, test_engine) -> None:
    alice_headers, bob_headers, conversation_id = await _pair(api_client)
    sent = await _send(api_client, conversation_id, alice_headers, "to delete")
    message_id = sent.json()["data"]["id"]

    forbidden = await api_client.delete(f"{API}/messages/{message_id}", headers=bob_headers)
    assert forbidden.status_code == 403

    deleted = await api_client.delete(f"{API}/messages/{message_id}", headers=alice_headers)
    assert deleted.status_code == 204

    history = await api_client.get(
        f"{API}/conversations/{conversation_id}/messages", headers=bob_headers
    )
    assert history.json()["data"]["items"] == []

    async with AsyncSession(test_engine) as session:
        message = await session.scalar(select(Message).where(Message.id == UUID(message_id)))
        assert message is not None
        assert message.deleted_at is not None
        assert message.content == ""


async def test_mark_read_clears_unread_count(api_client) -> None:
    alice_headers, bob_headers, conversation_id = await _pair(api_client)

    await _send(api_client, conversation_id, alice_headers, "one")
    second = await _send(api_client, conversation_id, alice_headers, "two")
    last_id = second.json()["data"]["id"]

    before = await api_client.get(f"{API}/conversations", headers=bob_headers)
    direct = next(item for item in before.json()["data"] if item["id"] == conversation_id)
    assert direct["unread_count"] == 2

    marked = await api_client.post(
        f"{API}/conversations/{conversation_id}/read",
        json={"last_message_id": last_id},
        headers=bob_headers,
    )
    assert marked.status_code == 200
    assert marked.json()["data"]["unread_count"] == 0
    assert marked.json()["data"]["last_read_message_id"] == last_id

    await asyncio.sleep(0.01)
    await _send(api_client, conversation_id, alice_headers, "three")

    after = await api_client.get(f"{API}/conversations", headers=bob_headers)
    direct_after = next(item for item in after.json()["data"] if item["id"] == conversation_id)
    assert direct_after["unread_count"] == 1


async def test_reply_to_message_from_other_conversation_is_rejected(
    api_client,
) -> None:
    alice_headers, _, first_conversation = await _pair(api_client)
    carol_id, _ = await _user(api_client, _unique("carol"))
    second_conversation = await _direct(api_client, alice_headers, carol_id)

    sent = await _send(api_client, first_conversation, alice_headers, "context")
    foreign_message_id = sent.json()["data"]["id"]

    response = await _send(
        api_client,
        second_conversation,
        alice_headers,
        "wrong reply",
        reply_to_id=foreign_message_id,
    )

    assert response.status_code == 400
