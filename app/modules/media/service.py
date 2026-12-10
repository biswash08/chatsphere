"""Attachment download authorisation."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from app.core.exceptions import NotFoundError
from app.modules.conversations.repository import ConversationRepository
from app.modules.media.models import Attachment
from app.modules.media.repository import AttachmentRepository
from app.modules.media.storage import LocalStorage
from app.modules.messages.models import Message


class AttachmentService:
    """Resolves an attachment to a file path only for conversation members."""

    def __init__(
        self,
        session,
        *,
        attachments: AttachmentRepository | None = None,
        conversations: ConversationRepository | None = None,
        storage: LocalStorage | None = None,
    ) -> None:
        self.session = session
        self.attachments = attachments or AttachmentRepository(session)
        self.conversations = conversations or ConversationRepository(session)
        self.storage = storage or LocalStorage()

    async def get_for_user(self, attachment_id: UUID, user_id: UUID) -> tuple[Attachment, Path]:
        attachment = await self.attachments.get_attachment(attachment_id)
        if attachment is None:
            raise NotFoundError("Attachment not found.")

        message = await self.session.get(Message, attachment.message_id)
        if message is None or message.deleted_at is not None:
            raise NotFoundError("Attachment not found.")

        membership = await self.conversations.get_member(message.conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Attachment not found.")

        path = self.storage.path_for(attachment.storage_key)
        if not path.exists():
            raise NotFoundError("Attachment not found.")
        return attachment, path
