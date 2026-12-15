"""Roles and Permissions API Endpoints."""

import uuid
from typing import List

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cached_fetch
from app.core.deps import get_current_user, require_owner, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.rbac import PermissionRead, RoleCreateRequest, RoleRead, RoleUpdatePermissionsRequest
from app.services.rbac_service import RbacService

router = APIRouter(tags=["Roles & Permissions"])


@router.get(
    "/permissions",
    response_model=List[PermissionRead],
    summary="List system permissions",
    dependencies=[Depends(require_permission("roles.manage"))],
)
async def list_permissions(
    db: AsyncSession = Depends(get_db),
):
    """Returns all available system permissions grouped by module."""
    async def _load() -> List[PermissionRead]:
        permissions = await RbacService.list_permissions(db)
        return [PermissionRead.model_validate(p) for p in permissions]

    return await cached_fetch(db, "rbac:permissions", 120.0, _load)


@router.get(
    "/roles",
    response_model=List[RoleRead],
    summary="List roles with permissions",
    dependencies=[Depends(require_permission("roles.manage"))],
)
async def list_roles(
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns all roles available to the organization with assigned permissions."""
    async def _load() -> List[RoleRead]:
        roles = await RbacService.list_roles(db, current_user.organization_id)
        return [RoleRead.model_validate(r) for r in roles]

    return await cached_fetch(db, f"rbac:roles:{current_user.organization_id}", 60.0, _load)


@router.get(
    "/roles/{role_id}",
    response_model=RoleRead,
    summary="Get single role details",
    dependencies=[Depends(require_permission("roles.manage"))],
)
async def get_role(
    role_id: uuid.UUID,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetches details of a specific role."""
    role = await RbacService.get_role(db, role_id, current_user.organization_id)
    return role


@router.put(
    "/roles/{role_id}/permissions",
    response_model=RoleRead,
    summary="Update role permissions",
    dependencies=[Depends(require_owner)],
)
async def update_role_permissions(
    role_id: uuid.UUID,
    payload: RoleUpdatePermissionsRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Updates the permissions assigned to a role.
    Owner role permissions cannot be stripped.
    This operation is logged in the system audit trail.
    """
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    updated_role = await RbacService.update_role_permissions(
        db=db,
        role_id=role_id,
        organization_id=current_user.organization_id,
        new_permission_codes=payload.permission_codes,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return updated_role


@router.post(
    "/roles",
    response_model=RoleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create custom non-system role",
    dependencies=[Depends(require_owner)],
)
async def create_custom_role(
    payload: RoleCreateRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a customizable non-system role scoped to the organization (Owner only)."""
    return await RbacService.create_custom_role(
        db=db,
        organization_id=current_user.organization_id,
        name=payload.name,
        description=payload.description,
        permission_codes=payload.permission_codes,
        actor_user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.delete(
    "/roles/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete custom non-system role",
    dependencies=[Depends(require_owner)],
)
async def delete_custom_role(
    role_id: uuid.UUID,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deletes a customizable non-system role (system roles cannot be deleted)."""
    await RbacService.delete_custom_role(
        db=db,
        role_id=role_id,
        organization_id=current_user.organization_id,
        actor_user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return None
