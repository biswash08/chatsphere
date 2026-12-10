"""Process-wide singletons for the WebSocket layer."""

from __future__ import annotations

from app.core.config import get_settings
from app.websocket.connection_manager import manager
from app.websocket.event_bus import EventBus
from app.websocket.presence import PresenceService

event_bus = EventBus(
    channel=get_settings().ws_pubsub_channel,
    connection_manager=manager,
)
presence = PresenceService()
