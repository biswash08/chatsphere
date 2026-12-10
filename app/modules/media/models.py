"""Attachment ORM model (file/image metadata; bytes live in object storage)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import CreatedAtMixin, UUIDMixin

if TYPE_CHECKING:
    from app.modules.messages.models import Message
    from app.modules.users.models import User


class Attachment(UUIDMixin, CreatedAtMixin, Base):
    """Metadata for a file or image attached to a message."""

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint("file_size > 0", name="file_size_positive"),
        Index("ix_attachments_message_id", "message_id"),
        Index("ix_attachments_uploader_id", "uploader_id"),
    )

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    uploader_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(127), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)

    message: Mapped[Message] = relationship(back_populates="attachments")
    uploader: Mapped[User | None] = relationship(back_populates="attachments")
