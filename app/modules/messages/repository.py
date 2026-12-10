"""Database access for messages."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.messages.models import Message


class MessageRepository:
    """Concentrates queries used by the messaging module."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_message(self, message_id: UUID) -> Message | None:
        return await self.session.get(Message, message_id)

    async def list_messages(
        self, conversation_id: UUID, *, before: Message | None, limit: int
    ) -> list[Message]:
        """Return up to ``limit + 1`` messages older than ``before``, newest first."""
        stmt = select(Message).where(
            Message.conversation_id == conversation_id,
            Message.deleted_at.is_(None),
        )
        if before is not None:
            stmt = stmt.where(
                tuple_(Message.created_at, Message.id) < (before.created_at, before.id)
            )
        stmt = stmt.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1)
        return list(await self.session.scalars(stmt))

    async def search_messages(
        self,
        conversation_id: UUID,
        query: str,
        *,
        before: Message | None,
        limit: int,
    ) -> list[Message]:
        """Case-insensitive substring search over live message content."""
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = select(Message).where(
            Message.conversation_id == conversation_id,
            Message.deleted_at.is_(None),
            Message.content.ilike(f"%{escaped}%", escape="\\"),
        )
        if before is not None:
            stmt = stmt.where(
                tuple_(Message.created_at, Message.id) < (before.created_at, before.id)
            )
        stmt = stmt.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1)
        return list(await self.session.scalars(stmt))

    def add_message(self, message: Message) -> None:
        self.session.add(message)

    async def flush(self) -> None:
        await self.session.flush()

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
