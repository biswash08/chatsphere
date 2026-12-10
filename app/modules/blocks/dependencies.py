"""FastAPI dependencies for the blocks module."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.modules.blocks.service import BlockService


def get_block_service(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> BlockService:
    return BlockService(session)


BlockServiceDep = Annotated[BlockService, Depends(get_block_service)]
