"""Message mutation routes (``/api/v1/messages``)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.core.dependencies import get_current_user
from app.modules.messages.dependencies import get_message_service
from app.modules.messages.schemas import MessagePublic, MessageUpdateRequest
from app.modules.messages.service import MessageService
from app.modules.shared.responses import ApiResponse
from app.modules.users.models import User

router = APIRouter(prefix="/messages", tags=["Messages"])


@router.patch(
    "/{message_id}",
    response_model=ApiResponse[MessagePublic],
    summary="Edit one of your messages",
)
async def edit_message(
    message_id: UUID,
    payload: MessageUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> ApiResponse[MessagePublic]:
    message = await service.edit_message(message_id, current_user.id, payload)
    return ApiResponse(message="Message updated.", data=message)


@router.delete(
    "/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete (soft) a message",
)
async def delete_message(
    message_id: UUID,
    current_user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> Response:
    await service.delete_message(message_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
