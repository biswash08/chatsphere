"""Tests for typing indicators over HTTP and WebSocket."""

from __future__ import annotations

import uuid
from uuid import UUID

import pytest
from app.core.config import get_settings
from app.main import app
from app.websocket import routes as ws_routes
from fastapi.testclient import TestClient

from redis import Redis

API = "/api/v1"
WS_PATH = "/api/v1/ws"
PASSWORD = "StrongPass123"
TICKET_PATTERN = "ws_ticket:*"
PRESENCE_PATTERN = "presence:user:*"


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


async def test_typing_endpoint_requires_membership(api_client) -> None:
    _, alice_headers = await _user(api_client, _unique("alice"))
    bob_id, bob_headers = await _user(api_client, _unique("bob"))
    conversation_id = await _direct(api_client, alice_headers, bob_id)

    started = await api_client.post(
        f"{API}/conversations/{conversation_id}/typing",
        json={"is_typing": True},
        headers=alice_headers,
    )
    assert started.status_code == 204

    stopped = await api_client.post(
        f"{API}/conversations/{conversation_id}/typing",
        json={"is_typing": False},
        headers=bob_headers,
    )
    assert stopped.status_code == 204

    _, intruder_headers = await _user(api_client, _unique("intruder"))
    forbidden = await api_client.post(
        f"{API}/conversations/{conversation_id}/typing",
        json={"is_typing": True},
        headers=intruder_headers,
    )
    assert forbidden.status_code == 404


class _FakeSession:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc_info) -> bool:
        return False


class _FakeConversationRepository:
    def __init__(self, member_ids: list[UUID]) -> None:
        self.member_ids = member_ids

    async def get_member(self, conversation_id, user_id):
        return object()

    async def list_member_ids(self, conversation_id):
        return self.member_ids


@pytest.fixture
def redis_sync():
    client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    for pattern in (TICKET_PATTERN, PRESENCE_PATTERN):
        for key in client.scan_iter(match=pattern):
            client.delete(key)
    try:
        yield client
    finally:
        for pattern in (TICKET_PATTERN, PRESENCE_PATTERN):
            for key in client.scan_iter(match=pattern):
                client.delete(key)
        client.close()


@pytest.fixture
def client(redis_sync):
    with TestClient(app) as test_client:
        yield test_client


def _issue_ticket(redis_sync: Redis, user_id: str) -> str:
    ticket = uuid.uuid4().hex
    redis_sync.setex(f"ws_ticket:{ticket}", 30, user_id)
    return ticket


def _receive_until(websocket, event_type: str, *, limit: int = 12) -> dict:
    for _ in range(limit):
        message = websocket.receive_json()
        if message.get("type") == event_type:
            return message
    raise AssertionError(f"Did not receive a {event_type!r} event")


def test_typing_frame_is_relayed_to_other_members(client, redis_sync, monkeypatch) -> None:
    alice = str(uuid.uuid4())
    bob = str(uuid.uuid4())
    conversation_id = str(uuid.uuid4())

    monkeypatch.setattr(ws_routes, "AsyncSessionLocal", lambda: _FakeSession())
    monkeypatch.setattr(
        ws_routes,
        "ConversationRepository",
        lambda session: _FakeConversationRepository([UUID(alice), UUID(bob)]),
    )

    with client.websocket_connect(f"{WS_PATH}?ticket={_issue_ticket(redis_sync, alice)}") as ws_a:
        _receive_until(ws_a, "connected")
        with client.websocket_connect(f"{WS_PATH}?ticket={_issue_ticket(redis_sync, bob)}") as ws_b:
            _receive_until(ws_b, "connected")

            ws_a.send_json(
                {
                    "type": "typing",
                    "data": {"conversation_id": conversation_id, "is_typing": True},
                }
            )

            event = _receive_until(ws_b, "typing")
            assert event["data"] == {
                "conversation_id": conversation_id,
                "user_id": alice,
                "is_typing": True,
            }


def test_typing_frame_validation_errors(client, redis_sync, monkeypatch) -> None:
    user_id = str(uuid.uuid4())
    monkeypatch.setattr(ws_routes, "AsyncSessionLocal", lambda: _FakeSession())
    monkeypatch.setattr(
        ws_routes,
        "ConversationRepository",
        lambda session: _FakeConversationRepository([UUID(user_id)]),
    )

    with client.websocket_connect(
        f"{WS_PATH}?ticket={_issue_ticket(redis_sync, user_id)}"
    ) as websocket:
        _receive_until(websocket, "connected")

        websocket.send_json({"type": "typing", "data": {"conversation_id": str(uuid.uuid4())}})
        error = _receive_until(websocket, "error")
        assert "is_typing" in error["data"]["message"]

        websocket.send_json(
            {"type": "typing", "data": {"conversation_id": "not-a-uuid", "is_typing": True}}
        )
        invalid = _receive_until(websocket, "error")
        assert "conversation id" in invalid["data"]["message"]
