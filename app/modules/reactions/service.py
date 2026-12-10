"""Business logic for adding and removing message reactions."""

from __future__ import annotations

from uuid import UUID

from app.core.exceptions import BadRequestError, NotFoundError
from app.modules.conversations.repository import ConversationRepository
from app.modules.messages.models import Message
from app.modules.messages.repository import MessageRepository
from app.modules.reactions.models import MessageReaction
from app.modules.reactions.repository import ReactionRepository
from app.modules.reactions.schemas import ReactionPublic
from app.websocket.container import event_bus
from app.websocket.event_bus import EventBus
from app.websocket.events import envelope


class ReactionService:
    """Adds reactions idempotently and broadcasts aggregate counts."""

    def __init__(
        self,
        session,
        *,
        reactions: ReactionRepository | None = None,
        conversations: ConversationRepository | None = None,
        messages: MessageRepository | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.reactions = reactions or ReactionRepository(session)
        self.conversations = conversations or ConversationRepository(session)
        self.messages = messages or MessageRepository(session)
        self.bus = bus or event_bus

    async def add(self, message_id: UUID, user_id: UUID, emoji: str) -> tuple[ReactionPublic, bool]:
        emoji = emoji.strip()
        if not emoji:
            raise BadRequestError("A reaction emoji is required.")
        message = await self._get_message(message_id, user_id)

        existing = await self.reactions.get(message_id, user_id, emoji)
        if existing is not None:
            count = await self.reactions.count(message_id, emoji)
            return ReactionPublic(emoji=emoji, count=count, reacted_by_me=True), False

        self.reactions.add(MessageReaction(message_id=message_id, user_id=user_id, emoji=emoji))
        await self.reactions.commit()
        count = await self.reactions.count(message_id, emoji)
        await self._publish(message, "reaction.added", user_id, emoji, count)
        return ReactionPublic(emoji=emoji, count=count, reacted_by_me=True), True

    async def remove(self, message_id: UUID, user_id: UUID, emoji: str) -> None:
        emoji = emoji.strip()
        if not emoji:
            raise BadRequestError("A reaction emoji is required.")
        message = await self._get_message(message_id, user_id)

        existing = await self.reactions.get(message_id, user_id, emoji)
        if existing is not None:
            await self.reactions.delete(existing)
            await self.reactions.commit()
        count = await self.reactions.count(message_id, emoji)
        await self._publish(message, "reaction.removed", user_id, emoji, count)

    async def list(self, message_id: UUID, user_id: UUID) -> list[ReactionPublic]:
        message = await self._get_message(message_id, user_id)
        return await self.reactions.list_for_message(message.id, user_id)

    # ----------------------------------------------------------------- helpers
    async def _get_message(self, message_id: UUID, user_id: UUID) -> Message:
        message = await self.messages.get_message(message_id)
        if message is None or message.deleted_at is not None:
            raise NotFoundError("Message not found.")
        membership = await self.conversations.get_member(message.conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Message not found.")
        return message

    async def _publish(
        self,
        message: Message,
        event_type: str,
        user_id: UUID,
        emoji: str,
        count: int,
    ) -> None:
        event = envelope(
            event_type,
            {
                "message_id": str(message.id),
                "conversation_id": str(message.conversation_id),
                "user_id": str(user_id),
                "emoji": emoji,
                "count": count,
            },
        )
        for member_id in await self.conversations.list_member_ids(message.conversation_id):
            await self.bus.publish_to_user(str(member_id), event)
