"""Standard API response envelopes."""

from __future__ import annotations

from pydantic import BaseModel


class ApiResponse[T](BaseModel):
    """Successful response envelope: ``{success, message, data}``."""

    success: bool = True
    message: str = "OK"
    data: T | None = None


class MessageResponse(BaseModel):
    """Response envelope for operations that return no data."""

    success: bool = True
    message: str
    data: None = None
