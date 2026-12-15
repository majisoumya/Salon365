"""Payment Service: Manages payment lifecycle, gateway adapters, webhooks, refunds, and reconciliation.

Security & Trust Principles:
1. Payment confirmation happens ONLY through cryptographically verified gateway webhooks,
   trusted backend gateway status queries, or authorized staff offline settlement records.
   Frontend redirects and AI tools NEVER directly mark a payment as paid.
2. Webhook events are deduplicated via unique (provider, event_id) in webhook_events.
3. Delayed, invalid, amount-mismatched, and out-of-order events are handled safely
   without corrupting appointment slots or double-counting balances.
4. No sensitive card data (PAN, CVV, expiry) is accepted or stored (PCI SAQ-A posture).
"""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import logging
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import commit_and_invalidate
from app.core.config import get_settings
from app.core.deps import enforce_branch_access, resolve_allowed_branch_ids
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.payment import (
    Payment,
    PaymentReconciliationException,
    PaymentTransaction,
    Refund,
    WebhookEvent,
)
from app.schemas.auth import UserSummary
from app.services.payment.provider import (
    GatewayPaymentRecord,
    PaymentProvider,
    sanitize_payment_payload,
)
from app.services.payment.razorpay_provider import RazorpayPaymentProvider
from app.services.payment.test_provider import TestPaymentProvider

logger = logging.getLogger(__name__)

# Allowed Payment Status State Machine
VALID_PAYMENT_TRANSITIONS: Dict[str, Set[str]] = {
    "created": {"pending", "failed", "cancelled"},
    "pending": {"paid", "failed", "expired", "cancelled"},
    "failed": {"pending", "paid", "expired", "cancelled"},
    "expired": {"paid", "cancelled"},  # 'paid' only via late-payment exception workflow
    "paid": {"partially_refunded", "refunded"},
    "partially_refunded": {"refunded"},
    "refunded": set(),
    "cancelled": set(),
}

# Singleton test provider instance so simulated statuses persist across requests in dev/test
_TEST_PROVIDER = TestPaymentProvider()


def get_payment_provider(gateway: Optional[str] = None) -> PaymentProvider:
    """Resolves the configured payment gateway adapter cleanly from settings."""
    settings = get_settings()
    chosen = (gateway or settings.PAYMENT_PROVIDER or "fake").lower()

    if chosen == "razorpay":
        return RazorpayPaymentProvider(
            key_id=settings.RAZORPAY_KEY_ID,
            key_secret=settings.RAZORPAY_KEY_SECRET,
            webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET,
        )
    if chosen in ("fake", "test_mode"):
        return _TEST_PROVIDER
    return _TEST_PROVIDER


def get_active_gateway_name() -> str:
    """Returns canonical gateway identifier stored on newly initiated Payment rows."""
    settings = get_settings()
    configured = (settings.PAYMENT_PROVIDER or "fake").lower()
    if configured == "razorpay":
        return "razorpay"
    return "test_mode"


def get_gateway_configuration_summary() -> Dict[str, Any]:
    """Returns non-secret configuration diagnostics for dashboard and health checks."""
    settings = get_settings()
    provider_mode = (settings.PAYMENT_PROVIDER or "fake").lower()
    rzp = RazorpayPaymentProvider(
        key_id=settings.RAZORPAY_KEY_ID,
        key_secret=settings.RAZORPAY_KEY_SECRET,
        webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET,
    )
    return {
        "configured_provider": provider_mode,
        "active_gateway": get_active_gateway_name(),
        "live_credentials_configured": rzp.is_configured,
        "webhook_secret_configured": bool(settings.RAZORPAY_WEBHOOK_SECRET),
        "sandbox_mode": provider_mode in ("fake", "test_mode")
        or (settings.RAZORPAY_KEY_ID or "").startswith("rzp_test_"),
        "pci_mode": "hosted_payment_links_saq_a",
    }


def _to_rupees(raw_amount: Any, provider_name: str, already_decimal: bool = False) -> Optional[Decimal]:
    if raw_amount is None:
        return None
    if already_decimal or isinstance(raw_amount, Decimal):
        return Decimal(str(raw_amount)).quantize(Decimal("0.01"))
    # Razorpay webhook entities report amounts as integer minor subunits (paise)
    if provider_name == "razorpay" and isinstance(raw_amount, int):
        return (Decimal(raw_amount) / Decimal("100")).quantize(Decimal("0.01"))
    return Decimal(str(raw_amount)).quantize(Decimal("0.01"))


