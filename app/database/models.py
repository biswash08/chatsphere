"""Model registry.

Importing this module registers every ORM model on :attr:`Base.metadata`.
Alembic's ``env.py`` and the test suite import this module so that all tables
and relationships are visible in one place.
"""

from __future__ import annotations

from app.background.models import OutboxEvent
from app.modules.auth.models import RefreshSession
from app.modules.blocks.models import UserBlock
from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.media.models import Attachment
from app.modules.messages.models import Message, MessageReceipt
from app.modules.notifications.models import Notification
from app.modules.reactions.models import MessageReaction
from app.modules.users.models import User

__all__ = [
    "Attachment",
    "Conversation",
    "ConversationMember",
    "Message",
    "MessageReceipt",
    "MessageReaction",
    "Notification",
    "OutboxEvent",
    "RefreshSession",
    "User",
    "UserBlock",
]
