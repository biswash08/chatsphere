"""Explicit transaction helpers.

Business services use these helpers so that transaction boundaries are visible
and intentional rather than relying on implicit commits.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession


@asynccontextmanager
async def transaction(session: AsyncSession) -> AsyncIterator[AsyncSession]:
    """Run a block inside a database transaction, committing on success."""
    async with session.begin():
        yield session
