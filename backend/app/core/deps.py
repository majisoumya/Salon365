"""FastAPI Dependencies for Authentication, Session Resolution, and RBAC."""

import uuid
from typing import Callable, List, Optional, Set, Tuple

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.core.security import decode_access_token, decode_customer_access_token
from app.db.session import get_db
from app.models.customer import Customer
from app.services.auth_service import AuthService
from app.schemas.auth import UserSummary

security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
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
    request.state.permission_version = user_profile.permission_version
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


def _extract_request_branch_uuids(request: Request) -> List[uuid.UUID]:
    """Collects distinct valid branch UUIDs from path params, query params, and X-Branch-ID header."""
    raw_candidates = [
        request.path_params.get("branch_id"),
        request.path_params.get("b"),
        request.query_params.get("branch_id"),
        request.headers.get("x-branch-id"),
    ]
    resolved: List[uuid.UUID] = []
    for raw in raw_candidates:
        if not raw:
            continue
        try:
            parsed = uuid.UUID(str(raw))
        except ValueError:
            raise AppException(
                code="INVALID_BRANCH_ID",
                message=f"Invalid branch identifier '{raw}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if parsed not in resolved:
            resolved.append(parsed)
    return resolved


def resolve_allowed_branch_ids(
    user: Optional[UserSummary],
    permission_code: str,
) -> Optional[List[uuid.UUID]]:
    """
    Returns `None` when user holds org-wide scope for `permission_code`,
    or the explicit list of branch UUIDs the user is authorized to access.
    """
    if user is None:
        return None
    if user.is_owner or "*" in user.permissions:
        return None

    allowed: List[uuid.UUID] = []
    for assignment in user.roles:
        has_perm = "*" in assignment.permissions or permission_code in assignment.permissions
        if not has_perm:
            continue
        if assignment.branch_id is None:
            return None
        if assignment.branch_id not in allowed:
            allowed.append(assignment.branch_id)
    return allowed


def enforce_branch_access(
    user: Optional[UserSummary],
    permission_code: str,
    branch_id: Optional[uuid.UUID],
) -> None:
    """Raises 403 PERMISSION_DENIED if a branch-scoped user attempts cross-branch access."""
    if user is None or branch_id is None:
        return
    if not user.has_permission(permission_code, branch_id=branch_id):
        raise AppException(
            code="PERMISSION_DENIED",
            message=f"Access denied for branch '{branch_id}' (missing '{permission_code}').",
            status_code=status.HTTP_403_FORBIDDEN,
            details={"required_permission": permission_code, "branch_id": str(branch_id)},
        )


def require_permission(permission_code: str) -> Callable:
    """
    Dependency factory checking whether the authenticated user holds the required permission code.
    Inspects path params ('branch_id', 'b'), query param ('branch_id'), and 'X-Branch-ID' header.
    Owner role ('*') always passes.
    """

    async def permission_checker(
        request: Request,
        current_user: UserSummary = Depends(get_current_user),
    ) -> UserSummary:
        branch_uuids = _extract_request_branch_uuids(request)
        if not branch_uuids:
            if not current_user.has_permission(permission_code, branch_id=None):
                raise AppException(
                    code="PERMISSION_DENIED",
                    message=f"Access denied. Missing required permission: '{permission_code}'.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    details={"required_permission": permission_code, "branch_id": None},
                )
        else:
            for branch_uuid in branch_uuids:
                if not current_user.has_permission(permission_code, branch_id=branch_uuid):
                    raise AppException(
                        code="PERMISSION_DENIED",
                        message=f"Access denied. Missing required permission: '{permission_code}'.",
                        status_code=status.HTTP_403_FORBIDDEN,
                        details={
                            "required_permission": permission_code,
                            "branch_id": str(branch_uuid),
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
        branch_uuids = _extract_request_branch_uuids(request)
        if not branch_uuids:
            if not current_user.has_role(role_name, branch_id=None):
                raise AppException(
                    code="ROLE_REQUIRED",
                    message=f"Access restricted to users with '{role_name}' role.",
                    status_code=status.HTTP_403_FORBIDDEN,
                    details={"required_role": role_name},
                )
        else:
            for branch_uuid in branch_uuids:
                if not current_user.has_role(role_name, branch_id=branch_uuid):
                    raise AppException(
                        code="ROLE_REQUIRED",
                        message=f"Access restricted to users with '{role_name}' role.",
                        status_code=status.HTTP_403_FORBIDDEN,
                        details={"required_role": role_name, "branch_id": str(branch_uuid)},
                    )
        return current_user

    return role_checker


async def get_current_customer(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    salon360_customer_token: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> Customer:
    """Resolves the authenticated Customer from Bearer JWT or customer cookie (`typ='customer'`)."""
    raw_token = (credentials.credentials if credentials else None) or salon360_customer_token
    if not raw_token:
        raise AppException(
            code="CUSTOMER_UNAUTHORIZED",
            message="Please sign in to your customer account to continue.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    payload = decode_customer_access_token(raw_token)
    cust_id_str = payload.get("sub")
    org_id_str = payload.get("org")
    if not cust_id_str or not org_id_str:
        raise AppException(
            code="INVALID_TOKEN",
            message="Customer token payload is malformed.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        cust_uuid = uuid.UUID(cust_id_str)
        org_uuid = uuid.UUID(org_id_str)
    except ValueError:
        raise AppException(
            code="INVALID_TOKEN",
            message="Invalid customer identifier in token.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    res = await db.execute(
        select(Customer).where(
            Customer.id == cust_uuid,
            Customer.organization_id == org_uuid,
            Customer.deleted_at.is_(None),
        )
    )
    customer = res.scalar_one_or_none()
    if not customer:
        raise AppException(
            code="CUSTOMER_NOT_FOUND",
            message="Customer account not found or deactivated.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return customer
