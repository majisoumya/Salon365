"""Availability and Scheduling Engine.

Calculates real-time, un-conflicted booking slots using:
- Salon hours (branch_hours) and closures (branch_closures)
- Branch timezone conversions to/from UTC
- Staff weekly schedules (shifts minus breaks)
- Approved staff leave (staff_leave)
- Service duration and buffers (buffer_before, buffer_after)
- Existing appointments & active holds (appointment_services)
- Booking policy rules (min notice, max advance, slot interval)
"""

import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch

from app.models.catalog import BranchService, Service
from app.models.appointment import AppointmentService
from app.models.staff import Staff, StaffLeave, StaffSchedule, StaffService
from app.models.tenancy import Branch, BranchClosure, BranchHours
from app.schemas.availability import (
    AvailabilityDayResponse,
    AvailabilitySlot,
    EligibleStaffSummary,
)

logger = logging.getLogger(__name__)


def subtract_interval(
    intervals: List[Tuple[datetime, datetime]],
    cut: Tuple[datetime, datetime],
) -> List[Tuple[datetime, datetime]]:
    """Subtracts interval [cut_start, cut_end] from a list of disjoint intervals."""
    cut_start, cut_end = cut
    if cut_start >= cut_end:
        return intervals

    result: List[Tuple[datetime, datetime]] = []
    for start, end in intervals:
        if cut_end <= start or cut_start >= end:
            # No overlap
            result.append((start, end))
        else:
            # Overlapping
            if cut_start > start:
                result.append((start, cut_start))
            if cut_end < end:
                result.append((cut_end, end))
    return result


