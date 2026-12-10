"""Database access for per-message receipts."""

from __future__ import annotations

from uuid import UUID

from app.modules.messages.models import MessageReceipt
from app.modules.users.models import User
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class ReceiptRepository:
    """Reads and writes per-message delivery/read state."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, message_id: UUID, user_id: UUID) -> MessageReceipt | None:
        stmt = select(MessageReceipt).where(
            MessageReceipt.message_id == message_id,
            MessageReceipt.user_id == user_id,
        )
        return await self.session.scalar(stmt)

    async def list_for_message(self, message_id: UUID) -> list[tuple[MessageReceipt, User]]:
        stmt = (
            select(MessageReceipt, User)
            .join(User, User.id == MessageReceipt.user_id)
            .where(MessageReceipt.message_id == message_id)
            .order_by(User.username, User.id)
        )
        return list((await self.session.execute(stmt)).all())

    def add(self, receipt: MessageReceipt) -> None:
        self.session.add(receipt)

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
