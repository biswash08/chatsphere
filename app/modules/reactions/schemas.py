"""Request/response schemas for message reactions."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReactionCreateRequest(BaseModel):
    emoji: str = Field(min_length=1, max_length=32)


class ReactionPublic(BaseModel):
    emoji: str
    count: int
    reacted_by_me: bool
