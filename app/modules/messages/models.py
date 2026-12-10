"""Message, receipt ORM models."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import CreatedAtMixin, UUIDMixin
from app.modules.shared.enums import MessageType, enum_type

if TYPE_CHECKING:
    from app.modules.conversations.models import Conversation
    from app.modules.media.models import Attachment
    from app.modules.reactions.models import MessageReaction
    from app.modules.users.models import User


class Message(UUIDMixin, CreatedAtMixin, Base):
    """A message posted in a conversation."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "message_type IN ('image', 'file') OR content IS NOT NULL",
            name="content_required",
        ),
        Index("ix_messages_conversation_created_at", "conversation_id", "created_at", "id"),
        Index("ix_messages_sender_id", "sender_id"),
        Index("ix_messages_reply_to_id", "reply_to_id"),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    sender_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reply_to_id: Mapped[UUID | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    content: Mapped[str | None] = mapped_column(Text)
    message_type: Mapped[MessageType] = mapped_column(
        enum_type(MessageType, "message_type"),
        nullable=False,
        server_default=text("'text'"),
    )
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    sender: Mapped[User | None] = relationship(
        back_populates="sent_messages", foreign_keys=[sender_id]
    )
    reply_to: Mapped[Message | None] = relationship(
        remote_side="Message.id",
        back_populates="replies",
        foreign_keys=[reply_to_id],
    )
    replies: Mapped[list[Message]] = relationship(
        back_populates="reply_to", foreign_keys=[reply_to_id]
    )
    attachments: Mapped[list[Attachment]] = relationship(
        back_populates="message", cascade="all, delete-orphan", passive_deletes=True
    )
    reactions: Mapped[list[MessageReaction]] = relationship(
        back_populates="message", cascade="all, delete-orphan", passive_deletes=True
    )
    receipts: Mapped[list[MessageReceipt]] = relationship(
        back_populates="message", cascade="all, delete-orphan", passive_deletes=True
    )


class MessageReceipt(UUIDMixin, Base):
    """Per-user delivery and read state for a message.

    For large groups the conversation member read pointer is preferred; this
    table provides precise per-message receipts where needed.
    """

    __tablename__ = "message_receipts"
    __table_args__ = (
        UniqueConstraint("message_id", "user_id", name="uq_message_receipts_message_user"),
        CheckConstraint(
            "delivered_at IS NOT NULL OR read_at IS NOT NULL",
            name="receipt_has_timestamp",
        ),
        Index("ix_message_receipts_user_id", "user_id"),
    )

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    message: Mapped[Message] = relationship(back_populates="receipts")
    user: Mapped[User] = relationship(back_populates="receipts")
