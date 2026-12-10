"""Shared async Redis client with explicit lifecycle management."""

from __future__ import annotations

from redis.asyncio import Redis, from_url

from app.core.config import get_settings

_redis: Redis | None = None


def get_redis() -> Redis:
    """Return the process-wide Redis client, creating it on first use."""
    global _redis
    if _redis is None:
        _redis = from_url(get_settings().redis_url, decode_responses=True)
    return _redis


async def close_redis() -> None:
    """Close the Redis client and release its connection pool."""
    global _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None
