"""Authentication routes (``/api/v1/auth``)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.core.config import get_settings
from app.core.dependencies import get_current_user
from app.modules.auth.dependencies import get_auth_service
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
    UserPublic,
    VerifyEmailRequest,
    WsTicketResponse,
)
from app.modules.auth.service import AuthService
from app.modules.shared.responses import ApiResponse, MessageResponse
from app.modules.users.models import User
from app.redis.rate_limit import rate_limiter

settings = get_settings()

router = APIRouter(prefix="/auth", tags=["Authentication"])

_login_limiter = rate_limiter(
    "login", settings.login_rate_limit, settings.login_rate_window_seconds
)
_register_limiter = rate_limiter(
    "register", settings.register_rate_limit, settings.register_rate_window_seconds
)
_refresh_limiter = rate_limiter(
    "refresh", settings.refresh_rate_limit, settings.refresh_rate_window_seconds
)
_password_limiter = rate_limiter(
    "password", settings.password_reset_rate_limit, settings.password_reset_rate_window_seconds
)


@router.post(
    "/register",
    response_model=ApiResponse[UserPublic],
    status_code=status.HTTP_201_CREATED,
    summary="Register a new account",
    dependencies=[Depends(_register_limiter)],
)
async def register(
    payload: RegisterRequest,
    service: AuthService = Depends(get_auth_service),
) -> ApiResponse[UserPublic]:
    user = await service.register(payload)
    return ApiResponse(
        message="Registration successful. Please verify your email.",
        data=UserPublic.model_validate(user),
    )


@router.post(
    "/login",
    response_model=ApiResponse[TokenPair],
    summary="Authenticate and receive a token pair",
    dependencies=[Depends(_login_limiter)],
)
async def login(
    payload: LoginRequest,
    service: AuthService = Depends(get_auth_service),
) -> ApiResponse[TokenPair]:
    tokens = await service.login(payload)
    return ApiResponse(message="Login successful.", data=tokens)


@router.post(
    "/refresh",
    response_model=ApiResponse[TokenPair],
    summary="Rotate a refresh token",
    dependencies=[Depends(_refresh_limiter)],
)
async def refresh(
    payload: RefreshRequest,
    service: AuthService = Depends(get_auth_service),
) -> ApiResponse[TokenPair]:
    tokens = await service.refresh(payload.refresh_token)
    return ApiResponse(message="Token refreshed.", data=tokens)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Revoke a single refresh session",
)
async def logout(
    payload: LogoutRequest,
    service: AuthService = Depends(get_auth_service),
) -> Response:
    await service.logout(payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Revoke every session for the current user",
)
async def logout_all(
    current_user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    await service.logout_all(current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/me",
    response_model=ApiResponse[UserPublic],
    summary="Get the authenticated user",
)
async def read_me(
    current_user: User = Depends(get_current_user),
) -> ApiResponse[UserPublic]:
    return ApiResponse(
        message="Current user retrieved.",
        data=UserPublic.model_validate(current_user),
    )


@router.post(
    "/password/forgot",
    response_model=MessageResponse,
    summary="Request a password reset email",
    dependencies=[Depends(_password_limiter)],
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    await service.forgot_password(str(payload.email))
    return MessageResponse(message="If an account exists, a password reset email has been sent.")


@router.post(
    "/password/reset",
    response_model=MessageResponse,
    summary="Reset a password using a one-time token",
    dependencies=[Depends(_password_limiter)],
)
async def reset_password(
    payload: ResetPasswordRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    await service.reset_password(payload.token, payload.new_password)
    return MessageResponse(message="Password has been reset.")


@router.post(
    "/verify-email",
    response_model=MessageResponse,
    summary="Verify an email address using a one-time token",
)
async def verify_email(
    payload: VerifyEmailRequest,
    service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    await service.verify_email(payload.token)
    return MessageResponse(message="Email verified successfully.")


@router.post(
    "/ws-ticket",
    response_model=ApiResponse[WsTicketResponse],
    summary="Issue a short-lived, single-use WebSocket ticket",
)
async def create_ws_ticket(
    current_user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> ApiResponse[WsTicketResponse]:
    ticket = await service.issue_ws_ticket(current_user)
    return ApiResponse(message="WebSocket ticket issued.", data=ticket)
