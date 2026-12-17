"""Public Customer Self-Booking Service.

Handles:
- Customer profile lookup or automatic inline enrollment via E.164 phone
- Automatic stylist resolution when 'Any Available Stylist' is selected
- Server-side price recalculation and advance deposit evaluation
- Database GiST exclusion constraint enforcement (zero double booking)
- iCalendar (.ics) generation for calendar integration
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, List, Optional, Tuple
from zoneinfo import ZoneInfo
import asyncpg
from fastapi import status
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppException, NotFoundError, SlotUnavailableError
from app.db.base import generate_uuid
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.catalog import BranchService, Service
from app.models.customer import Customer, CustomerPreference
from app.models.staff import Staff, StaffService
from app.models.tenancy import Branch
from app.schemas.public_booking import PublicBookingCreate, PublicBookingResponse
from app.schemas.pricing import QuoteRequest, QuoteRequestItem
from app.services.pricing_service import PricingService
from app.services.payment.payment_service import PaymentService

logger = logging.getLogger(__name__)


def generate_ics(
    summary: str,
    description: str,
    location: str,
    start_dt: datetime,
    end_dt: datetime,
    uid: str,
) -> str:
    """Generates standard iCalendar (RFC 5545) VCALENDAR string for Apple/Google Calendar."""
    fmt = "%Y%m%dT%H%M%SZ"
    s_utc = start_dt.astimezone(timezone.utc).strftime(fmt)
    e_utc = end_dt.astimezone(timezone.utc).strftime(fmt)
    now_utc = datetime.now(timezone.utc).strftime(fmt)

    clean_summary = summary.replace("\n", " ").strip()
    clean_desc = description.replace("\n", "\\n").strip()
    clean_loc = location.replace("\n", ", ").strip()

    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Salon360//Online Booking System//EN\r\n"
        "CALSCALE:GREGORIAN\r\n"
        "METHOD:PUBLISH\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}@salon360.app\r\n"
        f"DTSTAMP:{now_utc}\r\n"
        f"DTSTART:{s_utc}\r\n"
        f"DTEND:{e_utc}\r\n"
        f"SUMMARY:{clean_summary}\r\n"
        f"DESCRIPTION:{clean_desc}\r\n"
        f"LOCATION:{clean_loc}\r\n"
        "STATUS:CONFIRMED\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


class PublicBookingService:
    """Public customer booking orchestration with strict validation and concurrency safety."""

    @staticmethod
    async def create_booking(
        db: AsyncSession,
        data: PublicBookingCreate,
        background_tasks: Optional[Any] = None,
    ) -> PublicBookingResponse:
        """
        Processes self-service booking from web widget or WhatsApp webview.
        Enforces GiST exclusion constraint and avoids false payment labeling.
        """
        now_utc = datetime.now(timezone.utc)

        # 1. Fetch & Validate Branch
        branch_res = await db.execute(
            select(Branch).where(Branch.id == data.branch_id, Branch.is_active == True)
        )
        branch = branch_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Salon branch '{data.branch_id}' not found or inactive.")

        organization_id = branch.organization_id
        try:
            tz = ZoneInfo(branch.timezone or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")

        # 2. Idempotency check
        if data.idempotency_key:
            idem_res = await db.execute(
                select(Appointment)
                .options(
                    selectinload(Appointment.customer),
                    selectinload(Appointment.branch),
                    selectinload(Appointment.services).selectinload(DBAppointmentService.service),
                    selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
                )
                .where(
                    Appointment.organization_id == organization_id,
                    Appointment.idempotency_key == data.idempotency_key,
                )
            )
            existing_app = idem_res.scalar_one_or_none()
            if existing_app:
                return PublicBookingService._build_response(existing_app, tz)

        # 3. Customer Inline Resolution / Registration
        cust_res = await db.execute(
            select(Customer)
            .options(selectinload(Customer.preferences))
            .where(
                Customer.organization_id == organization_id,
                Customer.phone_e164 == data.phone,
                Customer.deleted_at.is_(None),
            )
        )
        customer = cust_res.scalar_one_or_none()

        if customer:
            # Update customer details
            customer.full_name = data.full_name.strip()
            if data.email and not customer.email:
                customer.email = data.email.strip().lower()
            if data.marketing_opt_in and not customer.marketing_opt_in:
                customer.marketing_opt_in = True
                customer.marketing_opt_in_at = now_utc
            customer.whatsapp_opt_in = data.whatsapp_opt_in

            if data.is_sensitive:
                if customer.preferences:
                    customer.preferences.is_sensitive = True
                    if data.allergies_sensitivities:
                        customer.preferences.allergies_sensitivities = data.allergies_sensitivities.strip()
                else:
                    pref = CustomerPreference(
                        customer_id=customer.id,
                        is_sensitive=True,
                        allergies_sensitivities=data.allergies_sensitivities.strip() if data.allergies_sensitivities else None,
                    )
                    db.add(pref)
        else:
            # Register new customer inline
            customer = Customer(
                organization_id=organization_id,
                full_name=data.full_name.strip(),
                phone_e164=data.phone,
                email=data.email.strip().lower() if data.email else None,
                source="web",
                marketing_opt_in=data.marketing_opt_in,
                marketing_opt_in_at=now_utc if data.marketing_opt_in else None,
                whatsapp_opt_in=data.whatsapp_opt_in,
                preferred_branch_id=branch.id,
            )
            db.add(customer)
            await db.flush()

            if data.is_sensitive:
                pref = CustomerPreference(
                    customer_id=customer.id,
                    is_sensitive=True,
                    allergies_sensitivities=data.allergies_sensitivities.strip() if data.allergies_sensitivities else None,
                )
                db.add(pref)

        # 4. Service Lines, Staff Assignment & Price Recalculation (batched BranchService lookup)
        subtotal = Decimal("0.00")
        advance_required = Decimal("0.00")
        earliest_start: Optional[datetime] = None
        latest_end: Optional[datetime] = None
        db_services_to_insert: List[DBAppointmentService] = []
        primary_service_name = "Salon Service"
        primary_stylist_name = "Assigned Stylist"
        total_duration_min = 0

        req_service_ids = list({item.service_id for item in data.services})
        bs_map: dict = {}
        if len(req_service_ids) == 1:
            bs_one = (
                await db.execute(
                    select(BranchService)
                    .options(selectinload(BranchService.service))
                    .where(
                        BranchService.branch_id == data.branch_id,
                        BranchService.service_id == req_service_ids[0],
                        BranchService.is_active == True,
                    )
                )
            ).scalar_one_or_none()
            if bs_one:
                bs_map[bs_one.service_id] = bs_one
        elif req_service_ids:
            bs_rows = (
                await db.execute(
                    select(BranchService)
                    .options(selectinload(BranchService.service))
                    .where(
                        BranchService.branch_id == data.branch_id,
                        BranchService.service_id.in_(req_service_ids),
                        BranchService.is_active == True,
                    )
                )
            ).scalars().all()
            bs_map = {row.service_id: row for row in bs_rows}

        for idx, item in enumerate(data.services):
            bs = bs_map.get(item.service_id)
            if not bs or not bs.service.is_active:
                raise NotFoundError(f"Service with ID '{item.service_id}' is not available at this salon.")

            # Resolve staff
            chosen_staff_id = item.staff_id
            if not chosen_staff_id:
                eligible_res = await db.execute(
                    select(Staff)
                    .join(StaffService, StaffService.staff_id == Staff.id)
                    .where(
                        Staff.branch_id == data.branch_id,
                        Staff.is_active == True,
                        Staff.is_bookable == True,
                        StaffService.branch_service_id == bs.id,
                    )
                )
                eligible_staff = eligible_res.scalars().all()
                if not eligible_staff:
                    raise AppException(
                        "NO_STAFF",
                        f"No stylist available for service '{bs.service.name}'.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )
                staff_member = eligible_staff[0]
                chosen_staff_id = staff_member.id
            else:
                staff_res = await db.execute(
                    select(Staff)
                    .join(StaffService, StaffService.staff_id == Staff.id)
                    .where(
                        Staff.id == chosen_staff_id,
                        Staff.branch_id == data.branch_id,
                        Staff.is_active == True,
                        Staff.is_bookable == True,
                        StaffService.branch_service_id == bs.id,
                    )
                )
                staff_member = staff_res.scalar_one_or_none()
                if not staff_member:
                    raise AppException(
                        "STAFF_UNAVAILABLE",
                        f"Selected stylist is not available for service '{bs.service.name}'.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

            duration_min = bs.duration_min or bs.service.default_duration_min
            line_price = bs.base_price or getattr(bs.service, "default_price", Decimal("0.00"))
            buffer_before = bs.buffer_before_min or 0
            buffer_after = bs.buffer_after_min or 0
            ends_at = item.starts_at + timedelta(minutes=duration_min)
            total_duration_min += int(duration_min or 30)
            if idx == 0:
                primary_service_name = bs.service.name
                primary_stylist_name = staff_member.display_name

            subtotal += line_price

            # Advance Deposit Calculation based on branch policy
            if bs.advance_type == "percent" and bs.advance_value > 0:
                line_advance = (line_price * (bs.advance_value / Decimal("100"))).quantize(Decimal("0.01"))
                advance_required += line_advance
            elif bs.advance_type == "fixed" and bs.advance_value > 0:
                advance_required += min(bs.advance_value, line_price)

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
                staff_id=chosen_staff_id,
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

        # 5. Dynamic Quote Calculation, Wallet Application & Policy Snapshot
        from app.services.cancellation_service import CancellationService
        from app.services.wallet_service import WalletService

        if data.referral_code and data.referral_code.strip():
            from app.schemas.loyalty import ReferralRegisterRequest
            from app.services.loyalty.benefits_service import BenefitsService

            await BenefitsService.register_referral(
                db=db,
                organization_id=organization_id,
                req=ReferralRegisterRequest(
                    branch_id=data.branch_id,
                    code=data.referral_code.strip().upper(),
                    referred_customer_id=customer.id,
                    source="web",
                ),
            )

        quote = await PricingService.calculate_quote(
            db=db,
            organization_id=organization_id,
            request=QuoteRequest(
                branch_id=data.branch_id,
                customer_id=customer.id,
                use_wallet=data.use_wallet,
                promo_code=data.promo_code.strip().upper() if data.promo_code else None,
                services=[
                    QuoteRequestItem(
                        service_id=item.service_id,
                        staff_id=s.staff_id,
                        starts_at=item.starts_at,
                    )
                    for item, s in zip(data.services, db_services_to_insert)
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
        advance_paid = Decimal("0.00")  # Explicitly ZERO. Never falsely marked as paid!
        balance_due = max(Decimal("0.00"), grand_total - advance_paid - wallet_applied)

        # Status determination:
        # If remaining advance deposit after wallet credit > 0, mark as 'pending_payment'
        # Otherwise, mark as 'confirmed'
        initial_status = "pending_payment" if advance_required > Decimal("0.00") else "confirmed"

        appt_id = generate_uuid()

        # 6. Consume caller's checkout hold & expire lapsed holds atomically before inserting booked slots
        release_cond = and_(
            DBAppointmentService.status == "held",
            DBAppointmentService.expires_at.is_not(None),
            DBAppointmentService.expires_at <= now_utc,
        )
        if data.hold_id:
            release_cond = or_(
                release_cond,
                and_(
                    DBAppointmentService.id == data.hold_id,
                    DBAppointmentService.status == "held",
                    DBAppointmentService.appointment_id.is_(None),
                ),
            )
        await db.execute(
            update(DBAppointmentService)
            .where(release_cond)
            .values(status="cancelled", updated_at=now_utc)
        )

        # Insert Appointment first so FK source_appointment_id -> appointments.id is satisfied
        appointment = Appointment(
            id=appt_id,
            organization_id=organization_id,
            branch_id=data.branch_id,
            customer_id=customer.id,
            status=initial_status,
            source="web",
            start_at=earliest_start,
            end_at=latest_end,
            subtotal=subtotal,
            discount_total=quote.discount_total,
            surge_total=quote.surge_total,
            tax_total=quote.tax_total,
            grand_total=grand_total,
            advance_required=advance_required,
            advance_paid=advance_paid,
            wallet_applied=wallet_applied,
            balance_due=balance_due,
            pricing_snapshot=quote.pricing_snapshot,
            cancellation_policy_snapshot=policy.model_dump(mode="json"),
            notes=data.notes.strip() if data.notes else None,
            idempotency_key=data.idempotency_key,
            version=1,
        )
        db.add(appointment)
        await db.flush()

        if wallet_applied > Decimal("0.00"):
            await WalletService.debit_wallet_fefo(
                db=db,
                organization_id=organization_id,
                customer_id=customer.id,
                amount=wallet_applied,
                reason=f"Wallet credit applied toward online booking #{str(appt_id)[:8]}",
                tx_type="debit_booking",
                branch_id=data.branch_id,
                source_appointment_id=appt_id,
                idempotency_key=f"appt_wallet:{appt_id}",
                actor_type="customer",
                auto_commit=False,
            )

        for s in db_services_to_insert:
            s.appointment_id = appointment.id
            db.add(s)

        # Audit History
        history = AppointmentStatusHistory(
            appointment_id=appointment.id,
            from_status=None,
            to_status=initial_status,
            changed_by_type="customer",
            changed_by_id=None,
            reason="Customer completed online booking on salon web portal.",
        )
        db.add(history)

        customer.last_visit_at = latest_end

        # 6. Commit with Concurrency Conflict Handling
        try:
            await db.commit()
            from app.core.cache import app_cache
            app_cache.invalidate_prefix("availability:")
            app_cache.invalidate_prefix("dashboard:")
            app_cache.invalidate_prefix("appts:")
            app_cache.invalidate_prefix("reports:")
            app_cache.invalidate_prefix("customers:")
            app_cache.invalidate_prefix("wallets:")
        except IntegrityError as exc:
            await db.rollback()
            err_str = str(exc).lower()
            if "no_staff_overlap" in err_str or "exclusion" in err_str:
                raise SlotUnavailableError(
                    "The selected time slot was just booked by another client. Please select another time or stylist.",
                    details={"branch_id": str(data.branch_id), "starts_at": earliest_start.isoformat()},
                )
            raise AppException("BOOKING_FAILED", "Failed to confirm online appointment.", details={"error": str(exc)})

        appt_id = appointment.id
        short_ref = f"S360-{branch.code}-{str(appt_id)[:8].upper()}"
        local_start = appointment.start_at.astimezone(tz)

        # 7. Build Public Response directly from already-loaded entities (avoids redundant 4-table reload)
        response = PublicBookingService._build_response(
            appointment,
            tz,
            branch_override=branch,
            service_name_override=primary_service_name,
            stylist_name_override=primary_stylist_name,
            duration_override=total_duration_min,
        )

        if initial_status == "pending_payment":
            try:
                payment = await PaymentService.create_advance_payment_link(
                    db=db,
                    organization_id=organization_id,
                    appointment_id=appt_id,
                )
                response.payment_url = payment.payment_url
            except Exception as pe:
                logger.warning(f"Could not automatically generate advance link: {pe}")

        if initial_status in ("confirmed", "pending_payment") and isinstance(db, AsyncSession):
            import os
            from app.services.notifications.email_job_service import EmailJobService

            email_job_id: Optional[uuid.UUID] = None
            if customer.email:
                try:
                    addr_parts = [p for p in [branch.address, branch.city] if p]
                    email_job_id = await EmailJobService.enqueue_booking_confirmation(
                        db=db,
                        organization_id=organization_id,
                        branch_id=branch.id,
                        appointment_id=appt_id,
                        customer_id=customer.id,
                        recipient_email=customer.email,
                        appointment_version=appointment.version or 1,
                        payload={
                            "customer_name": customer.full_name or "Valued Guest",
                            "service_name": primary_service_name,
                            "stylist_name": primary_stylist_name,
                            "branch_name": branch.name,
                            "branch_address": ", ".join(addr_parts) if addr_parts else branch.name,
                            "branch_phone": branch.phone or "",
                            "appointment_time": local_start.strftime("%d %b %Y, %I:%M %p"),
                            "duration_min": total_duration_min or 30,
                            "booking_ref": short_ref,
                            "status_label": (
                                "Pending Advance Deposit"
                                if initial_status == "pending_payment"
                                else "Booking Confirmed"
                            ),
                            "subtotal": str(appointment.subtotal or Decimal("0.00")),
                            "discount_total": str(appointment.discount_total or Decimal("0.00")),
                            "wallet_applied": str(appointment.wallet_applied or Decimal("0.00")),
                            "grand_total": str(appointment.grand_total or appointment.subtotal or Decimal("0.00")),
                            "balance_due": str(appointment.balance_due or Decimal("0.00")),
                            "start_at_iso": appointment.start_at.isoformat(),
                            "end_at_iso": appointment.end_at.isoformat(),
                        },
                    )
                    await db.commit()
                except Exception as ej_exc:
                    logger.warning("Failed to enqueue email job for %s: %s", appt_id, ej_exc)

            async def _dispatch_whatsapp_bg(org_id: uuid.UUID, target_appt_id: uuid.UUID):
                try:
                    from app.db.session import get_sessionmaker
                    from app.services.notifications.notification_service import NotificationService

                    sm = get_sessionmaker()
                    async with sm() as bg_db:
                        await NotificationService.on_booking_confirmed(
                            db=bg_db,
                            organization_id=org_id,
                            appointment_id=target_appt_id,
                            skip_email=True,
                        )
                        await bg_db.commit()
                except Exception as ne:
                    logger.warning(f"Could not dispatch online booking WhatsApp confirmation: {ne}")

            if "PYTEST_CURRENT_TEST" in os.environ:
                if email_job_id is not None:
                    await EmailJobService.process_due_jobs(db=db, limit=1, job_id=email_job_id)
                await _dispatch_whatsapp_bg(organization_id, appt_id)
            elif background_tasks is not None:
                if email_job_id is not None:
                    background_tasks.add_task(EmailJobService.process_job_in_background, email_job_id)
                background_tasks.add_task(_dispatch_whatsapp_bg, organization_id, appt_id)
            else:
                import asyncio

                if email_job_id is not None:
                    asyncio.create_task(EmailJobService.process_job_in_background(email_job_id))
                asyncio.create_task(_dispatch_whatsapp_bg(organization_id, appt_id))

        return response

    @staticmethod
    def _build_response(
        a: Appointment,
        tz: ZoneInfo,
        payment_url: Optional[str] = None,
        *,
        branch_override: Optional[Branch] = None,
        service_name_override: Optional[str] = None,
        stylist_name_override: Optional[str] = None,
        duration_override: Optional[int] = None,
    ) -> PublicBookingResponse:
        br = branch_override or a.branch
        short_ref = f"S360-{br.code}-{str(a.id)[:8].upper()}"
        if service_name_override and stylist_name_override and duration_override is not None:
            service_name = service_name_override
            stylist_name = stylist_name_override
            duration_min = duration_override
        else:
            primary_service = a.services[0] if a.services else None
            service_name = primary_service.service.name if (primary_service and primary_service.service) else "Salon Service"
            stylist_name = primary_service.staff.display_name if (primary_service and primary_service.staff) else "Assigned Stylist"
            duration_min = sum(s.duration_min for s in a.services)

        local_s = a.start_at.astimezone(tz)
        local_e = a.end_at.astimezone(tz)

        if a.advance_required > Decimal("0.00"):
            status_label = "Pending Advance Deposit"
            deposit_policy_note = (
                f"An advance deposit of ₹{a.advance_required} is required to guarantee your slot. "
                f"The remaining balance of ₹{a.balance_due} is payable at the salon counter."
            )
        else:
            status_label = "Booking Confirmed"
            deposit_policy_note = (
                f"No advance payment required. Please pay the total amount of ₹{a.grand_total} at the salon counter."
            )

        addr_parts = [p for p in [getattr(br, "address", None), getattr(br, "city", None)] if p]
        branch_addr_str = ", ".join(addr_parts) if addr_parts else (getattr(br, "name", "Salon"))

        ics_content = generate_ics(
            summary=f"{service_name} at {br.name}",
            description=f"Stylist: {stylist_name}\nService: {service_name}\nStatus: {status_label}\n{deposit_policy_note}",
            location=f"{br.name}, {branch_addr_str}",
            start_dt=a.start_at,
            end_dt=a.end_at,
            uid=str(a.id),
        )

        return PublicBookingResponse(
            booking_reference=short_ref,
            appointment_id=a.id,
            status=a.status,
            status_label=status_label,
            branch_name=br.name,
            branch_address=branch_addr_str,
            branch_phone=getattr(br, "phone", None),
            stylist_name=stylist_name,
            service_name=service_name,
            duration_min=duration_min,
            start_at=a.start_at,
            end_at=a.end_at,
            local_start_time=local_s.strftime("%I:%M %p"),
            local_end_time=local_e.strftime("%I:%M %p"),
            local_date=local_s.strftime("%A, %d %B %Y"),
            subtotal=a.subtotal,
            discount_total=a.discount_total or Decimal("0.00"),
            surge_total=a.surge_total or Decimal("0.00"),
            grand_total=a.grand_total or a.subtotal,
            advance_required=a.advance_required,
            advance_paid=a.advance_paid,
            wallet_applied=a.wallet_applied or Decimal("0.00"),
            balance_due=a.balance_due,
            deposit_policy_note=deposit_policy_note,
            calendar_ics=ics_content,
            payment_url=payment_url,
        )
