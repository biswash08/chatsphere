"""FastAPI dependencies for the reactions module."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.modules.reactions.service import ReactionService


def get_reaction_service(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ReactionService:
    return ReactionService(session)


ReactionServiceDep = Annotated[ReactionService, Depends(get_reaction_service)]
