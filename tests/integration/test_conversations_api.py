"""Integration tests for conversations and membership."""

from __future__ import annotations

import uuid
from uuid import UUID

from app.modules.blocks.models import UserBlock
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


async def _direct(client, headers: dict, target_id: str):
    return await client.post(
        f"{API}/conversations/direct", json={"user_id": target_id}, headers=headers
    )


async def _group(client, headers: dict, name: str, member_ids: list[str]):
    return await client.post(
        f"{API}/conversations/groups",
        json={"name": name, "member_ids": member_ids},
        headers=headers,
    )


async def test_direct_conversation_is_idempotent(api_client) -> None:
    alice = _unique("alice")
    bob = _unique("bob")
    alice_id, alice_headers = await _user(api_client, alice)
    bob_id, bob_headers = await _user(api_client, bob)

    first = await _direct(api_client, alice_headers, bob_id)
    assert first.status_code == 201, first.text
    detail = first.json()["data"]
    assert detail["type"] == "direct"
    assert {member["username"] for member in detail["members"]} == {alice, bob}
    conversation_id = detail["id"]

    again = await _direct(api_client, alice_headers, bob_id)
    assert again.status_code == 200
    assert again.json()["data"]["id"] == conversation_id

    reverse = await _direct(api_client, bob_headers, alice_id)
    assert reverse.status_code == 200
    assert reverse.json()["data"]["id"] == conversation_id


async def test_direct_conversation_with_self_is_rejected(api_client) -> None:
    alice_id, alice_headers = await _user(api_client, _unique("alice"))

    response = await _direct(api_client, alice_headers, alice_id)

    assert response.status_code == 400
    assert response.json()["error_code"] == "BAD_REQUEST"


async def test_blocked_users_cannot_start_direct(api_client, test_engine) -> None:
    alice_id, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))

    async with AsyncSession(test_engine) as session:
        session.add(UserBlock(blocker_id=UUID(alice_id), blocked_id=UUID(bob_id)))
        await session.commit()

    response = await _direct(api_client, alice_headers, bob_id)

    assert response.status_code == 403
    assert response.json()["error_code"] == "FORBIDDEN"


async def test_group_creation_and_admin_permissions(api_client) -> None:
    alice = _unique("alice")
    bob = _unique("bob")
    carol = _unique("carol")
    dave = _unique("dave")

    _, alice_headers = await _user(api_client, alice)
    bob_id, bob_headers = await _user(api_client, bob)
    carol_id, _ = await _user(api_client, carol)
    dave_id, _ = await _user(api_client, dave)

    created = await _group(api_client, alice_headers, "Project X", [bob_id, carol_id])
    assert created.status_code == 201, created.text
    detail = created.json()["data"]
    conversation_id = detail["id"]
    assert len(detail["members"]) == 3
    roles = {member["username"]: member["role"] for member in detail["members"]}
    assert roles[alice] == "owner"
    assert roles[bob] == "member"

    forbidden = await api_client.post(
        f"{API}/conversations/{conversation_id}/members",
        json={"user_id": dave_id},
        headers=bob_headers,
    )
    assert forbidden.status_code == 403

    added = await api_client.post(
        f"{API}/conversations/{conversation_id}/members",
        json={"user_id": dave_id},
        headers=alice_headers,
    )
    assert added.status_code == 200, added.text
    assert len(added.json()["data"]["members"]) == 4

    renamed = await api_client.patch(
        f"{API}/conversations/{conversation_id}",
        json={"name": "Project Y"},
        headers=alice_headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["name"] == "Project Y"


async def test_member_can_leave_but_owner_must_transfer(api_client) -> None:
    alice = _unique("alice")
    bob = _unique("bob")
    alice_id, alice_headers = await _user(api_client, alice)
    bob_id, bob_headers = await _user(api_client, bob)

    created = await _group(api_client, alice_headers, "Leaving", [bob_id])
    conversation_id = created.json()["data"]["id"]

    owner_leave = await api_client.delete(
        f"{API}/conversations/{conversation_id}/members/{alice_id}",
        headers=alice_headers,
    )
    assert owner_leave.status_code == 403

    member_leave = await api_client.delete(
        f"{API}/conversations/{conversation_id}/members/{bob_id}",
        headers=bob_headers,
    )
    assert member_leave.status_code == 204

    after = await api_client.get(f"{API}/conversations/{conversation_id}", headers=alice_headers)
    assert after.status_code == 200
    assert len(after.json()["data"]["members"]) == 1


async def test_list_conversations_includes_titles_and_members(api_client) -> None:
    alice = _unique("alice")
    bob = _unique("bob")
    carol = _unique("carol")
    _, alice_headers = await _user(api_client, alice)
    bob_id, _ = await _user(api_client, bob)
    carol_id, _ = await _user(api_client, carol)

    await _direct(api_client, alice_headers, bob_id)
    await _group(api_client, alice_headers, "Squad", [carol_id])

    response = await api_client.get(f"{API}/conversations", headers=alice_headers)
    assert response.status_code == 200
    items = response.json()["data"]
    assert len(items) == 2

    by_type = {item["type"]: item for item in items}
    assert by_type["direct"]["title"] == bob
    assert by_type["direct"]["member_count"] == 2
    assert by_type["group"]["title"] == "Squad"
    assert by_type["group"]["member_count"] == 2
    assert by_type["direct"]["unread_count"] == 0


async def test_non_member_cannot_view_conversation(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, _ = await _user(api_client, _unique("bob"))
    _, intruder_headers = await _user(api_client, _unique("intruder"))

    created = await _direct(api_client, alice_headers, bob_id)
    conversation_id = created.json()["data"]["id"]

    response = await api_client.get(
        f"{API}/conversations/{conversation_id}", headers=intruder_headers
    )

    assert response.status_code == 404
