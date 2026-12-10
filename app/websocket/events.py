"""WebSocket event types and message envelope helpers.

Every frame is a JSON object shaped as ``{"type": <str>, "data": <object>}``.
Keeping the envelope small and uniform lets clients dispatch on ``type`` without
versioning the transport itself.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

# WebSocket close codes used by the application (4000-4999 is the private range).
WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_IDLE_TIMEOUT = 4408
WS_CLOSE_INTERNAL_ERROR = 1011


class ServerEvent:
    """Event types the server may send to a client."""

    CONNECTED = "connected"
    PING = "ping"
    PONG = "pong"
    PRESENCE = "presence"
    TYPING = "typing"
    ERROR = "error"


class ClientEvent:
    """Event types the server understands from a client."""

    PING = "ping"
    PONG = "pong"
    TYPING = "typing"


def utc_timestamp() -> str:
    """Return an ISO-8601 UTC timestamp for event payloads."""
    return datetime.now(UTC).isoformat()


def envelope(event_type: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a standard ``{type, data}`` event envelope."""
    return {"type": event_type, "data": data or {}}


def presence_event(user_id: str, status: str) -> dict[str, Any]:
    """Build a presence update for ``status`` (``online`` or ``offline``)."""
    return envelope(ServerEvent.PRESENCE, {"user_id": str(user_id), "status": status})
