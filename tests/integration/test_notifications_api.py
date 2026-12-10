"""Integration tests for in-app notifications."""

from __future__ import annotations

import uuid

from app.modules.conversations.models import ConversationMember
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


async def test_message_notification_lifecycle(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)
    message = await _send(api_client, conversation_id, alice_headers, "ping bob")

    inbox = await api_client.get(f"{API}/notifications", headers=bob_headers)
    assert inbox.status_code == 200
    body = inbox.json()["data"]
    assert body["total"] == 1
    assert body["unread_count"] == 1
    notification = body["items"][0]
    assert notification["type"] == "message"
    assert notification["is_read"] is False
    assert notification["payload"] == {
        "conversation_id": conversation_id,
        "message_id": message["id"],
    }

    sender_inbox = await api_client.get(f"{API}/notifications", headers=alice_headers)
    assert sender_inbox.json()["data"]["total"] == 0

    marked = await api_client.post(
        f"{API}/notifications/{notification['id']}/read", headers=bob_headers
    )
    assert marked.status_code == 204

    after = await api_client.get(f"{API}/notifications", headers=bob_headers)
    assert after.json()["data"]["unread_count"] == 0
    assert after.json()["data"]["items"][0]["is_read"] is True

    unread_only = await api_client.get(
        f"{API}/notifications", params={"unread_only": True}, headers=bob_headers
    )
    assert unread_only.json()["data"]["total"] == 0


async def test_mark_all_notifications_read(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    await _send(api_client, conversation_id, alice_headers, "one")
    await _send(api_client, conversation_id, alice_headers, "two")

    inbox = await api_client.get(f"{API}/notifications", headers=bob_headers)
    assert inbox.json()["data"]["unread_count"] == 2

    marked = await api_client.post(f"{API}/notifications/read-all", headers=bob_headers)
    assert marked.status_code == 204

    after = await api_client.get(f"{API}/notifications", headers=bob_headers)
    assert after.json()["data"]["unread_count"] == 0
    assert after.json()["data"]["total"] == 2
    assert all(item["is_read"] for item in after.json()["data"]["items"])


async def test_mentions_are_typed_separately(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_username = _unique("bob")
    bob_id, bob_headers = await _user(api_client, bob_username)
    carol_id, carol_headers = await _user(api_client, _unique("carol"))

    created = await api_client.post(
        f"{API}/conversations/groups",
        json={"name": "Team", "member_ids": [bob_id, carol_id]},
        headers=alice_headers,
    )
    assert created.status_code == 201, created.text
    conversation_id = created.json()["data"]["id"]

    await _send(api_client, conversation_id, alice_headers, f"@{bob_username} look here")

    bob_inbox = await api_client.get(f"{API}/notifications", headers=bob_headers)
    bob_items = bob_inbox.json()["data"]["items"]
    assert len(bob_items) == 1
    assert bob_items[0]["type"] == "mention"

    carol_inbox = await api_client.get(f"{API}/notifications", headers=carol_headers)
    carol_items = carol_inbox.json()["data"]["items"]
    assert len(carol_items) == 1
    assert carol_items[0]["type"] == "message"


async def test_muted_members_receive_only_mentions(api_client, test_engine) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_username = _unique("bob")
    bob_id, bob_headers = await _user(api_client, bob_username)
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    async with AsyncSession(test_engine) as session:
        member = await session.scalar(
            select(ConversationMember).where(
                ConversationMember.conversation_id == uuid.UUID(conversation_id),
                ConversationMember.user_id == uuid.UUID(bob_id),
            )
        )
        assert member is not None
        member.is_muted = True
        await session.commit()

    await _send(api_client, conversation_id, alice_headers, "silent update")
    muted_inbox = await api_client.get(f"{API}/notifications", headers=bob_headers)
    assert muted_inbox.json()["data"]["total"] == 0

    await _send(api_client, conversation_id, alice_headers, f"@{bob_username} urgent")
    mentioned_inbox = await api_client.get(f"{API}/notifications", headers=bob_headers)
    items = mentioned_inbox.json()["data"]["items"]
    assert len(items) == 1
    assert items[0]["type"] == "mention"
