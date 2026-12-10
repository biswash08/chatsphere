"""Request/response schemas for the messaging API."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.media.schemas import AttachmentPublic
from app.modules.reactions.schemas import ReactionPublic
from app.modules.shared.enums import MessageType


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    reply_to_id: UUID | None = None


class MessageUpdateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class MessagePublic(BaseModel):
    """A message as exposed to API clients."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    sender_id: UUID | None
    content: str | None
    message_type: MessageType
    reply_to_id: UUID | None
    edited_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime
    reactions: list[ReactionPublic] = Field(default_factory=list)
    attachments: list[AttachmentPublic] = Field(default_factory=list)


class MessagePage(BaseModel):
    """Keyset-paginated page of messages, newest first."""

    items: list[MessagePublic]
    next_cursor: UUID | None = None
    has_more: bool = False


class ReadRequest(BaseModel):
    last_message_id: UUID | None = None


class ReadStatePublic(BaseModel):
    conversation_id: UUID
    last_read_message_id: UUID | None
    last_read_at: datetime
    unread_count: int
