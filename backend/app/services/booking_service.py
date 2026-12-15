"""Booking Service with Concurrency Protection and Double-Booking Guarantees.

Handles:
- Appointment creation with transactional GiST exclusion constraint enforcement
- Pre-booking temporary slot holds (8-minute TTL)
- Atomic rescheduling with conflict detection
- Status lifecycle state machine transitions (confirmed, checked_in, in_service, completed, cancelled)
- Optimistic locking and idempotency key handling
"""

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Set
from zoneinfo import ZoneInfo
import asyncpg
from fastapi import BackgroundTasks, status
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate, is_cacheable_db, user_scope_key
from app.core.deps import enforce_branch_access, resolve_allowed_branch_ids
from app.core.errors import AppException, NotFoundError, SlotUnavailableError
from app.db.base import generate_uuid
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.catalog import BranchService, Service
from app.models.customer import Customer
from app.models.staff import Staff, StaffLeave, StaffSchedule, StaffService
from app.models.tenancy import Branch, BranchClosure, BranchHours
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentDetailResponse,
    AppointmentReschedule,
    AppointmentServiceSummary,
    AppointmentStatusUpdate,
    AppointmentSummaryResponse,
    StatusHistoryEntry,
)
from app.schemas.auth import UserSummary
from app.schemas.availability import SlotHoldCreate, SlotHoldResponse
from app.schemas.pricing import QuoteRequest, QuoteRequestItem
from app.services.pricing_service import PricingService

logger = logging.getLogger(__name__)
_LAST_HOLD_PURGE_AT: float = 0.0


async def _dispatch_booking_confirmed_background(
    organization_id: uuid.UUID,
    appointment_id: uuid.UUID,
) -> None:
    """Runs post-booking WhatsApp/Email/Reminder dispatch outside the HTTP response path."""
    try:
        from app.db.session import get_sessionmaker
        from app.services.notifications.notification_service import NotificationService

        session_factory = get_sessionmaker()
        async with session_factory() as bg_db:
            await NotificationService.on_booking_confirmed(
                db=bg_db,
                organization_id=organization_id,
                appointment_id=appointment_id,
            )
    except Exception as exc:
        logger.warning("Failed background booking confirmation notification: %s", exc)


