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
    UserRead,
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
    """Returns all active staff users in the organization with their assigned branch roles."""
    users = await RbacService.list_users(db, current_user.organization_id)
    return users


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