class AvailabilityService:
    """Core mathematical and transactional availability engine."""

    @staticmethod
    async def get_day_availability(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        service_id: uuid.UUID,
        target_date: date,
        staff_id: Optional[uuid.UUID] = None,
        slot_interval_min: Optional[int] = None,
        min_notice_minutes: int = 60,
        max_advance_days: int = 60,
        current_time_utc: Optional[datetime] = None,
    ) -> AvailabilityDayResponse:
        """Calculates available booking slots on target_date strictly from persisted DB state."""
        if current_time_utc is not None:
            return await AvailabilityService._compute_day_availability(
                db=db,
                organization_id=organization_id,
                branch_id=branch_id,
                service_id=service_id,
                target_date=target_date,
                staff_id=staff_id,
                slot_interval_min=slot_interval_min,
                min_notice_minutes=min_notice_minutes,
                max_advance_days=max_advance_days,
                current_time_utc=current_time_utc,
            )

        cache_key = (
            f"availability:day:{organization_id}:{branch_id}:{service_id}:"
            f"{target_date.isoformat()}:{staff_id or 'all'}:{slot_interval_min or 'auto'}:"
            f"{min_notice_minutes}:{max_advance_days}"
        )
        return await cached_fetch(
            db,
            cache_key,
            20.0,
            lambda: AvailabilityService._compute_day_availability(
                db=db,
                organization_id=organization_id,
                branch_id=branch_id,
                service_id=service_id,
                target_date=target_date,
                staff_id=staff_id,
                slot_interval_min=slot_interval_min,
                min_notice_minutes=min_notice_minutes,
                max_advance_days=max_advance_days,
                current_time_utc=None,
            ),
        )

    @staticmethod
    async def _compute_day_availability(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        service_id: uuid.UUID,
        target_date: date,
        staff_id: Optional[uuid.UUID] = None,
        slot_interval_min: Optional[int] = None,
        min_notice_minutes: int = 60,
        max_advance_days: int = 60,
        current_time_utc: Optional[datetime] = None,
    ) -> AvailabilityDayResponse:
        """Core slot calculation for target_date."""
        now_utc = current_time_utc or datetime.now(timezone.utc)

        # 1. Fetch Branch & Timezone
        branch_res = await db.execute(
            select(Branch).where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
                Branch.is_active == True,
            )
        )
        branch = branch_res.scalar_one_or_none()
        if not branch:
            raise ValueError(f"Active branch with ID '{branch_id}' not found.")

        try:
            tz = ZoneInfo(branch.timezone or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")

        # 2. Check Branch Closures & Holidays
        closure_res = await db.execute(
            select(BranchClosure).where(
                BranchClosure.branch_id == branch_id,
                BranchClosure.start_date <= target_date,
                BranchClosure.end_date >= target_date,
            )
        )
        closures = closure_res.scalars().all()
        for closure in closures:
            if not closure.override_open_time and not closure.override_close_time:
                # Full day closure
                return AvailabilityDayResponse(
                    branch_id=branch.id,
                    branch_name=branch.name,
                    timezone=branch.timezone,
                    date=target_date,
                    is_open=False,
                    closed_reason=f"Salon closed: {closure.reason}",
                    eligible_staff=[],
                    slots=[],
                )

        # 3. Check Regular Branch Operating Hours
        # Python weekday: 0=Monday, 6=Sunday
        weekday = target_date.weekday()
        hours_res = await db.execute(
            select(BranchHours).where(
                BranchHours.branch_id == branch_id,
                BranchHours.weekday == weekday,
            )
        )
        branch_hour = hours_res.scalar_one_or_none()

        if not branch_hour or branch_hour.is_closed:
            return AvailabilityDayResponse(
                branch_id=branch.id,
                branch_name=branch.name,
                timezone=branch.timezone,
                date=target_date,
                is_open=False,
                closed_reason="Branch is scheduled closed on this weekday.",
                eligible_staff=[],
                slots=[],
            )

        # Salon operating window in branch timezone converted to UTC
        salon_open_time = branch_hour.open_time
        salon_close_time = branch_hour.close_time

        # Check if an override closure was defined for this day
        for closure in closures:
            if closure.override_open_time and closure.override_close_time:
                salon_open_time = closure.override_open_time
                salon_close_time = closure.override_close_time

        local_open_dt = datetime.combine(target_date, salon_open_time, tzinfo=tz)
        local_close_dt = datetime.combine(target_date, salon_close_time, tzinfo=tz)
        utc_salon_open = local_open_dt.astimezone(timezone.utc)
        utc_salon_close = local_close_dt.astimezone(timezone.utc)

        # Start and end of the local day in UTC
        utc_day_start = datetime.combine(target_date, time.min, tzinfo=tz).astimezone(
            timezone.utc
        )
        utc_day_end = datetime.combine(target_date, time.max, tzinfo=tz).astimezone(
            timezone.utc
        )

        # 4. Fetch Service & Assigned Pricing
        bs_res = await db.execute(
            select(BranchService)
            .options(selectinload(BranchService.service))
            .where(
                BranchService.branch_id == branch_id,
                BranchService.service_id == service_id,
                BranchService.is_active == True,
            )
        )
        branch_service = bs_res.scalar_one_or_none()
        if not branch_service or not branch_service.service.is_active:
            return AvailabilityDayResponse(
                branch_id=branch.id,
                branch_name=branch.name,
                timezone=branch.timezone,
                date=target_date,
                is_open=True,
                closed_reason="Service is currently inactive or not available at this branch.",
                eligible_staff=[],
                slots=[],
            )

        base_duration = branch_service.duration_min or branch_service.service.default_duration_min
        base_price = branch_service.base_price if hasattr(branch_service, "base_price") else getattr(branch_service.service, "default_price", Decimal("0.00"))
        buffer_before = branch_service.buffer_before_min or 0
        buffer_after = branch_service.buffer_after_min or 0

        # 5. Fetch Eligible Staff
        staff_query = (
            select(Staff)
            .join(StaffService, StaffService.staff_id == Staff.id)
            .where(
                Staff.branch_id == branch_id,
                Staff.is_active == True,
                Staff.is_bookable == True,
                StaffService.branch_service_id == branch_service.id,
            )
            .distinct()
        )
        if staff_id:
            staff_query = staff_query.where(Staff.id == staff_id)

        staff_res = await db.execute(staff_query)
        eligible_staff_list = staff_res.scalars().all()

        if not eligible_staff_list:
            return AvailabilityDayResponse(
                branch_id=branch.id,
                branch_name=branch.name,
                timezone=branch.timezone,
                date=target_date,
                is_open=True,
                closed_reason="No eligible staff members assigned to this service.",
                eligible_staff=[],
                slots=[],
            )

        eligible_staff_summaries = [
            EligibleStaffSummary(
                staff_id=s.id,
                display_name=s.display_name,
                designation=s.designation,
                is_bookable=s.is_bookable,
            )
            for s in eligible_staff_list
        ]

        # 6. Calculate Free Intervals & Slots Per Staff (batched when >1 stylist to eliminate N+1 RTTs)
        candidate_slots: List[AvailabilitySlot] = []
        batched_schedules: dict = {}
        batched_leaves: dict = {}
        batched_booked: dict = {}
        batched_staff_srv: dict = {}
        use_batch = len(eligible_staff_list) > 1
        if use_batch:
            staff_ids = [s.id for s in eligible_staff_list]
            all_scheds = (
                await db.execute(
                    select(StaffSchedule).where(
                        StaffSchedule.staff_id.in_(staff_ids),
                        StaffSchedule.weekday == weekday,
                    )
                )
            ).scalars().all()
            for row in all_scheds:
                batched_schedules.setdefault(row.staff_id, []).append(row)

            all_leaves = (
                await db.execute(
                    select(StaffLeave).where(
                        StaffLeave.staff_id.in_(staff_ids),
                        StaffLeave.status == "approved",
                        StaffLeave.start_time <= utc_day_end,
                        StaffLeave.end_time >= utc_day_start,
                    )
                )
            ).scalars().all()
            for row in all_leaves:
                batched_leaves.setdefault(row.staff_id, []).append(row)

            all_booked = (
                await db.execute(
                    select(AppointmentService).where(
                        AppointmentService.staff_id.in_(staff_ids),
                        AppointmentService.status.in_(["held", "booked", "in_service"]),
                        AppointmentService.starts_at <= utc_day_end,
                        AppointmentService.ends_at >= utc_day_start,
                    )
                )
            ).scalars().all()
            for row in all_booked:
                batched_booked.setdefault(row.staff_id, []).append(row)

            all_ss = (
                await db.execute(
                    select(StaffService).where(
                        StaffService.staff_id.in_(staff_ids),
                        StaffService.branch_service_id == branch_service.id,
                    )
                )
            ).scalars().all()
            for row in all_ss:
                batched_staff_srv[row.staff_id] = row

        for st in eligible_staff_list:
            # Check staff schedule for this weekday
            if use_batch:
                schedules = batched_schedules.get(st.id, [])
            else:
                sched_res = await db.execute(
                    select(StaffSchedule).where(
                        StaffSchedule.staff_id == st.id,
                        StaffSchedule.weekday == weekday,
                    )
                )
                schedules = sched_res.scalars().all()

            work_shifts = [s for s in schedules if s.kind == "work"]
            break_intervals = [s for s in schedules if s.kind == "break"]

            if not work_shifts:
                # Staff has day off
                continue

            # Convert work shifts to UTC and clip to salon hours
            free_intervals: List[Tuple[datetime, datetime]] = []
            for w in work_shifts:
                shift_start = datetime.combine(target_date, w.start_time, tzinfo=tz).astimezone(timezone.utc)
                shift_end = datetime.combine(target_date, w.end_time, tzinfo=tz).astimezone(timezone.utc)
                # Intersect with salon open hours
                effective_start = max(shift_start, utc_salon_open)
                effective_end = min(shift_end, utc_salon_close)
                if effective_start < effective_end:
                    free_intervals.append((effective_start, effective_end))

            # Subtract breaks
            for b in break_intervals:
                b_start = datetime.combine(target_date, b.start_time, tzinfo=tz).astimezone(timezone.utc)
                b_end = datetime.combine(target_date, b.end_time, tzinfo=tz).astimezone(timezone.utc)
                free_intervals = subtract_interval(free_intervals, (b_start, b_end))

            # Subtract staff approved leave
            if use_batch:
                leaves = batched_leaves.get(st.id, [])
            else:
                leave_res = await db.execute(
                    select(StaffLeave).where(
                        StaffLeave.staff_id == st.id,
                        StaffLeave.status == "approved",
                        StaffLeave.start_time <= utc_day_end,
                        StaffLeave.end_time >= utc_day_start,
                    )
                )
                leaves = leave_res.scalars().all()
            for l in leaves:
                l_start = l.start_time.replace(tzinfo=timezone.utc) if l.start_time.tzinfo is None else l.start_time
                l_end = l.end_time.replace(tzinfo=timezone.utc) if l.end_time.tzinfo is None else l.end_time
                free_intervals = subtract_interval(free_intervals, (l_start, l_end))

            # Subtract existing bookings & active holds
            if use_batch:
                booked_services = batched_booked.get(st.id, [])
            else:
                app_services_res = await db.execute(
                    select(AppointmentService).where(
                        AppointmentService.staff_id == st.id,
                        AppointmentService.status.in_(["held", "booked", "in_service"]),
                        AppointmentService.starts_at <= utc_day_end,
                        AppointmentService.ends_at >= utc_day_start,
                    )
                )
                booked_services = app_services_res.scalars().all()

            for bs in booked_services:
                # If held slot is expired, ignore it
                if bs.status == "held" and bs.expires_at and bs.expires_at <= now_utc:
                    continue

                # Buffer before & after are part of the occupied block
                b_before = bs.buffer_before_min or 0
                b_after = bs.buffer_after_min or 0
                occupied_start = bs.starts_at - timedelta(minutes=b_before)
                occupied_end = bs.ends_at + timedelta(minutes=b_after)
                free_intervals = subtract_interval(
                    free_intervals, (occupied_start, occupied_end)
                )

            # Staff-specific duration override if configured
            if use_batch:
                staff_srv = batched_staff_srv.get(st.id)
            else:
                staff_srv_res = await db.execute(
                    select(StaffService).where(
                        StaffService.staff_id == st.id,
                        StaffService.branch_service_id == branch_service.id,
                    )
                )
                staff_srv = staff_srv_res.scalar_one_or_none()
            duration_min = (
                staff_srv.duration_override_min
                if (staff_srv and staff_srv.duration_override_min)
                else base_duration
            )

            # Generate slots aligned to each free interval using service duration gap
            effective_interval = slot_interval_min if slot_interval_min is not None else duration_min
            slot_delta = timedelta(minutes=max(5, effective_interval))

            for free_start, free_end in free_intervals:
                curr_slot_utc = free_start + timedelta(minutes=buffer_before)
                while curr_slot_utc < free_end:
                    slot_start = curr_slot_utc
                    slot_end = slot_start + timedelta(minutes=duration_min)
                    needed_block_start = slot_start - timedelta(minutes=buffer_before)
                    needed_block_end = slot_end + timedelta(minutes=buffer_after)

                    if needed_block_end > free_end or needed_block_end > utc_salon_close:
                        break

                    notice_satisfied = (
                        slot_start >= now_utc + timedelta(minutes=min_notice_minutes)
                    )
                    advance_satisfied = (
                        slot_start <= now_utc + timedelta(days=max_advance_days)
                    )

                    if notice_satisfied and advance_satisfied and needed_block_start >= free_start:
                        local_s = slot_start.astimezone(tz)
                        local_e = slot_end.astimezone(tz)
                        candidate_slots.append(
                            AvailabilitySlot(
                                start_at=slot_start,
                                end_at=slot_end,
                                local_start_time=local_s.strftime("%I:%M %p"),
                                local_end_time=local_e.strftime("%I:%M %p"),
                                staff_id=st.id,
                                staff_name=st.display_name,
                                service_id=service_id,
                                service_name=branch_service.service.name,
                                duration_min=duration_min,
                                buffer_before_min=buffer_before,
                                buffer_after_min=buffer_after,
                                price=Decimal(str(base_price)),
                            )
                        )

                    curr_slot_utc += slot_delta

        # Sort candidate slots by start time, then staff name
        candidate_slots.sort(key=lambda s: (s.start_at, s.staff_name))

        empty_reason = None
        if not candidate_slots:
            local_today = now_utc.astimezone(tz).date()
            if target_date == local_today:
                empty_reason = (
                    "No remaining slots available for today. Please select tomorrow or another date."
                )
            else:
                empty_reason = (
                    "No stylists are scheduled or available for this service on the selected date."
                )

        return AvailabilityDayResponse(
            branch_id=branch.id,
            branch_name=branch.name,
            timezone=branch.timezone,
            date=target_date,
            is_open=True,
            closed_reason=empty_reason,
            eligible_staff=eligible_staff_summaries,
            slots=candidate_slots,
        )
