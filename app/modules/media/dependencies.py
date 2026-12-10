"""FastAPI dependencies for the media module."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.modules.media.service import AttachmentService


def get_attachment_service(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AttachmentService:
    return AttachmentService(session)


AttachmentServiceDep = Annotated[AttachmentService, Depends(get_attachment_service)]
