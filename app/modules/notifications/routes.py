"""HTTP routes for the notifications inbox."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.dependencies import get_current_user
from app.modules.notifications.dependencies import get_notification_service
from app.modules.notifications.schemas import NotificationList
from app.modules.notifications.service import NotificationService
from app.modules.shared.responses import ApiResponse
from app.modules.users.models import User

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=ApiResponse[NotificationList], summary="List your notifications")
async def list_notifications(
    current_user: User = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApiResponse[NotificationList]:
    notifications = await service.list(
        current_user.id,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )
    return ApiResponse(message="Notifications retrieved.", data=notifications)


@router.post(
    "/read-all",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Mark every notification as read",
)
async def mark_all_read(
    current_user: User = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
) -> Response:
    await service.mark_all_read(current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{notification_id}/read",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Mark a single notification as read",
)
async def mark_read(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
) -> Response:
    await service.mark_read(notification_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
