"""ChatSphere API application entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import __version__
from app.core.config import get_settings
from app.core.exception_handlers import register_exception_handlers
from app.core.health import router as health_router
from app.core.logging import configure_logging, get_logger
from app.database.session import engine
from app.modules.auth.routes import router as auth_router
from app.modules.blocks.routes import router as blocks_router
from app.modules.conversations.routes import router as conversations_router
from app.modules.media.routes import router as media_router
from app.modules.messages.routes import router as messages_router
from app.modules.notifications.routes import router as notifications_router
from app.modules.reactions.routes import router as reactions_router
from app.modules.receipts.routes import router as receipts_router
from app.redis.client import close_redis, get_redis
from app.websocket.container import event_bus
from app.websocket.routes import router as websocket_router

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Manage startup and shutdown of shared infrastructure."""
    logger.info(
        "Starting %s v%s (env=%s)",
        settings.app_name,
        settings.app_version,
        settings.app_env,
    )

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        logger.info("PostgreSQL connection established")
    except Exception as exc:  # noqa: BLE001 - do not crash on optional startup check
        logger.warning("PostgreSQL not reachable at startup: %s", exc)

    try:
        if await get_redis().ping():
            logger.info("Redis connection established")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis not reachable at startup: %s", exc)

    await event_bus.start()

    yield

    await event_bus.stop()
    await close_redis()
    await engine.dispose()
    logger.info("Shutdown complete")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Real-time messaging backend built with FastAPI.",
    debug=settings.debug,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)
app.include_router(health_router)
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(conversations_router, prefix=settings.api_v1_prefix)
app.include_router(messages_router, prefix=settings.api_v1_prefix)
app.include_router(reactions_router, prefix=settings.api_v1_prefix)
app.include_router(media_router, prefix=settings.api_v1_prefix)
app.include_router(notifications_router, prefix=settings.api_v1_prefix)
app.include_router(receipts_router, prefix=settings.api_v1_prefix)
app.include_router(blocks_router, prefix=settings.api_v1_prefix)
app.include_router(websocket_router, prefix=settings.api_v1_prefix)


@app.get("/", tags=["root"])
async def root() -> dict[str, object]:
    """Root endpoint confirming the API is running."""
    return {
        "success": True,
        "message": f"{settings.app_name} is running",
        "data": {
            "name": settings.app_name,
            "version": __version__,
            "environment": settings.app_env,
            "docs": "/docs",
            "health": "/health",
        },
    }
