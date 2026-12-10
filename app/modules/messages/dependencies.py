"""Dependency wiring for the messages module."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.modules.messages.service import MessageService


async def get_message_service(db: AsyncSession = Depends(get_db)) -> MessageService:
    return MessageService(db)
