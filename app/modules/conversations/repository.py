"""Database access for conversations and membership."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.modules.blocks.models import UserBlock
from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.messages.models import Message
from app.modules.users.models import User


class ConversationRepository:
    """Concentrates queries used by the conversations module."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------- users
    async def get_active_user(self, user_id: UUID) -> User | None:
        user = await self.session.get(User, user_id)
        if user is not None and user.is_active:
            return user
        return None

    async def get_users(self, user_ids: list[UUID]) -> list[User]:
        if not user_ids:
            return []
        result = await self.session.scalars(select(User).where(User.id.in_(user_ids)))
        return list(result)

    async def users_blocked_between(self, first: UUID, second: UUID) -> bool:
        stmt = (
            select(UserBlock.id)
            .where(
                or_(
                    and_(UserBlock.blocker_id == first, UserBlock.blocked_id == second),
                    and_(UserBlock.blocker_id == second, UserBlock.blocked_id == first),
                )
            )
            .limit(1)
        )
        return await self.session.scalar(stmt) is not None

    # ----------------------------------------------------------- conversations
    async def get_conversation(self, conversation_id: UUID) -> Conversation | None:
        return await self.session.get(Conversation, conversation_id)

    async def get_direct_by_key(self, direct_key: str) -> Conversation | None:
        return await self.session.scalar(
            select(Conversation).where(Conversation.direct_key == direct_key)
        )

    async def get_conversation_with_members(self, conversation_id: UUID) -> Conversation | None:
        stmt = (
            select(Conversation)
            .where(Conversation.id == conversation_id)
            .options(selectinload(Conversation.members).selectinload(ConversationMember.user))
        )
        return await self.session.scalar(stmt)

    def add_conversation(self, conversation: Conversation) -> None:
        self.session.add(conversation)

    # -------------------------------------------------------------- membership
    async def get_member(self, conversation_id: UUID, user_id: UUID) -> ConversationMember | None:
        stmt = select(ConversationMember).where(
            ConversationMember.conversation_id == conversation_id,
            ConversationMember.user_id == user_id,
        )
        return await self.session.scalar(stmt)

    async def list_member_ids(self, conversation_id: UUID) -> list[UUID]:
        result = await self.session.scalars(
            select(ConversationMember.user_id).where(
                ConversationMember.conversation_id == conversation_id
            )
        )
        return list(result)

    async def count_members(self, conversation_id: UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(ConversationMember)
            .where(ConversationMember.conversation_id == conversation_id)
        )
        return await self.session.scalar(stmt) or 0

    def add_member(self, member: ConversationMember) -> None:
        self.session.add(member)

    async def remove_member(self, member: ConversationMember) -> None:
        await self.session.delete(member)

    async def list_members_with_users(
        self, conversation_ids: list[UUID]
    ) -> dict[UUID, list[ConversationMember]]:
        if not conversation_ids:
            return {}
        stmt = (
            select(ConversationMember)
            .where(ConversationMember.conversation_id.in_(conversation_ids))
            .options(selectinload(ConversationMember.user))
            .order_by(ConversationMember.joined_at)
        )
        grouped: dict[UUID, list[ConversationMember]] = {}
        for member in await self.session.scalars(stmt):
            grouped.setdefault(member.conversation_id, []).append(member)
        return grouped

    # ------------------------------------------------------------- list/summary
    async def list_summaries(self, user_id: UUID) -> list:
        last_message_ranked = (
            select(
                Message.id.label("message_id"),
                Message.conversation_id.label("conversation_id"),
                Message.sender_id.label("sender_id"),
                Message.content.label("content"),
                Message.message_type.label("message_type"),
                Message.reply_to_id.label("reply_to_id"),
                Message.edited_at.label("edited_at"),
                Message.deleted_at.label("deleted_at"),
                Message.created_at.label("created_at"),
                func.row_number()
                .over(
                    partition_by=Message.conversation_id,
                    order_by=(Message.created_at.desc(), Message.id.desc()),
                )
                .label("rank"),
            )
            .where(Message.deleted_at.is_(None))
            .subquery()
        )
        last_message = select(last_message_ranked).where(last_message_ranked.c.rank == 1).subquery()

        member_alias = aliased(ConversationMember)
        member_count = (
            select(func.count(member_alias.id))
            .where(member_alias.conversation_id == Conversation.id)
            .correlate(Conversation)
            .scalar_subquery()
        )
        unread_count = (
            select(func.count(Message.id))
            .where(
                Message.conversation_id == Conversation.id,
                Message.deleted_at.is_(None),
                Message.sender_id != user_id,
                or_(
                    ConversationMember.last_read_at.is_(None),
                    Message.created_at > ConversationMember.last_read_at,
                ),
            )
            .correlate(Conversation, ConversationMember)
            .scalar_subquery()
        )

        stmt = (
            select(
                Conversation,
                member_count.label("member_count"),
                unread_count.label("unread_count"),
                last_message.c.message_id.label("last_message_id"),
                last_message.c.sender_id.label("last_sender_id"),
                last_message.c.content.label("last_content"),
                last_message.c.message_type.label("last_message_type"),
                last_message.c.reply_to_id.label("last_reply_to_id"),
                last_message.c.edited_at.label("last_edited_at"),
                last_message.c.deleted_at.label("last_deleted_at"),
                last_message.c.created_at.label("last_created_at"),
            )
            .join(
                ConversationMember,
                ConversationMember.conversation_id == Conversation.id,
            )
            .outerjoin(last_message, last_message.c.conversation_id == Conversation.id)
            .where(ConversationMember.user_id == user_id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        )
        return list((await self.session.execute(stmt)).all())

    # ------------------------------------------------------------------ helpers
    async def get_last_message(self, conversation_id: UUID) -> Message | None:
        stmt = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.deleted_at.is_(None),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(1)
        )
        return await self.session.scalar(stmt)

    async def count_unread(
        self, conversation_id: UUID, user_id: UUID, since: datetime | None
    ) -> int:
        stmt = select(func.count(Message.id)).where(
            Message.conversation_id == conversation_id,
            Message.deleted_at.is_(None),
            Message.sender_id != user_id,
        )
        if since is not None:
            stmt = stmt.where(Message.created_at > since)
        return await self.session.scalar(stmt) or 0

    async def flush(self) -> None:
        await self.session.flush()

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()
