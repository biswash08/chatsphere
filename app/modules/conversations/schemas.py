"""Request/response schemas for the conversations API."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.messages.schemas import MessagePublic
from app.modules.shared.enums import ConversationType, MemberRole


class DirectConversationRequest(BaseModel):
    user_id: UUID


class GroupConversationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    member_ids: list[UUID] = Field(min_length=1)


class ConversationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    avatar_url: str | None = Field(default=None, max_length=500)


class MemberAddRequest(BaseModel):
    user_id: UUID


class TypingRequest(BaseModel):
    is_typing: bool = True


class ConversationMemberPublic(BaseModel):
    user_id: UUID
    username: str
    full_name: str | None
    avatar_url: str | None
    role: MemberRole
    joined_at: datetime
    is_muted: bool


class ConversationDetail(BaseModel):
    id: UUID
    type: ConversationType
    name: str | None
    description: str | None
    avatar_url: str | None
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime
    members: list[ConversationMemberPublic]


class ConversationSummary(BaseModel):
    """Conversation list item with the data needed to render a chat list."""

    id: UUID
    type: ConversationType
    title: str
    name: str | None
    avatar_url: str | None
    created_at: datetime
    updated_at: datetime
    member_count: int
    unread_count: int
    last_message: MessagePublic | None
    members: list[ConversationMemberPublic]
