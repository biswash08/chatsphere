"""Centralised exception handlers producing a consistent JSON error envelope.

Every error response has the shape::

    {
        "success": false,
        "message": "...",
        "error_code": "...",
        "details": null
    }

Internal details (stack traces, SQL errors) are logged but never leaked to
clients.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.constants import (
    ERROR_CODE_FORBIDDEN,
    ERROR_CODE_INTERNAL,
    ERROR_CODE_NOT_FOUND,
    ERROR_CODE_UNAUTHENTICATED,
    ERROR_CODE_VALIDATION,
)
from app.core.exceptions import AppError
from app.core.logging import get_logger

logger = get_logger(__name__)

_HTTP_STATUS_TO_ERROR_CODE = {
    400: "BAD_REQUEST",
    401: ERROR_CODE_UNAUTHENTICATED,
    403: ERROR_CODE_FORBIDDEN,
    404: ERROR_CODE_NOT_FOUND,
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: ERROR_CODE_VALIDATION,
    429: "RATE_LIMITED",
}


def _error_response(
    *,
    status_code: int,
    message: str,
    error_code: str,
    details: Any = None,
) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "message": message,
            "error_code": error_code,
            "details": jsonable_encoder(details),
        },
        headers=headers,
    )


async def app_exception_handler(_: Request, exc: AppError) -> JSONResponse:
    return _error_response(
        status_code=exc.status_code,
        message=exc.message,
        error_code=exc.error_code,
        details=exc.details,
    )


async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return _error_response(
        status_code=422,
        message="Request validation failed.",
        error_code=ERROR_CODE_VALIDATION,
        details=exc.errors(),
    )


async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    error_code = _HTTP_STATUS_TO_ERROR_CODE.get(exc.status_code, "HTTP_ERROR")
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return _error_response(
        status_code=exc.status_code,
        message=message,
        error_code=error_code,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception(
        "Unhandled exception while processing request",
        extra={"method": request.method, "path": request.url.path},
    )
    return _error_response(
        status_code=500,
        message="An internal server error occurred.",
        error_code=ERROR_CODE_INTERNAL,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach all exception handlers to the given FastAPI application."""
    app.add_exception_handler(AppError, app_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