class BookingService:
    """Core booking service guaranteeing zero double bookings and transactional consistency."""

    VALID_STATUS_TRANSITIONS: dict = {
        "pending_payment": {"confirmed", "cancelled", "expired"},
        "confirmed": {"checked_in", "cancelled", "no_show"},
        "checked_in": {"in_service", "cancelled"},
        "in_service": {"completed", "cancelled"},
        "completed": set(),  # Terminal state
        "cancelled": set(),  # Terminal state
        "no_show": set(),    # Terminal state
        "expired": set(),    # Terminal state
    }

    @staticmethod
    async def _validate_availability_rules(
        db: AsyncSession,
        branch: Branch,
        staff: Staff,
        starts_at: datetime,
        ends_at: datetime,
    ) -> None:
        """
        Validates appointment against salon hours, branch closures, staff leave,
        and staff working schedules. Ensures manual bookings obey the same availability
        rules as customer bookings.
        """
        try:
            tz = ZoneInfo(branch.timezone or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")

        local_start = starts_at.astimezone(tz)
        local_end = ends_at.astimezone(tz)
        target_date = local_start.date()

        # 1. Branch Closures
        closure_res = await db.execute(
            select(BranchClosure).where(
                BranchClosure.branch_id == branch.id,
                BranchClosure.start_date <= target_date,
                BranchClosure.end_date >= target_date,
            )
        )
        closures = closure_res.scalars().all()
        for c in closures:
            if not c.override_open_time and not c.override_close_time:
                raise AppException(
                    "BRANCH_CLOSED",
                    f"Salon is closed on {target_date} ({c.reason or 'Holiday'}).",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

        # 2. Branch Operating Hours
        weekday = target_date.weekday()
        hours_res = await db.execute(
            select(BranchHours).where(
                BranchHours.branch_id == branch.id,
                BranchHours.weekday == weekday,
            )
        )
        hours = hours_res.scalar_one_or_none()
        if hours:
            if hours.is_closed:
                raise AppException(
                    "BRANCH_CLOSED",
                    f"Salon is closed on {target_date.strftime('%A')}s.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if hours.open_time and hours.close_time:
                appt_s = local_start.time()
                appt_e = local_end.time()
                if appt_s < hours.open_time or appt_e > hours.close_time:
                    raise AppException(
                        "OUTSIDE_HOURS",
                        f"Appointment ({appt_s.strftime('%I:%M %p')} - {appt_e.strftime('%I:%M %p')}) "
                        f"falls outside salon operating hours ({hours.open_time.strftime('%I:%M %p')} - {hours.close_time.strftime('%I:%M %p')}).",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

        # 3. Staff Leave
        leave_res = await db.execute(
            select(StaffLeave).where(
                StaffLeave.staff_id == staff.id,
                StaffLeave.status == "approved",
                StaffLeave.start_time <= ends_at,
                StaffLeave.end_time >= starts_at,
            )
        )
        approved_leaves = leave_res.scalars().all()
        if approved_leaves:
            l = approved_leaves[0]
            raise AppException(
                "STAFF_ON_LEAVE",
                f"Stylist {staff.display_name} is on approved leave on {target_date} ({l.reason or 'Leave'}).",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        # 4. Staff Working Schedule & Breaks
        sched_res = await db.execute(
            select(StaffSchedule).where(
                StaffSchedule.staff_id == staff.id,
                StaffSchedule.weekday == weekday,
            )
        )
        schedules = sched_res.scalars().all()
        if schedules:
            work_shifts = [s for s in schedules if s.kind == "work"]
            break_intervals = [s for s in schedules if s.kind == "break"]

            if work_shifts:
                appt_s = local_start.time()
                appt_e = local_end.time()
                # Must fall within at least one work shift
                in_shift = any(w.start_time <= appt_s and appt_e <= w.end_time for w in work_shifts)
                if not in_shift:
                    shift_str = ", ".join(f"{w.start_time.strftime('%I:%M %p')}-{w.end_time.strftime('%I:%M %p')}" for w in work_shifts)
                    raise AppException(
                        "STAFF_UNAVAILABLE",
                        f"Stylist {staff.display_name} work shift on {target_date.strftime('%A')} is {shift_str}.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

            # Cannot overlap breaks
            appt_s = local_start.time()
            appt_e = local_end.time()
            for b in break_intervals:
                if not (appt_e <= b.start_time or appt_s >= b.end_time):
                    raise AppException(
                        "STAFF_ON_BREAK",
                        f"Stylist {staff.display_name} is on scheduled break ({b.start_time.strftime('%I:%M %p')} - {b.end_time.strftime('%I:%M %p')}).",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

    @staticmethod
    async def create_slot_hold(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: SlotHoldCreate,
        user: Optional[UserSummary] = None,
    ) -> SlotHoldResponse:
        """
        Creates a temporary hold on a staff time slot during checkout.
        The GiST exclusion constraint immediately protects this slot against any
        other concurrent booking or hold.
        """
        now_utc = datetime.now(timezone.utc)
        expires_at = now_utc + timedelta(minutes=data.hold_duration_minutes)

        # Fetch service duration
        bs_res = await db.execute(
            select(BranchService)
            .options(selectinload(BranchService.service))
            .where(
                BranchService.branch_id == data.branch_id,
                BranchService.service_id == data.service_id,
                BranchService.is_active == True,
            )
        )
        bs = bs_res.scalar_one_or_none()
        if not bs:
            raise NotFoundError(f"Service '{data.service_id}' is not active at branch '{data.branch_id}'.")

        duration_min = data.duration_min or bs.duration_min or bs.service.default_duration_min
        ends_at = data.starts_at + timedelta(minutes=duration_min)
        buffer_before = data.buffer_before_min if data.buffer_before_min else (bs.buffer_before_min or 0)
        buffer_after = data.buffer_after_min if data.buffer_after_min else (bs.buffer_after_min or 0)

        occupied_range = asyncpg.Range(
            data.starts_at - timedelta(minutes=buffer_before),
            ends_at + timedelta(minutes=buffer_after),
            lower_inc=True,
            upper_inc=False,
        )

        hold_service = DBAppointmentService(
            appointment_id=None,
            branch_service_id=bs.id,
            service_id=data.service_id,
            staff_id=data.staff_id,
            starts_at=data.starts_at,
            ends_at=ends_at,
            buffer_before_min=buffer_before,
            buffer_after_min=buffer_after,
            occupied=occupied_range,
            price=bs.base_price or getattr(bs.service, "default_price", Decimal("0.00")),
            duration_min=duration_min,
            status="held",
            expires_at=expires_at,
        )

        await BookingService.purge_expired_holds(db=db, now_utc=now_utc)
        if data.replace_hold_id:
            await db.execute(
                update(DBAppointmentService)
                .where(
                    and_(
                        DBAppointmentService.id == data.replace_hold_id,
                        DBAppointmentService.status == "held",
                        DBAppointmentService.appointment_id.is_(None),
                    )
                )
                .values(status="cancelled", updated_at=now_utc)
            )
        db.add(hold_service)
        try:
            await commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "commissions:")
            await db.refresh(hold_service)
        except IntegrityError as exc:
            await db.rollback()
            err_str = str(exc).lower()
            if "no_staff_overlap" in err_str or "exclusion" in err_str:
                raise SlotUnavailableError(
                    "The requested slot is already held or booked by another client.",
                    details={"staff_id": str(data.staff_id), "starts_at": data.starts_at.isoformat()},
                )
            raise AppException("HOLD_FAILED", "Failed to place slot hold.", details={"error": str(exc)})

        return SlotHoldResponse(
            hold_id=hold_service.id,
            staff_id=hold_service.staff_id,
            starts_at=hold_service.starts_at,
            ends_at=hold_service.ends_at,
            expires_at=hold_service.expires_at,
            status="held",
        )

    @staticmethod
    async def purge_expired_holds(
        db: AsyncSession,
        now_utc: Optional[datetime] = None,
    ) -> None:
        """Marks TTL-expired checkout holds as cancelled so PostgreSQL GiST constraints stop blocking them."""
        global _LAST_HOLD_PURGE_AT
        if now_utc is None and is_cacheable_db(db):
            mono_now = time.monotonic()
            if mono_now - _LAST_HOLD_PURGE_AT < 30.0:
                return
            _LAST_HOLD_PURGE_AT = mono_now

        ts = now_utc or datetime.now(timezone.utc)
        await db.execute(
            update(DBAppointmentService)
            .where(
                and_(
                    DBAppointmentService.status == "held",
                    DBAppointmentService.expires_at.is_not(None),
                    DBAppointmentService.expires_at <= ts,
                )
            )
            .values(status="cancelled", updated_at=ts)
        )

    @staticmethod
    async def release_slot_hold(
        db: AsyncSession,
        hold_id: uuid.UUID,
    ) -> bool:
        """Manually releases a held slot so other clients can book it immediately."""
        res = await db.execute(
            select(DBAppointmentService).where(
                DBAppointmentService.id == hold_id,
                DBAppointmentService.status == "held",
            )
        )
        hold = res.scalar_one_or_none()
        if hold:
            hold.status = "cancelled"
            await commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "commissions:")
            return True
        return False

    @staticmethod
    async def create_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: AppointmentCreate,
        user: UserSummary,
        background_tasks: Optional[BackgroundTasks] = None,
    ) -> AppointmentDetailResponse:
        """
        Atomically creates a new booking with service lines and status history.
        Enforces the database GiST exclusion constraint guaranteeing zero double-bookings.
        """
        # 1. Idempotency Check
        enforce_branch_access(user, "appointments.write", data.branch_id)
        if data.idempotency_key:
            existing_res = await db.execute(
                select(Appointment)
                .options(
                    selectinload(Appointment.customer),
                    selectinload(Appointment.branch),
                    selectinload(Appointment.services).selectinload(DBAppointmentService.service),
                    selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
                    selectinload(Appointment.status_history),
                )
                .where(
                    Appointment.organization_id == organization_id,
                    Appointment.idempotency_key == data.idempotency_key,
                )
            )
            existing = existing_res.scalar_one_or_none()
            if existing:
                return BookingService._format_detail(existing)

        # 2. Validate Customer
        cust_res = await db.execute(
            select(Customer).where(
                Customer.id == data.customer_id,
                Customer.organization_id == organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        customer = cust_res.scalar_one_or_none()
        if not customer:
            raise NotFoundError(f"Customer with ID '{data.customer_id}' not found.")

        # 3. Validate Branch
        branch_res = await db.execute(
            select(Branch).where(
                Branch.id == data.branch_id,
                Branch.organization_id == organization_id,
                Branch.is_active == True,
            )
        )
        branch = branch_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Branch with ID '{data.branch_id}' not found or inactive.")

        # 4. Process Service Lines & Calculate Totals
        subtotal = Decimal("0.00")
        earliest_start: Optional[datetime] = None
        latest_end: Optional[datetime] = None
        db_services_to_insert: List[DBAppointmentService] = []

        for item in data.services:
            bs_res = await db.execute(
                select(BranchService)
                .options(selectinload(BranchService.service))
                .where(
                    BranchService.branch_id == data.branch_id,
                    BranchService.service_id == item.service_id,
                    BranchService.is_active == True,
                )
            )
            bs = bs_res.scalar_one_or_none()
            if not bs or not bs.service.is_active:
                raise NotFoundError(f"Service '{item.service_id}' is not active at branch '{data.branch_id}'.")

            # Validate staff is active, bookable, and assigned to this service
            staff_res = await db.execute(
                select(Staff)
                .join(StaffService, StaffService.staff_id == Staff.id)
                .where(
                    Staff.id == item.staff_id,
                    Staff.branch_id == data.branch_id,
                    Staff.is_active == True,
                    Staff.is_bookable == True,
                    StaffService.branch_service_id == bs.id,
                )
            )
            staff_member = staff_res.scalar_one_or_none()
            if not staff_member:
                raise AppException(
                    "STAFF_INELIGIBLE",
                    f"Staff '{item.staff_id}' is not eligible or available for service '{bs.service.name}'.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

            duration_min = item.duration_min or bs.duration_min or bs.service.default_duration_min
            line_price = item.price or bs.base_price or getattr(bs.service, "default_price", Decimal("0.00"))
            ends_at = item.starts_at + timedelta(minutes=duration_min)
            buffer_before = item.buffer_before_min if item.buffer_before_min else (bs.buffer_before_min or 0)
            buffer_after = item.buffer_after_min if item.buffer_after_min else (bs.buffer_after_min or 0)

            # Enforce salon hours, branch closures, and staff availability rules
            if not data.override_notice_restrictions:
                await BookingService._validate_availability_rules(
                    db=db,
                    branch=branch,
                    staff=staff_member,
                    starts_at=item.starts_at,
                    ends_at=ends_at,
                )

            subtotal += line_price

            if earliest_start is None or item.starts_at < earliest_start:
                earliest_start = item.starts_at
            if latest_end is None or ends_at > latest_end:
                latest_end = ends_at

            occupied_range = asyncpg.Range(
                item.starts_at - timedelta(minutes=buffer_before),
                ends_at + timedelta(minutes=buffer_after),
                lower_inc=True,
                upper_inc=False,
            )

            db_svc = DBAppointmentService(
                branch_service_id=bs.id,
                service_id=item.service_id,
                staff_id=item.staff_id,
                starts_at=item.starts_at,
                ends_at=ends_at,
                buffer_before_min=buffer_before,
                buffer_after_min=buffer_after,
                occupied=occupied_range,
                price=line_price,
                duration_min=duration_min,
                status="booked",
            )
            db_services_to_insert.append(db_svc)

        if not earliest_start or not latest_end:
            raise AppException("INVALID_TIMES", "Could not calculate appointment start and end times.")

        # 5. Pricing Quote Calculation & Policy Snapshot
        from app.services.cancellation_service import CancellationService
        from app.services.wallet_service import WalletService

        quote = await PricingService.calculate_quote(
            db=db,
            organization_id=organization_id,
            request=QuoteRequest(
                branch_id=data.branch_id,
                customer_id=data.customer_id if data.use_wallet else None,
                use_wallet=data.use_wallet,
                services=[
                    QuoteRequestItem(
                        service_id=item.service_id,
                        staff_id=item.staff_id,
                        starts_at=item.starts_at,
                    )
                    for item in data.services
                ],
            ),
        )
        policy = await CancellationService.get_policy(
            db=db, organization_id=organization_id, branch_id=data.branch_id
        )

        subtotal = quote.subtotal
        grand_total = quote.grand_total
        wallet_applied = quote.wallet_applied if data.use_wallet else Decimal("0.00")
        advance_required = max(Decimal("0.00"), quote.advance_required - wallet_applied)
        balance_due = max(Decimal("0.00"), grand_total - wallet_applied)

        appt_id = generate_uuid()

        if wallet_applied > Decimal("0.00"):
            await WalletService.debit_wallet_fefo(
                db=db,
                organization_id=organization_id,
                customer_id=data.customer_id,
                amount=wallet_applied,
                reason=f"Wallet credit applied toward booking #{str(appt_id)[:8]}",
                tx_type="debit_booking",
                branch_id=data.branch_id,
                source_appointment_id=appt_id,
                idempotency_key=f"appt_wallet:{appt_id}",
                actor_type="user",
                actor_id=user.id,
                auto_commit=False,
            )

        # 6. Build Appointment & Status History
        await BookingService.purge_expired_holds(db=db)
        appointment = Appointment(
            id=appt_id,
            organization_id=organization_id,
            branch_id=data.branch_id,
            customer_id=data.customer_id,
            status="confirmed",
            source=data.source,
            start_at=earliest_start,
            end_at=latest_end,
            subtotal=subtotal,
            discount_total=quote.discount_total,
            surge_total=quote.surge_total,
            tax_total=quote.tax_total,
            grand_total=grand_total,
            advance_required=advance_required,
            advance_paid=Decimal("0.00"),
            wallet_applied=wallet_applied,
            balance_due=balance_due,
            pricing_snapshot=quote.pricing_snapshot,
            cancellation_policy_snapshot=policy.model_dump(mode="json"),
            notes=data.notes,
            idempotency_key=data.idempotency_key,
            version=1,
        )
        db.add(appointment)
        await db.flush()  # Generate appointment.id

        # Associate services with appointment
        for s in db_services_to_insert:
            s.appointment_id = appointment.id
            db.add(s)

        # Status History
        history = AppointmentStatusHistory(
            appointment_id=appointment.id,
            from_status=None,
            to_status="confirmed",
            changed_by_type="user",
            changed_by_id=user.id,
            reason="Appointment booked via dashboard management engine.",
        )
        db.add(history)

        # Update customer last visit / stats
        customer.last_visit_at = latest_end

        # 6. Commit with Concurrency Exception Handling
        try:
            await commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "commissions:")
        except IntegrityError as exc:
            await db.rollback()
            err_str = str(exc).lower()
            if "no_staff_overlap" in err_str or "exclusion" in err_str:
                raise SlotUnavailableError(
                    "The requested staff slot conflicts with another booking or active hold.",
                    details={"error": "Exclusion constraint violation (no_staff_overlap)"},
                )
            raise AppException("BOOKING_FAILED", "Failed to book appointment.", details={"error": str(exc)})

        detail = await BookingService.get_appointment(
            db=db, organization_id=organization_id, appointment_id=appointment.id
        )
        if isinstance(db, AsyncSession) and detail.status == "confirmed":
            if background_tasks is not None:
                background_tasks.add_task(
                    _dispatch_booking_confirmed_background,
                    organization_id,
                    detail.id,
                )
            else:
                try:
                    from app.services.notifications.notification_service import NotificationService

                    await NotificationService.on_booking_confirmed(
                        db=db, organization_id=organization_id, appointment_id=detail.id
                    )
                except Exception as exc:
                    logger.warning("Failed booking confirmation notification: %s", exc)
        return detail

    @staticmethod
    async def reschedule_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        data: AppointmentReschedule,
        user: UserSummary,
    ) -> AppointmentDetailResponse:
        """
        Atomically reschedules an appointment to a new start time or staff member.
        The GiST exclusion constraint verifies that the new time slot has no conflicts.
        """
        # Fetch and lock appointment row
        res = await db.execute(
            select(Appointment)
            .options(selectinload(Appointment.services))
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
            .with_for_update()
        )
        appointment = res.scalar_one_or_none()
        if not appointment:
            raise NotFoundError(f"Appointment '{appointment_id}' not found.")
        enforce_branch_access(user, "appointments.write", appointment.branch_id)

        if appointment.status in ("completed", "cancelled", "no_show"):
            raise AppException(
                "INVALID_STATE",
                f"Cannot reschedule an appointment with status '{appointment.status}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        # Fetch service lines
        svc_res = await db.execute(
            select(DBAppointmentService).where(
                DBAppointmentService.appointment_id == appointment_id
            )
        )
        services = svc_res.scalars().all()
        if not services:
            raise AppException("NO_SERVICES", "Appointment has no service lines.")

        # Calculate time shift delta
        old_start = appointment.start_at
        time_shift = data.new_starts_at - old_start

        earliest_start: Optional[datetime] = None
        latest_end: Optional[datetime] = None

        for s in services:
            s.starts_at = s.starts_at + time_shift
            s.ends_at = s.ends_at + time_shift
            if data.new_staff_id:
                s.staff_id = data.new_staff_id

            # Update occupied dummy string (DB trigger syncs range)
            b_before = s.buffer_before_min or 0
            b_after = s.buffer_after_min or 0
            s.occupied = asyncpg.Range(
                s.starts_at - timedelta(minutes=b_before),
                s.ends_at + timedelta(minutes=b_after),
                lower_inc=True,
                upper_inc=False,
            )

            if earliest_start is None or s.starts_at < earliest_start:
                earliest_start = s.starts_at
            if latest_end is None or s.ends_at > latest_end:
                latest_end = s.ends_at

        appointment.start_at = earliest_start
        appointment.end_at = latest_end
        appointment.version += 1

        history = AppointmentStatusHistory(
            appointment_id=appointment.id,
            from_status=appointment.status,
            to_status=appointment.status,
            changed_by_type="user",
            changed_by_id=user.id,
            reason=f"Rescheduled to {data.new_starts_at.isoformat()}. Reason: {data.reason or 'User request'}",
        )
        db.add(history)

        try:
            await commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "commissions:")
        except IntegrityError as exc:
            await db.rollback()
            err_str = str(exc).lower()
            if "no_staff_overlap" in err_str or "exclusion" in err_str:
                raise SlotUnavailableError(
                    "The rescheduled time slot conflicts with another appointment for this stylist.",
                    details={"new_starts_at": data.new_starts_at.isoformat()},
                )
            raise AppException("RESCHEDULE_FAILED", "Failed to reschedule appointment.", details={"error": str(exc)})

        detail = await BookingService.get_appointment(
            db=db, organization_id=organization_id, appointment_id=appointment.id
        )
        if isinstance(db, AsyncSession):
            try:
                from app.services.notifications.notification_service import NotificationService

                await NotificationService.on_booking_rescheduled(
                    db=db, organization_id=organization_id, appointment_id=detail.id
                )
            except Exception as exc:
                logger.warning("Failed reschedule notification: %s", exc)
        return detail

    @staticmethod
    async def update_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        data: AppointmentStatusUpdate,
        user: UserSummary,
    ) -> AppointmentDetailResponse:
        """Transitions appointment lifecycle status and updates occupied range constraints."""
        res = await db.execute(
            select(Appointment)
            .options(selectinload(Appointment.services))
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
            .with_for_update()
        )
        appointment = res.scalar_one_or_none()
        if not appointment:
            raise NotFoundError(f"Appointment '{appointment_id}' not found.")
        req_perm = (
            "appointments.write"
            if data.status == "cancelled"
            and user is not None
            and not user.has_permission("appointments.status", branch_id=appointment.branch_id)
            else "appointments.status"
        )
        enforce_branch_access(user, req_perm, appointment.branch_id)
        await BookingService._enforce_stylist_own_appointment(db, organization_id, user, appointment)

        old_status = appointment.status
        new_status = data.status

        if new_status in {"cancelled", "no_show"} and user is not None and not user.has_permission(
            "appointments.write", branch_id=appointment.branch_id
        ):
            raise AppException(
                "PERMISSION_DENIED",
                "Cancelling or marking no-show requires 'appointments.write' permission.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        # Validate state machine transition
        if new_status == old_status:
            return await BookingService.get_appointment(
                db=db, organization_id=organization_id, appointment_id=appointment.id
            )

        allowed = BookingService.VALID_STATUS_TRANSITIONS.get(old_status, set())
        if new_status not in allowed:
            allowed_str = ", ".join(sorted(allowed)) if allowed else "none (terminal state)"
            raise AppException(
                "INVALID_STATUS_TRANSITION",
                f"Cannot transition appointment from '{old_status}' to '{new_status}'. Allowed transitions: [{allowed_str}].",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        appointment.status = new_status
        appointment.version += 1
        now_utc = datetime.now(timezone.utc)

        if new_status == "cancelled":
            appointment.cancelled_at = now_utc
            appointment.cancelled_by = user.id
            appointment.cancel_reason = data.reason or "Cancelled by salon staff"

            # Releasing occupied status on services frees the GiST exclusion constraint!
            await db.execute(
                update(DBAppointmentService)
                .where(DBAppointmentService.appointment_id == appointment_id)
                .values(status="cancelled", updated_at=now_utc)
            )
        elif new_status == "no_show":
            # Releasing occupied status frees stylist schedule
            await db.execute(
                update(DBAppointmentService)
                .where(DBAppointmentService.appointment_id == appointment_id)
                .values(status="no_show", updated_at=now_utc)
            )
        elif new_status == "completed":
            appointment.completed_at = now_utc
            await db.execute(
                update(DBAppointmentService)
                .where(DBAppointmentService.appointment_id == appointment_id)
                .values(status="completed", updated_at=now_utc)
            )
        elif new_status == "in_service":
            await db.execute(
                update(DBAppointmentService)
                .where(DBAppointmentService.appointment_id == appointment_id)
                .values(status="in_service", updated_at=now_utc)
            )

        history = AppointmentStatusHistory(
            appointment_id=appointment.id,
            from_status=old_status,
            to_status=new_status,
            changed_by_type="user",
            changed_by_id=user.id,
            reason=data.reason or f"Status transitioned to {new_status}",
        )
        db.add(history)

        await commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "commissions:")

        detail = await BookingService.get_appointment(
            db=db, organization_id=organization_id, appointment_id=appointment.id
        )
        if isinstance(db, AsyncSession):
            try:
                from app.services.notifications.notification_service import NotificationService

                if new_status == "confirmed":
                    await NotificationService.on_booking_confirmed(
                        db=db, organization_id=organization_id, appointment_id=detail.id
                    )
                elif new_status == "cancelled":
                    await NotificationService.on_booking_cancelled(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=detail.id,
                        outcome_summary=data.reason or "Cancelled by salon staff",
                    )
                    from app.services.commission_service import CommissionService

                    await CommissionService.reverse_for_appointment_refund(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=detail.id,
                        reference_id=f"cancel:{detail.id}",
                        reason=data.reason or "Appointment cancelled",
                        actor_user=user,
                    )
                elif new_status in ("no_show", "completed"):
                    await NotificationService.cancel_appointment_reminders(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=detail.id,
                        reason=f"Appointment transitioned to {new_status}",
                    )
                    if new_status == "completed":
                        from app.services.commission_service import CommissionService
                        from app.services.inventory_service import InventoryService
                        from app.services.loyalty.benefits_service import BenefitsService
                        from app.services.loyalty.loyalty_service import LoyaltyService

                        await LoyaltyService.earn_points_for_appointment(
                            db=db,
                            organization_id=organization_id,
                            appointment_id=detail.id,
                        )
                        await BenefitsService.process_referral_qualification_for_appointment(
                            db=db,
                            organization_id=organization_id,
                            appointment_id=detail.id,
                        )
                        await InventoryService.consume_for_completed_appointment(
                            db=db,
                            organization_id=organization_id,
                            appointment_id=detail.id,
                        )
                        await CommissionService.accrue_for_appointment(
                            db=db,
                            organization_id=organization_id,
                            appointment_id=detail.id,
                        )
            except Exception as exc:
                logger.warning("Failed status-transition notification: %s", exc)
        return detail

    @staticmethod
    async def list_appointments(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        customer_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 50,
        offset: int = 0,
        user: Optional[UserSummary] = None,
    ) -> List[AppointmentSummaryResponse]:
        """Queries appointments with filtering, search and eager relationship loading."""
        enforce_branch_access(user, "appointments.read", branch_id)
        allowed_branches = resolve_allowed_branch_ids(user, "appointments.read")
        is_stylist_only, own_staff_id = await BookingService._resolve_stylist_scope(
            db, organization_id, user
        )
        if is_stylist_only:
            if own_staff_id is None:
                return []
            staff_id = own_staff_id
        cache_key = (
            f"appts:list:{organization_id}:{user_scope_key(user)}:{branch_id}:{customer_id}:"
            f"{staff_id}:{status_filter}:{search}:{start_date}:{end_date}:{limit}:{offset}"
        )

        async def _load() -> List[AppointmentSummaryResponse]:
            return await BookingService._query_appointments(
                db=db,
                organization_id=organization_id,
                branch_id=branch_id,
                allowed_branches=allowed_branches,
                customer_id=customer_id,
                staff_id=staff_id,
                status_filter=status_filter,
                search=search,
                start_date=start_date,
                end_date=end_date,
                limit=limit,
                offset=offset,
                mask_customer_pii=(
                    user is not None and not user.has_permission("customers.read", branch_id=branch_id)
                ),
            )

        return await cached_fetch(db, cache_key, 45.0, _load)

    @staticmethod
    async def _query_appointments(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID],
        allowed_branches: Optional[List[uuid.UUID]],
        customer_id: Optional[uuid.UUID],
        staff_id: Optional[uuid.UUID],
        status_filter: Optional[str],
        search: Optional[str],
        start_date: Optional[datetime],
        end_date: Optional[datetime],
        limit: int,
        offset: int,
        mask_customer_pii: bool = False,
        exclude_unconfirmed: bool = False,
    ) -> List[AppointmentSummaryResponse]:

        query = (
            select(Appointment)
            .options(
                selectinload(Appointment.customer),
                selectinload(Appointment.branch),
                selectinload(Appointment.services).selectinload(DBAppointmentService.service),
                selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
            )
            .where(Appointment.organization_id == organization_id)
        )

        if branch_id:
            query = query.where(Appointment.branch_id == branch_id)
        elif allowed_branches is not None:
            query = query.where(Appointment.branch_id.in_(allowed_branches))
        if customer_id:
            query = query.where(Appointment.customer_id == customer_id)
        if status_filter:
            query = query.where(Appointment.status == status_filter)
        elif exclude_unconfirmed:
            query = query.where(Appointment.status != "pending_payment")
        if start_date:
            query = query.where(Appointment.start_at >= start_date)
        if end_date:
            query = query.where(Appointment.start_at <= end_date)

        if search:
            search_pattern = f"%{search.strip()}%"
            query = query.join(Appointment.customer).where(
                or_(
                    Customer.full_name.ilike(search_pattern),
                    Customer.phone_e164.ilike(search_pattern),
                    Appointment.notes.ilike(search_pattern),
                )
            )

        if staff_id:
            query = query.join(Appointment.services).where(
                DBAppointmentService.staff_id == staff_id
            ).distinct()

        query = query.order_by(Appointment.start_at.asc()).limit(limit).offset(offset)
        res = await db.execute(query)
        appointments = res.scalars().all()

        results: List[AppointmentSummaryResponse] = []
        for a in appointments:
            primary_svc = a.services[0] if a.services else None
            p_svc_name = primary_svc.service.name if (primary_svc and primary_svc.service) else None
            p_staff_name = primary_svc.staff.display_name if (primary_svc and primary_svc.staff) else None
            p_staff_id = primary_svc.staff_id if primary_svc else None

            svc_summaries = [
                AppointmentServiceSummary(
                    id=s.id,
                    service_id=s.service_id,
                    service_name=s.service.name if s.service else "Service",
                    staff_id=s.staff_id,
                    staff_name=s.staff.display_name if s.staff else "Stylist",
                    starts_at=s.starts_at,
                    ends_at=s.ends_at,
                    buffer_before_min=s.buffer_before_min or 0,
                    buffer_after_min=s.buffer_after_min or 0,
                    duration_min=s.duration_min,
                    price=s.price,
                    status=s.status,
                )
                for s in a.services
            ]

            results.append(
                AppointmentSummaryResponse(
                    id=a.id,
                    organization_id=a.organization_id,
                    branch_id=a.branch_id,
                    branch_name=a.branch.name if a.branch else None,
                    customer_id=a.customer_id,
                    customer_name=a.customer.full_name if a.customer else None,
                    customer_phone=None if mask_customer_pii else (a.customer.phone_e164 if a.customer else None),
                    status=a.status,
                    source=a.source,
                    start_at=a.start_at,
                    end_at=a.end_at,
                    grand_total=a.grand_total,
                    advance_required=a.advance_required,
                    advance_paid=a.advance_paid,
                    balance_due=a.balance_due,
                    notes=a.notes,
                    version=a.version,
                    services_count=len(a.services),
                    primary_service_name=p_svc_name,
                    primary_staff_name=p_staff_name,
                    primary_staff_id=p_staff_id,
                    services=svc_summaries,
                    created_at=a.created_at,
                    updated_at=a.updated_at,
                )
            )

        return results

    @staticmethod
    async def get_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        user: Optional[UserSummary] = None,
    ) -> AppointmentDetailResponse:
        """Fetches complete appointment record with service breakdown and status history."""
        res = await db.execute(
            select(Appointment)
            .options(
                selectinload(Appointment.customer),
                selectinload(Appointment.branch),
                selectinload(Appointment.services).selectinload(DBAppointmentService.service),
                selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
                selectinload(Appointment.status_history),
            )
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
        )
        appointment = res.scalar_one_or_none()
        if not appointment:
            raise NotFoundError(f"Appointment '{appointment_id}' not found.")
        enforce_branch_access(user, "appointments.read", appointment.branch_id)
        await BookingService._enforce_stylist_own_appointment(db, organization_id, user, appointment)

        detail = BookingService._format_detail(appointment)
        if user is not None and not user.has_permission("customers.read", branch_id=appointment.branch_id):
            detail.customer_phone = None
        return detail

    @staticmethod
    async def _resolve_stylist_scope(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: Optional[UserSummary],
    ) -> tuple[bool, Optional[uuid.UUID]]:
        if (
            user is None
            or user.is_owner
            or user.has_role("branch_manager")
            or user.has_role("receptionist")
            or user.has_permission("appointments.write")
        ):
            return False, None
        staff_id = (
            await db.execute(
                select(Staff.id).where(
                    Staff.organization_id == organization_id,
                    Staff.user_id == user.id,
                    Staff.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        return True, staff_id

    @staticmethod
    async def _enforce_stylist_own_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: Optional[UserSummary],
        appointment: Appointment,
    ) -> None:
        is_stylist_only, own_staff_id = await BookingService._resolve_stylist_scope(
            db, organization_id, user
        )
        if not is_stylist_only:
            return
        assigned_staff_ids = {s.staff_id for s in (appointment.services or [])}
        if own_staff_id is None or own_staff_id not in assigned_staff_ids:
            raise AppException(
                code="PERMISSION_DENIED",
                message="Stylists can only view or update their own assigned appointments.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    @staticmethod
    def _format_detail(a: Appointment) -> AppointmentDetailResponse:
        services_list = [
            AppointmentServiceSummary(
                id=s.id,
                service_id=s.service_id,
                service_name=s.service.name if s.service else None,
                staff_id=s.staff_id,
                staff_name=s.staff.display_name if s.staff else None,
                starts_at=s.starts_at,
                ends_at=s.ends_at,
                buffer_before_min=s.buffer_before_min,
                buffer_after_min=s.buffer_after_min,
                duration_min=s.duration_min,
                price=s.price,
                status=s.status,
            )
            for s in a.services
        ]

        history_list = [
            StatusHistoryEntry(
                id=h.id,
                from_status=h.from_status,
                to_status=h.to_status,
                changed_by_type=h.changed_by_type,
                reason=h.reason,
                created_at=h.created_at,
            )
            for h in a.status_history
        ]

        return AppointmentDetailResponse(
            id=a.id,
            organization_id=a.organization_id,
            branch_id=a.branch_id,
            branch_name=a.branch.name if a.branch else None,
            customer_id=a.customer_id,
            customer_name=a.customer.full_name if a.customer else None,
            customer_phone=a.customer.phone_e164 if a.customer else None,
            status=a.status,
            source=a.source,
            start_at=a.start_at,
            end_at=a.end_at,
            subtotal=a.subtotal,
            discount_total=a.discount_total,
            surge_total=a.surge_total,
            tax_total=a.tax_total,
            grand_total=a.grand_total,
            advance_required=a.advance_required,
            advance_paid=a.advance_paid,
            wallet_applied=a.wallet_applied,
            balance_due=a.balance_due,
            pricing_snapshot=a.pricing_snapshot or {},
            cancellation_policy_snapshot=a.cancellation_policy_snapshot or {},
            notes=a.notes,
            version=a.version,
            cancelled_at=a.cancelled_at,
            cancel_reason=a.cancel_reason,
            completed_at=a.completed_at,
            services_count=len(a.services),
            services=services_list,
            status_history=history_list,
            created_at=a.created_at,
            updated_at=a.updated_at,
        )

    @staticmethod
    async def get_stylist_notifications(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        limit: int = 40,
    ) -> List[dict]:
        """
        Returns real appointment event notifications (new confirmed/walk-in bookings,
        reschedules, cancellations) strictly scoped to the authenticated stylist's own staff profile.
        """
        enforce_branch_access(user, "appointments.read", branch_id)
        cache_key = f"appts:notif:{organization_id}:{user.id}:{branch_id or 'all'}:{limit}"

        async def _load_notif() -> List[dict]:
            return await BookingService._compute_stylist_notifications(
                db=db,
                organization_id=organization_id,
                user=user,
                branch_id=branch_id,
                limit=limit,
            )

        return await cached_fetch(db, cache_key, 20.0, _load_notif)

    @staticmethod
    async def _compute_stylist_notifications(
        db: AsyncSession,
        organization_id: uuid.UUID,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        limit: int = 40,
    ) -> List[dict]:
        staff_id = (
            await db.execute(
                select(Staff.id).where(
                    Staff.organization_id == organization_id,
                    Staff.user_id == user.id,
                    Staff.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not staff_id:
            return []

        stmt = (
            select(AppointmentStatusHistory, Appointment)
            .join(Appointment, Appointment.id == AppointmentStatusHistory.appointment_id)
            .join(DBAppointmentService, DBAppointmentService.appointment_id == Appointment.id)
            .options(
                selectinload(Appointment.customer),
                selectinload(Appointment.services).selectinload(DBAppointmentService.service),
            )
            .where(
                Appointment.organization_id == organization_id,
                Appointment.status != "expired",
                DBAppointmentService.staff_id == staff_id,
            )
        )
        if branch_id:
            stmt = stmt.where(Appointment.branch_id == branch_id)

        stmt = stmt.order_by(AppointmentStatusHistory.created_at.desc()).limit(limit)
        rows = (await db.execute(stmt)).all()

        events: List[dict] = []
        seen_ids: set = set()
        for hist, appt in rows:
            if hist.id in seen_ids:
                continue
            seen_ids.add(hist.id)

            cust_name = appt.customer.full_name if appt.customer else "Guest"
            svc_name = (
                appt.services[0].service.name
                if appt.services and appt.services[0].service
                else "Salon Service"
            )
            src_label = "Walk-in" if appt.source == "walk_in" else (appt.source or "Online").replace("_", " ").title()

            if hist.to_status == "confirmed" and hist.from_status in (None, "pending_payment"):
                ev_type = "new_assignment"
                title = f"New {src_label} Appointment"
                msg = f"{cust_name} booked {svc_name}."
            elif hist.to_status == "cancelled":
                ev_type = "cancelled"
                title = "Appointment Cancelled"
                msg = f"{cust_name} ({svc_name}) was cancelled."
            elif "reschedul" in (hist.reason or "").lower():
                ev_type = "rescheduled"
                title = "Appointment Rescheduled"
                msg = f"{cust_name} ({svc_name}) was rescheduled."
            else:
                ev_type = f"status_{hist.to_status}"
                title = f"Status: {hist.to_status.replace('_', ' ').title()}"
                msg = f"{cust_name} ({svc_name}) — {hist.reason or hist.to_status.replace('_', ' ')}."

            events.append(
                {
                    "id": str(hist.id),
                    "appointment_id": str(appt.id),
                    "event_type": ev_type,
                    "title": title,
                    "message": msg,
                    "source": appt.source,
                    "status": appt.status,
                    "customer_name": cust_name,
                    "service_name": svc_name,
                    "start_at": appt.start_at.isoformat() if appt.start_at else None,
                    "created_at": hist.created_at.isoformat() if hist.created_at else None,
                }
            )
        return events
