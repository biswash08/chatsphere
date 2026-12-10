"""User ORM model."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.modules.auth.models import RefreshSession
    from app.modules.blocks.models import UserBlock
    from app.modules.conversations.models import Conversation, ConversationMember
    from app.modules.media.models import Attachment
    from app.modules.messages.models import Message, MessageReceipt
    from app.modules.notifications.models import Notification
    from app.modules.reactions.models import MessageReaction


class User(UUIDMixin, TimestampMixin, Base):
    """A registered ChatSphere user."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("char_length(username) >= 3", name="username_min_length"),)

    username: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(100))
    bio: Mapped[str | None] = mapped_column(String(500))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    # One-time, hashed tokens for email verification and password recovery.
    email_verification_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    email_verification_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_reset_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    password_reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    refresh_sessions: Mapped[list[RefreshSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    memberships: Mapped[list[ConversationMember]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    created_conversations: Mapped[list[Conversation]] = relationship(
        back_populates="creator", foreign_keys="Conversation.created_by"
    )
    sent_messages: Mapped[list[Message]] = relationship(
        back_populates="sender", foreign_keys="Message.sender_id"
    )
    attachments: Mapped[list[Attachment]] = relationship(back_populates="uploader")
    reactions: Mapped[list[MessageReaction]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    receipts: Mapped[list[MessageReceipt]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    blocks_made: Mapped[list[UserBlock]] = relationship(
        back_populates="blocker",
        foreign_keys="UserBlock.blocker_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    blocks_received: Mapped[list[UserBlock]] = relationship(
        back_populates="blocked",
        foreign_keys="UserBlock.blocked_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
