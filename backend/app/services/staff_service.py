"""Staff Domain Service: Profiles, Recurring Schedules, Leave Exceptions, and Service Assignments."""

import uuid
from datetime import date, datetime, time
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate, user_scope_key
from app.core.errors import AppException
from app.models.audit import AuditLog
from app.models.catalog import BranchService, Service, ServiceCategory
from app.models.identity import Role, User, UserBranchRole
from app.models.staff import Staff, StaffLeave, StaffSchedule, StaffService as StaffServiceModel
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.staff import (
    PublicStaffItem,
    ScheduleItem,
    ScheduleResponse,
    StaffAssignedServiceResponse,
    StaffBranchAssignmentItem,
    StaffCreate,
    StaffDetailResponse,
    StaffDirectoryItem,
    StaffDirectoryResponse,
    StaffLeaveCreate,
    StaffLeaveResponse,
    StaffLeaveUpdate,
    StaffServicesUpdate,
    StaffSummaryResponse,
    StaffUpdate,
    WeeklyScheduleUpdate,
    _parse_time_str,
)


class StaffManagementService:
    """Encapsulates salon staff workforce operations, schedules, leave, and service skill matrix."""

    @staticmethod
    def _verify_branch_scope(user: UserSummary, target_branch_id: uuid.UUID) -> None:
        """Enforces that branch-scoped staff cannot access or modify staff in another branch."""
        if user.is_owner:
            return
        # If user has org-wide role with wildcard permission
        if "*" in user.permissions:
            return

        # Check if user has an assignment to target_branch_id
        assigned_branches: Set[uuid.UUID] = {
            r.branch_id for r in user.roles if r.branch_id is not None
        }
        # If user has a null branch assignment (org-wide role)
        has_org_wide = any(r.branch_id is None for r in user.roles)
        if not has_org_wide and target_branch_id not in assigned_branches:
            raise AppException(
                status_code=403,
                message="Access denied: You do not have permission to manage staff for this branch.",
            )

    # =========================================================================
    # STAFF PROFILES
    # =========================================================================

    @staticmethod
    async def list_staff(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        active_only: bool = False,
        bookable_only: bool = False,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        user: Optional[UserSummary] = None,
    ) -> List[StaffSummaryResponse]:
        """Lists salon staff members within an organization and optional branch."""
        if user and branch_id:
            StaffManagementService._verify_branch_scope(user, branch_id)

        cache_key = (
            f"staff:list:{organization_id}:{user_scope_key(user)}:{branch_id}:"
            f"{active_only}:{bookable_only}:{search}:{limit}:{offset}"
        )

        async def _load() -> List[StaffSummaryResponse]:
            return await StaffManagementService._query_staff(
                db=db,
                organization_id=organization_id,
                branch_id=branch_id,
                active_only=active_only,
                bookable_only=bookable_only,
                search=search,
                limit=limit,
                offset=offset,
                user=user,
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _query_staff(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        active_only: bool = False,
        bookable_only: bool = False,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        user: Optional[UserSummary] = None,
    ) -> List[StaffSummaryResponse]:

        services_count_sq = (
            select(func.count(StaffServiceModel.branch_service_id))
            .where(StaffServiceModel.staff_id == Staff.id)
            .correlate(Staff)
            .scalar_subquery()
        )

        stmt = (
            select(
                Staff,
                Branch.name.label("branch_name"),
                services_count_sq.label("services_count"),
            )
            .join(Branch, Branch.id == Staff.branch_id)
            .where(
                Staff.organization_id == organization_id,
                Staff.deleted_at.is_(None),
            )
        )

        if branch_id:
            stmt = stmt.where(Staff.branch_id == branch_id)
        elif user and not user.is_owner and "*" not in user.permissions:
            has_org_wide = any(r.branch_id is None for r in user.roles)
            if not has_org_wide:
                allowed_branches = [r.branch_id for r in user.roles if r.branch_id is not None]
                if not allowed_branches:
                    return []
                stmt = stmt.where(Staff.branch_id.in_(allowed_branches))

        if active_only:
            stmt = stmt.where(Staff.is_active.is_(True))
        if bookable_only:
            stmt = stmt.where(Staff.is_bookable.is_(True))
        if search:
            q = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                (func.lower(Staff.display_name).like(q))
                | (func.lower(Staff.designation).like(q))
                | (func.lower(Staff.phone).like(q))
            )

        stmt = stmt.order_by(Staff.display_name.asc())
        if offset > 0:
            stmt = stmt.offset(offset)
        if limit is not None:
            stmt = stmt.limit(limit)

        result = await db.execute(stmt)
        items = []
        for st, b_name, s_count in result.all():
            items.append(
                StaffSummaryResponse(
                    id=st.id,
                    organization_id=st.organization_id,
                    branch_id=st.branch_id,
                    branch_name=b_name,
                    display_name=st.display_name,
                    phone=st.phone,
                    photo_url=st.photo_url,
                    bio=st.bio,
                    designation=st.designation,
                    is_bookable=st.is_bookable,
                    is_active=st.is_active,
                    user_id=st.user_id,
                    services_count=s_count or 0,
                    created_at=st.created_at,
                    updated_at=st.updated_at,
                )
            )
        return items

    @staticmethod
    async def get_staff(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        user: Optional[UserSummary] = None,
    ) -> StaffDetailResponse:
        """Fetches full staff details including weekly schedule, assigned services, and leave."""
        stmt = (
            select(Staff)
            .options(
                selectinload(Staff.schedules),
                selectinload(Staff.leave_records),
                selectinload(Staff.staff_services).selectinload(StaffServiceModel.branch_service).selectinload(BranchService.service).selectinload(Service.category),
            )
            .where(
                Staff.id == staff_id,
                Staff.organization_id == organization_id,
                Staff.deleted_at.is_(None),
            )
        )
        res = await db.execute(stmt)
        staff = res.scalar_one_or_none()
        if not staff:
            raise AppException(status_code=404, message="Staff member not found")

        if user:
            StaffManagementService._verify_branch_scope(user, staff.branch_id)

        # Build schedules
        schedules = [
            ScheduleResponse(
                id=s.id,
                staff_id=s.staff_id,
                weekday=s.weekday,
                start_time=s.start_time.strftime("%H:%M:%S"),
                end_time=s.end_time.strftime("%H:%M:%S"),
                kind=s.kind,
                valid_from=s.valid_from,
                valid_to=s.valid_to,
            )
            for s in sorted(staff.schedules, key=lambda x: (x.weekday, x.start_time))
        ]

        # Build assigned services
        assigned_services = []
        for ss in staff.staff_services:
            bs = ss.branch_service
            if bs and bs.service and bs.service.deleted_at is None:
                assigned_services.append(
                    StaffAssignedServiceResponse(
                        branch_service_id=bs.id,
                        service_id=bs.service.id,
                        service_name=bs.service.name,
                        category_name=bs.service.category.name if bs.service.category else None,
                        standard_duration_min=bs.duration_min,
                        effective_duration_min=ss.duration_override_min or bs.duration_min,
                        base_price=bs.base_price,
                        is_active=bs.is_active,
                    )
                )

        # Build leave records
        leave_records = [
            StaffLeaveResponse(
                id=l.id,
                staff_id=l.staff_id,
                start_time=l.start_time,
                end_time=l.end_time,
                reason=l.reason,
                status=l.status,
                created_by=l.created_by,
                created_at=l.created_at,
            )
            for l in sorted(staff.leave_records, key=lambda x: x.start_time, reverse=True)
        ]

        b_name = staff.branch.name if staff.branch else None

        return StaffDetailResponse(
            id=staff.id,
            organization_id=staff.organization_id,
            branch_id=staff.branch_id,
            branch_name=b_name,
            display_name=staff.display_name,
            phone=staff.phone,
            photo_url=staff.photo_url,
            bio=staff.bio,
            designation=staff.designation,
            is_bookable=staff.is_bookable,
            is_active=staff.is_active,
            user_id=staff.user_id,
            services_count=len(assigned_services),
            schedules=schedules,
            assigned_services=assigned_services,
            leave_records=leave_records,
            created_at=staff.created_at,
            updated_at=staff.updated_at,
        )

    @staticmethod
    async def create_staff(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: StaffCreate,
        user: UserSummary,
    ) -> StaffSummaryResponse:
        """Creates a new staff member profile and initializes default 6-day work shifts."""
        StaffManagementService._verify_branch_scope(user, data.branch_id)

        # Verify branch exists and belongs to organization
        b_res = await db.execute(
            select(Branch).where(
                Branch.id == data.branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        branch = b_res.scalar_one_or_none()
        if not branch:
            raise AppException(status_code=404, message="Target branch not found")

        # Check unique login link if user_id is provided
        if data.user_id:
            dup_user = await db.execute(
                select(Staff.id).where(
                    Staff.user_id == data.user_id,
                    Staff.deleted_at.is_(None),
                )
            )
            if dup_user.scalar_one_or_none():
                raise AppException(
                    status_code=409,
                    message="The specified user account is already linked to another staff profile.",
                )

        staff = Staff(
            organization_id=organization_id,
            branch_id=data.branch_id,
            user_id=data.user_id,
            display_name=data.display_name.strip(),
            phone=data.phone.strip() if data.phone else None,
            photo_url=data.photo_url.strip() if data.photo_url else None,
            bio=data.bio.strip() if data.bio else None,
            designation=data.designation.strip() or "Stylist",
            is_bookable=data.is_bookable,
            is_active=data.is_active,
        )
        db.add(staff)
        await db.flush()

        # Seed default 7-day schedule (10:00 - 19:00 with 13:30 - 14:30 lunch break)
        default_schedules = []
        for day in range(7):  # 0=Monday to 6=Sunday
            default_schedules.append(
                StaffSchedule(
                    staff_id=staff.id,
                    weekday=day,
                    start_time=time(10, 0),
                    end_time=time(19, 0),
                    kind="work",
                )
            )
            default_schedules.append(
                StaffSchedule(
                    staff_id=staff.id,
                    weekday=day,
                    start_time=time(13, 30),
                    end_time=time(14, 30),
                    kind="break",
                )
            )
        db.add_all(default_schedules)

        # Auto-assign active branch services for newly created bookable staff
        if staff.is_bookable:
            active_bs_ids = (
                await db.execute(
                    select(BranchService.id).where(
                        BranchService.branch_id == staff.branch_id,
                        BranchService.is_active == True,
                    )
                )
            ).scalars().all()
            if active_bs_ids:
                db.add_all(
                    [
                        StaffServiceModel(staff_id=staff.id, branch_service_id=bs_id)
                        for bs_id in active_bs_ids
                    ]
                )

        # Audit log
        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=staff.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="staff.created",
                entity_type="staff",
                entity_id=str(staff.id),
                after_state={
                    "display_name": staff.display_name,
                    "designation": staff.designation,
                    "branch_id": str(staff.branch_id),
                    "is_bookable": staff.is_bookable,
                },
            )
        )

        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")
        await db.refresh(staff)

        return StaffSummaryResponse(
            id=staff.id,
            organization_id=staff.organization_id,
            branch_id=staff.branch_id,
            branch_name=branch.name,
            display_name=staff.display_name,
            phone=staff.phone,
            photo_url=staff.photo_url,
            bio=staff.bio,
            designation=staff.designation,
            is_bookable=staff.is_bookable,
            is_active=staff.is_active,
            user_id=staff.user_id,
            services_count=0,
            created_at=staff.created_at,
            updated_at=staff.updated_at,
        )

    @staticmethod
    async def update_staff(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        data: StaffUpdate,
        user: UserSummary,
    ) -> StaffSummaryResponse:
        """Updates staff profile parameters."""
        stmt = select(Staff).where(
            Staff.id == staff_id,
            Staff.organization_id == organization_id,
            Staff.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        staff = res.scalar_one_or_none()
        if not staff:
            raise AppException(status_code=404, message="Staff member not found")

        StaffManagementService._verify_branch_scope(user, staff.branch_id)

        if data.branch_id and data.branch_id != staff.branch_id:
            StaffManagementService._verify_branch_scope(user, data.branch_id)
            b_check = await db.execute(
                select(Branch.id).where(
                    Branch.id == data.branch_id,
                    Branch.organization_id == organization_id,
                    Branch.deleted_at.is_(None),
                )
            )
            if not b_check.scalar_one_or_none():
                raise AppException(status_code=404, message="Target branch not found")
            staff.branch_id = data.branch_id

        if data.user_id is not None and data.user_id != staff.user_id:
            if data.user_id:
                dup_user = await db.execute(
                    select(Staff.id).where(
                        Staff.user_id == data.user_id,
                        Staff.id != staff_id,
                        Staff.deleted_at.is_(None),
                    )
                )
                if dup_user.scalar_one_or_none():
                    raise AppException(
                        status_code=409,
                        message="User account is already linked to another staff profile.",
                    )
            staff.user_id = data.user_id

        if data.display_name is not None:
            staff.display_name = data.display_name.strip()
        if data.phone is not None:
            staff.phone = data.phone.strip() if data.phone else None
        if data.photo_url is not None:
            staff.photo_url = data.photo_url.strip() if data.photo_url else None
        if data.bio is not None:
            staff.bio = data.bio.strip() if data.bio else None
        if data.designation is not None:
            staff.designation = data.designation.strip()
        if data.is_bookable is not None:
            staff.is_bookable = data.is_bookable
        if data.is_active is not None:
            staff.is_active = data.is_active

        staff.updated_at = datetime.utcnow()

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=staff.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="staff.updated",
                entity_type="staff",
                entity_id=str(staff.id),
                after_state={"display_name": staff.display_name, "is_active": staff.is_active},
            )
        )

        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")
        await db.refresh(staff)

        b_name = staff.branch.name if staff.branch else None
        # Count services
        cnt_res = await db.execute(
            select(func.count(StaffServiceModel.branch_service_id)).where(
                StaffServiceModel.staff_id == staff.id
            )
        )
        s_count = cnt_res.scalar_one() or 0

        return StaffSummaryResponse(
            id=staff.id,
            organization_id=staff.organization_id,
            branch_id=staff.branch_id,
            branch_name=b_name,
            display_name=staff.display_name,
            phone=staff.phone,
            photo_url=staff.photo_url,
            bio=staff.bio,
            designation=staff.designation,
            is_bookable=staff.is_bookable,
            is_active=staff.is_active,
            user_id=staff.user_id,
            services_count=s_count,
            created_at=staff.created_at,
            updated_at=staff.updated_at,
        )

    @staticmethod
    async def delete_staff(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        user: UserSummary,
    ) -> None:
        """
        Soft deletes a staff profile so historic appointments, commissions,
        and service logs remain intact and uncorrupted.
        """
        stmt = select(Staff).where(
            Staff.id == staff_id,
            Staff.organization_id == organization_id,
            Staff.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        staff = res.scalar_one_or_none()
        if not staff:
            raise AppException(status_code=404, message="Staff member not found")

        StaffManagementService._verify_branch_scope(user, staff.branch_id)

        staff.deleted_at = datetime.utcnow()
        staff.is_active = False
        staff.is_bookable = False

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=staff.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="staff.deactivated",
                entity_type="staff",
                entity_id=str(staff.id),
                after_state={"display_name": staff.display_name, "soft_deleted": True},
            )
        )
        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")

    # =========================================================================
    # RECURRING SCHEDULES & BREAKS
    # =========================================================================

    @staticmethod
    async def replace_schedule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        data: WeeklyScheduleUpdate,
        user: UserSummary,
    ) -> List[ScheduleResponse]:
        """
        Replaces the staff member's weekly recurring shift schedule and breaks.
        Validates that breaks are contained inside work shifts.
        """
        stmt = select(Staff).where(
            Staff.id == staff_id,
            Staff.organization_id == organization_id,
            Staff.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        staff = res.scalar_one_or_none()
        if not staff:
            raise AppException(status_code=404, message="Staff member not found")

        StaffManagementService._verify_branch_scope(user, staff.branch_id)

        # Validate that each break falls inside at least one work shift on the same weekday
        by_day: Dict[int, List[ScheduleItem]] = {}
        for s in data.schedules:
            by_day.setdefault(s.weekday, []).append(s)

        for day, items in by_day.items():
            work_shifts = [i for i in items if i.kind == "work"]
            breaks = [i for i in items if i.kind == "break"]

            for b in breaks:
                b_start = _parse_time_str(b.start_time)
                b_end = _parse_time_str(b.end_time)
                # Must be inside one work shift
                contained = any(
                    _parse_time_str(w.start_time) <= b_start and _parse_time_str(w.end_time) >= b_end
                    for w in work_shifts
                )
                if not contained:
                    raise AppException(
                        status_code=400,
                        message=(
                            f"Break time {b.start_time}-{b.end_time} on weekday {day} "
                            "must fall completely within an active work shift."
                        ),
                    )

        # Delete existing schedules for this staff
        await db.execute(delete(StaffSchedule).where(StaffSchedule.staff_id == staff_id))

        new_entities = []
        for item in data.schedules:
            sc = StaffSchedule(
                staff_id=staff_id,
                weekday=item.weekday,
                start_time=_parse_time_str(item.start_time),
                end_time=_parse_time_str(item.end_time),
                kind=item.kind,
                valid_from=item.valid_from or date.today(),
                valid_to=item.valid_to,
            )
            db.add(sc)
            new_entities.append(sc)

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=staff.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="staff_schedule.updated",
                entity_type="staff",
                entity_id=str(staff_id),
                after_state={"shifts_count": len(new_entities)},
            )
        )

        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")

        # Query back saved
        res_sched = await db.execute(
            select(StaffSchedule)
            .where(StaffSchedule.staff_id == staff_id)
            .order_by(StaffSchedule.weekday.asc(), StaffSchedule.start_time.asc())
        )
        return [
            ScheduleResponse(
                id=s.id,
                staff_id=s.staff_id,
                weekday=s.weekday,
                start_time=s.start_time.strftime("%H:%M:%S"),
                end_time=s.end_time.strftime("%H:%M:%S"),
                kind=s.kind,
                valid_from=s.valid_from,
                valid_to=s.valid_to,
            )
            for s in res_sched.scalars().all()
        ]

    # =========================================================================
    # STAFF LEAVE / TIME OFF
    # =========================================================================

    @staticmethod
    async def create_leave(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        data: StaffLeaveCreate,
        user: UserSummary,
    ) -> StaffLeaveResponse:
        """Creates a leave interval for a staff member with non-overlapping validation."""
        stmt = select(Staff).where(
            Staff.id == staff_id,
            Staff.organization_id == organization_id,
            Staff.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        staff = res.scalar_one_or_none()
        if not staff:
            raise AppException(status_code=404, message="Staff member not found")

        StaffManagementService._verify_branch_scope(user, staff.branch_id)

        # Check for overlapping active leave for this staff
        overlap_stmt = select(StaffLeave).where(
            StaffLeave.staff_id == staff_id,
            StaffLeave.status.in_(["approved", "pending"]),
            StaffLeave.start_time < data.end_time,
            StaffLeave.end_time > data.start_time,
        )
        existing_leave = (await db.execute(overlap_stmt)).scalar_one_or_none()
        if existing_leave:
            raise AppException(
                status_code=409,
                message=(
                    f"Staff member already has a {existing_leave.status} leave request "
                    f"from {existing_leave.start_time.strftime('%Y-%m-%d %H:%M')} "
                    f"to {existing_leave.end_time.strftime('%Y-%m-%d %H:%M')}."
                ),
            )

        leave_rec = StaffLeave(
            staff_id=staff_id,
            start_time=data.start_time,
            end_time=data.end_time,
            reason=data.reason.strip(),
            status="approved",
            created_by=user.id,
        )
        db.add(leave_rec)
        await db.flush()

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=staff.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="staff_leave.created",
                entity_type="staff_leave",
                entity_id=str(leave_rec.id),
                after_state={
                    "staff_id": str(staff_id),
                    "start_time": data.start_time.isoformat(),
                    "end_time": data.end_time.isoformat(),
                    "reason": leave_rec.reason,
                },
            )
        )

        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")
        await db.refresh(leave_rec)

        return StaffLeaveResponse.model_validate(leave_rec)

    @staticmethod
    async def list_leave(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        user: Optional[UserSummary] = None,
    ) -> List[StaffLeaveResponse]:
        """Lists leave records for a staff member."""
        stmt = (
            select(StaffLeave)
            .join(Staff, Staff.id == StaffLeave.staff_id)
            .where(
                StaffLeave.staff_id == staff_id,
                Staff.organization_id == organization_id,
            )
            .order_by(StaffLeave.start_time.desc())
        )
        res = await db.execute(stmt)
        return [StaffLeaveResponse.model_validate(l) for l in res.scalars().all()]

    @staticmethod
    async def update_leave_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
        leave_id: uuid.UUID,
        status: str,
        user: UserSummary,
    ) -> StaffLeaveResponse:
        """Approves, rejects, or cancels a leave request."""
        stmt = (
            select(StaffLeave)
            .join(Staff, Staff.id == StaffLeave.staff_id)
            .where(
                StaffLeave.id == leave_id,
                Staff.organization_id == organization_id,
            )
        )
        res = await db.execute(stmt)
        leave_rec = res.scalar_one_or_none()
        if not leave_rec:
            raise AppException(status_code=404, message="Leave record not found")

        StaffManagementService._verify_branch_scope(user, leave_rec.staff.branch_id)

        leave_rec.status = status
        leave_rec.updated_at = datetime.utcnow()

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=leave_rec.staff.branch_id if leave_rec.staff else None,
                actor_type="user",
                actor_id=str(user.id),
                action="staff_leave.status_updated",
                entity_type="staff_leave",
                entity_id=str(leave_rec.id),
                after_state={"new_status": status},
            )
        )

        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")
        await db.refresh(leave_rec)
        return StaffLeaveResponse.model_validate(leave_rec)

    # =========================================================================
    # SERVICE ASSIGNMENTS
    # =========================================================================

    @staticmethod
    async def assign_services(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        data: StaffServicesUpdate,
        user: UserSummary,
    ) -> List[StaffAssignedServiceResponse]:
        """Assigns which branch services this staff member is authorized to perform."""
        stmt = select(Staff).where(
            Staff.id == staff_id,
            Staff.organization_id == organization_id,
            Staff.deleted_at.is_(None),
        )
        res = await db.execute(stmt)
        staff = res.scalar_one_or_none()
        if not staff:
            raise AppException(status_code=404, message="Staff member not found")

        StaffManagementService._verify_branch_scope(user, staff.branch_id)

        # Verify that all branch_service_ids belong to the staff's branch
        requested_ids = [a.branch_service_id for a in data.assignments]
        if requested_ids:
            bs_check = await db.execute(
                select(BranchService.id).where(
                    BranchService.id.in_(requested_ids),
                    BranchService.branch_id == staff.branch_id,
                )
            )
            found_ids = set(bs_check.scalars().all())
            invalid_ids = set(requested_ids) - found_ids
            if invalid_ids:
                raise AppException(
                    status_code=400,
                    message="One or more selected services are not available at this staff member's branch.",
                )

        # Clear existing assignments
        await db.execute(
            delete(StaffServiceModel).where(StaffServiceModel.staff_id == staff_id)
        )

        # Insert new assignments
        new_assignments = [
            StaffServiceModel(
                staff_id=staff_id,
                branch_service_id=a.branch_service_id,
                duration_override_min=a.duration_override_min,
            )
            for a in data.assignments
        ]
        db.add_all(new_assignments)

        db.add(
            AuditLog(
                organization_id=organization_id,
                branch_id=staff.branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="staff_services.assigned",
                entity_type="staff",
                entity_id=str(staff_id),
                after_state={"assigned_count": len(new_assignments)},
            )
        )

        await commit_and_invalidate(db, "public:staff:", "staff:", "dashboard:", "availability:", "reports:")

        # Fetch and return formatted list
        return await StaffManagementService.list_assigned_services(
            db, organization_id, staff_id, user
        )

    @staticmethod
    async def list_assigned_services(
        db: AsyncSession,
        organization_id: uuid.UUID,
        staff_id: uuid.UUID,
        user: Optional[UserSummary] = None,
    ) -> List[StaffAssignedServiceResponse]:
        """Lists services currently assigned to this staff member."""
        stmt = (
            select(
                StaffServiceModel,
                BranchService,
                Service,
                ServiceCategory.name.label("category_name"),
            )
            .join(BranchService, BranchService.id == StaffServiceModel.branch_service_id)
            .join(Service, Service.id == BranchService.service_id)
            .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
            .where(
                StaffServiceModel.staff_id == staff_id,
                Service.deleted_at.is_(None),
            )
            .order_by(Service.sort_order.asc(), Service.name.asc())
        )
        res = await db.execute(stmt)
        items = []
        for ss, bs, srv, cat_name in res.all():
            items.append(
                StaffAssignedServiceResponse(
                    branch_service_id=bs.id,
                    service_id=srv.id,
                    service_name=srv.name,
                    category_name=cat_name,
                    standard_duration_min=bs.duration_min,
                    effective_duration_min=ss.duration_override_min or bs.duration_min,
                    base_price=bs.base_price,
                    is_active=bs.is_active,
                )
            )
        return items

    # =========================================================================
    # PUBLIC / WHATSAPP BOOKING STAFF LIST
    # =========================================================================

    @staticmethod
    async def get_public_staff(
        db: AsyncSession,
        branch_identifier: str,
        branch_service_id: Optional[uuid.UUID] = None,
    ) -> List[PublicStaffItem]:
        """
        Public endpoint for WhatsApp Receptionist bot and customer booking webview (60s TTL cached).
        Resolves branch by UUID or slug, and returns active, bookable staff members,
        optionally filtered by service capability.
        """
        from app.core.cache import cached_fetch

        async def _load() -> List[PublicStaffItem]:
            is_uuid = False
            parsed_uuid = None
            try:
                parsed_uuid = uuid.UUID(branch_identifier)
                is_uuid = True
            except ValueError:
                pass

            b_stmt = select(Branch).where(
                (Branch.id == parsed_uuid) if is_uuid else (Branch.slug == branch_identifier),
                Branch.deleted_at.is_(None),
                Branch.is_active.is_(True),
            )
            branch = (await db.execute(b_stmt)).scalar_one_or_none()
            if not branch:
                raise AppException(status_code=404, message="Branch not found or inactive")

            stmt = (
                select(Staff)
                .options(selectinload(Staff.staff_services))
                .where(
                    Staff.branch_id == branch.id,
                    Staff.is_active.is_(True),
                    Staff.is_bookable.is_(True),
                    Staff.deleted_at.is_(None),
                )
                .order_by(Staff.display_name.asc())
            )
            result = await db.execute(stmt)
            staff_list = result.scalars().all()

            items = []
            for st in staff_list:
                svc_ids = [ss.branch_service_id for ss in st.staff_services]
                if branch_service_id and branch_service_id not in svc_ids:
                    continue
                items.append(
                    PublicStaffItem(
                        staff_id=st.id,
                        display_name=st.display_name,
                        designation=st.designation,
                        photo_url=st.photo_url,
                        bio=st.bio,
                        supported_branch_service_ids=svc_ids,
                    )
                )
            return items

        return await cached_fetch(
            db,
            f"public:staff:{branch_identifier}:{branch_service_id or 'all'}",
            60.0,
            _load,
        )

    @staticmethod
    async def list_staff_directory(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        role: Optional[str] = None,
        account_status: Optional[str] = None,
        employment_status: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> StaffDirectoryResponse:
        """
        Unified role-based staff directory returning Branch Managers, Receptionists, and Stylists
        within the user's authorized organization and branch scope.
        """
        if branch_id is not None:
            StaffManagementService._verify_branch_scope(user, branch_id)

        cache_key = (
            f"staff:dir:{organization_id}:{user_scope_key(user)}:{branch_id or 'all'}:"
            f"{role or 'all'}:{account_status or 'all'}:{employment_status or 'all'}:"
            f"{search or ''}:{limit}:{offset}"
        )

        async def _load() -> StaffDirectoryResponse:
            return await StaffManagementService._compute_staff_directory(
                db=db,
                organization_id=organization_id,
                user=user,
                branch_id=branch_id,
                role=role,
                account_status=account_status,
                employment_status=employment_status,
                search=search,
                limit=limit,
                offset=offset,
            )

        return await cached_fetch(db, cache_key, 60.0, _load)

    @staticmethod
    async def _compute_staff_directory(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        role: Optional[str] = None,
        account_status: Optional[str] = None,
        employment_status: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> StaffDirectoryResponse:

        allowed_branches: Optional[Set[uuid.UUID]] = None
        if not user.is_owner and "*" not in user.permissions:
            has_org_wide = any(r.branch_id is None for r in user.roles)
            if not has_org_wide:
                allowed_branches = {r.branch_id for r in user.roles if r.branch_id is not None}
                if not allowed_branches:
                    return StaffDirectoryResponse(
                        items=[],
                        total=0,
                        counts_by_role={"all": 0, "stylist": 0, "receptionist": 0, "branch_manager": 0},
                        limit=limit,
                        offset=offset,
                    )

        # 1. Load Branch lookup map + Staff rows (with schedules, leaves, services)
        branch_res = await db.execute(
            select(Branch).where(Branch.organization_id == organization_id)
        )
        branch_name_map: Dict[uuid.UUID, str] = {
            b.id: b.name for b in branch_res.scalars().all()
        }

        staff_res = await db.execute(
            select(Staff)
            .options(
                selectinload(Staff.branch),
                selectinload(Staff.schedules),
                selectinload(Staff.leave_records),
                selectinload(Staff.staff_services),
            )
            .where(
                Staff.organization_id == organization_id,
                Staff.deleted_at.is_(None),
            )
        )
        staff_rows = list(staff_res.scalars().all())
        staff_by_user_id: Dict[uuid.UUID, Staff] = {
            st.user_id: st for st in staff_rows if st.user_id is not None
        }

        # 2. Load all Users with branch roles in this organization
        user_res = await db.execute(
            select(User)
            .options(
                selectinload(User.branch_roles).selectinload(UserBranchRole.role),
            )
            .where(
                User.organization_id == organization_id,
                User.deleted_at.is_(None),
            )
        )
        users = list(user_res.scalars().all())

        is_org_privileged = user.is_owner or "*" in user.permissions
        role_priority = (
            {"branch_manager": 0, "receptionist": 1, "stylist": 2}
            if is_org_privileged
            else {"receptionist": 1, "stylist": 2}
        )
        entries: List[StaffDirectoryItem] = []

        def _format_schedules(st_obj: Optional[Staff]) -> List[ScheduleResponse]:
            if not st_obj or not st_obj.schedules:
                return []
            return [
                ScheduleResponse(
                    id=sc.id,
                    staff_id=sc.staff_id,
                    weekday=sc.weekday,
                    start_time=sc.start_time.strftime("%H:%M"),
                    end_time=sc.end_time.strftime("%H:%M"),
                    kind=sc.kind,
                    valid_from=sc.valid_from,
                    valid_to=sc.valid_to,
                )
                for sc in sorted(st_obj.schedules, key=lambda x: (x.weekday, x.start_time))
            ]

        def _format_leaves(st_obj: Optional[Staff]) -> List[StaffLeaveResponse]:
            if not st_obj or not st_obj.leave_records:
                return []
            return [
                StaffLeaveResponse.model_validate(lv)
                for lv in sorted(st_obj.leave_records, key=lambda x: x.start_time, reverse=True)
            ]

        seen_user_ids: Set[uuid.UUID] = set()

        for u in users:
            op_assignments = [
                ubr
                for ubr in (u.branch_roles or [])
                if ubr.role and ubr.role.name in role_priority
            ]
            if not op_assignments:
                continue

            # Determine primary operational role
            op_assignments.sort(key=lambda ubr: role_priority.get(ubr.role.name, 99))
            primary_role = op_assignments[0].role.name

            # Branch scope check
            assigned_branches = [
                StaffBranchAssignmentItem(
                    branch_id=ubr.branch_id,
                    branch_name=branch_name_map.get(ubr.branch_id) if ubr.branch_id else "All Branches",
                    role=ubr.role.name,
                )
                for ubr in op_assignments
            ]
            assigned_branch_ids = {ubr.branch_id for ubr in op_assignments if ubr.branch_id is not None}

            linked_staff = staff_by_user_id.get(u.id)
            if linked_staff and linked_staff.branch_id:
                assigned_branch_ids.add(linked_staff.branch_id)

            if branch_id is not None:
                has_org_assignment = any(ubr.branch_id is None for ubr in op_assignments)
                if not has_org_assignment and branch_id not in assigned_branch_ids:
                    continue
            elif allowed_branches is not None:
                if not (assigned_branch_ids & allowed_branches):
                    continue

            seen_user_ids.add(u.id)

            # Pick display branch matching requested branch_id if available
            display_branch_id: Optional[uuid.UUID] = None
            display_branch_name: Optional[str] = None
            if branch_id is not None:
                matched = next((a for a in assigned_branches if a.branch_id == branch_id), None)
                if matched:
                    display_branch_id = matched.branch_id
                    display_branch_name = matched.branch_name
                elif linked_staff and linked_staff.branch_id == branch_id:
                    display_branch_id = linked_staff.branch_id
                    display_branch_name = linked_staff.branch.name if linked_staff.branch else None
            if display_branch_id is None:
                first_b = next((a for a in assigned_branches if a.branch_id is not None), None)
                if first_b:
                    display_branch_id = first_b.branch_id
                    display_branch_name = first_b.branch_name
                elif linked_staff:
                    display_branch_id = linked_staff.branch_id
                    display_branch_name = linked_staff.branch.name if linked_staff.branch else None

            default_designation = (
                "Branch Manager"
                if primary_role == "branch_manager"
                else ("Receptionist" if primary_role == "receptionist" else "Stylist")
            )

            entries.append(
                StaffDirectoryItem(
                    entry_id=f"user:{u.id}",
                    staff_id=linked_staff.id if linked_staff else None,
                    user_id=u.id,
                    organization_id=organization_id,
                    branch_id=display_branch_id,
                    branch_name=display_branch_name,
                    assigned_branches=assigned_branches,
                    role=primary_role,  # type: ignore[arg-type]
                    display_name=linked_staff.display_name if linked_staff else u.full_name,
                    email=u.email,
                    phone=(linked_staff.phone if linked_staff and linked_staff.phone else u.phone),
                    photo_url=linked_staff.photo_url if linked_staff else None,
                    bio=linked_staff.bio if linked_staff else None,
                    designation=(
                        linked_staff.designation
                        if linked_staff and linked_staff.designation
                        else default_designation
                    ),
                    is_bookable=(linked_staff.is_bookable if linked_staff else False),
                    account_is_active=u.is_active,
                    employment_is_active=(linked_staff.is_active if linked_staff else u.is_active),
                    services_count=len(linked_staff.staff_services) if linked_staff else 0,
                    schedules=_format_schedules(linked_staff),
                    leave_records=_format_leaves(linked_staff),
                    created_at=linked_staff.created_at if linked_staff else u.created_at,
                )
            )

        # 3. Include any Staff rows without a linked User (or whose User wasn't in op_assignments)
        for st in staff_rows:
            if st.user_id is not None and st.user_id in seen_user_ids:
                continue
            if branch_id is not None and st.branch_id != branch_id:
                continue
            if allowed_branches is not None and st.branch_id not in allowed_branches:
                continue

            entries.append(
                StaffDirectoryItem(
                    entry_id=f"staff:{st.id}",
                    staff_id=st.id,
                    user_id=st.user_id,
                    organization_id=organization_id,
                    branch_id=st.branch_id,
                    branch_name=st.branch.name if st.branch else None,
                    assigned_branches=[
                        StaffBranchAssignmentItem(
                            branch_id=st.branch_id,
                            branch_name=st.branch.name if st.branch else None,
                            role="stylist",
                        )
                    ],
                    role="stylist",
                    display_name=st.display_name,
                    email=None,
                    phone=st.phone,
                    photo_url=st.photo_url,
                    bio=st.bio,
                    designation=st.designation,
                    is_bookable=st.is_bookable,
                    account_is_active=None,
                    employment_is_active=st.is_active,
                    services_count=len(st.staff_services or []),
                    schedules=_format_schedules(st),
                    leave_records=_format_leaves(st),
                    created_at=st.created_at,
                )
            )

        counts_by_role = {
            "all": len(entries),
            "stylist": sum(1 for e in entries if e.role == "stylist"),
            "receptionist": sum(1 for e in entries if e.role == "receptionist"),
            "branch_manager": sum(1 for e in entries if e.role == "branch_manager"),
        }

        filtered = entries
        if role and role != "all":
            filtered = [e for e in filtered if e.role == role]
        if account_status == "active":
            filtered = [e for e in filtered if e.account_is_active is True]
        elif account_status == "inactive":
            filtered = [e for e in filtered if e.account_is_active is False]
        if employment_status == "active":
            filtered = [e for e in filtered if e.employment_is_active is True]
        elif employment_status == "inactive":
            filtered = [e for e in filtered if e.employment_is_active is False]

        if search and search.strip():
            q = search.strip().lower()
            filtered = [
                e
                for e in filtered
                if q in e.display_name.lower()
                or (e.email and q in e.email.lower())
                or (e.phone and q in e.phone.lower())
                or q in e.designation.lower()
            ]

        filtered.sort(key=lambda e: e.display_name.lower())
        total = len(filtered)
        paginated = filtered[offset : offset + limit]

        return StaffDirectoryResponse(
            items=paginated,
            total=total,
            counts_by_role=counts_by_role,
            limit=limit,
            offset=offset,
        )

    @staticmethod
    async def ensure_staff_profile(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        branch_id: uuid.UUID,
        actor_user: UserSummary,
    ) -> StaffDetailResponse:
        """
        Ensures a User (Branch Manager, Receptionist, or Stylist) has a linked Staff
        profile so working shifts, breaks, and leaves can be managed without duplicating accounts.
        """
        StaffManagementService._verify_branch_scope(actor_user, branch_id)

        existing = (
            await db.execute(
                select(Staff).where(
                    Staff.organization_id == organization_id,
                    Staff.user_id == user_id,
                    Staff.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if existing:
            return await StaffManagementService.get_staff(
                db=db, organization_id=organization_id, staff_id=existing.id, user=actor_user
            )

        user_res = await db.execute(
            select(User)
            .options(selectinload(User.branch_roles).selectinload(UserBranchRole.role))
            .where(
                User.id == user_id,
                User.organization_id == organization_id,
                User.deleted_at.is_(None),
            )
        )
        target_user = user_res.scalar_one_or_none()
        if not target_user:
            raise AppException(status_code=404, message="User not found in this organization.")

        role_names = {ubr.role.name for ubr in (target_user.branch_roles or []) if ubr.role}
        if not actor_user.is_owner and "*" not in actor_user.permissions:
            if "owner" in role_names or "branch_manager" in role_names:
                raise AppException(
                    code="PERMISSION_DENIED",
                    message="Branch Managers can only manage Stylist and Receptionist schedules.",
                    status_code=403,
                )
        if "branch_manager" in role_names:
            designation = "Branch Manager"
            is_bookable = False
        elif "receptionist" in role_names:
            designation = "Receptionist"
            is_bookable = False
        else:
            designation = "Stylist"
            is_bookable = True

        new_staff = Staff(
            organization_id=organization_id,
            branch_id=branch_id,
            user_id=target_user.id,
            display_name=target_user.full_name,
            phone=target_user.phone,
            designation=designation,
            is_bookable=is_bookable,
            is_active=target_user.is_active,
        )
        db.add(new_staff)
        await commit_and_invalidate(db, "staff:", "availability:")

        return await StaffManagementService.get_staff(
            db=db, organization_id=organization_id, staff_id=new_staff.id, user=actor_user
        )
