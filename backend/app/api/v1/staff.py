"""Staff Workforce, Schedules, Leave and Service Assignment API Endpoints."""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_permission
from app.core.errors import AppException
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.staff import (
    EnsureStaffProfileRequest,
    PublicStaffItem,
    ScheduleResponse,
    StaffAssignedServiceResponse,
    StaffCreate,
    StaffDetailResponse,
    StaffDirectoryResponse,
    StaffLeaveCreate,
    StaffLeaveResponse,
    StaffLeaveUpdate,
    StaffServicesUpdate,
    StaffSummaryResponse,
    StaffUpdate,
    WeeklyScheduleUpdate,
)
from app.services.staff_service import StaffManagementService

# Routers
branch_staff_router = APIRouter(tags=["Staff Management"])
staff_router = APIRouter(prefix="/staff", tags=["Staff Management"])
public_staff_router = APIRouter(prefix="/public/branches/{branch_identifier}/staff", tags=["Public Staff"])


# =============================================================================
# BRANCH-SCOPED STAFF DIRECTORY
# =============================================================================

@branch_staff_router.get("/branches/{branch_id}/staff", response_model=List[StaffSummaryResponse])
async def list_branch_staff(
    branch_id: uuid.UUID,
    active_only: bool = False,
    bookable_only: bool = False,
    search: Optional[str] = Query(None, description="Search staff name or designation"),
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists staff members assigned to a specific salon branch."""
    return await StaffManagementService.list_staff(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        active_only=active_only,
        bookable_only=bookable_only,
        search=search,
        user=user,
    )


@branch_staff_router.post(
    "/branches/{branch_id}/staff",
    response_model=StaffSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_branch_staff(
    branch_id: uuid.UUID,
    data: StaffCreate,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a new staff profile at the specified salon branch."""
    if data.branch_id != branch_id:
        data.branch_id = branch_id
    return await StaffManagementService.create_staff(
        db=db, organization_id=user.organization_id, data=data, user=user
    )


# =============================================================================
# ORGANIZATION & INDIVIDUAL STAFF ENDPOINTS
# =============================================================================

@staff_router.get("", response_model=List[StaffSummaryResponse])
async def list_organization_staff(
    branch_id: Optional[uuid.UUID] = Query(None, description="Optional branch filter"),
    active_only: bool = False,
    bookable_only: bool = False,
    search: Optional[str] = Query(None, description="Search staff name or designation"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists staff members across authorized branches (used by Staff, Customers, and Booking UIs)."""
    allowed = any(
        user.has_permission(perm, branch_id=branch_id)
        for perm in ("staff.manage", "customers.read", "appointments.read")
    )
    if not allowed:
        raise AppException(
            code="PERMISSION_DENIED",
            message="Access denied. Missing required permission to view staff directory.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return await StaffManagementService.list_staff(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        active_only=active_only,
        bookable_only=bookable_only,
        search=search,
        limit=limit,
        offset=offset,
        user=user,
    )


@staff_router.get("/directory", response_model=StaffDirectoryResponse)
async def list_staff_directory(
    branch_id: Optional[uuid.UUID] = Query(None, description="Optional branch filter; omit for all authorized branches"),
    role: Optional[str] = Query(None, description="Filter: all, stylist, receptionist, branch_manager"),
    account_status: Optional[str] = Query(None, description="Filter: all, active, inactive"),
    employment_status: Optional[str] = Query(None, description="Filter: all, active, inactive"),
    search: Optional[str] = Query(None, description="Search by name, email, phone, or designation"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Unified role-based staff directory across Branch Managers, Receptionists, and Stylists."""
    return await StaffManagementService.list_staff_directory(
        db=db,
        organization_id=user.organization_id,
        user=user,
        branch_id=branch_id,
        role=role,
        account_status=account_status,
        employment_status=employment_status,
        search=search,
        limit=limit,
        offset=offset,
    )


@staff_router.post("/ensure-profile", response_model=StaffDetailResponse)
async def ensure_staff_profile(
    data: EnsureStaffProfileRequest,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Ensures a User (Branch Manager, Receptionist, or Stylist) has a linked Staff schedule record."""
    return await StaffManagementService.ensure_staff_profile(
        db=db,
        organization_id=user.organization_id,
        user_id=data.user_id,
        branch_id=data.branch_id,
        actor_user=user,
    )


@staff_router.get("/me", response_model=StaffDetailResponse)
async def get_my_staff_profile(
    user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fetches the authenticated user's own linked staff profile, working hours, breaks, and leaves."""
    from sqlalchemy import select
    from app.models.staff import Staff

    res = await db.execute(
        select(Staff.id).where(
            Staff.organization_id == user.organization_id,
            Staff.user_id == user.id,
            Staff.deleted_at.is_(None),
        )
    )
    staff_id = res.scalar_one_or_none()
    if not staff_id:
        raise AppException(
            code="STAFF_PROFILE_NOT_FOUND",
            message="No staff profile is linked to your user account.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return await StaffManagementService.get_staff(
        db=db,
        organization_id=user.organization_id,
        staff_id=staff_id,
        user=None,
    )


@staff_router.get("/{staff_id}", response_model=StaffDetailResponse)
async def get_staff_detail(
    staff_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Fetches full staff profile, recurring schedule, assigned services, and leave records."""
    return await StaffManagementService.get_staff(
        db=db, organization_id=user.organization_id, staff_id=staff_id, user=user
    )


@staff_router.patch("/{staff_id}", response_model=StaffSummaryResponse)
async def update_staff_profile(
    staff_id: uuid.UUID,
    data: StaffUpdate,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Updates staff profile parameters (contact info, bio, bookability, active status)."""
    return await StaffManagementService.update_staff(
        db=db, organization_id=user.organization_id, staff_id=staff_id, data=data, user=user
    )


@staff_router.delete("/{staff_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_staff_profile(
    staff_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """
    Soft-deletes a staff profile.
    Ensures historic appointments, commissions and client service records remain intact.
    """
    await StaffManagementService.delete_staff(
        db=db, organization_id=user.organization_id, staff_id=staff_id, user=user
    )


# =============================================================================
# RECURRING SCHEDULE & SHIFTS
# =============================================================================

@staff_router.get("/{staff_id}/schedule", response_model=List[ScheduleResponse])
async def get_staff_schedule(
    staff_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Fetches the weekly recurring work shifts and breaks for a staff member."""
    detail = await StaffManagementService.get_staff(
        db=db, organization_id=user.organization_id, staff_id=staff_id, user=user
    )
    return detail.schedules


@staff_router.put("/{staff_id}/schedule", response_model=List[ScheduleResponse])
async def replace_staff_schedule(
    staff_id: uuid.UUID,
    data: WeeklyScheduleUpdate,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """
    Replaces the weekly recurring work shifts and breaks for a staff member.
    Validates boundary times and ensures non-overlapping work shifts.
    """
    return await StaffManagementService.replace_schedule(
        db=db, organization_id=user.organization_id, staff_id=staff_id, data=data, user=user
    )


# =============================================================================
# LEAVE & TIME-OFF EXCEPTIONS
# =============================================================================

@staff_router.get("/{staff_id}/leave", response_model=List[StaffLeaveResponse])
async def list_staff_leave(
    staff_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists scheduled leave and time-off records for a staff member."""
    return await StaffManagementService.list_leave(
        db=db, organization_id=user.organization_id, staff_id=staff_id, user=user
    )


@staff_router.post(
    "/{staff_id}/leave",
    response_model=StaffLeaveResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_staff_leave(
    staff_id: uuid.UUID,
    data: StaffLeaveCreate,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Requests or logs time-off for a staff member with non-overlapping interval validation."""
    return await StaffManagementService.create_leave(
        db=db, organization_id=user.organization_id, staff_id=staff_id, data=data, user=user
    )


@staff_router.patch("/leave/{leave_id}", response_model=StaffLeaveResponse)
async def update_staff_leave_status(
    leave_id: uuid.UUID,
    data: StaffLeaveUpdate,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Approves, rejects, or cancels a staff leave request."""
    return await StaffManagementService.update_leave_status(
        db=db, organization_id=user.organization_id, leave_id=leave_id, status=data.status, user=user
    )


# =============================================================================
# SERVICE SKILL ASSIGNMENTS
# =============================================================================

@staff_router.get("/{staff_id}/services", response_model=List[StaffAssignedServiceResponse])
async def list_staff_services(
    staff_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists branch services assigned to this staff member."""
    return await StaffManagementService.list_assigned_services(
        db=db, organization_id=user.organization_id, staff_id=staff_id, user=user
    )


@staff_router.put("/{staff_id}/services", response_model=List[StaffAssignedServiceResponse])
async def assign_staff_services(
    staff_id: uuid.UUID,
    data: StaffServicesUpdate,
    user: UserSummary = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Assigns authorized branch services and optional duration overrides to this staff member."""
    return await StaffManagementService.assign_services(
        db=db, organization_id=user.organization_id, staff_id=staff_id, data=data, user=user
    )


# =============================================================================
# PUBLIC / WHATSAPP BOOKING ENDPOINT
# =============================================================================

@public_staff_router.get("", response_model=List[PublicStaffItem])
async def get_public_staff(
    branch_identifier: str,
    response: Response,
    service_id: Optional[uuid.UUID] = Query(None, description="Optional service filter"),
    db: AsyncSession = Depends(get_db),
):
    """
    Public endpoint for WhatsApp receptionist bot and customer self-booking widget.
    No authentication required. Returns active, bookable staff at the branch.
    """
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    return await StaffManagementService.get_public_staff(
        db=db, branch_identifier=branch_identifier, branch_service_id=service_id
    )
