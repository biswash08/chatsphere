"""Response schemas for in-app notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.shared.enums import NotificationType


class NotificationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: NotificationType
    title: str
    body: str | None
    payload: dict[str, Any]
    is_read: bool
    created_at: datetime


class NotificationList(BaseModel):
    items: list[NotificationPublic]
    total: int
    unread_count: int
