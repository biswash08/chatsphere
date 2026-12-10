"""WebSocket endpoint with single-use ticket authentication.

Clients first obtain a ticket from ``POST /api/v1/auth/ws-ticket`` (authenticated
with their access token), then connect to ``/api/v1/ws?ticket=<ticket>``. The
ticket is consumed atomically from Redis so it cannot be replayed.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import suppress
from typing import Any

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import AsyncSessionLocal
from app.modules.conversations.repository import ConversationRepository
from app.redis.client import get_redis
from app.websocket.connection_manager import manager
from app.websocket.container import event_bus, presence
from app.websocket.events import (
    WS_CLOSE_IDLE_TIMEOUT,
    WS_CLOSE_INTERNAL_ERROR,
    WS_CLOSE_UNAUTHORIZED,
    ClientEvent,
    ServerEvent,
    envelope,
    presence_event,
    utc_timestamp,
)

logger = get_logger(__name__)
settings = get_settings()

router = APIRouter(tags=["WebSocket"])

TICKET_KEY_PREFIX = "ws_ticket:"


async def _consume_ticket(ticket: str) -> str | None:
    """Atomically fetch and delete a WebSocket ticket, returning its user id."""
    try:
        return await get_redis().getdel(f"{TICKET_KEY_PREFIX}{ticket}")
    except Exception as exc:  # noqa: BLE001 - treat Redis errors as auth failure
        logger.warning("Unable to consume WebSocket ticket: %s", exc)
        return None


async def _register_presence(user_id: str, connection_id: str) -> bool:
    try:
        return await presence.register(
            user_id, connection_id, ttl_seconds=settings.ws_idle_timeout_seconds
        )
    except Exception as exc:  # noqa: BLE001 - presence is best-effort
        logger.warning("Unable to register presence: %s", exc)
        return False


async def _unregister_presence(user_id: str, connection_id: str) -> bool:
    try:
        return await presence.unregister(user_id, connection_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Unable to unregister presence: %s", exc)
        return False


async def _close(websocket: WebSocket, code: int) -> None:
    with suppress(Exception):
        await websocket.close(code=code)


async def _heartbeat(websocket: WebSocket, user_id: str, connection_id: str) -> None:
    """Refresh presence and emit a server ping on a fixed cadence."""
    while True:
        await asyncio.sleep(settings.ws_heartbeat_seconds)
        try:
            await presence.refresh(
                user_id, connection_id, ttl_seconds=settings.ws_idle_timeout_seconds
            )
            await websocket.send_json(envelope(ServerEvent.PING, {"timestamp": utc_timestamp()}))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - socket or Redis gone; stop the heartbeat
            await _close(websocket, WS_CLOSE_INTERNAL_ERROR)
            return


def _handle_client_message(raw: str) -> dict[str, Any] | None:
    """Translate a client frame into an optional reply envelope."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return envelope(ServerEvent.ERROR, {"message": "Invalid JSON payload."})
    if not isinstance(payload, dict):
        return envelope(ServerEvent.ERROR, {"message": "Payload must be a JSON object."})

    event_type = payload.get("type")
    if event_type == ClientEvent.PING:
        return envelope(ServerEvent.PONG, {"timestamp": utc_timestamp()})
    if event_type == ClientEvent.PONG:
        return None
    return envelope(
        ServerEvent.ERROR,
        {"message": f"Unsupported event type: {event_type!r}."},
    )


async def _send(websocket: WebSocket, message: dict[str, Any]) -> None:
    with suppress(Exception):
        await websocket.send_json(message)


