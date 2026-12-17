"""Branch Operations, Operating Hours, Closures, and Settings API Endpoints."""

import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cached_fetch, user_scope_key
from app.core.deps import get_current_user, require_owner, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.tenancy import (
    BranchClosureCreate,
    BranchClosureRead,
    BranchCreate,
    BranchHoursItem,
    BranchHoursUpdate,
    BranchRead,
    BranchUpdate,
    BusinessSettingsUpdate,
    CloneBranchSettingsRequest,
)
from app.services.branch_service import BranchService, _format_time
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/branches", tags=["Branches"])
public_router = APIRouter(prefix="/public/branches", tags=["Public"])


def _branch_to_read(b) -> BranchRead:
    hours_read = [
        BranchHoursItem(
            weekday=h.weekday,
            open_time=_format_time(h.open_time),
            close_time=_format_time(h.close_time),
            is_closed=h.is_closed,
        )
        for h in b.hours
    ]
    closures_read = [
        BranchClosureRead(
            id=c.id,
            branch_id=c.branch_id,
            start_date=c.start_date,
            end_date=c.end_date,
            reason=c.reason,
            override_open_time=_format_time(c.override_open_time) if c.override_open_time else None,
            override_close_time=_format_time(c.override_close_time) if c.override_close_time else None,
        )
        for c in b.closures
    ]
    return BranchRead(
        id=b.id,
        organization_id=b.organization_id,
        name=b.name,
        code=b.code,
        address=b.address,
        city=b.city,
        phone=b.phone,
        whatsapp_phone_number_id=b.whatsapp_phone_number_id,
        timezone=b.timezone,
        is_active=b.is_active,
        public_slug=b.public_slug,
        hours=hours_read,
        closures=closures_read,
    )


