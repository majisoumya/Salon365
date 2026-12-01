"""FastAPI Dependencies for Authentication, Session Resolution, and RBAC."""

import uuid
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, Request, status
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


async def get_optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: AsyncSession = Depends(get_db),
) -> Optional[UserSummary]:
    """Resolves user if bearer token is provided; returns None otherwise without failing."""
    if not credentials or not credentials.credentials:
        return None
    try:
        token = credentials.credentials
        payload = decode_access_token(token)
        user_id_str = payload.get("sub")
        if not user_id_str:
            return None
        user_uuid = uuid.UUID(user_id_str)
        return await AuthService.get_user_profile(db, user_uuid)
    except Exception:
        return None


def require_permission(permission_code: str) -> Callable:
    """
    Dependency factory checking whether the authenticated user holds the required permission code.
    Inspects Request path parameters ('branch_id', 'b') or 'X-Branch-ID' header to enforce branch scoping.
    Owner role ('*') always passes.
    """

    async def permission_checker(
        request: Request,
        current_user: UserSummary = Depends(get_current_user),
    ) -> UserSummary:
        # Check if branch_id is present in path or header
        raw_branch_id = (
            request.path_params.get("branch_id")
            or request.path_params.get("b")
            or request.headers.get("x-branch-id")
        )
        branch_uuid: Optional[uuid.UUID] = None
        if raw_branch_id:
            try:
                branch_uuid = uuid.UUID(str(raw_branch_id))
            except ValueError:
                pass

        if not current_user.has_permission(permission_code, branch_id=branch_uuid):
            raise AppException(
                code="PERMISSION_DENIED",
                message=f"Access denied. Missing required permission: '{permission_code}'.",
                status_code=status.HTTP_403_FORBIDDEN,
                details={
                    "required_permission": permission_code,
                    "branch_id": str(branch_uuid) if branch_uuid else None,
                },
            )

        return current_user

    return permission_checker


async def require_owner(
    current_user: UserSummary = Depends(get_current_user),
) -> UserSummary:
    """Dependency verifying that the caller holds the Organization Owner role."""
    if not (current_user.has_role("owner") or "*" in current_user.permissions):
        raise AppException(
            code="OWNER_ACCESS_REQUIRED",
            message="Administrative operation restricted to organization owners.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return current_user


def require_role(role_name: str) -> Callable:
    """Dependency factory checking whether the user holds a specific role."""

    async def role_checker(
        request: Request,
        current_user: UserSummary = Depends(get_current_user),
    ) -> UserSummary:
        raw_branch_id = (
            request.path_params.get("branch_id")
            or request.path_params.get("b")
            or request.headers.get("x-branch-id")
        )
        branch_uuid: Optional[uuid.UUID] = None
        if raw_branch_id:
            try:
                branch_uuid = uuid.UUID(str(raw_branch_id))
            except ValueError:
                pass

        if not current_user.has_role(role_name, branch_id=branch_uuid):
            raise AppException(
                code="ROLE_REQUIRED",
                message=f"Access restricted to users with '{role_name}' role.",
                status_code=status.HTTP_403_FORBIDDEN,
                details={"required_role": role_name},
            )
        return current_user

    return role_checker
