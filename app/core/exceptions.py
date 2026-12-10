"""Reusable application exceptions.

A single :class:`AppError` hierarchy keeps error handling consistent across
every module: each subclass carries the HTTP status, a stable machine-readable
error code and a human-friendly message.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for all expected application errors."""

    status_code: int = 400
    error_code: str = "APP_ERROR"
    default_message: str = "An application error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        details: Any = None,
    ) -> None:
        self.message = message or self.default_message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.details = details
        super().__init__(self.message)


class BadRequestError(AppError):
    status_code = 400
    error_code = "BAD_REQUEST"
    default_message = "The request is invalid."


class UnauthenticatedError(AppError):
    status_code = 401
    error_code = "UNAUTHENTICATED"
    default_message = "Authentication is required."


class ForbiddenError(AppError):
    status_code = 403
    error_code = "FORBIDDEN"
    default_message = "You do not have permission to perform this action."


class NotFoundError(AppError):
    status_code = 404
    error_code = "NOT_FOUND"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    status_code = 409
    error_code = "CONFLICT"
    default_message = "The request conflicts with an existing resource."


class RateLimitedError(AppError):
    status_code = 429
    error_code = "RATE_LIMITED"
    default_message = "Too many requests. Please try again later."


class ServiceUnavailableError(AppError):
    status_code = 503
    error_code = "SERVICE_UNAVAILABLE"
    default_message = "A required service is currently unavailable."
