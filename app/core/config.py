"""Application configuration loaded from environment variables.

Settings are validated by Pydantic v2 and cached so the environment is parsed
only once per process. Every field can be overridden through the environment or
a local ``.env`` file, which keeps secrets out of source control.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "ChatSphere API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # Security
    secret_key: str
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    email_verification_expire_hours: int = 24
    password_reset_expire_minutes: int = 60
    ws_ticket_ttl_seconds: int = 30

    # WebSocket real-time layer
    ws_heartbeat_seconds: int = 30
    ws_idle_timeout_seconds: int = 90
    ws_pubsub_channel: str = "ws:events"

    # Media / attachments
    media_root: str = "media"
    max_upload_size_bytes: int = 10 * 1024 * 1024

    # Authentication rate limits (requests / window, per client IP)
    login_rate_limit: int = 10
    login_rate_window_seconds: int = 60
    register_rate_limit: int = 5
    register_rate_window_seconds: int = 300
    refresh_rate_limit: int = 30
    refresh_rate_window_seconds: int = 60
    password_reset_rate_limit: int = 5
    password_reset_rate_window_seconds: int = 300

    # PostgreSQL
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "chatsphere"
    postgres_password: str = "chatsphere"
    postgres_db: str = "chatsphere"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # CORS: comma-separated list of allowed origins
    cors_origins: str = "http://localhost:3000"

    @property
    def database_url(self) -> str:
        """Build the async SQLAlchemy URL for PostgreSQL (asyncpg driver)."""
        return (
            "postgresql+asyncpg://"
            f"{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        """Return CORS origins as a normalised list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
