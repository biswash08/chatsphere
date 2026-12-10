"""HTTP routes for message reactions."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.dependencies import get_current_user
from app.modules.reactions.dependencies import get_reaction_service
from app.modules.reactions.schemas import ReactionCreateRequest, ReactionPublic
from app.modules.reactions.service import ReactionService
from app.modules.shared.responses import ApiResponse
from app.modules.users.models import User

router = APIRouter(tags=["Reactions"])


@router.post(
    "/messages/{message_id}/reactions",
    response_model=ApiResponse[ReactionPublic],
    status_code=status.HTTP_201_CREATED,
    summary="React to a message",
)
async def add_reaction(
    message_id: UUID,
    payload: ReactionCreateRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    service: ReactionService = Depends(get_reaction_service),
) -> ApiResponse[ReactionPublic]:
    reaction, created = await service.add(message_id, current_user.id, payload.emoji)
    if not created:
        response.status_code = status.HTTP_200_OK
    return ApiResponse(message="Reaction added.", data=reaction)


@router.delete(
    "/messages/{message_id}/reactions",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Remove your reaction from a message",
)
async def remove_reaction(
    message_id: UUID,
    current_user: User = Depends(get_current_user),
    service: ReactionService = Depends(get_reaction_service),
    emoji: Annotated[str, Query(min_length=1, max_length=32)] = ...,
) -> Response:
    await service.remove(message_id, current_user.id, emoji)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/messages/{message_id}/reactions",
    response_model=ApiResponse[list[ReactionPublic]],
    summary="List reaction counts for a message",
)
async def list_reactions(
    message_id: UUID,
    current_user: User = Depends(get_current_user),
    service: ReactionService = Depends(get_reaction_service),
) -> ApiResponse[list[ReactionPublic]]:
    reactions = await service.list(message_id, current_user.id)
    return ApiResponse(message="Reactions retrieved.", data=reactions)
