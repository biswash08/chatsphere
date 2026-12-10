"""Business logic for blocking and unblocking users."""

from __future__ import annotations

from uuid import UUID

from app.core.exceptions import BadRequestError, NotFoundError
from app.modules.blocks.models import UserBlock
from app.modules.blocks.repository import BlockRepository
from app.modules.blocks.schemas import BlockedUserPublic
from app.modules.users.models import User


def _block_public(block: UserBlock, user: User) -> BlockedUserPublic:
    return BlockedUserPublic(
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        blocked_at=block.created_at,
    )


class BlockService:
    """Use-cases for the caller's block list."""

    def __init__(self, session, *, repository: BlockRepository | None = None) -> None:
        self.session = session
        self.repo = repository or BlockRepository(session)

    async def block(self, blocker_id: UUID, blocked_id: UUID) -> tuple[BlockedUserPublic, bool]:
        if blocker_id == blocked_id:
            raise BadRequestError("You cannot block yourself.")

        target = await self.session.get(User, blocked_id)
        if target is None or not target.is_active:
            raise NotFoundError("User not found.")

        existing = await self.repo.get(blocker_id, blocked_id)
        if existing is not None:
            return _block_public(existing, target), False

        block = UserBlock(blocker_id=blocker_id, blocked_id=blocked_id)
        self.repo.add(block)
        await self.repo.commit()
        return _block_public(block, target), True

    async def unblock(self, blocker_id: UUID, blocked_id: UUID) -> None:
        existing = await self.repo.get(blocker_id, blocked_id)
        if existing is not None:
            await self.repo.delete(existing)
            await self.repo.commit()

    async def list(self, blocker_id: UUID) -> list[BlockedUserPublic]:
        rows = await self.repo.list_for_user(blocker_id)
        return [_block_public(block, user) for block, user in rows]
