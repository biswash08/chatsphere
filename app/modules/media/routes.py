"""Authorised attachment downloads (``/api/v1/attachments``)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from app.core.dependencies import get_current_user
from app.modules.media.dependencies import AttachmentServiceDep
from app.modules.users.models import User

router = APIRouter(prefix="/attachments", tags=["Media"])


@router.get("/{attachment_id}", summary="Download an attachment")
async def download_attachment(
    attachment_id: UUID,
    service: AttachmentServiceDep,
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    attachment, path = await service.get_for_user(attachment_id, current_user.id)
    return FileResponse(
        path,
        media_type=attachment.mime_type,
        filename=attachment.file_name,
    )
