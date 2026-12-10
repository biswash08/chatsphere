"""Database access for message reactions."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.reactions.models import MessageReaction
from app.modules.reactions.schemas import ReactionPublic


class ReactionRepository:
    """Aggregates and mutates reaction rows."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, message_id: UUID, user_id: UUID, emoji: str) -> MessageReaction | None:
        stmt = select(MessageReaction).where(
            MessageReaction.message_id == message_id,
            MessageReaction.user_id == user_id,
            MessageReaction.emoji == emoji,
        )
        return await self.session.scalar(stmt)

    async def count(self, message_id: UUID, emoji: str) -> int:
        stmt = (
            select(func.count())
            .select_from(MessageReaction)
            .where(
                MessageReaction.message_id == message_id,
                MessageReaction.emoji == emoji,
            )
        )
        return await self.session.scalar(stmt) or 0

    async def list_for_message(self, message_id: UUID, user_id: UUID) -> list[ReactionPublic]:
        grouped = await self.list_for_messages([message_id], user_id)
        return grouped.get(message_id, [])

    async def list_for_messages(
        self, message_ids: list[UUID], user_id: UUID
    ) -> dict[UUID, list[ReactionPublic]]:
        if not message_ids:
            return {}
        stmt = (
            select(
                MessageReaction.message_id,
                MessageReaction.emoji,
                func.count(MessageReaction.id),
                func.bool_or(MessageReaction.user_id == user_id),
            )
            .where(MessageReaction.message_id.in_(message_ids))
            .group_by(MessageReaction.message_id, MessageReaction.emoji)
            .order_by(MessageReaction.emoji)
        )
        grouped: dict[UUID, list[ReactionPublic]] = {}
        for message_id, emoji, count, reacted_by_me in await self.session.execute(stmt):
            grouped.setdefault(message_id, []).append(
                ReactionPublic(emoji=emoji, count=count, reacted_by_me=bool(reacted_by_me))
            )
        return grouped

    def add(self, reaction: MessageReaction) -> None:
        self.session.add(reaction)

    async def delete(self, reaction: MessageReaction) -> None:
        await self.session.delete(reaction)

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
