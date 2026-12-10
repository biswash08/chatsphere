"""Redis pub/sub bridge for cross-instance WebSocket delivery.

HTTP handlers and background workers publish an envelope on a Redis channel; every
API instance runs a listener that forwards matching events to its *local*
connections. Envelope shape::

    {"scope": "user", "target": "<user id>", "event": {"type": ..., "data": ...}}
    {"scope": "broadcast", "event": {"type": ..., "data": ...}}

The listener reconnects automatically if Redis drops, so a transient outage does
not permanently disable real-time delivery.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress
from typing import Any

from app.core.logging import get_logger
from app.redis.client import get_redis
from app.websocket.connection_manager import ConnectionManager, manager

logger = get_logger(__name__)

RECONNECT_DELAY_SECONDS = 2


class EventBus:
    """Publishes events to Redis and dispatches them to local connections."""

    def __init__(
        self,
        *,
        channel: str,
        connection_manager: ConnectionManager | None = None,
    ) -> None:
        self.channel = channel
        self.manager = connection_manager or manager
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Begin listening for events in the background."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="ws-event-bus")

    async def stop(self) -> None:
        """Stop the listener and release the pub/sub connection."""
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def publish_to_user(self, user_id: str, event: dict[str, Any]) -> None:
        """Deliver ``event`` to every instance holding connections for a user."""
        await self._publish({"scope": "user", "target": str(user_id), "event": event})

    async def broadcast(self, event: dict[str, Any]) -> None:
        """Deliver ``event`` to every connected client on every instance."""
        await self._publish({"scope": "broadcast", "event": event})

    async def _publish(self, message: dict[str, Any]) -> None:
        try:
            await get_redis().publish(self.channel, json.dumps(message))
        except Exception as exc:  # noqa: BLE001 - never fail a request over fan-out
            logger.warning("Failed to publish WebSocket event: %s", exc)

    async def _run(self) -> None:
        while True:
            try:
                await self._listen()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - Redis may be restarting
                logger.warning("WebSocket event bus disconnected: %s", exc)
                await asyncio.sleep(RECONNECT_DELAY_SECONDS)

    async def _listen(self) -> None:
        pubsub = get_redis().pubsub()
        try:
            await pubsub.subscribe(self.channel)
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                await self._dispatch(message.get("data"))
        finally:
            with suppress(Exception):
                await pubsub.aclose()

    async def _dispatch(self, raw: Any) -> None:
        try:
            payload = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            logger.debug("Ignoring malformed WebSocket event: %r", raw)
            return
        if not isinstance(payload, dict):
            return

        event = payload.get("event")
        if not isinstance(event, dict):
            return

        scope = payload.get("scope", "broadcast")
        if scope == "user":
            target = payload.get("target")
            if target is None:
                return
            await self.manager.send_to_user(str(target), event)
        elif scope == "broadcast":
            await self.manager.broadcast(event)
