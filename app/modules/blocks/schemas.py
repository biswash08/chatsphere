"""Response schemas for user blocking."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class BlockedUserPublic(BaseModel):
    user_id: UUID
    username: str
    full_name: str | None
    avatar_url: str | None
    blocked_at: datetime
