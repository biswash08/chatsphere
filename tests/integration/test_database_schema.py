"""Database schema tests: constraints, relationships and cascades.

These tests run against a real PostgreSQL database (see ``conftest.py``) and are
rolled back after each test.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from app.background.models import OutboxEvent
from app.modules.blocks.models import UserBlock
from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.media.models import Attachment
from app.modules.messages.models import Message, MessageReceipt
from app.modules.notifications.models import Notification
from app.modules.reactions.models import MessageReaction
from app.modules.shared.enums import (
    ConversationType,
    MemberRole,
    MessageType,
    NotificationType,
)
from app.modules.users.models import User
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload


async def _create_user(session, username: str) -> User:
    user = User(
        username=username,
        email=f"{username}@example.com",
        hashed_password="hashed-password",
    )
    session.add(user)
    await session.flush()
    return user


async def _create_direct_conversation(session, first: User, second: User) -> Conversation:
    direct_key = ":".join(sorted([str(first.id), str(second.id)]))
    conversation = Conversation(
        type=ConversationType.DIRECT,
        created_by=first.id,
        direct_key=direct_key,
    )
    session.add(conversation)
    await session.flush()
    return conversation


async def _create_text_message(session, conversation: Conversation, sender: User) -> Message:
    message = Message(
        conversation_id=conversation.id,
        sender_id=sender.id,
        content="hello",
        message_type=MessageType.TEXT,
    )
    session.add(message)
    await session.flush()
    return message


async def test_username_must_be_unique(db_session) -> None:
    await _create_user(db_session, "alice")
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                User(
                    username="alice",
                    email="other-alice@example.com",
                    hashed_password="x",
                )
            )
            await db_session.flush()


async def test_username_minimum_length_enforced(db_session) -> None:
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(User(username="ab", email="ab@example.com", hashed_password="x"))
            await db_session.flush()


async def test_direct_conversation_requires_direct_key(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(Conversation(type=ConversationType.DIRECT, created_by=alice.id))
            await db_session.flush()


async def test_direct_conversation_key_is_unique(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    bob = await _create_user(db_session, "bob")
    conversation = await _create_direct_conversation(db_session, alice, bob)

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Conversation(
                    type=ConversationType.DIRECT,
                    created_by=alice.id,
                    direct_key=conversation.direct_key,
                )
            )
            await db_session.flush()


async def test_membership_unique_and_default_role(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    bob = await _create_user(db_session, "bob")
    conversation = await _create_direct_conversation(db_session, alice, bob)

    member = ConversationMember(conversation_id=conversation.id, user_id=alice.id)
    db_session.add(member)
    await db_session.flush()

    await db_session.refresh(member, ["role", "is_muted"])
    assert member.role == MemberRole.MEMBER
    assert member.is_muted is False

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(ConversationMember(conversation_id=conversation.id, user_id=alice.id))
            await db_session.flush()


async def test_conversation_and_message_relationships(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    bob = await _create_user(db_session, "bob")
    conversation = await _create_direct_conversation(db_session, alice, bob)
    db_session.add_all(
        [
            ConversationMember(conversation_id=conversation.id, user_id=alice.id),
            ConversationMember(conversation_id=conversation.id, user_id=bob.id),
        ]
    )
    await db_session.flush()

    parent = await _create_text_message(db_session, conversation, alice)
    reply = Message(
        conversation_id=conversation.id,
        sender_id=bob.id,
        content="hi back",
        message_type=MessageType.TEXT,
        reply_to_id=parent.id,
    )
    db_session.add(reply)
    await db_session.flush()

    loaded_reply = (
        await db_session.execute(
            select(Message).options(selectinload(Message.reply_to)).where(Message.id == reply.id)
        )
    ).scalar_one()
    assert loaded_reply.reply_to is not None
    assert loaded_reply.reply_to.id == parent.id

    loaded_conversation = (
        await db_session.execute(
            select(Conversation)
            .options(selectinload(Conversation.members))
            .where(Conversation.id == conversation.id)
        )
    ).scalar_one()
    member_ids = {member.user_id for member in loaded_conversation.members}
    assert member_ids == {alice.id, bob.id}


async def test_reaction_is_unique_per_user_message_emoji(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    bob = await _create_user(db_session, "bob")
    conversation = await _create_direct_conversation(db_session, alice, bob)
    message = await _create_text_message(db_session, conversation, alice)

    db_session.add(MessageReaction(message_id=message.id, user_id=bob.id, emoji="thumbsup"))
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(MessageReaction(message_id=message.id, user_id=bob.id, emoji="thumbsup"))
            await db_session.flush()


async def test_receipt_requires_a_timestamp(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    bob = await _create_user(db_session, "bob")
    conversation = await _create_direct_conversation(db_session, alice, bob)
    message = await _create_text_message(db_session, conversation, alice)

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(MessageReceipt(message_id=message.id, user_id=bob.id))
            await db_session.flush()


async def test_user_cannot_block_self(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(UserBlock(blocker_id=alice.id, blocked_id=alice.id))
            await db_session.flush()


async def test_deleting_message_cascades_children(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    bob = await _create_user(db_session, "bob")
    conversation = await _create_direct_conversation(db_session, alice, bob)
    message = await _create_text_message(db_session, conversation, alice)

    db_session.add_all(
        [
            Attachment(
                message_id=message.id,
                uploader_id=alice.id,
                file_name="notes.txt",
                storage_key="attachments/notes.txt",
                mime_type="text/plain",
                file_size=12,
            ),
            MessageReaction(message_id=message.id, user_id=bob.id, emoji="heart"),
            MessageReceipt(
                message_id=message.id,
                user_id=bob.id,
                delivered_at=datetime.now(UTC),
            ),
        ]
    )
    await db_session.flush()

    await db_session.execute(delete(Message).where(Message.id == message.id))

    for model in (Attachment, MessageReaction, MessageReceipt):
        remaining = await db_session.scalar(
            select(func.count()).select_from(model).where(model.message_id == message.id)
        )
        assert remaining == 0


async def test_notification_defaults(db_session) -> None:
    alice = await _create_user(db_session, "alice")
    notification = Notification(
        user_id=alice.id,
        type=NotificationType.MESSAGE,
        title="New message",
    )
    db_session.add(notification)
    await db_session.flush()
    await db_session.refresh(notification, ["payload", "is_read"])

    assert notification.payload == {}
    assert notification.is_read is False


async def test_outbox_event_defaults(db_session) -> None:
    event = OutboxEvent(event_type="message.created", aggregate_id=uuid.uuid4())
    db_session.add(event)
    await db_session.flush()
    await db_session.refresh(event, ["payload", "attempts", "processed_at"])

    assert event.payload == {}
    assert event.attempts == 0
    assert event.processed_at is None
