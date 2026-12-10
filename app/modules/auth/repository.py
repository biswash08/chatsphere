"""Database access for the authentication module."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import RefreshSession
from app.modules.users.models import User


class AuthRepository:
    """Concentrates all database queries used by authentication."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_user_by_id(self, user_id: UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def get_user_by_identifier(self, identifier: str) -> User | None:
        stmt = select(User).where(or_(User.username == identifier, User.email == identifier))
        return await self.session.scalar(stmt)

    async def get_user_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))

    async def get_user_by_verification_hash(self, token_hash: str) -> User | None:
        return await self.session.scalar(
            select(User).where(User.email_verification_token_hash == token_hash)
        )

    async def get_user_by_reset_hash(self, token_hash: str) -> User | None:
        return await self.session.scalar(
            select(User).where(User.password_reset_token_hash == token_hash)
        )

    def add_user(self, user: User) -> None:
        self.session.add(user)

    def add_session(self, refresh_session: RefreshSession) -> None:
        self.session.add(refresh_session)

    async def get_session_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> RefreshSession | None:
        stmt = select(RefreshSession).where(RefreshSession.token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        return await self.session.scalar(stmt)

    async def revoke_all_sessions(
        self, user_id: UUID, *, except_session_id: UUID | None = None
    ) -> None:
        stmt = update(RefreshSession).where(
            RefreshSession.user_id == user_id,
            RefreshSession.revoked_at.is_(None),
        )
        if except_session_id is not None:
            stmt = stmt.where(RefreshSession.id != except_session_id)
        await self.session.execute(stmt.values(revoked_at=datetime.now(UTC)))

    async def flush(self) -> None:
        await self.session.flush()

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
