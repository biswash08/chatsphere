"""Business logic for conversations and membership."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.conversations.repository import ConversationRepository
from app.modules.conversations.schemas import (
    ConversationDetail,
    ConversationMemberPublic,
    ConversationSummary,
    ConversationUpdateRequest,
    GroupConversationRequest,
)
from app.modules.messages.models import Message
from app.modules.messages.schemas import MessagePublic, ReadStatePublic
from app.modules.shared.enums import ConversationType, MemberRole
from app.modules.users.models import User
from app.websocket.container import event_bus
from app.websocket.event_bus import EventBus
from app.websocket.events import envelope

_ADMIN_ROLES = (MemberRole.OWNER, MemberRole.ADMIN)


def _now() -> datetime:
    return datetime.now(UTC)


def _member_public(member: ConversationMember) -> ConversationMemberPublic:
    user: User = member.user
    return ConversationMemberPublic(
        user_id=member.user_id,
        username=user.username,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        role=member.role,
        joined_at=member.joined_at,
        is_muted=member.is_muted,
    )


class ConversationService:
    """Use-cases for direct/group conversations and their members."""

    def __init__(
        self,
        session,
        *,
        repository: ConversationRepository | None = None,
        bus: EventBus | None = None,
    ) -> None:
        self.session = session
        self.repo = repository or ConversationRepository(session)
        self.bus = bus or event_bus

    # ------------------------------------------------------------------ create
    async def create_direct(
        self, current_user: User, target_user_id: UUID
    ) -> tuple[ConversationDetail, bool]:
        current_user_id = current_user.id
        if target_user_id == current_user_id:
            raise BadRequestError("You cannot start a conversation with yourself.")
        target = await self.repo.get_active_user(target_user_id)
        if target is None:
            raise NotFoundError("User not found.")
        if await self.repo.users_blocked_between(current_user_id, target.id):
            raise ForbiddenError("You cannot start a conversation with this user.")

        direct_key = ":".join(sorted((str(current_user_id), str(target.id))))
        existing = await self.repo.get_direct_by_key(direct_key)
        if existing is not None:
            return await self.get_detail(existing.id, current_user_id), False

        conversation = Conversation(
            type=ConversationType.DIRECT,
            created_by=current_user_id,
            direct_key=direct_key,
        )
        self.repo.add_conversation(conversation)
        try:
            await self.repo.flush()
        except IntegrityError:
            await self.repo.rollback()
            existing = await self.repo.get_direct_by_key(direct_key)
            if existing is not None:
                return await self.get_detail(existing.id, current_user_id), False
            raise

        self.repo.add_member(
            ConversationMember(
                conversation_id=conversation.id,
                user_id=current_user_id,
                role=MemberRole.OWNER,
            )
        )
        self.repo.add_member(
            ConversationMember(
                conversation_id=conversation.id,
                user_id=target.id,
                role=MemberRole.MEMBER,
            )
        )
        await self.repo.commit()

        detail = await self.get_detail(conversation.id, current_user_id)
        await self._publish_members(
            [current_user_id, target.id],
            "conversation.created",
            {"conversation_id": str(conversation.id), "type": ConversationType.DIRECT.value},
        )
        return detail, True

    async def create_group(
        self, current_user: User, payload: GroupConversationRequest
    ) -> ConversationDetail:
        name = payload.name.strip()
        if not name:
            raise BadRequestError("Group name is required.")

        member_ids = {member_id for member_id in payload.member_ids if member_id != current_user.id}
        if not member_ids:
            raise BadRequestError("A group needs at least one other member.")

        users = await self.repo.get_users(list(member_ids))
        if len(users) != len(member_ids) or any(not user.is_active for user in users):
            raise NotFoundError("One or more users were not found.")

        conversation = Conversation(
            type=ConversationType.GROUP,
            name=name,
            description=payload.description,
            created_by=current_user.id,
        )
        self.repo.add_conversation(conversation)
        await self.repo.flush()

        self.repo.add_member(
            ConversationMember(
                conversation_id=conversation.id,
                user_id=current_user.id,
                role=MemberRole.OWNER,
            )
        )
        for member_id in member_ids:
            self.repo.add_member(
                ConversationMember(
                    conversation_id=conversation.id,
                    user_id=member_id,
                    role=MemberRole.MEMBER,
                )
            )
        await self.repo.commit()

        detail = await self.get_detail(conversation.id, current_user.id)
        await self._publish_members(
            [current_user.id, *member_ids],
            "conversation.created",
            {
                "conversation_id": str(conversation.id),
                "type": ConversationType.GROUP.value,
                "name": name,
            },
        )
        return detail

    # -------------------------------------------------------------------- read
    async def get_detail(self, conversation_id: UUID, user_id: UUID) -> ConversationDetail:
        conversation = await self.repo.get_conversation_with_members(conversation_id)
        if conversation is None or all(
            member.user_id != user_id for member in conversation.members
        ):
            raise NotFoundError("Conversation not found.")
        return self._detail(conversation)

    async def list_conversations(self, user_id: UUID) -> list[ConversationSummary]:
        rows = await self.repo.list_summaries(user_id)
        conversation_ids = [row[0].id for row in rows]
        members_by_conversation = await self.repo.list_members_with_users(conversation_ids)

        summaries: list[ConversationSummary] = []
        for row in rows:
            conversation: Conversation = row[0]
            members = members_by_conversation.get(conversation.id, [])
            last_message = None
            if row.last_message_id is not None:
                last_message = MessagePublic(
                    id=row.last_message_id,
                    conversation_id=conversation.id,
                    sender_id=row.last_sender_id,
                    content=row.last_content,
                    message_type=row.last_message_type,
                    reply_to_id=row.last_reply_to_id,
                    edited_at=row.last_edited_at,
                    deleted_at=row.last_deleted_at,
                    created_at=row.last_created_at,
                )
            summaries.append(
                ConversationSummary(
                    id=conversation.id,
                    type=conversation.type,
                    title=self._title(conversation, members, user_id),
                    name=conversation.name,
                    avatar_url=conversation.avatar_url,
                    created_at=conversation.created_at,
                    updated_at=conversation.updated_at,
                    member_count=row.member_count,
                    unread_count=row.unread_count,
                    last_message=last_message,
                    members=[_member_public(member) for member in members],
                )
            )
        return summaries

    # ------------------------------------------------------------------ update
    async def update_conversation(
        self,
        conversation_id: UUID,
        user_id: UUID,
        payload: ConversationUpdateRequest,
    ) -> ConversationDetail:
        conversation = await self.repo.get_conversation(conversation_id)
        member = await self.repo.get_member(conversation_id, user_id)
        if conversation is None or member is None:
            raise NotFoundError("Conversation not found.")
        if conversation.type != ConversationType.GROUP:
            raise BadRequestError("Only group conversations can be updated.")
        if member.role not in _ADMIN_ROLES:
            raise ForbiddenError("Only group admins can update the conversation.")

        updates = payload.model_dump(exclude_unset=True)
        if "name" in updates:
            name = (updates["name"] or "").strip()
            if not name:
                raise BadRequestError("Group name cannot be empty.")
            conversation.name = name
        if "description" in updates:
            conversation.description = updates["description"]
        if "avatar_url" in updates:
            conversation.avatar_url = updates["avatar_url"]

        conversation.updated_at = _now()
        await self.repo.commit()

        detail = await self.get_detail(conversation_id, user_id)
        await self._publish_members(
            await self.repo.list_member_ids(conversation_id),
            "conversation.updated",
            {"conversation_id": str(conversation_id)},
        )
        return detail

    # -------------------------------------------------------------- membership
    async def add_member(
        self, conversation_id: UUID, user_id: UUID, target_user_id: UUID
    ) -> ConversationDetail:
        conversation = await self.repo.get_conversation(conversation_id)
        requester = await self.repo.get_member(conversation_id, user_id)
        if conversation is None or requester is None:
            raise NotFoundError("Conversation not found.")
        if conversation.type != ConversationType.GROUP:
            raise BadRequestError("Members can only be added to group conversations.")
        if requester.role not in _ADMIN_ROLES:
            raise ForbiddenError("Only group admins can add members.")

        target = await self.repo.get_active_user(target_user_id)
        if target is None:
            raise NotFoundError("User not found.")
        if await self.repo.get_member(conversation_id, target.id) is not None:
            raise ConflictError("User is already a member of this conversation.")

        self.repo.add_member(
            ConversationMember(
                conversation_id=conversation_id,
                user_id=target.id,
                role=MemberRole.MEMBER,
            )
        )
        conversation.updated_at = _now()
        await self.repo.commit()

        detail = await self.get_detail(conversation_id, user_id)
        await self._publish_members(
            await self.repo.list_member_ids(conversation_id),
            "conversation.member_added",
            {"conversation_id": str(conversation_id), "user_id": str(target.id)},
        )
        return detail

    async def remove_member(
        self, conversation_id: UUID, requester_id: UUID, target_id: UUID
    ) -> None:
        conversation = await self.repo.get_conversation(conversation_id)
        requester = await self.repo.get_member(conversation_id, requester_id)
        target = await self.repo.get_member(conversation_id, target_id)
        if conversation is None or requester is None or target is None:
            raise NotFoundError("Conversation membership not found.")
        if conversation.type != ConversationType.GROUP:
            raise BadRequestError("Membership changes are only supported for groups.")

        member_count = await self.repo.count_members(conversation_id)
        removing_self = target_id == requester_id
        if removing_self and requester.role == MemberRole.OWNER and member_count > 1:
            raise ForbiddenError("Transfer ownership before leaving the group.")
        if not removing_self:
            if requester.role not in _ADMIN_ROLES:
                raise ForbiddenError("Only group admins can remove members.")
            if target.role == MemberRole.OWNER:
                raise ForbiddenError("The group owner cannot be removed.")
            if requester.role == MemberRole.ADMIN and target.role == MemberRole.ADMIN:
                raise ForbiddenError("Admins cannot remove other admins.")

        await self.repo.remove_member(target)
        if member_count == 1:
            await self.session.delete(conversation)
            await self.repo.commit()
            return

        conversation.updated_at = _now()
        await self.repo.commit()

        remaining = await self.repo.list_member_ids(conversation_id)
        await self._publish_members(
            [*remaining, target_id],
            "conversation.member_removed",
            {"conversation_id": str(conversation_id), "user_id": str(target_id)},
        )

    # -------------------------------------------------------------------- read
    async def mark_read(
        self, conversation_id: UUID, user_id: UUID, last_message_id: UUID | None
    ) -> ReadStatePublic:
        member = await self.repo.get_member(conversation_id, user_id)
        if member is None:
            raise NotFoundError("Conversation not found.")

        last: Message | None
        if last_message_id is not None:
            last = await self.session.get(Message, last_message_id)
            if last is None or last.conversation_id != conversation_id:
                raise BadRequestError("Message does not belong to this conversation.")
        else:
            last = await self.repo.get_last_message(conversation_id)

        now = _now()
        if last is not None:
            member.last_read_message_id = last.id
            member.last_read_at = last.created_at
        else:
            member.last_read_at = now
        await self.repo.commit()

        unread = await self.repo.count_unread(conversation_id, user_id, member.last_read_at)
        await self._publish_members(
            await self.repo.list_member_ids(conversation_id),
            "read.receipt",
            {
                "conversation_id": str(conversation_id),
                "user_id": str(user_id),
                "last_read_message_id": (
                    str(member.last_read_message_id)
                    if member.last_read_message_id is not None
                    else None
                ),
                "last_read_at": member.last_read_at.isoformat(),
            },
        )
        return ReadStatePublic(
            conversation_id=conversation_id,
            last_read_message_id=member.last_read_message_id,
            last_read_at=member.last_read_at or now,
            unread_count=unread,
        )

    # ------------------------------------------------------------------ typing
    async def set_typing(self, conversation_id: UUID, user_id: UUID, is_typing: bool) -> None:
        member = await self.repo.get_member(conversation_id, user_id)
        if member is None:
            raise NotFoundError("Conversation not found.")

        event = envelope(
            "typing",
            {
                "conversation_id": str(conversation_id),
                "user_id": str(user_id),
                "is_typing": is_typing,
            },
        )
        for member_id in await self.repo.list_member_ids(conversation_id):
            if member_id != user_id:
                await self.bus.publish_to_user(str(member_id), event)

    # ----------------------------------------------------------------- helpers
    def _detail(self, conversation: Conversation) -> ConversationDetail:
        return ConversationDetail(
            id=conversation.id,
            type=conversation.type,
            name=conversation.name,
            description=conversation.description,
            avatar_url=conversation.avatar_url,
            created_by=conversation.created_by,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            members=[_member_public(member) for member in conversation.members],
        )

    def _title(
        self,
        conversation: Conversation,
        members: list[ConversationMember],
        user_id: UUID,
    ) -> str:
        if conversation.type == ConversationType.GROUP:
            return conversation.name or "Group"
        for member in members:
            if member.user_id != user_id:
                return member.user.full_name or member.user.username
        return conversation.name or "Direct message"

    async def _publish_members(self, member_ids: list[UUID], event_type: str, data: dict) -> None:
        event = envelope(event_type, data)
        for member_id in dict.fromkeys(member_ids):
            await self.bus.publish_to_user(str(member_id), event)
