"""Response schemas for attachments."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class AttachmentPublic(BaseModel):
    """Attachment metadata exposed to API clients."""

    id: UUID
    file_name: str
    mime_type: str
    file_size: int
    download_url: str
    created_at: datetime
