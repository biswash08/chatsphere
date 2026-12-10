"""Database access for user blocks."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.blocks.models import UserBlock
from app.modules.users.models import User


class BlockRepository:
    """Reads and mutates directed block relationships."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, blocker_id: UUID, blocked_id: UUID) -> UserBlock | None:
        stmt = select(UserBlock).where(
            UserBlock.blocker_id == blocker_id,
            UserBlock.blocked_id == blocked_id,
        )
        return await self.session.scalar(stmt)

    async def list_for_user(self, blocker_id: UUID) -> list[tuple[UserBlock, User]]:
        stmt = (
            select(UserBlock, User)
            .join(User, User.id == UserBlock.blocked_id)
            .where(UserBlock.blocker_id == blocker_id)
            .order_by(UserBlock.created_at.desc(), UserBlock.id.desc())
        )
        return list((await self.session.execute(stmt)).all())

    def add(self, block: UserBlock) -> None:
        self.session.add(block)

    async def delete(self, block: UserBlock) -> None:
        await self.session.delete(block)

    async def commit(self) -> None:
        await self.session.commit()
