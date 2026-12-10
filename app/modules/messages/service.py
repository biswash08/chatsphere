"""Business logic for sending, reading, editing and deleting messages."""

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, datetime
from uuid import UUID

from fastapi import UploadFile

from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.modules.conversations.models import Conversation
from app.modules.conversations.repository import ConversationRepository
from app.modules.media.models import Attachment
from app.modules.media.repository import AttachmentRepository
from app.modules.media.storage import LocalStorage
from app.modules.messages.models import Message
from app.modules.messages.presenter import build_message_public
from app.modules.messages.repository import MessageRepository
from app.modules.messages.schemas import (
    MessageCreateRequest,
    MessagePage,
    MessagePublic,
    MessageUpdateRequest,
)
from app.modules.notifications.service import NotificationService
from app.modules.reactions.repository import ReactionRepository
from app.modules.shared.enums import ConversationType, MemberRole, MessageType
from app.modules.users.models import User
from app.websocket.container import event_bus
from app.websocket.event_bus import EventBus
from app.websocket.events import envelope

_ADMIN_ROLES = (MemberRole.OWNER, MemberRole.ADMIN)
_MAX_CAPTION_LENGTH = 4000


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
        reactions: ReactionRepository | None = None,
        attachments: AttachmentRepository | None = None,
        notifications: NotificationService | None = None,
        storage: LocalStorage | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.messages = messages or MessageRepository(session)
        self.conversations = conversations or ConversationRepository(session)
        self.reactions = reactions or ReactionRepository(session)
        self.attachments = attachments or AttachmentRepository(session)
        self.notifications = notifications or NotificationService(session)
        self.storage = storage or LocalStorage()
        self.bus = bus or event_bus

    async def send(
        self, conversation_id: UUID, sender: User, payload: MessageCreateRequest
    ) -> MessagePublic:
        conversation = await self._authorize(conversation_id, sender.id)
        await self._validate_reply(conversation_id, payload.reply_to_id)

        content = payload.content.strip()
        if not content:
            raise BadRequestError("Message content cannot be empty.")

        message = Message(
            conversation_id=conversation_id,
            sender_id=sender.id,
            content=content,
            message_type=MessageType.TEXT,
            reply_to_id=payload.reply_to_id,
        )
        self.messages.add_message(message)
        await self.messages.flush()

        created_notifications = await self.notifications.build_message_notifications(
            sender=sender,
            conversation=conversation,
            message_id=message.id,
            content=content,
            members=await self._members(conversation_id),
        )
        conversation.updated_at = _now()
        await self.messages.commit()

        public = build_message_public(message)
        await self._publish_to_members(
            conversation_id, "message.created", public.model_dump(mode="json")
        )
        await self.notifications.publish_created(created_notifications)
        return public

    async def send_attachment(
        self,
        conversation_id: UUID,
        sender: User,
        *,
        upload: UploadFile,
        caption: str | None = None,
        reply_to_id: UUID | None = None,
    ) -> MessagePublic:
        conversation = await self._authorize(conversation_id, sender.id)
        await self._validate_reply(conversation_id, reply_to_id)

        content = (caption or "").strip()
        if len(content) > _MAX_CAPTION_LENGTH:
            raise BadRequestError(f"Caption cannot exceed {_MAX_CAPTION_LENGTH} characters.")

        mime_type = (upload.content_type or "application/octet-stream")[:127]
        storage_key, file_name = self.storage.build_key(conversation_id, upload.filename)
        file_size = await self.storage.save(storage_key, upload)
        message_type = MessageType.IMAGE if mime_type.startswith("image/") else MessageType.FILE

        message = Message(
            conversation_id=conversation_id,
            sender_id=sender.id,
            content=content or None,
            message_type=message_type,
            reply_to_id=reply_to_id,
        )
        self.messages.add_message(message)

        try:
            await self.messages.flush()
            attachment = Attachment(
                message_id=message.id,
                uploader_id=sender.id,
                file_name=file_name,
                storage_key=storage_key,
                mime_type=mime_type,
                file_size=file_size,
            )
            self.attachments.add_attachment(attachment)
            created_notifications = await self.notifications.build_message_notifications(
                sender=sender,
                conversation=conversation,
                message_id=message.id,
                content=content or None,
                members=await self._members(conversation_id),
            )
            conversation.updated_at = _now()
            await self.messages.commit()
        except Exception:
            await self.messages.rollback()
            await self._discard_file(storage_key)
            raise

        public = build_message_public(message, attachments=[attachment])
        await self._publish_to_members(
            conversation_id, "message.created", public.model_dump(mode="json")
        )
        await self.notifications.publish_created(created_notifications)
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
        return await self._build_page(rows, user_id, limit)

    async def search_messages(
        self,
        conversation_id: UUID,
        user_id: UUID,
        *,
        query: str,
        before_id: UUID | None,
        limit: int,
    ) -> MessagePage:
        membership = await self.conversations.get_member(conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Conversation not found.")

        query = query.strip()
        if not query:
            raise BadRequestError("Search query cannot be empty.")

        before: Message | None = None
        if before_id is not None:
            before = await self.messages.get_message(before_id)
            if before is None or before.conversation_id != conversation_id:
                raise BadRequestError("Invalid message cursor.")

        rows = await self.messages.search_messages(
            conversation_id, query, before=before, limit=limit
        )
        return await self._build_page(rows, user_id, limit)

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

        public = build_message_public(
            message,
            reactions=await self.reactions.list_for_message(message.id, user_id),
            attachments=await self.attachments.list_for_message(message.id),
        )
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
    async def _build_page(self, rows: list[Message], user_id: UUID, limit: int) -> MessagePage:
        has_more = len(rows) > limit
        items = rows[:limit]
        next_cursor = items[-1].id if has_more and items else None

        message_ids = [message.id for message in items]
        reaction_map = await self.reactions.list_for_messages(message_ids, user_id)
        attachment_map = await self.attachments.list_for_messages(message_ids)
        return MessagePage(
            items=[
                build_message_public(
                    message,
                    reactions=reaction_map.get(message.id, []),
                    attachments=attachment_map.get(message.id, []),
                )
                for message in items
            ],
            next_cursor=next_cursor,
            has_more=has_more,
        )

    async def _authorize(self, conversation_id: UUID, sender_id: UUID) -> Conversation:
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
        return conversation

    async def _validate_reply(self, conversation_id: UUID, reply_to_id: UUID | None) -> None:
        if reply_to_id is None:
            return
        reply = await self.messages.get_message(reply_to_id)
        if (
            reply is None
            or reply.conversation_id != conversation_id
            or reply.deleted_at is not None
        ):
            raise BadRequestError("The message being replied to is not available.")

    async def _members(self, conversation_id: UUID):
        grouped = await self.conversations.list_members_with_users([conversation_id])
        return grouped.get(conversation_id, [])

    async def _discard_file(self, storage_key: str) -> None:
        with suppress(Exception):  # pragma: no cover - best-effort cleanup
            await self.storage.delete(storage_key)

    async def _other_member_id(self, conversation_id: UUID, user_id: UUID) -> UUID | None:
        for member_id in await self.conversations.list_member_ids(conversation_id):
            if member_id != user_id:
                return member_id
        return None

    async def _publish_to_members(self, conversation_id: UUID, event_type: str, data: dict) -> None:
        event = envelope(event_type, data)
        for member_id in await self.conversations.list_member_ids(conversation_id):
            await self.bus.publish_to_user(str(member_id), event)