class PaymentService:
    """Core payment processing, webhook verification, refund, and reconciliation service."""

    @staticmethod
    def _can_transition(from_status: str, to_status: str) -> bool:
        if from_status == to_status:
            return True
        return to_status in VALID_PAYMENT_TRANSITIONS.get(from_status, set())

    @staticmethod
    async def create_advance_payment_link(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        callback_url: Optional[str] = None,
        expire_minutes: int = 15,
        retry_failed: bool = False,
        idempotency_key: Optional[str] = None,
        gateway_override: Optional[str] = None,
        user: Optional[UserSummary] = None,
    ) -> Payment:
        """
        Creates or retrieves a hosted payment link for an appointment requiring an advance deposit.
        Guarantees that appointments cannot be falsely confirmed without verified gateway events.
        """
        now_utc = datetime.now(timezone.utc)

        # 0. Optional Idempotency-Key Check
        if idempotency_key:
            idem_res = await db.execute(
                select(Payment)
                .options(selectinload(Payment.transactions))
                .where(
                    Payment.organization_id == organization_id,
                    Payment.idempotency_key == idempotency_key,
                )
            )
            existing_idem = idem_res.scalar_one_or_none()
            if existing_idem:
                return existing_idem

        # 1. Fetch Appointment with relations
        stmt = (
            select(Appointment)
            .options(
                selectinload(Appointment.customer),
                selectinload(Appointment.branch),
                selectinload(Appointment.services),
            )
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
        )
        res = await db.execute(stmt)
        appointment = res.scalar_one_or_none()
        if not appointment:
            raise NotFoundError(f"Appointment '{appointment_id}' not found.")

        if appointment.status in ("cancelled", "expired"):
            raise AppException(
                "APPOINTMENT_NOT_BOOKABLE",
                f"Cannot generate payment link for a '{appointment.status}' appointment.",
                status_code=400,
            )

        # 2. Verify Deposit Eligibility
        advance_req = appointment.advance_required or Decimal("0.00")
        advance_paid = appointment.advance_paid or Decimal("0.00")
        if advance_req <= Decimal("0.00"):
            raise AppException(
                "NO_DEPOSIT_REQUIRED",
                "This appointment does not require an advance deposit.",
                status_code=400,
            )

        remaining_deposit = advance_req - advance_paid
        if remaining_deposit <= Decimal("0.00"):
            raise AppException(
                "DEPOSIT_ALREADY_PAID",
                "The required advance deposit has already been fully paid.",
                status_code=400,
            )

        # 3. Check for existing active pending link (unless retrying)
        existing_res = await db.execute(
            select(Payment)
            .options(selectinload(Payment.transactions))
            .where(
                Payment.appointment_id == appointment.id,
                Payment.purpose == "advance",
                Payment.status == "pending",
            )
            .order_by(desc(Payment.attempt_no))
        )
        existing_pending = existing_res.scalars().first()
        if existing_pending and existing_pending.payment_url and not retry_failed:
            if not existing_pending.expires_at or existing_pending.expires_at > now_utc:
                return existing_pending

        # Compute next attempt number for auditability
        attempts_res = await db.execute(
            select(func.coalesce(func.max(Payment.attempt_no), 0)).where(
                Payment.appointment_id == appointment.id,
                Payment.purpose == "advance",
            )
        )
        next_attempt = int(attempts_res.scalar_one() or 0) + 1

        gateway_name = gateway_override or get_active_gateway_name()
        provider = get_payment_provider(gateway_name)

        # 4. Initialize Payment Record in 'created' state
        payment_id = generate_uuid()
        payment = Payment(
            id=payment_id,
            organization_id=organization_id,
            branch_id=appointment.branch_id,
            customer_id=appointment.customer_id,
            appointment_id=appointment.id,
            purpose="advance",
            attempt_no=next_attempt,
            amount=remaining_deposit,
            refunded_amount=Decimal("0.00"),
            currency="INR",
            status="created",
            gateway=gateway_name,
            idempotency_key=idempotency_key,
            metadata_json=sanitize_payment_payload(
                {
                    "appointment_id": str(appointment.id),
                    "attempt_no": next_attempt,
                    "created_by_user": user.email if user else "customer",
                    "client_source": appointment.source,
                }
            ),
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(payment)
        await db.flush()

        # 5. Invoke Gateway Provider
        cust_name = appointment.customer.full_name if appointment.customer else "Valued Client"
        cust_phone = appointment.customer.phone_e164 if appointment.customer else ""
        cust_email = appointment.customer.email if appointment.customer else None

        try:
            link_result = await provider.create_payment_link(
                payment_id=payment.id,
                amount=remaining_deposit,
                currency="INR",
                description=f"Advance Deposit for Salon Appointment #{str(appointment.id)[:8]}",
                customer_name=cust_name,
                customer_phone=cust_phone,
                customer_email=cust_email,
                callback_url=callback_url,
                expire_minutes=expire_minutes,
                notes={
                    "appointment_id": str(appointment.id),
                    "attempt_no": str(next_attempt),
                },
            )
        except Exception as exc:
            # Record failed gateway link attempt cleanly so ops can inspect & retry
            payment.status = "failed"
            payment.failure_reason = str(exc)[:500]
            fail_tx = PaymentTransaction(
                id=generate_uuid(),
                payment_id=payment.id,
                event_type="link_creation_failed",
                amount=remaining_deposit,
                currency="INR",
                status_before="created",
                status_after="failed",
                raw_payload={"error": str(exc)},
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.add(fail_tx)
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
            raise

        # 6. Transition 'created' -> 'pending' & Append Transaction Ledger
        payment.status = "pending"
        payment.gateway_order_id = link_result.gateway_order_id
        payment.gateway_link_id = link_result.gateway_link_id
        payment.payment_url = link_result.payment_url
        payment.expires_at = link_result.expires_at

        tx = PaymentTransaction(
            id=generate_uuid(),
            payment_id=payment.id,
            event_type="link_created",
            amount=remaining_deposit,
            currency="INR",
            status_before="created",
            status_after="pending",
            gateway_event_id=link_result.gateway_link_id,
            raw_payload=sanitize_payment_payload(link_result.model_dump(mode="json")),
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)

        await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        await db.refresh(payment)
        if isinstance(db, AsyncSession):
            import asyncio
            import os

            payment_id = payment.id

            async def _dispatch_payment_link_notice_bg(target_payment_id: uuid.UUID):
                try:
                    from app.db.session import get_sessionmaker
                    from app.services.notifications.notification_service import NotificationService

                    sm = get_sessionmaker()
                    async with sm() as bg_db:
                        p_res = await bg_db.execute(select(Payment).where(Payment.id == target_payment_id))
                        p_obj = p_res.scalar_one_or_none()
                        if p_obj:
                            await NotificationService.on_payment_status_notice(db=bg_db, payment=p_obj)
                            await bg_db.commit()
                except Exception as ne:
                    logger.warning("Failed payment link notice: %s", ne)

            if "PYTEST_CURRENT_TEST" in os.environ:
                try:
                    from app.services.notifications.notification_service import NotificationService

                    await NotificationService.on_payment_status_notice(db=db, payment=payment)
                except Exception as ne:
                    logger.warning("Failed payment link notice: %s", ne)
            else:
                asyncio.create_task(_dispatch_payment_link_notice_bg(payment_id))
        return payment

    @staticmethod
    async def record_offline_payment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        amount: Decimal,
        method: str,
        notes: Optional[str] = None,
        user: Optional[UserSummary] = None,
    ) -> Payment:
        """
        Records an in-person / POS settlement by authorized salon staff.
        Accurately updates advance_paid, balance_due, and appointment lifecycle state.
        """
        now_utc = datetime.now(timezone.utc)

        stmt = (
            select(Appointment)
            .options(
                selectinload(Appointment.customer),
                selectinload(Appointment.branch),
            )
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
        )
        res = await db.execute(stmt)
        appointment = res.scalar_one_or_none()
        if not appointment:
            raise NotFoundError(f"Appointment '{appointment_id}' not found.")
        enforce_branch_access(user, "payments.record", appointment.branch_id)

        if amount <= Decimal("0.00"):
            raise AppException(
                "INVALID_AMOUNT", "Payment amount must be greater than zero.", status_code=400
            )

        purpose = "advance" if appointment.status == "pending_payment" else "balance"
        payment_id = generate_uuid()

        payment = Payment(
            id=payment_id,
            organization_id=organization_id,
            branch_id=appointment.branch_id,
            customer_id=appointment.customer_id,
            appointment_id=appointment.id,
            purpose=purpose,
            attempt_no=1,
            amount=amount,
            refunded_amount=Decimal("0.00"),
            currency="INR",
            status="paid",
            gateway="offline",
            method=method,
            paid_at=now_utc,
            metadata_json=sanitize_payment_payload(
                {
                    "notes": notes,
                    "recorded_by_user_id": str(user.id) if user else None,
                    "recorded_by_email": user.email if user else "counter_staff",
                }
            ),
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(payment)
        await db.flush()

        tx = PaymentTransaction(
            id=generate_uuid(),
            payment_id=payment.id,
            event_type="offline_payment_recorded",
            amount=amount,
            currency="INR",
            status_before="created",
            status_after="paid",
            gateway_event_id=f"pos_{str(payment.id)[:8]}",
            raw_payload={
                "method": method,
                "notes": notes,
                "recorded_by": user.email if user else "counter_staff",
            },
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)

        old_status = appointment.status
        current_adv_paid = appointment.advance_paid or Decimal("0.00")
        current_wallet = appointment.wallet_applied or Decimal("0.00")
        grand_total = appointment.grand_total or Decimal("0.00")
        adv_required = appointment.advance_required or Decimal("0.00")

        appointment.advance_paid = current_adv_paid + amount
        appointment.balance_due = max(
            Decimal("0.00"),
            grand_total - appointment.advance_paid - current_wallet,
        )

        if appointment.status == "pending_payment" and appointment.advance_paid >= adv_required:
            appointment.status = "confirmed"
            history = AppointmentStatusHistory(
                appointment_id=appointment.id,
                from_status=old_status,
                to_status="confirmed",
                changed_by_type="user" if user else "staff",
                changed_by_id=user.id if user else None,
                reason=f"Offline advance payment of {amount} INR recorded via {method}.",
            )
            db.add(history)

        await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        await db.refresh(payment)
        if isinstance(db, AsyncSession):
            import asyncio
            import os

            payment_id = payment.id

            async def _dispatch_payment_link_notice_bg(target_payment_id: uuid.UUID):
                try:
                    from app.db.session import get_sessionmaker
                    from app.services.notifications.notification_service import NotificationService

                    sm = get_sessionmaker()
                    async with sm() as bg_db:
                        p_res = await bg_db.execute(select(Payment).where(Payment.id == target_payment_id))
                        p_obj = p_res.scalar_one_or_none()
                        if p_obj:
                            await NotificationService.on_payment_status_notice(db=bg_db, payment=p_obj)
                            await bg_db.commit()
                except Exception as ne:
                    logger.warning("Failed payment link notice: %s", ne)

            if "PYTEST_CURRENT_TEST" in os.environ:
                try:
                    from app.services.notifications.notification_service import NotificationService

                    await NotificationService.on_payment_status_notice(db=db, payment=payment)
                except Exception as ne:
                    logger.warning("Failed offline payment notice: %s", ne)
            else:
                asyncio.create_task(_dispatch_payment_link_notice_bg(payment_id))
            try:
                from app.services.commission_service import CommissionService

                await CommissionService.accrue_for_appointment(
                    db=db, organization_id=organization_id, appointment_id=appointment.id
                )
            except Exception as ce:
                logger.warning("Failed commission accrual on offline payment: %s", ce)
        return payment

    @staticmethod
    async def _is_appointment_slot_still_free(db: AsyncSession, appointment: Appointment) -> bool:
        """Checks whether all service slots for an expired appointment remain unoccupied."""
        svc_res = await db.execute(
            select(DBAppointmentService).where(
                DBAppointmentService.appointment_id == appointment.id
            )
        )
        lines = svc_res.scalars().all()
        if not lines:
            return True

        for line in lines:
            conflict_res = await db.execute(
                select(DBAppointmentService.id).where(
                    DBAppointmentService.staff_id == line.staff_id,
                    DBAppointmentService.appointment_id != appointment.id,
                    DBAppointmentService.status.in_(["booked", "held"]),
                    DBAppointmentService.starts_at < line.ends_at,
                    DBAppointmentService.ends_at > line.starts_at,
                )
            )
            if conflict_res.scalars().first() is not None:
                return False
        return True

    @staticmethod
    async def _expire_appointment_if_unpaid(
        db: AsyncSession,
        appointment: Appointment,
        reason: str,
    ) -> None:
        """Expires an unpaid pending_payment appointment and frees its occupied slots."""
        if appointment.status != "pending_payment":
            return
        if (appointment.advance_paid or Decimal("0.00")) >= (
            appointment.advance_required or Decimal("0.00")
        ) and (appointment.advance_required or Decimal("0.00")) > Decimal("0.00"):
            return

        old_status = appointment.status
        appointment.status = "expired"

        # Free occupied service lines so no_staff_overlap exclusion releases the time slot
        svc_res = await db.execute(
            select(DBAppointmentService).where(
                DBAppointmentService.appointment_id == appointment.id,
                DBAppointmentService.status.in_(["booked", "held"]),
            )
        )
        for line in svc_res.scalars().all():
            line.status = "cancelled"

        db.add(
            AppointmentStatusHistory(
                appointment_id=appointment.id,
                from_status=old_status,
                to_status="expired",
                changed_by_type="system",
                changed_by_id=None,
                reason=reason,
            )
        )

    @staticmethod
    async def _apply_verified_capture(
        db: AsyncSession,
        payment: Payment,
        provider_name: str,
        gateway_payment_id: str,
        observed_amount: Optional[Decimal],
        observed_currency: Optional[str],
        method: Optional[str],
        event_type: str,
        raw_payload: Dict[str, Any],
        paid_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Authoritative capture handler shared by verified webhooks and backend gateway polls.
        Enforces idempotency, amount/currency matching, and late-payment exception rules.
        """
        now_utc = paid_at or datetime.now(timezone.utc)
        sanitized_raw = sanitize_payment_payload(raw_payload)

        # 1. Idempotency Guard: Already settled or refunded
        if payment.status in ("paid", "partially_refunded", "refunded"):
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=payment.id,
                    event_type="duplicate_capture_ignored",
                    amount=payment.amount,
                    currency=payment.currency,
                    status_before=payment.status,
                    status_after=payment.status,
                    gateway_event_id=gateway_payment_id,
                    raw_payload=sanitized_raw,
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            return {"status": "ignored_duplicate", "payment_id": str(payment.id)}

        # 2. Amount & Currency Integrity Verification (Never confirm on mismatch!)
        if observed_amount is not None and abs(observed_amount - payment.amount) > Decimal("0.01"):
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=payment.id,
                    event_type="amount_mismatch",
                    amount=observed_amount,
                    currency=observed_currency or payment.currency,
                    status_before=payment.status,
                    status_after=payment.status,
                    gateway_event_id=gateway_payment_id,
                    raw_payload=sanitized_raw,
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            db.add(
                PaymentReconciliationException(
                    id=generate_uuid(),
                    organization_id=payment.organization_id,
                    branch_id=payment.branch_id,
                    payment_id=payment.id,
                    appointment_id=payment.appointment_id,
                    gateway=provider_name,
                    gateway_payment_id=gateway_payment_id,
                    gateway_link_id=payment.gateway_link_id,
                    exception_type="amount_mismatch",
                    expected_amount=payment.amount,
                    observed_amount=observed_amount,
                    details={
                        "expected_currency": payment.currency,
                        "observed_currency": observed_currency,
                        "event_type": event_type,
                    },
                    status="open",
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            return {
                "status": "flagged_amount_mismatch",
                "payment_id": str(payment.id),
                "expected": str(payment.amount),
                "observed": str(observed_amount),
            }

        if observed_currency and observed_currency.upper() != payment.currency.upper():
            db.add(
                PaymentReconciliationException(
                    id=generate_uuid(),
                    organization_id=payment.organization_id,
                    branch_id=payment.branch_id,
                    payment_id=payment.id,
                    appointment_id=payment.appointment_id,
                    gateway=provider_name,
                    gateway_payment_id=gateway_payment_id,
                    gateway_link_id=payment.gateway_link_id,
                    exception_type="currency_mismatch",
                    expected_amount=payment.amount,
                    observed_amount=observed_amount,
                    details={
                        "expected_currency": payment.currency,
                        "observed_currency": observed_currency,
                    },
                    status="open",
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            return {"status": "flagged_currency_mismatch", "payment_id": str(payment.id)}

        # 3. Transition Payment -> 'paid'
        prev_status = payment.status
        payment.status = "paid"
        payment.gateway_payment_id = gateway_payment_id
        payment.method = method or payment.method
        payment.paid_at = now_utc
        payment.failure_reason = None
        payment.last_synced_at = now_utc

        db.add(
            PaymentTransaction(
                id=generate_uuid(),
                payment_id=payment.id,
                event_type=event_type,
                amount=payment.amount,
                currency=payment.currency,
                status_before=prev_status,
                status_after="paid",
                gateway_event_id=gateway_payment_id,
                raw_payload=sanitized_raw,
                created_at=now_utc,
                updated_at=now_utc,
            )
        )

        # 4. Update Linked Appointment with Late/Out-of-Order Safeguard
        if payment.appointment_id:
            appt_res = await db.execute(
                select(Appointment).where(Appointment.id == payment.appointment_id)
            )
            appointment = appt_res.scalar_one_or_none()
            if appointment:
                old_appt_status = appointment.status
                current_adv_paid = appointment.advance_paid or Decimal("0.00")
                current_wallet = appointment.wallet_applied or Decimal("0.00")
                grand_total = appointment.grand_total or Decimal("0.00")

                if old_appt_status in ("expired", "cancelled"):
                    # Out-of-order late capture after expiry/cancellation!
                    can_reconfirm = (
                        old_appt_status == "expired"
                        and await PaymentService._is_appointment_slot_still_free(db, appointment)
                    )
                    if can_reconfirm:
                        appointment.advance_paid = current_adv_paid + payment.amount
                        appointment.balance_due = max(
                            Decimal("0.00"),
                            grand_total - appointment.advance_paid - current_wallet,
                        )
                        appointment.status = "confirmed"
                        # Restore cancelled service lines if any
                        svc_res = await db.execute(
                            select(DBAppointmentService).where(
                                DBAppointmentService.appointment_id == appointment.id
                            )
                        )
                        for line in svc_res.scalars().all():
                            if line.status == "cancelled":
                                line.status = "booked"

                        db.add(
                            AppointmentStatusHistory(
                                appointment_id=appointment.id,
                                from_status=old_appt_status,
                                to_status="confirmed",
                                changed_by_type="system",
                                changed_by_id=None,
                                reason=(
                                    f"Late payment verified ({gateway_payment_id}); "
                                    "slot remained free so appointment re-confirmed."
                                ),
                            )
                        )
                        db.add(
                            PaymentReconciliationException(
                                id=generate_uuid(),
                                organization_id=payment.organization_id,
                                branch_id=payment.branch_id,
                                payment_id=payment.id,
                                appointment_id=appointment.id,
                                gateway=provider_name,
                                gateway_payment_id=gateway_payment_id,
                                gateway_link_id=payment.gateway_link_id,
                                exception_type="late_payment_after_expiry",
                                expected_amount=payment.amount,
                                observed_amount=payment.amount,
                                details={"action_taken": "auto_reconfirmed_free_slot"},
                                status="resolved",
                                resolution_note="Auto-reconfirmed appointment because slot was still free.",
                                resolved_at=now_utc,
                                created_at=now_utc,
                                updated_at=now_utc,
                            )
                        )
                        return {
                            "status": "processed_late_reconfirmed",
                            "payment_id": str(payment.id),
                            "appointment_id": str(appointment.id),
                        }
                    else:
                        # Slot taken or appointment cancelled -> NEVER double book; flag for refund/wallet credit
                        appointment.advance_paid = current_adv_paid + payment.amount
                        db.add(
                            PaymentReconciliationException(
                                id=generate_uuid(),
                                organization_id=payment.organization_id,
                                branch_id=payment.branch_id,
                                payment_id=payment.id,
                                appointment_id=appointment.id,
                                gateway=provider_name,
                                gateway_payment_id=gateway_payment_id,
                                gateway_link_id=payment.gateway_link_id,
                                exception_type="late_payment_after_expiry",
                                expected_amount=payment.amount,
                                observed_amount=payment.amount,
                                details={
                                    "appointment_status": old_appt_status,
                                    "action_required": "issue_refund_or_wallet_credit",
                                },
                                status="open",
                                created_at=now_utc,
                                updated_at=now_utc,
                            )
                        )
                        return {
                            "status": "processed_late_exception_flagged",
                            "payment_id": str(payment.id),
                            "appointment_id": str(appointment.id),
                        }

                # Normal active booking flow
                appointment.advance_paid = current_adv_paid + payment.amount
                appointment.balance_due = max(
                    Decimal("0.00"),
                    grand_total - appointment.advance_paid - current_wallet,
                )

                if old_appt_status == "pending_payment":
                    appointment.status = "confirmed"
                    db.add(
                        AppointmentStatusHistory(
                            appointment_id=appointment.id,
                            from_status=old_appt_status,
                            to_status="confirmed",
                            changed_by_type="system",
                            changed_by_id=None,
                            reason=f"Advance deposit verified via {provider_name} payment ID {gateway_payment_id}.",
                        )
                    )

        return {"status": "processed", "payment_id": str(payment.id)}

    @staticmethod
    async def process_webhook(
        db: AsyncSession,
        provider_name: str,
        payload_bytes: bytes,
        signature: str,
        event_id_header: Optional[str] = None,
        secret: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Cryptographically verifies and idempotently reconciles incoming payment webhook events.
        Safely handles invalid signatures, duplicates, amount mismatches, failures,
        expirations, refunds, and out-of-order deliveries.
        """
        now_utc = datetime.now(timezone.utc)
        canonical_provider = "test_mode" if provider_name in ("fake", "test_mode") else provider_name
        settings = get_settings()
        if canonical_provider == "test_mode" and (
            (settings.APP_ENV or "").strip().lower() == "production"
            or (settings.PAYMENT_PROVIDER or "").strip().lower() == "razorpay"
        ):
            raise AppException(
                "SANDBOX_DISABLED",
                "Test-mode payment webhook is disabled in live/production configuration.",
                status_code=403,
            )

        provider = get_payment_provider(canonical_provider)
        if canonical_provider == "test_mode":
            webhook_secret = (
                secret
                or getattr(provider, "webhook_secret", "")
                or settings.RAZORPAY_WEBHOOK_SECRET
                or "test_webhook_secret_key_123"
            )
        else:
            webhook_secret = (
                secret
                or getattr(provider, "webhook_secret", "")
                or settings.RAZORPAY_WEBHOOK_SECRET
            )
            if not webhook_secret:
                raise AppException(
                    "WEBHOOK_SECRET_NOT_CONFIGURED",
                    "Gateway webhook secret is not configured; refusing unverified webhook.",
                    status_code=503,
                )

        # 1. Cryptographic HMAC Signature Verification on raw request bytes
        if not provider.verify_webhook_signature(payload_bytes, signature, webhook_secret):
            logger.warning(f"Rejected webhook for provider '{canonical_provider}': invalid HMAC signature.")
            raise AppException(
                "INVALID_SIGNATURE", "Webhook signature verification failed.", status_code=400
            )

        # 2. Parse Event Payload
        try:
            payload = json.loads(payload_bytes.decode("utf-8"))
        except Exception as exc:
            raise AppException("INVALID_PAYLOAD", f"Invalid JSON payload: {str(exc)}", status_code=400)

        sanitized_payload = sanitize_payment_payload(payload)
        event_name = str(payload.get("event", "payment.captured"))

        # Normalize Razorpay + test-mode entity extraction
        payload_wrapper = payload.get("payload") or {}
        payment_link_entity = (payload_wrapper.get("payment_link") or {}).get("entity") or {}
        payment_entity = (
            (payload_wrapper.get("payment") or {}).get("entity")
            or payload_wrapper.get("payment")
            or {}
        )
        refund_entity = (
            (payload_wrapper.get("refund") or {}).get("entity")
            or payload_wrapper.get("refund")
            or {}
        )

        if not isinstance(payment_entity, dict):
            payment_entity = {}
        if not isinstance(payment_link_entity, dict):
            payment_link_entity = {}

        # Derive stable unique event_id for deduplication
        event_id = (
            event_id_header
            or payload.get("event_id")
            or payload.get("id")
            or hashlib.sha256(
                f"{canonical_provider}:{event_name}:{payload_bytes.decode('utf-8', errors='ignore')}".encode(
                    "utf-8"
                )
            ).hexdigest()
        )

        # 3. Webhook Event Idempotency Deduplication (provider, event_id)
        existing_wh_res = await db.execute(
            select(WebhookEvent).where(
                WebhookEvent.provider == canonical_provider,
                WebhookEvent.event_id == str(event_id),
            )
        )
        if existing_wh_res.scalar_one_or_none() is not None:
            return {"status": "ignored_duplicate", "event_id": str(event_id)}

        wh_event = WebhookEvent(
            id=generate_uuid(),
            provider=canonical_provider,
            event_id=str(event_id),
            event_type=event_name,
            signature_valid=True,
            status="received",
            payload=sanitized_payload,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(wh_event)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            return {"status": "ignored_duplicate", "event_id": str(event_id)}

        # Extract common identifiers
        gateway_link_id = (
            payment_link_entity.get("id")
            or payment_entity.get("gateway_link_id")
            or payment_entity.get("link_id")
            or payload.get("gateway_link_id")
        )
        gateway_payment_id = (
            payment_entity.get("gateway_payment_id")
            or payment_entity.get("id")
            or refund_entity.get("payment_id")
            or f"pay_wh_{int(now_utc.timestamp())}"
        )
        reference_id = (
            payment_link_entity.get("reference_id")
            or (payment_entity.get("notes") or {}).get("payment_id")
            or payment_entity.get("payment_id")
            or payload.get("payment_id")
        )

        # 4. Handle Refund Webhook Events
        if event_name.startswith("refund."):
            gw_refund_id = refund_entity.get("id")
            if gw_refund_id:
                ref_res = await db.execute(
                    select(Refund).where(Refund.gateway_refund_id == gw_refund_id)
                )
                refund_row = ref_res.scalar_one_or_none()
                if refund_row:
                    refund_row.status = "failed" if event_name == "refund.failed" else "processed"
                    refund_row.processed_at = now_utc
                    wh_event.status = "processed"
                    wh_event.processed_at = now_utc
                    await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
                    return {"status": "processed", "refund_id": str(refund_row.id)}
            wh_event.status = "processed"
            wh_event.processed_at = now_utc
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
            return {"status": "processed", "event_id": str(event_id)}

        # 5. Locate Local Payment Record
        payment = None
        if gateway_link_id:
            res = await db.execute(
                select(Payment).where(Payment.gateway_link_id == gateway_link_id)
            )
            payment = res.scalar_one_or_none()

        if not payment and gateway_payment_id:
            res = await db.execute(
                select(Payment).where(Payment.gateway_payment_id == gateway_payment_id)
            )
            payment = res.scalar_one_or_none()

        if not payment and reference_id:
            try:
                pid = uuid.UUID(str(reference_id))
                res = await db.execute(select(Payment).where(Payment.id == pid))
                payment = res.scalar_one_or_none()
            except ValueError:
                pass

        if not payment:
            wh_event.status = "failed"
            wh_event.error_message = f"Payment record not found (link={gateway_link_id}, ref={reference_id})"
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
            raise NotFoundError(
                f"Payment record for gateway link '{gateway_link_id}' not found."
            )

        # 6. Dispatch by Event Type
        if event_name in ("payment_link.paid", "payment.captured", "order.paid"):
            raw_amount = payment_entity.get("amount") or payment_link_entity.get("amount_paid")
            already_dec = isinstance(raw_amount, str) and "." in raw_amount
            observed_amount = _to_rupees(raw_amount, canonical_provider, already_decimal=already_dec)
            observed_currency = payment_entity.get("currency") or payment_link_entity.get("currency")
            method = payment_entity.get("method")

            outcome = await PaymentService._apply_verified_capture(
                db=db,
                payment=payment,
                provider_name=canonical_provider,
                gateway_payment_id=str(gateway_payment_id),
                observed_amount=observed_amount,
                observed_currency=observed_currency,
                method=method,
                event_type="webhook_payment_captured",
                raw_payload=sanitized_payload,
                paid_at=now_utc,
            )
            wh_event.status = (
                "ignored_duplicate"
                if outcome["status"] == "ignored_duplicate"
                else (
                    "flagged"
                    if "flagged" in outcome["status"] or "exception" in outcome["status"]
                    else "processed"
                )
            )
            wh_event.processed_at = now_utc
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
            if isinstance(db, AsyncSession):
                try:
                    from app.services.notifications.notification_service import NotificationService

                    if outcome["status"] in ("processed", "processed_late_reconfirmed"):
                        await NotificationService.on_payment_status_notice(db=db, payment=payment)
                    elif outcome["status"] == "processed_late_exception_flagged":
                        await NotificationService.on_staff_escalation(
                            db=db,
                            organization_id=payment.organization_id,
                            branch_id=payment.branch_id,
                            conversation_id=None,
                            customer_phone=None,
                            reason="late_payment_exception",
                            summary=f"Late payment ₹{payment.amount} received on cancelled/expired appointment {payment.appointment_id}; manual refund/credit review needed.",
                            dedupe_token=f"late_pay:{payment.id}",
                        )
                except Exception as ne:
                    logger.warning("Failed webhook payment notification: %s", ne)
            return outcome

        if event_name in ("payment.failed", "payment_link.cancelled"):
            reason = (
                payment_entity.get("error_description")
                or payment_entity.get("error_reason")
                or payload.get("reason")
                or f"Gateway reported {event_name}"
            )
            # Out-of-order guard: never overwrite paid/refunded status with failed
            if payment.status in ("paid", "partially_refunded", "refunded"):
                db.add(
                    PaymentTransaction(
                        id=generate_uuid(),
                        payment_id=payment.id,
                        event_type="out_of_order_failed_ignored",
                        amount=payment.amount,
                        currency=payment.currency,
                        status_before=payment.status,
                        status_after=payment.status,
                        gateway_event_id=str(gateway_payment_id),
                        raw_payload=sanitized_payload,
                        created_at=now_utc,
                        updated_at=now_utc,
                    )
                )
                wh_event.status = "ignored_out_of_order"
                wh_event.processed_at = now_utc
                await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
                return {"status": "ignored_out_of_order", "payment_id": str(payment.id)}

            prev_status = payment.status
            payment.status = "cancelled" if event_name == "payment_link.cancelled" else "failed"
            payment.failure_reason = str(reason)[:500]
            payment.last_synced_at = now_utc
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=payment.id,
                    event_type="payment_failed",
                    amount=payment.amount,
                    currency=payment.currency,
                    status_before=prev_status,
                    status_after=payment.status,
                    gateway_event_id=str(gateway_payment_id),
                    raw_payload=sanitized_payload,
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            wh_event.status = "processed"
            wh_event.processed_at = now_utc
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
            if isinstance(db, AsyncSession) and payment.status == "failed":
                try:
                    from app.services.notifications.notification_service import NotificationService

                    await NotificationService.on_payment_status_notice(db=db, payment=payment)
                except Exception as ne:
                    logger.warning("Failed payment failure notification: %s", ne)
            return {"status": "processed_failure", "payment_id": str(payment.id)}

        if event_name == "payment_link.expired":
            if payment.status in ("paid", "partially_refunded", "refunded"):
                wh_event.status = "ignored_out_of_order"
                wh_event.processed_at = now_utc
                await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
                return {"status": "ignored_out_of_order", "payment_id": str(payment.id)}

            prev_status = payment.status
            payment.status = "expired"
            payment.last_synced_at = now_utc
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=payment.id,
                    event_type="link_expired",
                    amount=payment.amount,
                    currency=payment.currency,
                    status_before=prev_status,
                    status_after="expired",
                    gateway_event_id=str(gateway_link_id or gateway_payment_id),
                    raw_payload=sanitized_payload,
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            if payment.appointment_id:
                appt_res = await db.execute(
                    select(Appointment).where(Appointment.id == payment.appointment_id)
                )
                appt = appt_res.scalar_one_or_none()
                if appt:
                    await PaymentService._expire_appointment_if_unpaid(
                        db,
                        appt,
                        reason=f"Payment link {gateway_link_id} expired before deposit completion.",
                    )

            wh_event.status = "processed"
            wh_event.processed_at = now_utc
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
            return {"status": "processed_expiry", "payment_id": str(payment.id)}

        # Fallback for other non-terminal events
        wh_event.status = "processed"
        wh_event.processed_at = now_utc
        await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        return {"status": "processed", "payment_id": str(payment.id), "event": event_name}

    @staticmethod
    async def verify_payment_with_gateway(
        db: AsyncSession,
        organization_id: uuid.UUID,
        payment_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """
        Delayed-webhook fallback & return-page status refresh.
        Queries the authoritative payment gateway API directly; NEVER trusts client params.
        """
        now_utc = datetime.now(timezone.utc)
        res = await db.execute(
            select(Payment)
            .options(selectinload(Payment.transactions))
            .where(
                Payment.id == payment_id,
                Payment.organization_id == organization_id,
            )
        )
        payment = res.scalar_one_or_none()
        if not payment:
            raise NotFoundError(f"Payment '{payment_id}' not found.")

        if payment.gateway == "offline" or not payment.gateway_link_id:
            return {
                "payment": payment,
                "sync_status": "no_gateway_sync_required",
            }

        if payment.status in ("paid", "partially_refunded", "refunded"):
            return {
                "payment": payment,
                "sync_status": "already_settled",
            }

        provider = get_payment_provider(payment.gateway)
        gw_status = await provider.fetch_payment_status(payment.gateway_link_id)
        payment.last_synced_at = now_utc

        sync_outcome = "unchanged"
        if gw_status.status == "paid":
            res_cap = await PaymentService._apply_verified_capture(
                db=db,
                payment=payment,
                provider_name=payment.gateway,
                gateway_payment_id=gw_status.gateway_payment_id or f"pay_poll_{str(payment.id)[:8]}",
                observed_amount=gw_status.amount,
                observed_currency=gw_status.currency,
                method=gw_status.method,
                event_type="gateway_poll_captured",
                raw_payload=gw_status.raw_response,
                paid_at=gw_status.paid_at or now_utc,
            )
            sync_outcome = res_cap["status"]
        elif gw_status.status in ("failed", "cancelled") and payment.status == "pending":
            prev = payment.status
            payment.status = gw_status.status
            payment.failure_reason = gw_status.failure_reason or "Gateway reported failure on poll"
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=payment.id,
                    event_type="gateway_poll_failed",
                    amount=payment.amount,
                    currency=payment.currency,
                    status_before=prev,
                    status_after=payment.status,
                    gateway_event_id=gw_status.gateway_payment_id,
                    raw_payload=sanitize_payment_payload(gw_status.raw_response),
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            sync_outcome = "synced_failed"
        elif gw_status.status == "expired" and payment.status in ("pending", "failed"):
            prev = payment.status
            payment.status = "expired"
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=payment.id,
                    event_type="gateway_poll_expired",
                    amount=payment.amount,
                    currency=payment.currency,
                    status_before=prev,
                    status_after="expired",
                    gateway_event_id=payment.gateway_link_id,
                    raw_payload=sanitize_payment_payload(gw_status.raw_response),
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            if payment.appointment_id:
                appt_res = await db.execute(
                    select(Appointment).where(Appointment.id == payment.appointment_id)
                )
                appt = appt_res.scalar_one_or_none()
                if appt:
                    await PaymentService._expire_appointment_if_unpaid(
                        db,
                        appt,
                        reason="Payment link expired during gateway status verification.",
                    )
            sync_outcome = "synced_expired"

        await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        await db.refresh(payment)
        if isinstance(db, AsyncSession) and sync_outcome in ("processed", "processed_late_reconfirmed", "synced_failed"):
            try:
                from app.services.notifications.notification_service import NotificationService

                await NotificationService.on_payment_status_notice(db=db, payment=payment)
            except Exception as ne:
                logger.warning("Failed gateway-poll payment notice: %s", ne)
        return {"payment": payment, "sync_status": sync_outcome}

    @staticmethod
    async def expire_stale_pending_payments(
        db: AsyncSession,
        organization_id: Optional[uuid.UUID] = None,
        as_of: Optional[datetime] = None,
    ) -> int:
        """
        Expires pending payment links past expires_at and frees unpaid appointment slots.
        Designed for background TTL worker or manual reconciliation trigger.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        conditions = [
            Payment.status == "pending",
            Payment.expires_at.is_not(None),
            Payment.expires_at <= now_utc,
        ]
        if organization_id:
            conditions.append(Payment.organization_id == organization_id)

        res = await db.execute(select(Payment).where(*conditions))
        stale_payments = res.scalars().all()

        expired_count = 0
        for p in stale_payments:
            p.status = "expired"
            p.last_synced_at = now_utc
            db.add(
                PaymentTransaction(
                    id=generate_uuid(),
                    payment_id=p.id,
                    event_type="ttl_expired",
                    amount=p.amount,
                    currency=p.currency,
                    status_before="pending",
                    status_after="expired",
                    gateway_event_id=p.gateway_link_id,
                    raw_payload={"expired_at": now_utc.isoformat()},
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )
            if p.appointment_id:
                appt_res = await db.execute(
                    select(Appointment).where(Appointment.id == p.appointment_id)
                )
                appt = appt_res.scalar_one_or_none()
                if appt:
                    await PaymentService._expire_appointment_if_unpaid(
                        db,
                        appt,
                        reason="Pending payment link TTL expired; slot freed.",
                    )
            expired_count += 1

        if expired_count > 0:
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        return expired_count

    @staticmethod
    async def initiate_refund(
        db: AsyncSession,
        organization_id: uuid.UUID,
        payment_id: uuid.UUID,
        amount: Decimal,
        reason: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        user: Optional[UserSummary] = None,
    ) -> Refund:
        """Initiates a full or partial refund against a settled payment with cap & idempotency checks."""
        now_utc = datetime.now(timezone.utc)

        if idempotency_key:
            idem_res = await db.execute(
                select(Refund).where(
                    Refund.organization_id == organization_id,
                    Refund.idempotency_key == idempotency_key,
                )
            )
            existing_ref = idem_res.scalar_one_or_none()
            if existing_ref:
                return existing_ref

        pay_res = await db.execute(
            select(Payment).where(
                Payment.id == payment_id,
                Payment.organization_id == organization_id,
            )
        )
        payment = pay_res.scalar_one_or_none()
        if not payment:
            raise NotFoundError(f"Payment '{payment_id}' not found.")
        enforce_branch_access(user, "payments.refund", payment.branch_id)

        if payment.status not in ("paid", "partially_refunded"):
            raise AppException(
                "REFUND_NOT_ELIGIBLE",
                f"Cannot refund payment in '{payment.status}' status.",
                status_code=400,
            )

        already_refunded = payment.refunded_amount or Decimal("0.00")
        refundable = (payment.amount or Decimal("0.00")) - already_refunded
        if amount <= Decimal("0.00") or amount > refundable:
            raise AppException(
                "REFUND_AMOUNT_EXCEEDS_BALANCE",
                f"Refund amount ({amount}) must be > 0 and <= refundable balance ({refundable}).",
                status_code=400,
            )

        refund_id = generate_uuid()
        if payment.gateway == "offline" or not payment.gateway_payment_id:
            refund_status = "manual"
            gw_refund_id = f"manual_rfnd_{str(refund_id)[:8]}"
            raw_resp = {"mode": "offline_manual", "reason": reason}
        else:
            provider = get_payment_provider(payment.gateway)
            gw_result = await provider.refund(
                gateway_payment_id=payment.gateway_payment_id,
                amount=amount,
                reason=reason,
                idempotency_key=idempotency_key,
            )
            refund_status = gw_result.status
            gw_refund_id = gw_result.refund_id
            raw_resp = sanitize_payment_payload(gw_result.raw_response)

        refund_row = Refund(
            id=refund_id,
            organization_id=organization_id,
            payment_id=payment.id,
            appointment_id=payment.appointment_id,
            amount=amount,
            currency=payment.currency,
            reason=reason,
            status=refund_status,
            gateway_refund_id=gw_refund_id,
            idempotency_key=idempotency_key,
            initiated_by_user_id=user.id if user else None,
            processed_at=now_utc if refund_status in ("processed", "manual") else None,
            raw_response=raw_resp,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(refund_row)

        prev_status = payment.status
        payment.refunded_amount = already_refunded + amount
        payment.status = (
            "refunded" if payment.refunded_amount >= payment.amount else "partially_refunded"
        )

        db.add(
            PaymentTransaction(
                id=generate_uuid(),
                payment_id=payment.id,
                event_type="refund_initiated",
                amount=amount,
                currency=payment.currency,
                status_before=prev_status,
                status_after=payment.status,
                gateway_event_id=gw_refund_id,
                raw_payload=raw_resp,
                created_at=now_utc,
                updated_at=now_utc,
            )
        )

        # Reflect net paid amount on appointment
        if payment.appointment_id:
            appt_res = await db.execute(
                select(Appointment).where(Appointment.id == payment.appointment_id)
            )
            appt = appt_res.scalar_one_or_none()
            if appt:
                appt.advance_paid = max(
                    Decimal("0.00"), (appt.advance_paid or Decimal("0.00")) - amount
                )
                appt.balance_due = max(
                    Decimal("0.00"),
                    (appt.grand_total or Decimal("0.00"))
                    - appt.advance_paid
                    - (appt.wallet_applied or Decimal("0.00")),
                )

        await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        await db.refresh(refund_row)

        if isinstance(db, AsyncSession) and payment.appointment_id:
            if payment.status == "refunded":
                try:
                    from app.services.loyalty.loyalty_service import LoyaltyService

                    await LoyaltyService.reverse_points_for_refund(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=payment.appointment_id,
                        reason=f"Payment {payment.id} fully refunded",
                        actor_user=user,
                    )
                except Exception as exc:
                    logger.warning("Failed loyalty points reversal on refund: %s", exc)
            if payment.status in ("refunded", "partially_refunded"):
                try:
                    from app.services.commission_service import CommissionService

                    await CommissionService.reverse_for_appointment_refund(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=payment.appointment_id,
                        reference_id=str(refund_row.id),
                        refund_amount=amount,
                        reason=f"Payment {payment.id} refund ({payment.status})",
                        actor_user=user,
                    )
                except Exception as exc:
                    logger.warning("Failed commission reversal on refund: %s", exc)

        return refund_row

    @staticmethod
    async def run_reconciliation(
        db: AsyncSession,
        organization_id: uuid.UUID,
        from_dt: datetime,
        to_dt: datetime,
        gateway: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Compares local payment records in [from_dt, to_dt] against gateway settlement records.
        Logs open PaymentReconciliationException rows for mismatches or missing records.
        """
        now_utc = datetime.now(timezone.utc)
        gw_name = gateway or get_active_gateway_name()
        provider = get_payment_provider(gw_name)
        gw_records: List[GatewayPaymentRecord] = await provider.fetch_payments_in_range(
            from_dt, to_dt
        )

        local_res = await db.execute(
            select(Payment).where(
                Payment.organization_id == organization_id,
                Payment.gateway == gw_name,
                Payment.created_at >= from_dt,
                Payment.created_at <= to_dt,
            )
        )
        local_payments = local_res.scalars().all()

        local_by_gw_pid = {
            p.gateway_payment_id: p for p in local_payments if p.gateway_payment_id
        }
        local_by_link_id = {
            p.gateway_link_id: p for p in local_payments if p.gateway_link_id
        }
        local_by_id = {str(p.id): p for p in local_payments}

        seen_local_ids: Set[uuid.UUID] = set()
        created_exceptions: List[PaymentReconciliationException] = []

        # 1. Gateway -> Local checks
        for gw_rec in gw_records:
            local_p = (
                local_by_gw_pid.get(gw_rec.gateway_payment_id)
                or (local_by_link_id.get(gw_rec.gateway_link_id) if gw_rec.gateway_link_id else None)
                or (local_by_id.get(gw_rec.reference_payment_id) if gw_rec.reference_payment_id else None)
            )
            if not local_p:
                if gw_rec.status == "paid":
                    exc = PaymentReconciliationException(
                        id=generate_uuid(),
                        organization_id=organization_id,
                        gateway=gw_name,
                        gateway_payment_id=gw_rec.gateway_payment_id,
                        gateway_link_id=gw_rec.gateway_link_id,
                        exception_type="missing_local_payment",
                        expected_amount=Decimal("0.00"),
                        observed_amount=gw_rec.amount,
                        details=gw_rec.model_dump(mode="json"),
                        status="open",
                        created_at=now_utc,
                        updated_at=now_utc,
                    )
                    db.add(exc)
                    created_exceptions.append(exc)
                continue

            seen_local_ids.add(local_p.id)

            if gw_rec.status == "paid":
                if abs(gw_rec.amount - local_p.amount) > Decimal("0.01"):
                    exc = PaymentReconciliationException(
                        id=generate_uuid(),
                        organization_id=organization_id,
                        branch_id=local_p.branch_id,
                        payment_id=local_p.id,
                        appointment_id=local_p.appointment_id,
                        gateway=gw_name,
                        gateway_payment_id=gw_rec.gateway_payment_id,
                        gateway_link_id=gw_rec.gateway_link_id,
                        exception_type="amount_mismatch",
                        expected_amount=local_p.amount,
                        observed_amount=gw_rec.amount,
                        details={"gateway_record": gw_rec.model_dump(mode="json")},
                        status="open",
                        created_at=now_utc,
                        updated_at=now_utc,
                    )
                    db.add(exc)
                    created_exceptions.append(exc)
                elif local_p.status not in ("paid", "partially_refunded", "refunded"):
                    exc = PaymentReconciliationException(
                        id=generate_uuid(),
                        organization_id=organization_id,
                        branch_id=local_p.branch_id,
                        payment_id=local_p.id,
                        appointment_id=local_p.appointment_id,
                        gateway=gw_name,
                        gateway_payment_id=gw_rec.gateway_payment_id,
                        gateway_link_id=gw_rec.gateway_link_id,
                        exception_type="status_mismatch",
                        expected_amount=local_p.amount,
                        observed_amount=gw_rec.amount,
                        details={
                            "local_status": local_p.status,
                            "gateway_status": gw_rec.status,
                        },
                        status="open",
                        created_at=now_utc,
                        updated_at=now_utc,
                    )
                    db.add(exc)
                    created_exceptions.append(exc)

        # 2. Local Paid -> Missing in Gateway check
        for p in local_payments:
            if p.status in ("paid", "partially_refunded", "refunded") and p.id not in seen_local_ids:
                exc = PaymentReconciliationException(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=p.branch_id,
                    payment_id=p.id,
                    appointment_id=p.appointment_id,
                    gateway=gw_name,
                    gateway_payment_id=p.gateway_payment_id,
                    gateway_link_id=p.gateway_link_id,
                    exception_type="missing_gateway_payment",
                    expected_amount=p.amount,
                    observed_amount=Decimal("0.00"),
                    details={"local_status": p.status},
                    status="open",
                    created_at=now_utc,
                    updated_at=now_utc,
                )
                db.add(exc)
                created_exceptions.append(exc)

        if created_exceptions:
            await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")

        return {
            "gateway": gw_name,
            "checked_local_payments": len(local_payments),
            "checked_gateway_records": len(gw_records),
            "new_exceptions_count": len(created_exceptions),
            "exceptions": created_exceptions,
        }

    @staticmethod
    async def list_reconciliation_exceptions(
        db: AsyncSession,
        organization_id: uuid.UUID,
        status: Optional[str] = None,
        limit: int = 50,
    ) -> List[PaymentReconciliationException]:
        conditions = [PaymentReconciliationException.organization_id == organization_id]
        if status:
            conditions.append(PaymentReconciliationException.status == status)
        res = await db.execute(
            select(PaymentReconciliationException)
            .where(*conditions)
            .order_by(desc(PaymentReconciliationException.created_at))
            .limit(limit)
        )
        return list(res.scalars().all())

    @staticmethod
    async def resolve_reconciliation_exception(
        db: AsyncSession,
        organization_id: uuid.UUID,
        exception_id: uuid.UUID,
        resolution_note: str,
        status_choice: str,
        user: UserSummary,
    ) -> PaymentReconciliationException:
        res = await db.execute(
            select(PaymentReconciliationException).where(
                PaymentReconciliationException.id == exception_id,
                PaymentReconciliationException.organization_id == organization_id,
            )
        )
        exc = res.scalar_one_or_none()
        if not exc:
            raise NotFoundError(f"Reconciliation exception '{exception_id}' not found.")

        exc.status = status_choice if status_choice in ("resolved", "ignored") else "resolved"
        exc.resolution_note = resolution_note.strip()
        exc.resolved_by_user_id = user.id
        exc.resolved_at = datetime.now(timezone.utc)
        await commit_and_invalidate(db, "payments:", "appts:", "dashboard:", "reports:", "wallets:")
        await db.refresh(exc)
        return exc

    @staticmethod
    async def get_payment_detail(
        db: AsyncSession,
        organization_id: uuid.UUID,
        payment_id: uuid.UUID,
        user: Optional[UserSummary] = None,
    ) -> Payment:
        res = await db.execute(
            select(Payment)
            .options(selectinload(Payment.transactions), selectinload(Payment.refunds))
            .where(
                Payment.id == payment_id,
                Payment.organization_id == organization_id,
            )
        )
        payment = res.scalar_one_or_none()
        if not payment:
            raise NotFoundError(f"Payment '{payment_id}' not found.")
        enforce_branch_access(user, "payments.read", payment.branch_id)
        return payment

    @staticmethod
    async def list_payments(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        appointment_id: Optional[uuid.UUID] = None,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        user: Optional[UserSummary] = None,
    ) -> Dict[str, Any]:
        """Queries payment records with filters and audit history."""
        enforce_branch_access(user, "payments.read", branch_id)
        allowed_branches = resolve_allowed_branch_ids(user, "payments.read")

        conditions = [Payment.organization_id == organization_id]
        if branch_id:
            conditions.append(Payment.branch_id == branch_id)
        elif allowed_branches is not None:
            conditions.append(Payment.branch_id.in_(allowed_branches))
        if appointment_id:
            conditions.append(Payment.appointment_id == appointment_id)
        if status:
            conditions.append(Payment.status == status)

        count_stmt = select(func.count(Payment.id)).where(*conditions)
        total_res = await db.execute(count_stmt)
        total = total_res.scalar_one()

        stmt = (
            select(Payment)
            .options(selectinload(Payment.transactions), selectinload(Payment.refunds))
            .where(*conditions)
            .order_by(desc(Payment.created_at))
            .limit(limit)
            .offset(offset)
        )
        items_res = await db.execute(stmt)
        items = items_res.scalars().all()

        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }
