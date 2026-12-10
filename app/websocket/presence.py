"""Redis-backed presence tracking.

Each user owns a sorted set ``presence:user:<id>`` whose members are connection
ids and whose scores are expiry timestamps. Heartbeats refresh the score, so a
crashed instance naturally expires its stale entries. A user is online while the
set holds at least one unexpired connection, which keeps presence accurate across
multiple API instances.
"""

from __future__ import annotations

import time

from app.redis.client import get_redis

PRESENCE_KEY_PREFIX = "presence:user:"


def _key(user_id: str) -> str:
    return f"{PRESENCE_KEY_PREFIX}{user_id}"


class PresenceService:
    """Tracks live WebSocket connections per user in Redis."""

    async def register(self, user_id: str, connection_id: str, *, ttl_seconds: int) -> bool:
        """Register a connection and report whether the user was previously offline."""
        redis = get_redis()
        key = _key(user_id)
        now = time.time()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, "-inf", now)
            pipe.zcard(key)
            pipe.zadd(key, {connection_id: now + ttl_seconds})
            pipe.expire(key, ttl_seconds * 2)
            results = await pipe.execute()
        return results[1] == 0

    async def refresh(self, user_id: str, connection_id: str, *, ttl_seconds: int) -> None:
        """Extend the expiry of a live connection (called on each heartbeat)."""
        redis = get_redis()
        key = _key(user_id)
        now = time.time()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.zadd(key, {connection_id: now + ttl_seconds}, xx=True)
            pipe.expire(key, ttl_seconds * 2)
            await pipe.execute()

    async def unregister(self, user_id: str, connection_id: str) -> bool:
        """Remove a connection and report whether the user is now fully offline."""
        redis = get_redis()
        key = _key(user_id)
        now = time.time()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.zrem(key, connection_id)
            pipe.zremrangebyscore(key, "-inf", now)
            pipe.zcard(key)
            results = await pipe.execute()
        if results[2] == 0:
            await redis.delete(key)
            return True
        return False

    async def is_online(self, user_id: str) -> bool:
        """Return whether the user currently has at least one live connection."""
        redis = get_redis()
        key = _key(user_id)
        await redis.zremrangebyscore(key, "-inf", time.time())
        return await redis.zcard(key) > 0

    async def connection_count(self, user_id: str) -> int:
        """Return the number of live connections for a user."""
        redis = get_redis()
        key = _key(user_id)
        await redis.zremrangebyscore(key, "-inf", time.time())
        return await redis.zcard(key)