async def _handle_typing(websocket: WebSocket, user_id: str, data: Any) -> None:
    """Relay a typing indicator to the other members of a conversation."""
    if not isinstance(data, dict):
        await _send(
            websocket,
            envelope(ServerEvent.ERROR, {"message": "Typing data must be an object."}),
        )
        return
    is_typing = data.get("is_typing")
    if not isinstance(is_typing, bool):
        await _send(
            websocket,
            envelope(
                ServerEvent.ERROR,
                {"message": "is_typing must be a boolean."},
            ),
        )
        return
    try:
        conversation_id = uuid.UUID(str(data.get("conversation_id")))
        user_uuid = uuid.UUID(user_id)
    except (ValueError, TypeError, AttributeError):
        await _send(
            websocket,
            envelope(ServerEvent.ERROR, {"message": "Invalid conversation id."}),
        )
        return

    async with AsyncSessionLocal() as session:
        repo = ConversationRepository(session)
        if await repo.get_member(conversation_id, user_uuid) is None:
            await _send(
                websocket,
                envelope(ServerEvent.ERROR, {"message": "Conversation not found."}),
            )
            return
        member_ids = await repo.list_member_ids(conversation_id)

    event = envelope(
        ServerEvent.TYPING,
        {
            "conversation_id": str(conversation_id),
            "user_id": user_id,
            "is_typing": is_typing,
        },
    )
    for member_id in member_ids:
        if str(member_id) != user_id:
            await event_bus.publish_to_user(str(member_id), event)


async def _handle_client_message(websocket: WebSocket, user_id: str, raw: str) -> None:
    """Dispatch one client frame, replying or broadcasting as appropriate."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        await _send(
            websocket,
            envelope(ServerEvent.ERROR, {"message": "Invalid JSON payload."}),
        )
        return
    if not isinstance(payload, dict):
        await _send(
            websocket,
            envelope(ServerEvent.ERROR, {"message": "Payload must be a JSON object."}),
        )
        return

    event_type = payload.get("type")
    if event_type == ClientEvent.PING:
        await _send(websocket, envelope(ServerEvent.PONG, {"timestamp": utc_timestamp()}))
    elif event_type == ClientEvent.PONG:
        return
    elif event_type == ClientEvent.TYPING:
        await _handle_typing(websocket, user_id, payload.get("data"))
    else:
        await _send(
            websocket,
            envelope(
                ServerEvent.ERROR,
                {"message": f"Unsupported event type: {event_type!r}."},
            ),
        )


async def _receive_loop(websocket: WebSocket, user_id: str) -> None:
    while True:
        try:
            raw = await asyncio.wait_for(
                websocket.receive_text(), timeout=settings.ws_idle_timeout_seconds
            )
        except TimeoutError:
            await _close(websocket, WS_CLOSE_IDLE_TIMEOUT)
            return
        except WebSocketDisconnect:
            return

        try:
            await _handle_client_message(websocket, user_id, raw)
        except Exception:  # noqa: BLE001 - socket closed or backing store failed
            return


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    ticket: str = Query(min_length=1, max_length=512),
) -> None:
    """Authenticate, register the connection and run its message loop."""
    user_id = await _consume_ticket(ticket)
    if user_id is None:
        await _close(websocket, WS_CLOSE_UNAUTHORIZED)
        return

    connection_id = str(uuid.uuid4())
    await manager.register(user_id, websocket)
    became_online = await _register_presence(user_id, connection_id)

    try:
        await websocket.send_json(
            envelope(
                ServerEvent.CONNECTED,
                {
                    "user_id": user_id,
                    "connection_id": connection_id,
                },
            )
        )
        if became_online:
            await event_bus.broadcast(presence_event(user_id, "online"))
    except Exception:  # noqa: BLE001 - client vanished during the handshake
        await manager.unregister(user_id, websocket)
        await _unregister_presence(user_id, connection_id)
        return

    heartbeat = asyncio.create_task(
        _heartbeat(websocket, user_id, connection_id),
        name=f"ws-heartbeat-{connection_id}",
    )
    try:
        await _receive_loop(websocket, user_id)
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat
        await manager.unregister(user_id, websocket)
        if await _unregister_presence(user_id, connection_id):
            await event_bus.broadcast(presence_event(user_id, "offline"))
