"""Cancellation Service: Policy Configuration, Dry-Run Eligibility, Execution & Audit Records.

Implements:
1. Hierarchical cancellation policies per organization/branch (`cancellation.policy`).
2. Policy snapshotting onto appointments at booking creation.
3. Exact boundary eligibility evaluation (24h, 4h, 0h, no-show, salon-initiated, force majeure).
4. Financial outcomes: wallet credit lot carry-forward, gateway refund, partial split, or forfeiture.
5. Idempotent execution freeing stylist slots and creating immutable CancellationRecord audit logs.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import commit_and_invalidate
from app.core.deps import enforce_branch_access, resolve_allowed_branch_ids
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.customer import Customer
from app.models.payment import Payment
from app.models.wallet import CancellationRecord
from app.schemas.auth import UserSummary
from app.schemas.cancellation import (
    CancellationEligibilityResponse,
    CancellationPolicyConfig,
    CancellationRecordResponse,
)
from app.services.payment.payment_service import PaymentService
from app.services.settings_service import SettingsService
from app.services.wallet_service import WalletService

logger = logging.getLogger(__name__)

CANCELLATION_POLICY_SETTING_KEY = "cancellation.policy"


def _round_curr(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CancellationService:
    """Configurable policy-driven cancellation and forfeiture engine."""

    @staticmethod
    async def get_policy(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
    ) -> CancellationPolicyConfig:
        """Resolves effective cancellation & wallet application policy (branch -> org -> default)."""
        effective = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=branch_id
        )
        raw_policy = effective.get(CANCELLATION_POLICY_SETTING_KEY)
        if isinstance(raw_policy, dict) and "windows" in raw_policy:
            return CancellationPolicyConfig.model_validate(raw_policy)
        return CancellationPolicyConfig()

    @staticmethod
    async def update_policy(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID],
        policy: CancellationPolicyConfig,
        actor_user: UserSummary,
    ) -> CancellationPolicyConfig:
        """Validates and saves cancellation policy via hierarchical SettingsService."""
        serialized = policy.model_dump(mode="json")
        await SettingsService.update_settings(
            db=db,
            organization_id=organization_id,
            branch_id=branch_id,
            settings_dict={CANCELLATION_POLICY_SETTING_KEY: serialized},
            actor_user=actor_user,
        )
        return policy

    @staticmethod
    def _resolve_snapshot_policy(snapshot: Optional[Dict[str, Any]], fallback: CancellationPolicyConfig) -> CancellationPolicyConfig:
        """Uses booking's immutable policy snapshot if complete, otherwise falls back safely."""
        if isinstance(snapshot, dict) and "windows" in snapshot:
            try:
                return CancellationPolicyConfig.model_validate(snapshot)
            except Exception:
                pass
        return fallback

    @staticmethod
    async def evaluate_cancellation(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        initiated_by: str = "customer",
        preferred_resolution: str = "wallet_credit",
        force_majeure_override: bool = False,
        mark_no_show: bool = False,
        as_of: Optional[datetime] = None,
        user: Optional[UserSummary] = None,
    ) -> CancellationEligibilityResponse:
        """
        Dry-run eligibility calculator computing exact credit, refund, or forfeiture amounts
        from the appointment's policy snapshot before committing cancellation.
        """
        now_utc = as_of or datetime.now(timezone.utc)
        appt_res = await db.execute(
            select(Appointment).where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
        )
        appt = appt_res.scalar_one_or_none()
        if not appt:
            raise NotFoundError(f"Appointment '{appointment_id}' not found.")
        enforce_branch_access(user, "appointments.read", appt.branch_id)

        fallback_policy = await CancellationService.get_policy(
            db=db, organization_id=organization_id, branch_id=appt.branch_id
        )
        policy = CancellationService._resolve_snapshot_policy(
            appt.cancellation_policy_snapshot, fallback_policy
        )

        # Compute exact hours remaining before start_at
        delta_seconds = (appt.start_at - now_utc).total_seconds()
        hours_before = Decimal(str(delta_seconds / 3600.0)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        advance_paid = _round_curr(appt.advance_paid or Decimal("0.00"))
        wallet_applied = _round_curr(appt.wallet_applied or Decimal("0.00"))
        total_committed = _round_curr(advance_paid + wallet_applied)

        cancellable_statuses = {"pending_payment", "confirmed", "checked_in"}
        can_cancel = appt.status in cancellable_statuses

        if total_committed <= Decimal("0.00"):
            return CancellationEligibilityResponse(
                appointment_id=appt.id,
                appointment_status=appt.status,
                can_cancel=can_cancel,
                hours_before_start=hours_before,
                matched_window_hours=0,
                outcome="no_advance_paid",
                advance_paid_amount=advance_paid,
                wallet_applied_amount=wallet_applied,
                total_committed_amount=Decimal("0.00"),
                credited_amount=Decimal("0.00"),
                refunded_amount=Decimal("0.00"),
                forfeited_amount=Decimal("0.00"),
                credit_expires_at=None,
                explanation="No advance deposit or wallet credit was applied to this appointment; zero financial penalty applies.",
                policy_snapshot=policy.model_dump(mode="json"),
            )

        validity_days = policy.credit_validity_days
        credit_expiry = (
            now_utc + timedelta(days=validity_days) if validity_days > 0 else None
        )

        # 1. Special Rule: Salon-Initiated or Force Majeure Override always returns 100% value
        if initiated_by == "salon" or force_majeure_override:
            if (
                preferred_resolution == "refund_to_source"
                and policy.refund_to_source_allowed
                and advance_paid > Decimal("0.00")
            ):
                return CancellationEligibilityResponse(
                    appointment_id=appt.id,
                    appointment_status=appt.status,
                    can_cancel=can_cancel,
                    hours_before_start=hours_before,
                    matched_window_hours=0,
                    outcome="refund_to_source",
                    advance_paid_amount=advance_paid,
                    wallet_applied_amount=wallet_applied,
                    total_committed_amount=total_committed,
                    credited_amount=wallet_applied,
                    refunded_amount=advance_paid,
                    forfeited_amount=Decimal("0.00"),
                    credit_expires_at=credit_expiry if wallet_applied > 0 else None,
                    explanation=(
                        "Full 100% value returned (salon-initiated or force majeure override): "
                        f"₹{advance_paid} refunded to payment source"
                        + (f" and ₹{wallet_applied} restored to wallet." if wallet_applied > 0 else ".")
                    ),
                    policy_snapshot=policy.model_dump(mode="json"),
                )

            return CancellationEligibilityResponse(
                appointment_id=appt.id,
                appointment_status=appt.status,
                can_cancel=can_cancel,
                hours_before_start=hours_before,
                matched_window_hours=0,
                outcome="wallet_credit",
                advance_paid_amount=advance_paid,
                wallet_applied_amount=wallet_applied,
                total_committed_amount=total_committed,
                credited_amount=total_committed,
                refunded_amount=Decimal("0.00"),
                forfeited_amount=Decimal("0.00"),
                credit_expires_at=credit_expiry,
                explanation=(
                    "Full 100% value returned as wallet credit (salon-initiated or force majeure override): "
                    f"₹{total_committed} credited for {validity_days} days."
                ),
                policy_snapshot=policy.model_dump(mode="json"),
            )

        # 2. No-Show Handling
        if mark_no_show:
            if policy.no_show_outcome == "wallet_credit":
                return CancellationEligibilityResponse(
                    appointment_id=appt.id,
                    appointment_status=appt.status,
                    can_cancel=can_cancel,
                    hours_before_start=hours_before,
                    matched_window_hours=0,
                    outcome="wallet_credit",
                    advance_paid_amount=advance_paid,
                    wallet_applied_amount=wallet_applied,
                    total_committed_amount=total_committed,
                    credited_amount=total_committed,
                    refunded_amount=Decimal("0.00"),
                    forfeited_amount=Decimal("0.00"),
                    credit_expires_at=credit_expiry,
                    explanation=f"No-show policy carries forward ₹{total_committed} to wallet.",
                    policy_snapshot=policy.model_dump(mode="json"),
                )
            return CancellationEligibilityResponse(
                appointment_id=appt.id,
                appointment_status=appt.status,
                can_cancel=can_cancel,
                hours_before_start=hours_before,
                matched_window_hours=0,
                outcome="forfeit",
                advance_paid_amount=advance_paid,
                wallet_applied_amount=wallet_applied,
                total_committed_amount=total_committed,
                credited_amount=Decimal("0.00"),
                refunded_amount=Decimal("0.00"),
                forfeited_amount=total_committed,
                credit_expires_at=None,
                explanation=f"No-show policy forfeits committed advance/wallet value of ₹{total_committed}.",
                policy_snapshot=policy.model_dump(mode="json"),
            )

        # 3. Match Time Window (sorted descending by hours_before_min)
        sorted_windows = sorted(policy.windows, key=lambda w: w.hours_before_min, reverse=True)
        matched_rule = sorted_windows[-1]
        for rule in sorted_windows:
            if hours_before >= Decimal(str(rule.hours_before_min)):
                matched_rule = rule
                break

        pct = Decimal(str(matched_rule.credit_percent)) / Decimal("100")

        if matched_rule.outcome == "forfeit" or matched_rule.credit_percent == 0:
            return CancellationEligibilityResponse(
                appointment_id=appt.id,
                appointment_status=appt.status,
                can_cancel=can_cancel,
                hours_before_start=hours_before,
                matched_window_hours=matched_rule.hours_before_min,
                outcome="forfeit",
                advance_paid_amount=advance_paid,
                wallet_applied_amount=wallet_applied,
                total_committed_amount=total_committed,
                credited_amount=Decimal("0.00"),
                refunded_amount=Decimal("0.00"),
                forfeited_amount=total_committed,
                credit_expires_at=None,
                explanation=(
                    f"Cancelled with {hours_before}h notice (below {matched_rule.hours_before_min}h policy threshold): "
                    f"₹{total_committed} advance is forfeited per policy."
                ),
                policy_snapshot=policy.model_dump(mode="json"),
            )

        # Handle refund_to_source if explicitly configured & allowed
        if (
            (matched_rule.outcome == "refund_to_source" or preferred_resolution == "refund_to_source")
            and policy.refund_to_source_allowed
            and advance_paid > Decimal("0.00")
            and matched_rule.outcome == "refund_to_source"
        ):
            refund_amt = _round_curr(advance_paid * pct)
            wallet_ret = _round_curr(wallet_applied * pct)
            forfeited_amt = max(Decimal("0.00"), _round_curr(total_committed - refund_amt - wallet_ret))
            return CancellationEligibilityResponse(
                appointment_id=appt.id,
                appointment_status=appt.status,
                can_cancel=can_cancel,
                hours_before_start=hours_before,
                matched_window_hours=matched_rule.hours_before_min,
                outcome="refund_to_source" if forfeited_amt == 0 else "partial",
                advance_paid_amount=advance_paid,
                wallet_applied_amount=wallet_applied,
                total_committed_amount=total_committed,
                credited_amount=wallet_ret,
                refunded_amount=refund_amt,
                forfeited_amount=forfeited_amt,
                credit_expires_at=credit_expiry if wallet_ret > 0 else None,
                explanation=(
                    f"Matched >= {matched_rule.hours_before_min}h window ({matched_rule.credit_percent}%): "
                    f"₹{refund_amt} refunded to original payment method"
                    + (f", ₹{forfeited_amt} forfeited." if forfeited_amt > 0 else ".")
                ),
                policy_snapshot=policy.model_dump(mode="json"),
            )

        # Wallet Carry-Forward Credit (Full or Partial)
        credit_amt = _round_curr(total_committed * pct)
        forfeited_amt = max(Decimal("0.00"), _round_curr(total_committed - credit_amt))
        outcome_label = "wallet_credit" if forfeited_amt == Decimal("0.00") else "partial"

        return CancellationEligibilityResponse(
            appointment_id=appt.id,
            appointment_status=appt.status,
            can_cancel=can_cancel,
            hours_before_start=hours_before,
            matched_window_hours=matched_rule.hours_before_min,
            outcome=outcome_label,
            advance_paid_amount=advance_paid,
            wallet_applied_amount=wallet_applied,
            total_committed_amount=total_committed,
            credited_amount=credit_amt,
            refunded_amount=Decimal("0.00"),
            forfeited_amount=forfeited_amt,
            credit_expires_at=credit_expiry if credit_amt > 0 else None,
            explanation=(
                f"Matched >= {matched_rule.hours_before_min}h window ({matched_rule.credit_percent}% carry-forward): "
                f"₹{credit_amt} credited to customer wallet (valid {validity_days} days)"
                + (f", ₹{forfeited_amt} forfeited." if forfeited_amt > 0 else ".")
            ),
            policy_snapshot=policy.model_dump(mode="json"),
        )

    @staticmethod
    async def process_cancellation(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        initiated_by: str,
        reason: str,
        preferred_resolution: str = "wallet_credit",
        force_majeure_override: bool = False,
        mark_no_show: bool = False,
        user: Optional[UserSummary] = None,
        as_of: Optional[datetime] = None,
    ) -> CancellationRecordResponse:
        """
        Atomically cancels or marks no-show on an appointment according to policy snapshot:
        1. Releases stylist slot(s) cleanly.
        2. Credits carry-forward wallet lot / initiates gateway refund / records forfeiture.
        3. Creates immutable CancellationRecord and AppointmentStatusHistory entries.
        Idempotent if appointment was already cancelled via CancellationRecord.
        """
        now_utc = as_of or datetime.now(timezone.utc)

        # 1. Idempotency Check: Existing CancellationRecord
        existing_rec_res = await db.execute(
            select(CancellationRecord)
            .options(selectinload(CancellationRecord.customer))
            .where(
                CancellationRecord.appointment_id == appointment_id,
                CancellationRecord.organization_id == organization_id,
            )
        )
        existing_rec = existing_rec_res.scalar_one_or_none()
        if existing_rec:
            enforce_branch_access(user, "appointments.write", existing_rec.branch_id)
            return CancellationRecordResponse(
                id=existing_rec.id,
                organization_id=existing_rec.organization_id,
                branch_id=existing_rec.branch_id,
                appointment_id=existing_rec.appointment_id,
                customer_id=existing_rec.customer_id,
                customer_name=existing_rec.customer.full_name if existing_rec.customer else None,
                initiated_by=existing_rec.initiated_by,
                hours_before_start=existing_rec.hours_before_start,
                outcome=existing_rec.outcome,
                advance_paid_amount=existing_rec.advance_paid_amount,
                credited_amount=existing_rec.credited_amount,
                refunded_amount=existing_rec.refunded_amount,
                forfeited_amount=existing_rec.forfeited_amount,
                wallet_tx_id=existing_rec.wallet_tx_id,
                refund_id=existing_rec.refund_id,
                force_majeure_override=existing_rec.force_majeure_override,
                reason=existing_rec.reason,
                created_at=existing_rec.created_at,
            )

        # 2. Evaluate Eligibility
        eval_res = await CancellationService.evaluate_cancellation(
            db=db,
            organization_id=organization_id,
            appointment_id=appointment_id,
            initiated_by=initiated_by,
            preferred_resolution=preferred_resolution,
            force_majeure_override=force_majeure_override,
            mark_no_show=mark_no_show,
            as_of=now_utc,
            user=None,
        )
        # Load appointment with lock for update
        appt_res = await db.execute(
            select(Appointment)
            .options(selectinload(Appointment.customer))
            .where(
                Appointment.id == appointment_id,
                Appointment.organization_id == organization_id,
            )
            .with_for_update()
        )
        appt = appt_res.scalar_one()
        enforce_branch_access(user, "appointments.write", appt.branch_id)
        if not eval_res.can_cancel:
            raise AppException(
                "INVALID_CANCELLATION_STATE",
                f"Appointment in '{eval_res.appointment_status}' status cannot be cancelled.",
                status_code=400,
            )

        old_status = appt.status
        target_status = "no_show" if mark_no_show else "cancelled"
        svc_line_status = "no_show" if mark_no_show else "cancelled"

        appt.status = target_status
        appt.version = (appt.version or 1) + 1
        if not mark_no_show:
            appt.cancelled_at = now_utc
            appt.cancelled_by = user.id if user else None
            appt.cancel_reason = reason.strip()

        # Release occupied service lines so slot exclusion constraint opens up immediately
        await db.execute(
            update(DBAppointmentService)
            .where(DBAppointmentService.appointment_id == appointment_id)
            .values(status=svc_line_status, updated_at=now_utc)
        )

        # 3. Execute Financial Outcomes
        wallet_tx_id: Optional[uuid.UUID] = None
        refund_id: Optional[uuid.UUID] = None
        final_refunded = eval_res.refunded_amount
        final_credited = eval_res.credited_amount
        final_outcome = eval_res.outcome

        if final_refunded > Decimal("0.00"):
            # Locate captured online/offline payment for gateway refund
            pay_res = await db.execute(
                select(Payment)
                .where(
                    Payment.appointment_id == appointment_id,
                    Payment.status.in_(["paid", "partially_refunded"]),
                )
                .order_by(desc(Payment.created_at))
            )
            paid_payment = pay_res.scalars().first()
            if paid_payment and (paid_payment.amount - (paid_payment.refunded_amount or Decimal("0.00"))) >= final_refunded:
                refund_row = await PaymentService.initiate_refund(
                    db=db,
                    organization_id=organization_id,
                    payment_id=paid_payment.id,
                    amount=final_refunded,
                    reason=f"Cancellation refund: {reason.strip()}",
                    idempotency_key=f"cancel_refund:{appointment_id}",
                    user=user,
                )
                refund_id = refund_row.id
            else:
                # Safe fallback: carry forward as wallet credit if no online refundable payment exists
                final_credited += final_refunded
                final_refunded = Decimal("0.00")
                final_outcome = "wallet_credit" if eval_res.forfeited_amount == 0 else "partial"

        if final_credited > Decimal("0.00"):
            wallet_tx = await WalletService.credit_wallet(
                db=db,
                organization_id=organization_id,
                customer_id=appt.customer_id,
                amount=final_credited,
                tx_type="credit_advance_carry",
                reason=f"Appointment cancellation carry-forward credit ({reason.strip()})",
                expires_at=eval_res.credit_expires_at,
                branch_id=appt.branch_id,
                source_appointment_id=appt.id,
                idempotency_key=f"cancel_credit:{appt.id}",
                actor_type="user" if user else initiated_by,
                actor_id=user.id if user else None,
                auto_commit=False,
            )
            wallet_tx_id = wallet_tx.id

        # 4. Status History & Immutable Cancellation Record
        db.add(
            AppointmentStatusHistory(
                appointment_id=appt.id,
                from_status=old_status,
                to_status=target_status,
                changed_by_type="user" if user else initiated_by,
                changed_by_id=user.id if user else None,
                reason=f"{reason.strip()} | Outcome: {final_outcome} (Credit: ₹{final_credited}, Refund: ₹{final_refunded}, Forfeit: ₹{eval_res.forfeited_amount})",
            )
        )

        record = CancellationRecord(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=appt.branch_id,
            appointment_id=appt.id,
            customer_id=appt.customer_id,
            initiated_by=initiated_by,
            actor_user_id=user.id if user else None,
            hours_before_start=eval_res.hours_before_start,
            outcome=final_outcome,
            advance_paid_amount=eval_res.total_committed_amount,
            credited_amount=final_credited,
            refunded_amount=final_refunded,
            forfeited_amount=eval_res.forfeited_amount,
            wallet_tx_id=wallet_tx_id,
            refund_id=refund_id,
            policy_snapshot=eval_res.policy_snapshot,
            force_majeure_override=force_majeure_override,
            reason=reason.strip(),
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(record)
        await commit_and_invalidate(db, "availability:", "dashboard:", "appts:", "reports:", "wallets:", "cancellations:")
        await db.refresh(record)

        if isinstance(db, AsyncSession):
            try:
                from app.services.notifications.notification_service import NotificationService

                if not mark_no_show:
                    summary = (
                        f"Outcome: {final_outcome.replace('_', ' ')} "
                        f"(Wallet credit: ₹{final_credited}, Refund: ₹{final_refunded}, Forfeit: ₹{eval_res.forfeited_amount})"
                    )
                    await NotificationService.on_booking_cancelled(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=appt.id,
                        outcome_summary=summary,
                    )
                else:
                    await NotificationService.cancel_appointment_reminders(
                        db=db,
                        organization_id=organization_id,
                        appointment_id=appt.id,
                        reason="Marked as no-show",
                    )
            except Exception:
                pass

        return CancellationRecordResponse(
            id=record.id,
            organization_id=record.organization_id,
            branch_id=record.branch_id,
            appointment_id=record.appointment_id,
            customer_id=record.customer_id,
            customer_name=appt.customer.full_name if appt.customer else None,
            initiated_by=record.initiated_by,
            hours_before_start=record.hours_before_start,
            outcome=record.outcome,
            advance_paid_amount=record.advance_paid_amount,
            credited_amount=record.credited_amount,
            refunded_amount=record.refunded_amount,
            forfeited_amount=record.forfeited_amount,
            wallet_tx_id=record.wallet_tx_id,
            refund_id=record.refund_id,
            force_majeure_override=record.force_majeure_override,
            reason=record.reason,
            created_at=record.created_at,
        )

    @staticmethod
    async def list_cancellations(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        customer_id: Optional[uuid.UUID] = None,
        limit: int = 50,
        user: Optional[UserSummary] = None,
    ) -> List[CancellationRecordResponse]:
        """Queries cancellation financial outcome audit history."""
        enforce_branch_access(user, "appointments.read", branch_id)
        allowed_branches = resolve_allowed_branch_ids(user, "appointments.read")
        conditions = [CancellationRecord.organization_id == organization_id]
        if branch_id:
            conditions.append(CancellationRecord.branch_id == branch_id)
        elif allowed_branches is not None:
            conditions.append(CancellationRecord.branch_id.in_(allowed_branches))
        if customer_id:
            conditions.append(CancellationRecord.customer_id == customer_id)

        res = await db.execute(
            select(CancellationRecord)
            .options(selectinload(CancellationRecord.customer))
            .where(*conditions)
            .order_by(desc(CancellationRecord.created_at))
            .limit(limit)
        )
        records = res.scalars().all()
        return [
            CancellationRecordResponse(
                id=r.id,
                organization_id=r.organization_id,
                branch_id=r.branch_id,
                appointment_id=r.appointment_id,
                customer_id=r.customer_id,
                customer_name=r.customer.full_name if r.customer else None,
                initiated_by=r.initiated_by,
                hours_before_start=r.hours_before_start,
                outcome=r.outcome,
                advance_paid_amount=r.advance_paid_amount,
                credited_amount=r.credited_amount,
                refunded_amount=r.refunded_amount,
                forfeited_amount=r.forfeited_amount,
                wallet_tx_id=r.wallet_tx_id,
                refund_id=r.refund_id,
                force_majeure_override=r.force_majeure_override,
                reason=r.reason,
                created_at=r.created_at,
            )
            for r in records
        ]
