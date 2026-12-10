"""Health and readiness endpoints.

* ``/health`` and ``/health/live`` are liveness probes: they only confirm the
  process is running and accepting requests.
* ``/health/ready`` is a readiness probe: it verifies dependencies (PostgreSQL
  and Redis) before reporting success, so orchestrators do not route traffic to
  an instance that cannot serve it.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import engine
from app.redis.client import get_redis

logger = get_logger(__name__)
settings = get_settings()

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness probe")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }


@router.get("/health/live", summary="Liveness probe (alias)")
async def live() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/health/ready", summary="Readiness probe")
async def ready() -> JSONResponse:
    checks: dict[str, str] = {}
    healthy = True

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001 - report as unhealthy, keep serving
        healthy = False
        checks["database"] = f"error: {type(exc).__name__}"
        logger.warning("Database readiness check failed: %s", exc)

    try:
        if await get_redis().ping():
            checks["redis"] = "ok"
        else:
            healthy = False
            checks["redis"] = "error: ping returned falsy"
    except Exception as exc:  # noqa: BLE001
        healthy = False
        checks["redis"] = f"error: {type(exc).__name__}"
        logger.warning("Redis readiness check failed: %s", exc)

    return JSONResponse(
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ok" if healthy else "unavailable", "checks": checks},
    )
