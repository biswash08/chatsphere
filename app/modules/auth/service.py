"""Authentication business logic.

Coordinates password hashing, JWT issuance, refresh-token rotation and one-time
token flows. Routes stay thin and delegate here; database access is isolated in
:class:`AuthRepository`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import BadRequestError, ConflictError, UnauthenticatedError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_dummy_password,
    verify_password,
)
from app.modules.auth.models import RefreshSession
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    LoginRequest,
    RegisterRequest,
    TokenPair,
    WsTicketResponse,
)
from app.modules.users.models import User
from app.redis.client import get_redis
from app.services.email_service import EmailService, get_email_service

logger = get_logger(__name__)
settings = get_settings()

WS_TICKET_PREFIX = "ws_ticket:"


def _now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    """Use-cases for registration, login, sessions and account recovery."""

    def __init__(
        self,
        session,
        *,
        repository: AuthRepository | None = None,
        email_service: EmailService | None = None,
    ) -> None:
        self.session = session
        self.repo = repository or AuthRepository(session)
        self.email = email_service or get_email_service()

    # ------------------------------------------------------------------ register
    async def register(self, data: RegisterRequest) -> User:
        username = data.username.strip().lower()
        email = str(data.email).strip().lower()

        existing = await self.repo.get_user_by_identifier(username)
        if existing is None:
            existing = await self.repo.get_user_by_email(email)
        if existing is not None:
            raise ConflictError("Registration could not be completed.")

        user = User(
            username=username,
            email=email,
            hashed_password=hash_password(data.password),
            full_name=data.full_name,
        )
        self.repo.add_user(user)
        try:
            await self.repo.flush()
        except IntegrityError as exc:
            await self.repo.rollback()
            raise ConflictError("Registration could not be completed.") from exc

        verification_token = self._issue_verification_token(user)
        await self.repo.commit()
        await self._safe_send_verification(user, verification_token)
        return user

    # --------------------------------------------------------------------- login
    async def login(self, data: LoginRequest) -> TokenPair:
        identifier = data.identifier.strip().lower()
        user = await self.repo.get_user_by_identifier(identifier)

        if user is None:
            verify_dummy_password(data.password)
            raise UnauthenticatedError("Invalid credentials.")
        if not verify_password(data.password, user.hashed_password):
            raise UnauthenticatedError("Invalid credentials.")
        if not user.is_active:
            raise UnauthenticatedError("Invalid credentials.")

        tokens = await self._create_token_pair(user, device_name=data.device_name)
        await self.repo.commit()
        return tokens

    # ------------------------------------------------------------------- refresh
    async def refresh(self, refresh_token: str) -> TokenPair:
        token_hash = hash_token(refresh_token)
        refresh_session = await self.repo.get_session_by_hash(token_hash, for_update=True)
        now = _now()

        if refresh_session is None:
            raise UnauthenticatedError("Invalid refresh token.")

        # Reuse of an already-revoked token implies theft or tampering: revoke
        # every session for the user and reject the request.
        if refresh_session.revoked_at is not None:
            await self.repo.revoke_all_sessions(refresh_session.user_id)
            await self.repo.commit()
            raise UnauthenticatedError("Refresh token has been revoked.")

        if refresh_session.expires_at <= now:
            raise UnauthenticatedError("Refresh token has expired.")

        user = await self.repo.get_user_by_id(refresh_session.user_id)
        if user is None or not user.is_active:
            raise UnauthenticatedError("Authentication failed.")

        refresh_session.revoked_at = now
        tokens = await self._create_token_pair(user, device_name=refresh_session.device_name)
        await self.repo.commit()
        return tokens

    # -------------------------------------------------------------------- logout
    async def logout(self, refresh_token: str) -> None:
        refresh_session = await self.repo.get_session_by_hash(hash_token(refresh_token))
        if refresh_session is not None and refresh_session.revoked_at is None:
            refresh_session.revoked_at = _now()
            await self.repo.commit()

    async def logout_all(self, user: User) -> None:
        await self.repo.revoke_all_sessions(user.id)
        await self.repo.commit()

    # --------------------------------------------------------- password recovery
    async def forgot_password(self, email: str) -> None:
        user = await self.repo.get_user_by_email(email.strip().lower())
        if user is None or not user.is_active:
            # Do not reveal whether the account exists.
            return

        token = generate_opaque_token()
        user.password_reset_token_hash = hash_token(token)
        user.password_reset_expires_at = _now() + timedelta(
            minutes=settings.password_reset_expire_minutes
        )
        await self.repo.commit()
        await self._safe_send_password_reset(user, token)

    async def reset_password(self, token: str, new_password: str) -> None:
        user = await self.repo.get_user_by_reset_hash(hash_token(token))
        now = _now()
        if (
            user is None
            or user.password_reset_expires_at is None
            or user.password_reset_expires_at <= now
        ):
            raise BadRequestError("Invalid or expired password reset token.")

        user.hashed_password = hash_password(new_password)
        user.password_reset_token_hash = None
        user.password_reset_expires_at = None
        await self.repo.revoke_all_sessions(user.id)
        await self.repo.commit()

    # ------------------------------------------------------------ email verify
    async def verify_email(self, token: str) -> None:
        user = await self.repo.get_user_by_verification_hash(hash_token(token))
        now = _now()
        if (
            user is None
            or user.email_verification_expires_at is None
            or user.email_verification_expires_at <= now
        ):
            raise BadRequestError("Invalid or expired verification token.")

        user.is_verified = True
        user.email_verification_token_hash = None
        user.email_verification_expires_at = None
        await self.repo.commit()

    # -------------------------------------------------------------- ws tickets
    async def issue_ws_ticket(self, user: User) -> WsTicketResponse:
        ticket = generate_opaque_token(32)
        await get_redis().setex(
            f"{WS_TICKET_PREFIX}{ticket}",
            settings.ws_ticket_ttl_seconds,
            str(user.id),
        )
        return WsTicketResponse(ticket=ticket, expires_in=settings.ws_ticket_ttl_seconds)

    # ------------------------------------------------------------------ helpers
    def _issue_verification_token(self, user: User) -> str:
        token = generate_opaque_token()
        user.email_verification_token_hash = hash_token(token)
        user.email_verification_expires_at = _now() + timedelta(
            hours=settings.email_verification_expire_hours
        )
        return token

    async def _create_token_pair(self, user: User, *, device_name: str | None) -> TokenPair:
        refresh_token = generate_opaque_token()
        refresh_session = RefreshSession(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            device_name=device_name,
            expires_at=_now() + timedelta(days=settings.refresh_token_expire_days),
        )
        self.repo.add_session(refresh_session)
        await self.repo.flush()

        access_token, expires_in = create_access_token(user.id)
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
        )

    async def _safe_send_verification(self, user: User, token: str) -> None:
        try:
            await self.email.send_verification_email(
                email=user.email, username=user.username, token=token
            )
        except Exception as exc:  # noqa: BLE001 - email failure must not fail signup
            logger.warning("Failed to send verification email: %s", exc)

    async def _safe_send_password_reset(self, user: User, token: str) -> None:
        try:
            await self.email.send_password_reset_email(
                email=user.email, username=user.username, token=token
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to send password reset email: %s", exc)
