"""Email delivery service.

In development the token is logged instead of being sent. Real SMTP/provider
integration is introduced in the notifications phase; this service boundary lets
callers send verification and password-reset emails without knowing the
transport.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()


class EmailService:
    """Sends transactional emails. Override in tests to capture messages."""

    async def send_verification_email(self, *, email: str, username: str, token: str) -> None:
        self._deliver("verification", email, token)

    async def send_password_reset_email(self, *, email: str, username: str, token: str) -> None:
        self._deliver("password-reset", email, token)

    def _deliver(self, purpose: str, email: str, token: str) -> None:
        if settings.debug:
            logger.info("Development %s email to %s (token: %s)", purpose, email, token)
        else:
            logger.info("%s email queued for %s", purpose, email)


_email_service = EmailService()


def get_email_service() -> EmailService:
    """FastAPI dependency returning the shared email service."""
    return _email_service
