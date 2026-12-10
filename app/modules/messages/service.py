"""Business logic for sending, reading, editing and deleting messages."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.modules.conversations.repository import ConversationRepository
from app.modules.messages.models import Message
from app.modules.messages.repository import MessageRepository
from app.modules.messages.schemas import (
    MessageCreateRequest,
    MessagePage,
    MessagePublic,
    MessageUpdateRequest,
)
from app.modules.shared.enums import ConversationType, MemberRole, MessageType
from app.modules.users.models import User
from app.websocket.container import event_bus
from app.websocket.event_bus import EventBus
from app.websocket.events import envelope

_ADMIN_ROLES = (MemberRole.OWNER, MemberRole.ADMIN)


def _now() -> datetime:
    return datetime.now(UTC)


class MessageService:
    """Use-cases for the message lifecycle inside a conversation."""

    def __init__(
        self,
        session,
        *,
        messages: MessageRepository | None = None,
        conversations: ConversationRepository | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.messages = messages or MessageRepository(session)
        self.conversations = conversations or ConversationRepository(session)
        self.bus = bus or event_bus

    async def send(
        self, conversation_id: UUID, sender: User, payload: MessageCreateRequest
    ) -> MessagePublic:
        sender_id = sender.id
        conversation = await self.conversations.get_conversation(conversation_id)
        membership = await self.conversations.get_member(conversation_id, sender_id)
        if conversation is None or membership is None:
            raise NotFoundError("Conversation not found.")

        if conversation.type == ConversationType.DIRECT:
            other_id = await self._other_member_id(conversation_id, sender_id)
            if other_id is not None and await self.conversations.users_blocked_between(
                sender_id, other_id
            ):
                raise ForbiddenError("You cannot message this user.")

        content = payload.content.strip()
        if not content:
            raise BadRequestError("Message content cannot be empty.")
        if payload.reply_to_id is not None:
            reply = await self.messages.get_message(payload.reply_to_id)
            if (
                reply is None
                or reply.conversation_id != conversation_id
                or reply.deleted_at is not None
            ):
                raise BadRequestError("The message being replied to is not available.")

        message = Message(
            conversation_id=conversation_id,
            sender_id=sender_id,
            content=content,
            message_type=MessageType.TEXT,
            reply_to_id=payload.reply_to_id,
        )
        self.messages.add_message(message)
        conversation.updated_at = _now()
        await self.messages.commit()

        public = MessagePublic.model_validate(message)
        await self._publish_to_members(
            conversation_id, "message.created", public.model_dump(mode="json")
        )
        return public

    async def list_messages(
        self,
        conversation_id: UUID,
        user_id: UUID,
        *,
        before_id: UUID | None,
        limit: int,
    ) -> MessagePage:
        membership = await self.conversations.get_member(conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Conversation not found.")

        before: Message | None = None
        if before_id is not None:
            before = await self.messages.get_message(before_id)
            if before is None or before.conversation_id != conversation_id:
                raise BadRequestError("Invalid message cursor.")

        rows = await self.messages.list_messages(conversation_id, before=before, limit=limit)
        has_more = len(rows) > limit
        items = rows[:limit]
        next_cursor = items[-1].id if has_more and items else None
        return MessagePage(
            items=[MessagePublic.model_validate(message) for message in items],
            next_cursor=next_cursor,
            has_more=has_more,
        )

    async def edit_message(
        self, message_id: UUID, user_id: UUID, payload: MessageUpdateRequest
    ) -> MessagePublic:
        message = await self.messages.get_message(message_id)
        if message is None or message.deleted_at is not None:
            raise NotFoundError("Message not found.")
        membership = await self.conversations.get_member(message.conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Message not found.")
        if message.sender_id != user_id:
            raise ForbiddenError("You can only edit your own messages.")

        content = payload.content.strip()
        if not content:
            raise BadRequestError("Message content cannot be empty.")

        message.content = content
        message.edited_at = _now()
        await self.messages.commit()

        public = MessagePublic.model_validate(message)
        await self._publish_to_members(
            message.conversation_id, "message.updated", public.model_dump(mode="json")
        )
        return public

    async def delete_message(self, message_id: UUID, user_id: UUID) -> None:
        message = await self.messages.get_message(message_id)
        if message is None:
            raise NotFoundError("Message not found.")
        membership = await self.conversations.get_member(message.conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Message not found.")
        if message.sender_id != user_id and membership.role not in _ADMIN_ROLES:
            raise ForbiddenError("You cannot delete this message.")

        if message.deleted_at is not None:
            return

        message.deleted_at = _now()
        # Keep the "content_required" check constraint satisfied while removing
        # the body; clients rely on the message.deleted event to hide it.
        message.content = ""
        await self.messages.commit()
        await self._publish_to_members(
            message.conversation_id,
            "message.deleted",
            {"id": str(message.id), "conversation_id": str(message.conversation_id)},
        )

    # ----------------------------------------------------------------- helpers
    async def _other_member_id(self, conversation_id: UUID, user_id: UUID) -> UUID | None:
        for member_id in await self.conversations.list_member_ids(conversation_id):
            if member_id != user_id:
                return member_id
        return None

    async def _publish_to_members(self, conversation_id: UUID, event_type: str, data: dict) -> None:
        event = envelope(event_type, data)
        for member_id in await self.conversations.list_member_ids(conversation_id):
            await self.bus.publish_to_user(str(member_id), event)
