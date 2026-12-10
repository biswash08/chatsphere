"""User block management routes (``/api/v1/blocks``)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.core.dependencies import get_current_user
from app.modules.blocks.dependencies import BlockServiceDep
from app.modules.blocks.schemas import BlockedUserPublic
from app.modules.shared.responses import ApiResponse
from app.modules.users.models import User

router = APIRouter(prefix="/blocks", tags=["Blocks"])


@router.post(
    "/{user_id}",
    response_model=ApiResponse[BlockedUserPublic],
    status_code=status.HTTP_201_CREATED,
    summary="Block a user",
)
async def block_user(
    user_id: UUID,
    response: Response,
    service: BlockServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[BlockedUserPublic]:
    blocked, created = await service.block(current_user.id, user_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return ApiResponse(
        message="User blocked." if created else "User was already blocked.",
        data=blocked,
    )


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Unblock a user",
)
async def unblock_user(
    user_id: UUID,
    service: BlockServiceDep,
    current_user: User = Depends(get_current_user),
) -> Response:
    await service.unblock(current_user.id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "",
    response_model=ApiResponse[list[BlockedUserPublic]],
    summary="List users you have blocked",
)
async def list_blocked(
    service: BlockServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[list[BlockedUserPublic]]:
    blocked = await service.list(current_user.id)
    return ApiResponse(message="Blocked users retrieved.", data=blocked)
