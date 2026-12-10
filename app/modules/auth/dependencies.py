"""Dependency wiring for the authentication module."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.modules.auth.service import AuthService
from app.services.email_service import EmailService, get_email_service


def get_auth_service(
    db: AsyncSession = Depends(get_db),
    email_service: EmailService = Depends(get_email_service),
) -> AuthService:
    """Provide an :class:`AuthService` bound to the request session."""
    return AuthService(db, email_service=email_service)
