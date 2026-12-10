"""Build API representations of messages with reactions and attachments."""

from __future__ import annotations

from app.core.config import get_settings
from app.modules.media.models import Attachment
from app.modules.media.schemas import AttachmentPublic
from app.modules.messages.models import Message
from app.modules.messages.schemas import MessagePublic
from app.modules.reactions.schemas import ReactionPublic


def attachment_public(attachment: Attachment) -> AttachmentPublic:
    """Convert an attachment row into its API representation."""
    prefix = get_settings().api_v1_prefix.rstrip("/")
    return AttachmentPublic(
        id=attachment.id,
        file_name=attachment.file_name,
        mime_type=attachment.mime_type,
        file_size=attachment.file_size,
        download_url=f"{prefix}/attachments/{attachment.id}",
        created_at=attachment.created_at,
    )


def build_message_public(
    message: Message,
    *,
    reactions: list[ReactionPublic] | None = None,
    attachments: list[Attachment] | None = None,
) -> MessagePublic:
    """Assemble a message response without touching lazy ORM relationships."""
    return MessagePublic(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        content=message.content,
        message_type=message.message_type,
        reply_to_id=message.reply_to_id,
        edited_at=message.edited_at,
        deleted_at=message.deleted_at,
        created_at=message.created_at,
        reactions=reactions or [],
        attachments=[attachment_public(item) for item in attachments or []],
    )
