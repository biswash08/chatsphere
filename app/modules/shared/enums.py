"""Shared enumerations used across domain models.

Enumerations are stored as ``VARCHAR`` columns with database ``CHECK``
constraints (``native_enum=False``) rather than PostgreSQL native enum types.
This keeps values validated at the database level while allowing new values to
be added with a simple migration instead of ``ALTER TYPE`` operations.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


class ConversationType(StrEnum):
    DIRECT = "direct"
    GROUP = "group"


class MemberRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class MessageType(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    FILE = "file"
    SYSTEM = "system"


class NotificationType(StrEnum):
    MESSAGE = "message"
    MENTION = "mention"
    REACTION = "reaction"
    INVITE = "invite"
    SYSTEM = "system"


def enum_type(enum_cls: type[StrEnum], name: str) -> SAEnum:
    """Build a portable, check-constrained enum column type.

    The database stores the enum *values* (e.g. ``"group"``) rather than the
    member names, and a naming convention friendly CHECK constraint is created.
    """
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )
