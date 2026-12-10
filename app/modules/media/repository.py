"""Database access for attachments."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.media.models import Attachment


class AttachmentRepository:
    """Queries and persists attachment metadata rows."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_attachment(self, attachment_id: UUID) -> Attachment | None:
        return await self.session.get(Attachment, attachment_id)

    async def list_for_message(self, message_id: UUID) -> list[Attachment]:
        return (await self.list_for_messages([message_id])).get(message_id, [])

    async def list_for_messages(self, message_ids: list[UUID]) -> dict[UUID, list[Attachment]]:
        if not message_ids:
            return {}
        stmt = (
            select(Attachment)
            .where(Attachment.message_id.in_(message_ids))
            .order_by(Attachment.created_at, Attachment.id)
        )
        grouped: dict[UUID, list[Attachment]] = {}
        for attachment in await self.session.scalars(stmt):
            grouped.setdefault(attachment.message_id, []).append(attachment)
        return grouped

    def add_attachment(self, attachment: Attachment) -> None:
        self.session.add(attachment)
