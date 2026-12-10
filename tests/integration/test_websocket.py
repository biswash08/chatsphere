"""Integration tests for the real-time WebSocket layer.

These tests use Starlette's synchronous ``TestClient`` so the application
lifespan (and therefore the Redis event-bus listener) runs exactly as in
production. Tickets and presence keys are seeded through a synchronous Redis
client, while the server talks to Redis asynchronously.
"""

from __future__ import annotations

import json
import time
import uuid

import pytest
from app.core.config import get_settings
from app.main import app
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from redis import Redis

WS_PATH = "/api/v1/ws"
CHANNEL = get_settings().ws_pubsub_channel
TICKET_PATTERN = "ws_ticket:*"
PRESENCE_PATTERN = "presence:user:*"


def _clear_keys(client: Redis) -> None:
    for pattern in (TICKET_PATTERN, PRESENCE_PATTERN):
        for key in client.scan_iter(match=pattern):
            client.delete(key)


@pytest.fixture
def redis_sync():
    client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    _clear_keys(client)
    try:
        yield client
    finally:
        _clear_keys(client)
        client.close()


@pytest.fixture
def client(redis_sync):
    with TestClient(app) as test_client:
        yield test_client


def _issue_ticket(redis_sync: Redis, user_id: str) -> str:
    ticket = uuid.uuid4().hex
    redis_sync.setex(f"ws_ticket:{ticket}", 30, user_id)
    return ticket


def _receive_until(websocket, event_type: str, *, limit: int = 8) -> dict:
    for _ in range(limit):
        message = websocket.receive_json()
        if message.get("type") == event_type:
            return message
    raise AssertionError(f"Did not receive a {event_type!r} event")


def _receive_presence(websocket, user_id: str, status: str, *, limit: int = 12) -> dict:
    for _ in range(limit):
        message = websocket.receive_json()
        data = message.get("data", {})
        if (
            message.get("type") == "presence"
            and data.get("user_id") == user_id
            and data.get("status") == status
        ):
            return message
    raise AssertionError(f"Did not receive {status!r} presence for {user_id}")


def test_handshake_sends_connected_and_answers_ping(client, redis_sync) -> None:
    user_id = str(uuid.uuid4())
    ticket = _issue_ticket(redis_sync, user_id)

    with client.websocket_connect(f"{WS_PATH}?ticket={ticket}") as websocket:
        connected = _receive_until(websocket, "connected")
        assert connected["data"]["user_id"] == user_id
        assert connected["data"]["connection_id"]

        websocket.send_json({"type": "ping"})
        pong = _receive_until(websocket, "pong")
        assert "timestamp" in pong["data"]


def test_ticket_is_single_use(client, redis_sync) -> None:
    user_id = str(uuid.uuid4())
    ticket = _issue_ticket(redis_sync, user_id)

    with client.websocket_connect(f"{WS_PATH}?ticket={ticket}") as websocket:
        _receive_until(websocket, "connected")

    with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"{WS_PATH}?ticket={ticket}"):
        pass


def test_unknown_ticket_is_rejected(client) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"{WS_PATH}?ticket=does-not-exist"),
    ):
        pass


def test_unsupported_and_malformed_frames_return_errors(client, redis_sync) -> None:
    user_id = str(uuid.uuid4())
    ticket = _issue_ticket(redis_sync, user_id)

    with client.websocket_connect(f"{WS_PATH}?ticket={ticket}") as websocket:
        _receive_until(websocket, "connected")

        websocket.send_json({"type": "bogus"})
        unsupported = _receive_until(websocket, "error")
        assert "Unsupported event type" in unsupported["data"]["message"]

        websocket.send_text("not json")
        malformed = _receive_until(websocket, "error")
        assert malformed["data"]["message"] == "Invalid JSON payload."


def test_presence_online_and_offline_are_broadcast(client, redis_sync) -> None:
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())

    with client.websocket_connect(f"{WS_PATH}?ticket={_issue_ticket(redis_sync, user_a)}") as ws_a:
        _receive_until(ws_a, "connected")

        with client.websocket_connect(
            f"{WS_PATH}?ticket={_issue_ticket(redis_sync, user_b)}"
        ) as ws_b:
            _receive_until(ws_b, "connected")
            online = _receive_presence(ws_a, user_b, "online")
            assert online["data"]["status"] == "online"

            # Close inside the block so the endpoint can finish its cleanup
            # before Starlette's test client cancels the session task.
            ws_b.close()
            offline = _receive_presence(ws_a, user_b, "offline")
            assert offline["data"]["status"] == "offline"


def test_presence_is_tracked_in_redis(client, redis_sync) -> None:
    user_id = str(uuid.uuid4())
    ticket = _issue_ticket(redis_sync, user_id)
    presence_key = f"presence:user:{user_id}"

    with client.websocket_connect(f"{WS_PATH}?ticket={ticket}") as websocket:
        _receive_until(websocket, "connected")
        assert redis_sync.zcard(presence_key) == 1

        websocket.close()
        for _ in range(100):
            if redis_sync.zcard(presence_key) == 0:
                break
            time.sleep(0.02)

    assert redis_sync.zcard(presence_key) == 0


def test_targeted_event_is_delivered_to_user(client, redis_sync) -> None:
    user_id = str(uuid.uuid4())
    ticket = _issue_ticket(redis_sync, user_id)

    with client.websocket_connect(f"{WS_PATH}?ticket={ticket}") as websocket:
        _receive_until(websocket, "connected")

        redis_sync.publish(
            CHANNEL,
            json.dumps(
                {
                    "scope": "user",
                    "target": user_id,
                    "event": {"type": "message", "data": {"text": "hello"}},
                }
            ),
        )

        message = _receive_until(websocket, "message")
        assert message["data"]["text"] == "hello"


def test_broadcast_event_reaches_all_clients(client, redis_sync) -> None:
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())

    with client.websocket_connect(f"{WS_PATH}?ticket={_issue_ticket(redis_sync, user_a)}") as ws_a:
        _receive_until(ws_a, "connected")
        with client.websocket_connect(
            f"{WS_PATH}?ticket={_issue_ticket(redis_sync, user_b)}"
        ) as ws_b:
            _receive_until(ws_b, "connected")

            redis_sync.publish(
                CHANNEL,
                json.dumps(
                    {
                        "scope": "broadcast",
                        "event": {"type": "announcement", "data": {"text": "hi all"}},
                    }
                ),
            )

            for websocket in (ws_a, ws_b):
                announcement = _receive_until(websocket, "announcement")
                assert announcement["data"]["text"] == "hi all"
