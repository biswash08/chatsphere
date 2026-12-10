"""Business logic for per-message receipts."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from app.core.exceptions import NotFoundError
from app.modules.conversations.repository import ConversationRepository
from app.modules.messages.models import Message, MessageReceipt
from app.modules.messages.repository import MessageRepository
from app.modules.receipts.repository import ReceiptRepository
from app.modules.receipts.schemas import ReceiptList, ReceiptPublic
from app.modules.users.models import User
from app.websocket.container import event_bus
from app.websocket.event_bus import EventBus
from app.websocket.events import envelope


def _now() -> datetime:
    return datetime.now(UTC)


def _receipt_public(receipt: MessageReceipt, username: str) -> ReceiptPublic:
    return ReceiptPublic(
        message_id=receipt.message_id,
        user_id=receipt.user_id,
        username=username,
        delivered_at=receipt.delivered_at,
        read_at=receipt.read_at,
    )


class ReceiptService:
    """Records delivered/read timestamps and broadcasts receipt updates."""

    def __init__(
        self,
        session,
        *,
        receipts: ReceiptRepository | None = None,
        messages: MessageRepository | None = None,
        conversations: ConversationRepository | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.receipts = receipts or ReceiptRepository(session)
        self.messages = messages or MessageRepository(session)
        self.conversations = conversations or ConversationRepository(session)
        self.bus = bus or event_bus

    async def mark(self, message_id: UUID, user: User, *, read: bool) -> ReceiptPublic:
        message = await self._authorize(message_id, user.id)
        now = _now()
        receipt = await self.receipts.get(message_id, user.id)
        changed = False

        if receipt is None:
            receipt = MessageReceipt(
                message_id=message_id,
                user_id=user.id,
                delivered_at=now,
                read_at=now if read else None,
            )
            self.receipts.add(receipt)
            changed = True
        else:
            if receipt.delivered_at is None:
                receipt.delivered_at = now
                changed = True
            if read and receipt.read_at is None:
                receipt.read_at = now
                changed = True

        if changed:
            await self.receipts.commit()
            await self._publish(message, _receipt_public(receipt, user.username))

        return _receipt_public(receipt, user.username)

    async def list(self, message_id: UUID, user_id: UUID) -> ReceiptList:
        message = await self._authorize(message_id, user_id)
        rows = await self.receipts.list_for_message(message.id)
        return ReceiptList(
            message_id=message.id,
            receipts=[_receipt_public(receipt, user.username) for receipt, user in rows],
        )

    # ----------------------------------------------------------------- helpers
    async def _authorize(self, message_id: UUID, user_id: UUID) -> Message:
        message = await self.messages.get_message(message_id)
        if message is None or message.deleted_at is not None:
            raise NotFoundError("Message not found.")
        membership = await self.conversations.get_member(message.conversation_id, user_id)
        if membership is None:
            raise NotFoundError("Message not found.")
        return message

    async def _publish(self, message: Message, receipt: ReceiptPublic) -> None:
        event = envelope("receipt.updated", receipt.model_dump(mode="json"))
        for member_id in await self.conversations.list_member_ids(message.conversation_id):
            await self.bus.publish_to_user(str(member_id), event)
