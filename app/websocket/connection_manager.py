"""In-process registry of live WebSocket connections.

The manager only knows about sockets attached to *this* process. Cross-instance
delivery is handled by :mod:`app.websocket.event_bus`, which feeds remote events
into these local connections.
"""

from __future__ import annotations

import asyncio

from fastapi import WebSocket

from app.core.logging import get_logger

logger = get_logger(__name__)


class ConnectionManager:
    """Tracks WebSocket connections per user and fans out messages locally."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def register(self, user_id: str, websocket: WebSocket) -> None:
        """Accept the handshake and track the socket under ``user_id``."""
        await websocket.accept()
        async with self._lock:
            self._connections.setdefault(str(user_id), set()).add(websocket)

    async def unregister(self, user_id: str, websocket: WebSocket) -> int:
        """Stop tracking a socket and return the remaining local connections."""
        async with self._lock:
            sockets = self._connections.get(str(user_id))
            if sockets is not None:
                sockets.discard(websocket)
                if not sockets:
                    self._connections.pop(str(user_id), None)
            return len(self._connections.get(str(user_id), ()))

    def connection_count(self, user_id: str) -> int:
        """Return the number of local connections for a user."""
        return len(self._connections.get(str(user_id), ()))

    def online_user_ids(self) -> set[str]:
        """Return the ids of users with at least one local connection."""
        return set(self._connections)

    async def send_to_user(self, user_id: str, message: dict) -> int:
        """Send ``message`` to every local socket of a user; return the count sent."""
        async with self._lock:
            sockets = list(self._connections.get(str(user_id), ()))
        return await self._send_many(str(user_id), sockets, message)

    async def broadcast(self, message: dict) -> int:
        """Send ``message`` to every local socket; return the count sent."""
        async with self._lock:
            recipients = [
                (user_id, websocket)
                for user_id, sockets in self._connections.items()
                for websocket in sockets
            ]
        sent = 0
        for user_id, websocket in recipients:
            if await self._send_one(user_id, websocket, message):
                sent += 1
        return sent

    async def _send_many(self, user_id: str, sockets: list[WebSocket], message: dict) -> int:
        results = await asyncio.gather(
            *(self._send_one(user_id, websocket, message) for websocket in sockets)
        )
        return sum(1 for sent in results if sent)

    async def _send_one(self, user_id: str, websocket: WebSocket, message: dict) -> bool:
        try:
            await websocket.send_json(message)
            return True
        except Exception as exc:  # noqa: BLE001 - drop sockets that can no longer receive
            logger.debug("Dropping dead socket for user %s: %s", user_id, exc)
            await self.unregister(user_id, websocket)
            return False


manager = ConnectionManager()
