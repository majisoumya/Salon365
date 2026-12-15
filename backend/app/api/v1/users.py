"""Staff Users and Role Assignment API Endpoints."""

import uuid
from typing import List

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_owner, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.rbac import (
    AssignBranchRoleRequest,
    UserBranchRoleRead,
    UserCreateRequest,
    UserOverrideRead,
    UserOverrideUpsertRequest,
    UserPasswordResetRequest,
    UserRead,
    UserStatusUpdateRequest,
)
from app.services.rbac_service import RbacService

router = APIRouter(prefix="/users", tags=["Staff Users"])


@router.get(
    "",
    response_model=List[UserRead],
    summary="List organization staff users",
    dependencies=[Depends(require_permission("users.manage"))],
)
async def list_users(
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns active staff users in the organization (scoped to branch receptionist/stylist for Branch Managers)."""
    users = await RbacService.list_users(db, current_user.organization_id)
    if current_user.is_owner:
        return users

    has_org_scope = any(r.branch_id is None for r in current_user.roles)
    accessible_branches = {r.branch_id for r in current_user.roles if r.branch_id is not None}
    scoped: List[UserRead] = []
    for u in users:
        role_names = {r.role_name for r in u.roles}
        if not role_names or not role_names.issubset({"receptionist", "stylist"}):
            continue
        user_branches = {r.branch_id for r in u.roles if r.branch_id}
        if not has_org_scope and not (user_branches & accessible_branches):
            continue
        scoped.append(u)
    return scoped


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create staff user",
    dependencies=[Depends(require_permission("users.manage"))],
)
async def create_user(
    payload: UserCreateRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a new staff user and assigns their initial role."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    created = await RbacService.create_staff_user(
        db=db,
        organization_id=current_user.organization_id,
        request=payload,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    # Return user read
    users = await RbacService.list_users(db, current_user.organization_id)
    user_read = next(u for u in users if u.id == created.id)
    return user_read


@router.post(
    "/{user_id}/branch-roles",
    response_model=UserBranchRoleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Assign role to user for branch or organization",
    dependencies=[Depends(require_owner)],
)
async def assign_branch_role(
    user_id: uuid.UUID,
    payload: AssignBranchRoleRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Assigns an additional role to a user for a branch or organization-wide."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    ubr = await RbacService.assign_user_branch_role(
        db=db,
        organization_id=current_user.organization_id,
        user_id=user_id,
        role_name=payload.role_name,
        branch_id=payload.branch_id,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return UserBranchRoleRead(
        id=ubr.id,
        role_name=payload.role_name,
        branch_id=ubr.branch_id,
        created_at=ubr.created_at,
    )


@router.delete(
    "/{user_id}/branch-roles/{assignment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove branch role from user",
    dependencies=[Depends(require_owner)],
)
async def remove_branch_role(
    user_id: uuid.UUID,
    assignment_id: uuid.UUID,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Removes a role assignment from a user. Sole active owner protection is enforced."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    await RbacService.remove_user_branch_role(
        db=db,
        organization_id=current_user.organization_id,
        user_id=user_id,
        assignment_id=assignment_id,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )


@router.patch(
    "/{user_id}/status",
    response_model=UserRead,
    summary="Activate, suspend, or deactivate staff account",
    dependencies=[Depends(require_permission("users.manage"))],
)
async def update_user_status(
    user_id: uuid.UUID,
    payload: UserStatusUpdateRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await RbacService.update_user_status(
        db=db,
        organization_id=current_user.organization_id,
        user_id=user_id,
        is_active=payload.is_active,
        reason=payload.reason,
        actor_user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.get(
    "/{user_id}/overrides",
    response_model=List[UserOverrideRead],
    summary="List individual user permission overrides",
    dependencies=[Depends(require_owner)],
)
async def list_user_overrides(
    user_id: uuid.UUID,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = await RbacService.list_user_overrides(db, current_user.organization_id, user_id)
    return [
        UserOverrideRead(
            id=r.id,
            permission_code=r.permission.code if r.permission else "",
            branch_id=r.branch_id,
            effect=r.effect,  # type: ignore[arg-type]
            reason=r.reason,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.put(
    "/{user_id}/overrides",
    response_model=UserOverrideRead,
    summary="Grant or deny an individual user permission override",
    dependencies=[Depends(require_owner)],
)
async def upsert_user_override(
    user_id: uuid.UUID,
    payload: UserOverrideUpsertRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await RbacService.upsert_user_override(
        db=db,
        organization_id=current_user.organization_id,
        user_id=user_id,
        permission_code=payload.permission_code,
        branch_id=payload.branch_id,
        effect=payload.effect,
        reason=payload.reason,
        actor_user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return UserOverrideRead(
        id=row.id,
        permission_code=row.permission.code if row.permission else payload.permission_code,
        branch_id=row.branch_id,
        effect=row.effect,  # type: ignore[arg-type]
        reason=row.reason,
        created_at=row.created_at,
    )


@router.delete(
    "/{user_id}/overrides/{override_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove an individual user permission override",
    dependencies=[Depends(require_owner)],
)
async def delete_user_override(
    user_id: uuid.UUID,
    override_id: uuid.UUID,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await RbacService.delete_user_override(
        db=db,
        organization_id=current_user.organization_id,
        user_id=user_id,
        override_id=override_id,
        actor_user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return None


@router.patch(
    "/{user_id}/password",
    status_code=status.HTTP_200_OK,
    summary="Set or reset a staff user's password",
    dependencies=[Depends(require_permission("users.manage"))],
)
async def reset_user_password(
    user_id: uuid.UUID,
    payload: UserPasswordResetRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await RbacService.reset_user_password(
        db=db,
        organization_id=current_user.organization_id,
        user_id=user_id,
        new_password=payload.password,
        actor_user=current_user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return {"status": "password_updated"}
