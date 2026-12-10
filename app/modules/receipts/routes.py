"""Per-message delivery and read receipt routes."""

from __future__ import annotations

from uuid import UUID

from app.core.dependencies import get_current_user
from app.modules.receipts.dependencies import ReceiptServiceDep
from app.modules.receipts.schemas import ReceiptList, ReceiptPublic
from app.modules.shared.responses import ApiResponse
from app.modules.users.models import User
from fastapi import APIRouter, Depends

router = APIRouter(prefix="/messages", tags=["Receipts"])


@router.post(
    "/{message_id}/delivered",
    response_model=ApiResponse[ReceiptPublic],
    summary="Mark a message as delivered to you",
)
async def mark_delivered(
    message_id: UUID,
    service: ReceiptServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[ReceiptPublic]:
    receipt = await service.mark(message_id, current_user, read=False)
    return ApiResponse(message="Delivery recorded.", data=receipt)


@router.post(
    "/{message_id}/read",
    response_model=ApiResponse[ReceiptPublic],
    summary="Mark a message as read by you",
)
async def mark_message_read(
    message_id: UUID,
    service: ReceiptServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[ReceiptPublic]:
    receipt = await service.mark(message_id, current_user, read=True)
    return ApiResponse(message="Read receipt recorded.", data=receipt)


@router.get(
    "/{message_id}/receipts",
    response_model=ApiResponse[ReceiptList],
    summary="List delivery and read receipts for a message",
)
async def list_receipts(
    message_id: UUID,
    service: ReceiptServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[ReceiptList]:
    receipts = await service.list(message_id, current_user.id)
    return ApiResponse(message="Receipts retrieved.", data=receipts)
