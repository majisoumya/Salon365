"""Staff Authentication Endpoints."""

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.db.session import get_db
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    PasswordResetChallengeResponse,
    RefreshRequest,
    StaffForgotPasswordRequest,
    StaffPasswordResetResponse,
    StaffResetPasswordRequest,
    TokenResponse,
    UserSummary,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "salon360_refresh"


def set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    max_age = settings.REFRESH_TOKEN_TTL_DAYS * 24 * 3600
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_token,
        max_age=max_age,
        expires=max_age,
        path="/api/v1/auth",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN != "localhost" else None,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN != "localhost" else None,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Staff Login",
    description="Authenticates staff/admin user with email and password, returning short-lived JWT and setting HttpOnly refresh cookie.",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    settings = get_settings()
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    access_token, raw_refresh, user_summary = await AuthService.authenticate_staff(
        db=db,
        email=payload.email,
        password=payload.password,
        ip_address=client_ip,
        user_agent=user_agent,
    )

    # Set secure HttpOnly cookie for web clients
    set_refresh_cookie(response, raw_refresh)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
        user=user_summary,
        refresh_token=raw_refresh,  # also provided in body for non-browser/API clients
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate Session Refresh Token",
    description="Rotates the refresh token and returns a new access token.",
)
async def refresh_token(
    response: Response,
    body: Optional[RefreshRequest] = None,
    salon360_refresh: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    settings = get_settings()

    # Prioritize cookie; fall back to body payload
    token_to_use = salon360_refresh
    if not token_to_use and body and body.refresh_token:
        token_to_use = body.refresh_token

    new_access_token, new_refresh_token, user_summary = await AuthService.refresh_session(
        db=db,
        raw_refresh_token=token_to_use or "",
    )

    set_refresh_cookie(response, new_refresh_token)

    return TokenResponse(
        access_token=new_access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
        user=user_summary,
        refresh_token=new_refresh_token,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Staff Logout",
    description="Revokes active session refresh token and clears browser cookies.",
)
async def logout(
    response: Response,
    body: Optional[LogoutRequest] = None,
    salon360_refresh: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    token_to_revoke = salon360_refresh
    if not token_to_revoke and body and body.refresh_token:
        token_to_revoke = body.refresh_token

    await AuthService.logout_staff(db=db, raw_refresh_token=token_to_revoke)
    clear_refresh_cookie(response)

    return {"status": "logged_out", "message": "Session successfully terminated."}


@router.get(
    "/me",
    response_model=UserSummary,
    summary="Get Current User Profile",
    description="Returns current authenticated user details, assigned branch roles, and granular permissions.",
)
async def get_me(
    current_user: UserSummary = Depends(get_current_user),
) -> UserSummary:
    return current_user


@router.post(
    "/forgot-password",
    response_model=PasswordResetChallengeResponse,
    status_code=status.HTTP_200_OK,
    summary="Request Staff Password Reset",
    description="Generates a time-limited 6-digit OTP reset challenge for a registered staff/owner email.",
)
async def forgot_staff_password(
    payload: StaffForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> PasswordResetChallengeResponse:
    challenge = await AuthService.request_password_reset(db=db, email=str(payload.email))
    return PasswordResetChallengeResponse(**challenge)


@router.post(
    "/reset-password",
    response_model=StaffPasswordResetResponse,
    status_code=status.HTTP_200_OK,
    summary="Complete Staff Password Reset",
    description="Verifies the OTP challenge and updates the staff account password, revoking active sessions.",
)
async def reset_staff_password(
    payload: StaffResetPasswordRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> StaffPasswordResetResponse:
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    await AuthService.reset_password(
        db=db,
        challenge_token=payload.challenge_token,
        otp=payload.otp,
        new_password=payload.new_password,
        ip_address=client_ip,
        user_agent=user_agent,
    )
    clear_refresh_cookie(response)
    return StaffPasswordResetResponse(
        status="password_reset",
        message="Password reset successfully. You can now sign in with your new password.",
    )
