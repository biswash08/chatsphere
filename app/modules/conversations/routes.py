"""Conversation and membership routes (``/api/v1/conversations``)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status

from app.core.dependencies import get_current_user
from app.modules.conversations.dependencies import get_conversation_service
from app.modules.conversations.schemas import (
    ConversationDetail,
    ConversationSummary,
    ConversationUpdateRequest,
    DirectConversationRequest,
    GroupConversationRequest,
    MemberAddRequest,
    TypingRequest,
)
from app.modules.conversations.service import ConversationService
from app.modules.messages.dependencies import get_message_service
from app.modules.messages.schemas import (
    MessageCreateRequest,
    MessagePage,
    MessagePublic,
    ReadRequest,
    ReadStatePublic,
)
from app.modules.messages.service import MessageService
from app.modules.shared.responses import ApiResponse
from app.modules.users.models import User

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.post(
    "/direct",
    response_model=ApiResponse[ConversationDetail],
    status_code=status.HTTP_201_CREATED,
    summary="Start (or reopen) a direct conversation",
)
async def create_direct_conversation(
    payload: DirectConversationRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[ConversationDetail]:
    detail, created = await service.create_direct(current_user, payload.user_id)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    message = "Direct conversation created." if created else "Direct conversation retrieved."
    return ApiResponse(message=message, data=detail)


@router.post(
    "/groups",
    response_model=ApiResponse[ConversationDetail],
    status_code=status.HTTP_201_CREATED,
    summary="Create a group conversation",
)
async def create_group_conversation(
    payload: GroupConversationRequest,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[ConversationDetail]:
    detail = await service.create_group(current_user, payload)
    return ApiResponse(message="Group conversation created.", data=detail)


@router.get(
    "",
    response_model=ApiResponse[list[ConversationSummary]],
    summary="List the current user's conversations",
)
async def list_conversations(
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[list[ConversationSummary]]:
    summaries = await service.list_conversations(current_user.id)
    return ApiResponse(message="Conversations retrieved.", data=summaries)


@router.get(
    "/{conversation_id}",
    response_model=ApiResponse[ConversationDetail],
    summary="Get a conversation and its members",
)
async def get_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[ConversationDetail]:
    detail = await service.get_detail(conversation_id, current_user.id)
    return ApiResponse(message="Conversation retrieved.", data=detail)


@router.patch(
    "/{conversation_id}",
    response_model=ApiResponse[ConversationDetail],
    summary="Update a group conversation",
)
async def update_conversation(
    conversation_id: UUID,
    payload: ConversationUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[ConversationDetail]:
    detail = await service.update_conversation(conversation_id, current_user.id, payload)
    return ApiResponse(message="Conversation updated.", data=detail)


@router.post(
    "/{conversation_id}/members",
    response_model=ApiResponse[ConversationDetail],
    summary="Add a member to a group conversation",
)
async def add_member(
    conversation_id: UUID,
    payload: MemberAddRequest,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[ConversationDetail]:
    detail = await service.add_member(conversation_id, current_user.id, payload.user_id)
    return ApiResponse(message="Member added.", data=detail)


@router.delete(
    "/{conversation_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Remove a member or leave a group conversation",
)
async def remove_member(
    conversation_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> Response:
    await service.remove_member(conversation_id, current_user.id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/read",
    response_model=ApiResponse[ReadStatePublic],
    summary="Mark a conversation as read",
)
async def mark_read(
    conversation_id: UUID,
    payload: ReadRequest | None = None,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> ApiResponse[ReadStatePublic]:
    last_message_id = payload.last_message_id if payload else None
    state = await service.mark_read(conversation_id, current_user.id, last_message_id)
    return ApiResponse(message="Conversation marked as read.", data=state)


@router.post(
    "/{conversation_id}/typing",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Broadcast a typing indicator to other members",
)
async def set_typing(
    conversation_id: UUID,
    payload: TypingRequest,
    current_user: User = Depends(get_current_user),
    service: ConversationService = Depends(get_conversation_service),
) -> Response:
    await service.set_typing(conversation_id, current_user.id, payload.is_typing)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/messages",
    response_model=ApiResponse[MessagePublic],
    status_code=status.HTTP_201_CREATED,
    summary="Send a message",
)
async def send_message(
    conversation_id: UUID,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> ApiResponse[MessagePublic]:
    message = await service.send(conversation_id, current_user, payload)
    return ApiResponse(message="Message sent.", data=message)


@router.post(
    "/{conversation_id}/messages/attachments",
    response_model=ApiResponse[MessagePublic],
    status_code=status.HTTP_201_CREATED,
    summary="Send an image or file attachment",
)
async def send_attachment(
    conversation_id: UUID,
    file: UploadFile = File(...),
    caption: str | None = Form(default=None, max_length=4000),
    reply_to_id: UUID | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> ApiResponse[MessagePublic]:
    message = await service.send_attachment(
        conversation_id,
        current_user,
        upload=file,
        caption=caption,
        reply_to_id=reply_to_id,
    )
    return ApiResponse(message="Attachment sent.", data=message)


@router.get(
    "/{conversation_id}/messages/search",
    response_model=ApiResponse[MessagePage],
    summary="Search conversation messages by content",
)
async def search_messages(
    conversation_id: UUID,
    q: str = Query(min_length=1, max_length=100, description="Case-insensitive text"),
    before: UUID | None = Query(default=None, description="Cursor: return older matches"),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> ApiResponse[MessagePage]:
    page = await service.search_messages(
        conversation_id,
        current_user.id,
        query=q,
        before_id=before,
        limit=limit,
    )
    return ApiResponse(message="Search results retrieved.", data=page)


@router.get(
    "/{conversation_id}/messages",
    response_model=ApiResponse[MessagePage],
    summary="List conversation messages (newest first)",
)
async def list_messages(
    conversation_id: UUID,
    before: UUID | None = Query(default=None, description="Cursor: return older messages"),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    service: MessageService = Depends(get_message_service),
) -> ApiResponse[MessagePage]:
    page = await service.list_messages(
        conversation_id, current_user.id, before_id=before, limit=limit
    )
    return ApiResponse(message="Messages retrieved.", data=page)
