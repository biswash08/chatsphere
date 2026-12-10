"""Redis-backed fixed-window rate limiting for sensitive endpoints."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import Request

from app.core.exceptions import RateLimitedError
from app.core.logging import get_logger
from app.redis.client import get_redis

logger = get_logger(__name__)


async def enforce_rate_limit(
    *,
    scope: str,
    identifier: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Increment the counter for a key and raise if the limit is exceeded."""
    redis = get_redis()
    key = f"ratelimit:{scope}:{identifier}"
    try:
        current = await redis.incr(key)
        if current == 1:
            await redis.expire(key, window_seconds)
        if current > limit:
            ttl = await redis.ttl(key)
            raise RateLimitedError(details={"retry_after_seconds": max(ttl, 1)})
    except RateLimitedError:
        raise
    except Exception as exc:  # noqa: BLE001 - fail open if Redis is unavailable
        logger.warning("Rate limiter unavailable, allowing request: %s", exc)


def rate_limiter(
    scope: str, limit: int, window_seconds: int
) -> Callable[[Request], Awaitable[None]]:
    """Build a FastAPI dependency that rate-limits requests per client IP."""

    async def dependency(request: Request) -> None:
        client = request.client.host if request.client else "unknown"
        await enforce_rate_limit(
            scope=scope,
            identifier=client,
            limit=limit,
            window_seconds=window_seconds,
        )

    return dependency
