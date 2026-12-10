"""FastAPI dependencies for the receipts module."""

from __future__ import annotations

from typing import Annotated

from app.database.session import get_db
from app.modules.receipts.service import ReceiptService
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession


def get_receipt_service(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ReceiptService:
    return ReceiptService(session)


ReceiptServiceDep = Annotated[ReceiptService, Depends(get_receipt_service)]