# ---------------------------------------------------------------------------
# Staff & Administration Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=List[BranchRead],
    summary="List accessible branches",
)
async def list_branches(
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns branches accessible to the staff member."""
    cache_key = f"branch:list:{current_user.organization_id}:{user_scope_key(current_user)}"

    async def _load() -> List[BranchRead]:
        branches = await BranchService.list_branches(db, current_user.organization_id, current_user)
        return [_branch_to_read(b) for b in branches]

    return await cached_fetch(db, cache_key, 60.0, _load)


@router.post(
    "",
    response_model=BranchRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new branch",
    dependencies=[Depends(require_permission("branches.manage"))],
)
async def create_branch(
    payload: BranchCreate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Creates a new branch and seeds initial 7-day operating hours."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    branch = await BranchService.create_branch(
        db=db,
        organization_id=current_user.organization_id,
        data=payload,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _branch_to_read(branch)


@router.get(
    "/{branch_id}",
    response_model=BranchRead,
    summary="Get single branch details",
)
async def get_branch(
    branch_id: uuid.UUID,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetches details, hours, and scheduled closures for a branch."""
    branch = await BranchService.get_branch(db, branch_id, current_user.organization_id)
    return _branch_to_read(branch)


@router.patch(
    "/{branch_id}",
    response_model=BranchRead,
    summary="Update branch details",
    dependencies=[Depends(require_permission("settings.manage"))],
)
async def update_branch(
    branch_id: uuid.UUID,
    payload: BranchUpdate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates branch profile (address, phone, timezone, active status)."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    branch = await BranchService.update_branch(
        db=db,
        branch_id=branch_id,
        organization_id=current_user.organization_id,
        data=payload,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _branch_to_read(branch)


@router.delete(
    "/{branch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a salon branch",
    dependencies=[Depends(require_permission("branches.delete"))],
)
async def delete_branch(
    branch_id: uuid.UUID,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Archives/deletes a branch (Owner or roles granted branches.delete only)."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    await BranchService.delete_branch(
        db=db,
        branch_id=branch_id,
        organization_id=current_user.organization_id,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return None


# ---------------------------------------------------------------------------
# Operating Hours Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/{branch_id}/hours",
    response_model=List[BranchHoursItem],
    summary="Get weekly operating hours",
)
async def get_branch_hours(
    branch_id: uuid.UUID,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetches the 7-day weekly operating hours for a branch."""
    branch = await BranchService.get_branch(db, branch_id, current_user.organization_id)
    return [
        BranchHoursItem(
            weekday=h.weekday,
            open_time=_format_time(h.open_time),
            close_time=_format_time(h.close_time),
            is_closed=h.is_closed,
        )
        for h in branch.hours
    ]


@router.put(
    "/{branch_id}/hours",
    response_model=List[BranchHoursItem],
    summary="Replace weekly operating hours",
    dependencies=[Depends(require_permission("settings.manage"))],
)
async def set_branch_hours(
    branch_id: uuid.UUID,
    payload: BranchHoursUpdate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Replaces all 7 weekdays of operating hours for the branch."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    updated = await BranchService.set_branch_hours(
        db=db,
        branch_id=branch_id,
        organization_id=current_user.organization_id,
        hours_items=payload.hours,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return [
        BranchHoursItem(
            weekday=h.weekday,
            open_time=_format_time(h.open_time),
            close_time=_format_time(h.close_time),
            is_closed=h.is_closed,
        )
        for h in updated
    ]


# ---------------------------------------------------------------------------
# Closures & Holidays Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/{branch_id}/closures",
    response_model=List[BranchClosureRead],
    summary="List scheduled closures and holidays",
)
async def list_branch_closures(
    branch_id: uuid.UUID,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists upcoming or scheduled holidays and closures."""
    branch = await BranchService.get_branch(db, branch_id, current_user.organization_id)
    return [
        BranchClosureRead(
            id=c.id,
            branch_id=c.branch_id,
            start_date=c.start_date,
            end_date=c.end_date,
            reason=c.reason,
            override_open_time=_format_time(c.override_open_time) if c.override_open_time else None,
            override_close_time=_format_time(c.override_close_time) if c.override_close_time else None,
        )
        for c in branch.closures
    ]


@router.post(
    "/{branch_id}/closures",
    response_model=BranchClosureRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add scheduled holiday or closure",
    dependencies=[Depends(require_permission("settings.manage"))],
)
async def add_branch_closure(
    branch_id: uuid.UUID,
    payload: BranchClosureCreate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Adds a holiday, closure, or operating hour override."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    closure = await BranchService.add_branch_closure(
        db=db,
        branch_id=branch_id,
        organization_id=current_user.organization_id,
        data=payload,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return BranchClosureRead(
        id=closure.id,
        branch_id=closure.branch_id,
        start_date=closure.start_date,
        end_date=closure.end_date,
        reason=closure.reason,
        override_open_time=_format_time(closure.override_open_time) if closure.override_open_time else None,
        override_close_time=_format_time(closure.override_close_time) if closure.override_close_time else None,
    )


@router.delete(
    "/{branch_id}/closures/{closure_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete holiday or closure",
    dependencies=[Depends(require_permission("settings.manage"))],
)
async def delete_branch_closure(
    branch_id: uuid.UUID,
    closure_id: uuid.UUID,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Removes a scheduled holiday or operating closure."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    await BranchService.delete_branch_closure(
        db=db,
        branch_id=branch_id,
        closure_id=closure_id,
        organization_id=current_user.organization_id,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )


# ---------------------------------------------------------------------------
# Branch Settings & Cloning Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/{branch_id}/settings",
    response_model=Dict[str, Any],
    summary="Get effective branch settings",
)
async def get_branch_settings(
    branch_id: uuid.UUID,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Resolves hierarchical business settings for this branch."""
    settings = await SettingsService.get_effective_settings(
        db=db,
        organization_id=current_user.organization_id,
        branch_id=branch_id,
    )
    return settings


@router.put(
    "/{branch_id}/settings",
    response_model=Dict[str, Any],
    summary="Update branch settings",
    dependencies=[Depends(require_permission("settings.manage"))],
)
async def update_branch_settings(
    branch_id: uuid.UUID,
    payload: BusinessSettingsUpdate,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates branch-level business settings."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    updated = await SettingsService.update_settings(
        db=db,
        organization_id=current_user.organization_id,
        branch_id=branch_id,
        settings_dict=payload.settings,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return updated


@router.post(
    "/{branch_id}/clone-settings",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Clone settings from another branch",
    dependencies=[Depends(require_permission("branches.manage"))],
)
async def clone_branch_settings(
    branch_id: uuid.UUID,
    payload: CloneBranchSettingsRequest,
    request: Request,
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Copies operating hours and branch settings from source branch."""
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    await BranchService.clone_branch_settings(
        db=db,
        target_branch_id=branch_id,
        source_branch_id=payload.source_branch_id,
        organization_id=current_user.organization_id,
        actor_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
    )


# ---------------------------------------------------------------------------
# Public Endpoint for Online Booking Site
# ---------------------------------------------------------------------------

@public_router.get(
    "",
    response_model=List[BranchRead],
    summary="Public list of active salon branches",
)
async def list_public_branches(
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Returns active branches for public customer browsing and booking (TTL cached)."""
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    from sqlalchemy import select
    from sqlalchemy.orm import joinedload
    from app.core.cache import cached_fetch
    from app.models.tenancy import Branch, Organization

    async def _load():
        org_res = await db.execute(select(Organization.id).limit(1))
        org_id = org_res.scalar_one_or_none()
        if not org_id:
            return []

        res = await db.execute(
            select(Branch)
            .where(
                Branch.organization_id == org_id,
                Branch.deleted_at.is_(None),
                Branch.is_active.is_(True),
            )
            .options(joinedload(Branch.hours), joinedload(Branch.closures))
            .order_by(Branch.name.asc())
        )
        branches = res.unique().scalars().all()
        return [_branch_to_read(b) for b in branches]

    return await cached_fetch(db, "public:branches", 300.0, _load)
