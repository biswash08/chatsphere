"""Response schemas for per-message delivery and read receipts."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ReceiptPublic(BaseModel):
    message_id: UUID
    user_id: UUID
    username: str
    delivered_at: datetime | None
    read_at: datetime | None


class ReceiptList(BaseModel):
    message_id: UUID
    receipts: list[ReceiptPublic]
