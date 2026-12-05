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
from app.models.staff import Staff, StaffLeave, StaffSchedule, StaffService as StaffServiceModel
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.staff import (
    PublicStaffItem,
    ScheduleItem,
    ScheduleResponse,
    StaffAssignedServiceResponse,
    StaffCreate,
    StaffDetailResponse,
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
