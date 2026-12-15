"""Staff Authentication Endpoints."""

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core.errors import AppException, app_exception_handler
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


def get_refresh_cookie_name(portal: Optional[str] = None) -> str:
    """Isolates refresh cookies per role portal on shared hosts (e.g. localhost) while preserving Owner/default compatibility."""
    if portal in {"branch_manager", "receptionist", "stylist"}:
        return f"{REFRESH_COOKIE_NAME}_{portal}"
    return REFRESH_COOKIE_NAME


def set_refresh_cookie(response: Response, raw_token: str, portal: Optional[str] = None) -> None:
    settings = get_settings()
    max_age = settings.REFRESH_TOKEN_TTL_DAYS * 24 * 3600
    response.set_cookie(
        key=get_refresh_cookie_name(portal),
        value=raw_token,
        max_age=max_age,
        expires=max_age,
        path="/api/v1/auth",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN != "localhost" else None,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response, portal: Optional[str] = None) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=get_refresh_cookie_name(portal),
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
        portal=payload.portal,
    )

    # Set secure HttpOnly cookie for web clients (isolated per portal on shared hosts)
    set_refresh_cookie(response, raw_refresh, portal=payload.portal)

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
    request: Request,
    response: Response,
    body: Optional[RefreshRequest] = None,
    salon360_refresh: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    settings = get_settings()
    portal = body.portal if body else None
    cookie_name = get_refresh_cookie_name(portal)

    # Prioritize portal-scoped cookie; fall back to default cookie (for owner/legacy) or body payload
    token_to_use = request.cookies.get(cookie_name)
    if not token_to_use and portal in {None, "owner"}:
        token_to_use = salon360_refresh
    if not token_to_use and body and body.refresh_token:
        token_to_use = body.refresh_token

    try:
        new_access_token, new_refresh_token, user_summary = await AuthService.refresh_session(
            db=db,
            raw_refresh_token=token_to_use or "",
        )
    except AppException as exc:
        if exc.status_code in (401, 403) and token_to_use:
            err_resp = await app_exception_handler(request, exc)
            clear_refresh_cookie(err_resp, portal=portal)
            return err_resp  # type: ignore[return-value]
        raise

    if portal is not None and not user_summary.has_role(portal):
        clear_refresh_cookie(response, portal=portal)
        raise AppException(
            code="PORTAL_ACCESS_DENIED",
            message=f"Access denied: your account is not authorized for the {portal.replace('_', ' ').title()} Portal.",
            status_code=403,
        )

    set_refresh_cookie(response, new_refresh_token, portal=portal)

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
    request: Request,
    response: Response,
    body: Optional[LogoutRequest] = None,
    salon360_refresh: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    portal = body.portal if body else None
    cookie_name = get_refresh_cookie_name(portal)
    token_to_revoke = request.cookies.get(cookie_name)
    if not token_to_revoke and portal in {None, "owner"}:
        token_to_revoke = salon360_refresh
    if not token_to_revoke and body and body.refresh_token:
        token_to_revoke = body.refresh_token

    await AuthService.logout_staff(db=db, raw_refresh_token=token_to_revoke)
    clear_refresh_cookie(response, portal=portal)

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


@router.get(
    "/permission-version",
    summary="Check Permission Revision",
    description="Lightweight endpoint returning current permission_version and active status for prompt portal refresh.",
)
async def get_permission_version_status(
    current_user: UserSummary = Depends(get_current_user),
) -> dict:
    return {
        "permission_version": current_user.permission_version,
        "is_active": current_user.is_active,
    }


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
