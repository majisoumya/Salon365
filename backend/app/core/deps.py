"""FastAPI Dependencies for Authentication, Session Resolution, and RBAC."""

import uuid
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.core.security import decode_access_token
from app.db.session import get_db
from app.services.auth_service import AuthService
from app.schemas.auth import UserSummary

security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: AsyncSession = Depends(get_db),
) -> UserSummary:
    """Extracts, verifies JWT access token and resolves current user profile."""
    if not credentials or not credentials.credentials:
        raise AppException(
            code="UNAUTHORIZED",
            message="Authentication credentials required. Please provide a valid Bearer token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    token = credentials.credentials
    payload = decode_access_token(token)
    user_id_str = payload.get("sub")

    if not user_id_str:
        raise AppException(
            code="INVALID_TOKEN",
            message="Token payload is malformed.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        user_uuid = uuid.UUID(user_id_str)
    except ValueError:
        raise AppException(
            code="INVALID_TOKEN",
            message="Invalid user identifier in token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user_profile = await AuthService.get_user_profile(db, user_uuid)
    return user_profile


def require_permission(permission_code: str) -> Callable:
    """Dependency factory checking whether the authenticated user holds the required permission code."""

    async def permission_checker(
        current_user: UserSummary = Depends(get_current_user),
    ) -> UserSummary:
        # Owner possesses '*' wild-card permission
        if "*" in current_user.permissions or permission_code in current_user.permissions:
            return current_user

        raise AppException(
            code="PERMISSION_DENIED",
            message=f"Access denied. Missing required permission: '{permission_code}'.",
            status_code=status.HTTP_403_FORBIDDEN,
            details={"required_permission": permission_code},
        )

    return permission_checker
