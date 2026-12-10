"""Conversation and membership ORM models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDMixin
from app.modules.shared.enums import ConversationType, MemberRole, enum_type

if TYPE_CHECKING:
    from app.modules.messages.models import Message
    from app.modules.users.models import User


class Conversation(UUIDMixin, TimestampMixin, Base):
    """A direct or group conversation."""

    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "(type = 'direct' AND direct_key IS NOT NULL) "
            "OR (type = 'group' AND direct_key IS NULL)",
            name="direct_key_consistency",
        ),
        Index("ix_conversations_created_by", "created_by"),
        Index("ix_conversations_updated_at", "updated_at"),
    )

    type: Mapped[ConversationType] = mapped_column(
        enum_type(ConversationType, "conversation_type"), nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Deterministic key for direct conversations, e.g. "uuid_a:uuid_b" with the
    # two participant IDs sorted. Guarantees a single direct conversation per
    # pair of users.
    direct_key: Mapped[str | None] = mapped_column(String(73), unique=True)

    creator: Mapped[User | None] = relationship(
        back_populates="created_conversations", foreign_keys=[created_by]
    )
    members: Mapped[list[ConversationMember]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True
    )
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", passive_deletes=True
    )


class ConversationMember(UUIDMixin, Base):
    """A user's membership in a conversation, including read pointer and role."""

    __tablename__ = "conversation_members"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "user_id", name="uq_conversation_members_conversation_user"
        ),
        Index("ix_conversation_members_user_id", "user_id"),
        Index("ix_conversation_members_last_read_message_id", "last_read_message_id"),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[MemberRole] = mapped_column(
        enum_type(MemberRole, "member_role"),
        nullable=False,
        server_default=text("'member'"),
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_read_message_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_muted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    conversation: Mapped[Conversation] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")
