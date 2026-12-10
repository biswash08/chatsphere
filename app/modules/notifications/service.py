"""Business logic for building, listing and reading notifications."""

from __future__ import annotations

import re
from uuid import UUID

from app.core.exceptions import NotFoundError
from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.notifications.models import Notification
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import NotificationList, NotificationPublic
from app.modules.shared.enums import NotificationType
from app.modules.users.models import User
from app.websocket.container import event_bus
from app.websocket.event_bus import EventBus
from app.websocket.events import envelope

_MENTION_RE = re.compile(r"@([A-Za-z0-9_]{3,32})")
_BODY_PREVIEW = 200


class NotificationService:
    """Creates message notifications and serves the notifications inbox."""

    def __init__(
        self,
        session,
        *,
        repository: NotificationRepository | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.repository = repository or NotificationRepository(session)
        self.bus = bus or event_bus

    # ------------------------------------------------------------ message flow
    async def build_message_notifications(
        self,
        *,
        sender: User,
        conversation: Conversation,
        message_id: UUID,
        content: str | None,
        members: list[ConversationMember],
    ) -> list[Notification]:
        """Stage notifications for every other member and flush them (no commit)."""
        mentions = {match.lower() for match in _MENTION_RE.findall(content or "")}
        preview = (content or "").strip()[:_BODY_PREVIEW] or "Sent an attachment."

        created: list[Notification] = []
        for member in members:
            if member.user_id == sender.id:
                continue
            mentioned = member.user.username.lower() in mentions
            if member.is_muted and not mentioned:
                continue
            notification = Notification(
                user_id=member.user_id,
                type=NotificationType.MENTION if mentioned else NotificationType.MESSAGE,
                title=(
                    f"{sender.username} mentioned you"
                    if mentioned
                    else f"New message from {sender.username}"
                ),
                body=preview,
                payload={
                    "conversation_id": str(conversation.id),
                    "message_id": str(message_id),
                },
            )
            self.repository.add(notification)
            created.append(notification)

        if created:
            await self.repository.flush()
        return created

    async def publish_created(self, notifications: list[Notification]) -> None:
        """Broadcast freshly committed notifications over WebSockets."""
        for notification in notifications:
            public = NotificationPublic.model_validate(notification)
            await self.bus.publish_to_user(
                str(notification.user_id),
                envelope("notification.created", public.model_dump(mode="json")),
            )

    # ---------------------------------------------------------------- inbox API
    async def list(
        self,
        user_id: UUID,
        *,
        unread_only: bool,
        limit: int,
        offset: int,
    ) -> NotificationList:
        items = await self.repository.list_for_user(
            user_id, unread_only=unread_only, limit=limit, offset=offset
        )
        total = await self.repository.count_for_user(user_id, unread_only=unread_only)
        unread = await self.repository.count_unread(user_id)
        return NotificationList(
            items=[NotificationPublic.model_validate(item) for item in items],
            total=total,
            unread_count=unread,
        )

    async def mark_read(self, notification_id: UUID, user_id: UUID) -> None:
        notification = await self.repository.get_for_user(notification_id, user_id)
        if notification is None:
            raise NotFoundError("Notification not found.")
        if not notification.is_read:
            notification.is_read = True
            await self.repository.commit()

    async def mark_all_read(self, user_id: UUID) -> None:
        await self.repository.mark_all_read(user_id)
        await self.repository.commit()
