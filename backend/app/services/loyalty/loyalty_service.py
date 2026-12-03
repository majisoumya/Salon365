"""Loyalty Service: Configurable Rules, Idempotent Point Earning, Capped Redemption & Reversals."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Optional
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment
from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.loyalty import LoyaltyAccount, LoyaltyTransaction
from app.schemas.auth import UserSummary
from app.schemas.loyalty import (
    LoyaltyAdjustRequest,
    LoyaltyRedeemRequest,
    LoyaltyRedeemResponse,
    LoyaltySettingsSchema,
    LoyaltySettingsUpdate,
    LoyaltySummaryResponse,
    LoyaltyTransactionResponse,
)
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


def _round_curr(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compute_tier(lifetime_earned: int) -> str:
    if lifetime_earned >= 5000:
        return "platinum"
    if lifetime_earned >= 2000:
        return "gold"
    if lifetime_earned >= 500:
        return "silver"
    return "standard"


class LoyaltyService:
    """Manages loyalty rules, point accounts, append-only transactions, and reversals."""

    @staticmethod
    async def get_settings(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
    ) -> LoyaltySettingsSchema:
        eff = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=branch_id
        )
        return LoyaltySettingsSchema(
            enabled=bool(eff.get("loyalty.enabled", True)),
            spend_unit_amount=int(eff.get("loyalty.spend_unit_amount", 100) or 100),
            points_per_unit=int(eff.get("loyalty.points_per_unit", 10) or 10),
            point_value_inr=Decimal(str(eff.get("loyalty.point_value_inr", 1) or 1)),
            min_redeem_points=int(eff.get("loyalty.min_redeem_points", 50) or 50),
            max_redeem_percent_of_bill=int(eff.get("loyalty.max_redeem_percent_of_bill", 25) or 25),
            points_expiry_days=int(eff.get("loyalty.points_expiry_days", 365) or 365),
            referral_enabled=bool(eff.get("referral.enabled", True)),
            referrer_reward_amount=Decimal(str(eff.get("referral.referrer_reward_amount", 200) or 200)),
            referee_reward_amount=Decimal(str(eff.get("referral.referee_reward_amount", 100) or 100)),
            referral_reward_expiry_days=int(eff.get("referral.reward_expiry_days", 90) or 90),
        )

    @staticmethod
    async def update_settings(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: LoyaltySettingsUpdate,
        actor_user: UserSummary,
    ) -> LoyaltySettingsSchema:
        mapping = {}
        if data.enabled is not None:
            mapping["loyalty.enabled"] = data.enabled
        if data.spend_unit_amount is not None:
            mapping["loyalty.spend_unit_amount"] = data.spend_unit_amount
        if data.points_per_unit is not None:
            mapping["loyalty.points_per_unit"] = data.points_per_unit
        if data.point_value_inr is not None:
            mapping["loyalty.point_value_inr"] = float(data.point_value_inr)
        if data.min_redeem_points is not None:
            mapping["loyalty.min_redeem_points"] = data.min_redeem_points
        if data.max_redeem_percent_of_bill is not None:
            mapping["loyalty.max_redeem_percent_of_bill"] = data.max_redeem_percent_of_bill
        if data.points_expiry_days is not None:
            mapping["loyalty.points_expiry_days"] = data.points_expiry_days
        if data.referral_enabled is not None:
            mapping["referral.enabled"] = data.referral_enabled
        if data.referrer_reward_amount is not None:
            mapping["referral.referrer_reward_amount"] = float(data.referrer_reward_amount)
        if data.referee_reward_amount is not None:
            mapping["referral.referee_reward_amount"] = float(data.referee_reward_amount)
        if data.referral_reward_expiry_days is not None:
            mapping["referral.reward_expiry_days"] = data.referral_reward_expiry_days

        if mapping:
            await SettingsService.update_settings(
                db=db,
                organization_id=organization_id,
                branch_id=data.branch_id,
                settings_dict=mapping,
                actor_user=actor_user,
            )
        return await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=data.branch_id)

    @staticmethod
    async def get_or_create_account(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        lock_for_update: bool = False,
    ) -> LoyaltyAccount:
        stmt = select(LoyaltyAccount).where(
            LoyaltyAccount.organization_id == organization_id,
            LoyaltyAccount.customer_id == customer_id,
        )
        if lock_for_update:
            stmt = stmt.with_for_update()

        acc = (await db.execute(stmt)).scalar_one_or_none()
        if acc:
            return acc

        cust = (
            await db.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not cust:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        now_utc = datetime.now(timezone.utc)
        acc = LoyaltyAccount(
            id=generate_uuid(),
            organization_id=organization_id,
            customer_id=customer_id,
            points_balance=0,
            lifetime_earned=0,
            lifetime_redeemed=0,
            tier="standard",
            version=1,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(acc)
        await db.flush()
        return acc

    @staticmethod
    async def get_customer_loyalty(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
    ) -> LoyaltySummaryResponse:
        cust = (
            await db.execute(
                select(Customer).where(
                    Customer.id == customer_id,
                    Customer.organization_id == organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not cust:
            raise NotFoundError(f"Customer '{customer_id}' not found.")

        acc = (
            await db.execute(
                select(LoyaltyAccount).where(
                    LoyaltyAccount.organization_id == organization_id,
                    LoyaltyAccount.customer_id == customer_id,
                )
            )
        ).scalar_one_or_none()
        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=branch_id)

        if not acc:
            return LoyaltySummaryResponse(
                customer_id=customer_id,
                customer_name=cust.full_name,
                points_balance=0,
                lifetime_earned=0,
                lifetime_redeemed=0,
                tier="standard",
                estimated_monetary_value=Decimal("0.00"),
                rules=rules,
                transactions=[],
            )

        txs = list(
            (
                await db.execute(
                    select(LoyaltyTransaction)
                    .where(LoyaltyTransaction.loyalty_account_id == acc.id)
                    .order_by(desc(LoyaltyTransaction.created_at))
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        est_value = _round_curr(Decimal(acc.points_balance) * rules.point_value_inr)
        return LoyaltySummaryResponse(
            customer_id=customer_id,
            customer_name=cust.full_name,
            points_balance=acc.points_balance,
            lifetime_earned=acc.lifetime_earned,
            lifetime_redeemed=acc.lifetime_redeemed,
            tier=acc.tier,
            estimated_monetary_value=est_value,
            rules=rules,
            transactions=[LoyaltyTransactionResponse.model_validate(t) for t in txs],
        )

    @staticmethod
    async def earn_points_for_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        auto_commit: bool = True,
    ) -> Optional[LoyaltyTransaction]:
        """Awards loyalty points once when an appointment reaches 'completed'."""
        appt = (
            await db.execute(
                select(Appointment).where(
                    Appointment.id == appointment_id,
                    Appointment.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not appt or appt.status != "completed":
            return None

        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=appt.branch_id)
        if not rules.enabled or rules.points_per_unit <= 0:
            return None

        eligible_amount = max(Decimal("0.00"), appt.grand_total or Decimal("0.00"))
        units = int(eligible_amount // Decimal(rules.spend_unit_amount))
        points = units * rules.points_per_unit
        if points <= 0:
            return None

        acc = await LoyaltyService.get_or_create_account(
            db=db, organization_id=organization_id, customer_id=appt.customer_id, lock_for_update=True
        )
        idem_key = f"appt_earn:{appt.id}"
        existing = (
            await db.execute(
                select(LoyaltyTransaction).where(
                    LoyaltyTransaction.loyalty_account_id == acc.id,
                    LoyaltyTransaction.idempotency_key == idem_key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return existing

        now_utc = datetime.now(timezone.utc)
        mon_val = _round_curr(Decimal(points) * rules.point_value_inr)
        tx = LoyaltyTransaction(
            id=generate_uuid(),
            loyalty_account_id=acc.id,
            organization_id=organization_id,
            customer_id=appt.customer_id,
            branch_id=appt.branch_id,
            tx_type="earn",
            points_delta=points,
            monetary_value=mon_val,
            appointment_id=appt.id,
            actor_type="system",
            reason=f"Completed visit reward (₹{eligible_amount})",
            idempotency_key=idem_key,
            metadata_json={"eligible_amount": str(eligible_amount)},
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)
        acc.points_balance += points
        acc.lifetime_earned += points
        acc.tier = _compute_tier(acc.lifetime_earned)
        acc.version += 1
        acc.updated_at = now_utc

        if auto_commit:
            await db.commit()
            await db.refresh(tx)
        else:
            await db.flush()
        return tx

    @staticmethod
    async def redeem_points(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        req: LoyaltyRedeemRequest,
        actor_user: Optional[UserSummary] = None,
        auto_commit: bool = True,
    ) -> LoyaltyRedeemResponse:
        """Validates eligibility, prevents duplicate/over-cap redemptions, and records debit tx."""
        appt: Optional[Appointment] = None
        branch_id = req.branch_id
        if req.appointment_id:
            appt = (
                await db.execute(
                    select(Appointment).where(
                        Appointment.id == req.appointment_id,
                        Appointment.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if not appt:
                raise NotFoundError(f"Appointment '{req.appointment_id}' not found.")
            if appt.customer_id != customer_id:
                raise AppException("CUSTOMER_MISMATCH", "Appointment does not belong to this customer.", 400)
            if appt.status in ("cancelled", "no_show"):
                raise AppException(
                    "APPOINTMENT_INELIGIBLE",
                    f"Cannot redeem loyalty points against '{appt.status}' appointment.",
                    status_code=400,
                )
            branch_id = branch_id or appt.branch_id

        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=branch_id)
        if not rules.enabled:
            raise AppException("LOYALTY_DISABLED", "Loyalty program is currently disabled.", status_code=400)

        bill_amount = req.bill_amount if req.bill_amount is not None else (appt.grand_total if appt else None)
        if bill_amount is None or bill_amount <= Decimal("0.00"):
            raise AppException(
                "BILL_AMOUNT_REQUIRED",
                "A positive bill amount or appointment total is required to validate redemption.",
                status_code=400,
            )

        acc = await LoyaltyService.get_or_create_account(
            db=db, organization_id=organization_id, customer_id=customer_id, lock_for_update=True
        )
        idem_key = req.idempotency_key or (f"appt_redeem:{appt.id}" if appt else None)
        if idem_key:
            existing = (
                await db.execute(
                    select(LoyaltyTransaction).where(
                        LoyaltyTransaction.loyalty_account_id == acc.id,
                        LoyaltyTransaction.idempotency_key == idem_key,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return LoyaltyRedeemResponse(
                    transaction=LoyaltyTransactionResponse.model_validate(existing),
                    points_redeemed=abs(existing.points_delta),
                    discount_amount=existing.monetary_value,
                    remaining_points=acc.points_balance,
                    appointment_id=existing.appointment_id,
                )

        if req.points < rules.min_redeem_points:
            raise AppException(
                "MIN_REDEEM_NOT_MET",
                f"Minimum redemption threshold is {rules.min_redeem_points} points.",
                status_code=400,
            )
        if acc.points_balance < req.points:
            raise AppException(
                "INSUFFICIENT_LOYALTY_POINTS",
                f"Insufficient points: available {acc.points_balance}, requested {req.points}.",
                status_code=400,
            )

        discount_amount = _round_curr(Decimal(req.points) * rules.point_value_inr)
        max_allowed = _round_curr((bill_amount * Decimal(rules.max_redeem_percent_of_bill)) / Decimal("100.00"))
        if discount_amount > max_allowed:
            raise AppException(
                "REDEMPTION_EXCEEDS_BILL_CAP",
                f"Redemption value ₹{discount_amount} exceeds max {rules.max_redeem_percent_of_bill}% bill cap (₹{max_allowed}).",
                status_code=400,
            )

        now_utc = datetime.now(timezone.utc)
        tx = LoyaltyTransaction(
            id=generate_uuid(),
            loyalty_account_id=acc.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=branch_id,
            tx_type="redeem",
            points_delta=-req.points,
            monetary_value=discount_amount,
            appointment_id=appt.id if appt else None,
            actor_type="user" if actor_user else "system",
            actor_id=actor_user.id if actor_user else None,
            reason=req.reason or "Checkout loyalty points redemption",
            idempotency_key=idem_key,
            metadata_json={"bill_amount": str(bill_amount), "max_allowed": str(max_allowed)},
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)
        acc.points_balance -= req.points
        acc.lifetime_redeemed += req.points
        acc.version += 1
        acc.updated_at = now_utc

        if appt and (appt.balance_due or Decimal("0.00")) > Decimal("0.00"):
            appt.balance_due = max(Decimal("0.00"), (appt.balance_due or Decimal("0.00")) - discount_amount)

        if actor_user:
            db.add(
                AuditLog(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=branch_id,
                    actor_type="user",
                    actor_id=str(actor_user.id),
                    action="loyalty.points_redeemed",
                    entity_type="loyalty_accounts",
                    entity_id=str(acc.id),
                    after_state={
                        "points_redeemed": req.points,
                        "discount_amount": str(discount_amount),
                        "remaining_points": acc.points_balance,
                    },
                )
            )

        if auto_commit:
            await db.commit()
            await db.refresh(tx)
        else:
            await db.flush()

        return LoyaltyRedeemResponse(
            transaction=LoyaltyTransactionResponse.model_validate(tx),
            points_redeemed=req.points,
            discount_amount=discount_amount,
            remaining_points=acc.points_balance,
            appointment_id=appt.id if appt else None,
        )

    @staticmethod
    async def reverse_points_for_refund(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        idempotency_key: Optional[str] = None,
        reason: Optional[str] = None,
        actor_user: Optional[UserSummary] = None,
        auto_commit: bool = True,
    ) -> Optional[LoyaltyTransaction]:
        """Reverses points previously earned on a refunded appointment (idempotent)."""
        earn_tx = (
            await db.execute(
                select(LoyaltyTransaction).where(
                    LoyaltyTransaction.organization_id == organization_id,
                    LoyaltyTransaction.appointment_id == appointment_id,
                    LoyaltyTransaction.tx_type == "earn",
                )
            )
        ).scalar_one_or_none()
        if not earn_tx:
            return None

        acc = await LoyaltyService.get_or_create_account(
            db=db, organization_id=organization_id, customer_id=earn_tx.customer_id, lock_for_update=True
        )
        idem_key = idempotency_key or f"appt_reverse:{appointment_id}"
        existing = (
            await db.execute(
                select(LoyaltyTransaction).where(
                    LoyaltyTransaction.loyalty_account_id == acc.id,
                    LoyaltyTransaction.idempotency_key == idem_key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return existing

        reversible_pts = min(earn_tx.points_delta, acc.points_balance)
        if reversible_pts <= 0:
            return None

        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=earn_tx.branch_id)
        now_utc = datetime.now(timezone.utc)
        mon_val = _round_curr(Decimal(reversible_pts) * rules.point_value_inr)
        tx = LoyaltyTransaction(
            id=generate_uuid(),
            loyalty_account_id=acc.id,
            organization_id=organization_id,
            customer_id=earn_tx.customer_id,
            branch_id=earn_tx.branch_id,
            tx_type="reverse",
            points_delta=-reversible_pts,
            monetary_value=mon_val,
            appointment_id=appointment_id,
            actor_type="user" if actor_user else "system",
            actor_id=actor_user.id if actor_user else None,
            reason=reason or "Loyalty points reversed due to appointment payment refund",
            idempotency_key=idem_key,
            metadata_json={
                "original_earn_tx_id": str(earn_tx.id),
                "unrecovered_points": max(0, earn_tx.points_delta - reversible_pts),
            },
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)
        acc.points_balance -= reversible_pts
        acc.version += 1
        acc.updated_at = now_utc

        if auto_commit:
            await db.commit()
            await db.refresh(tx)
        else:
            await db.flush()
        return tx

    @staticmethod
    async def adjust_points(
        db: AsyncSession,
        organization_id: uuid.UUID,
        customer_id: uuid.UUID,
        req: LoyaltyAdjustRequest,
        actor_user: UserSummary,
    ) -> LoyaltySummaryResponse:
        if req.points_delta == 0:
            raise AppException("INVALID_ADJUSTMENT", "Points adjustment delta cannot be zero.", 400)

        acc = await LoyaltyService.get_or_create_account(
            db=db, organization_id=organization_id, customer_id=customer_id, lock_for_update=True
        )
        if req.idempotency_key:
            existing = (
                await db.execute(
                    select(LoyaltyTransaction).where(
                        LoyaltyTransaction.loyalty_account_id == acc.id,
                        LoyaltyTransaction.idempotency_key == req.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return await LoyaltyService.get_customer_loyalty(
                    db=db, organization_id=organization_id, customer_id=customer_id, branch_id=req.branch_id
                )

        if acc.points_balance + req.points_delta < 0:
            raise AppException(
                "INSUFFICIENT_LOYALTY_POINTS",
                f"Adjustment would result in negative balance (current: {acc.points_balance}).",
                status_code=400,
            )

        rules = await LoyaltyService.get_settings(db=db, organization_id=organization_id, branch_id=req.branch_id)
        now_utc = datetime.now(timezone.utc)
        mon_val = _round_curr(Decimal(abs(req.points_delta)) * rules.point_value_inr)
        tx = LoyaltyTransaction(
            id=generate_uuid(),
            loyalty_account_id=acc.id,
            organization_id=organization_id,
            customer_id=customer_id,
            branch_id=req.branch_id,
            tx_type="adjust",
            points_delta=req.points_delta,
            monetary_value=mon_val,
            actor_type="user",
            actor_id=actor_user.id,
            reason=req.reason.strip(),
            idempotency_key=req.idempotency_key,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)
        acc.points_balance += req.points_delta
        if req.points_delta > 0:
            acc.lifetime_earned += req.points_delta
            acc.tier = _compute_tier(acc.lifetime_earned)
        acc.version += 1
        acc.updated_at = now_utc

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=req.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="loyalty.points_adjusted",
                entity_type="loyalty_accounts",
                entity_id=str(acc.id),
                after_state={"points_delta": req.points_delta, "balance": acc.points_balance, "reason": req.reason},
            )
        )
        await db.commit()
        return await LoyaltyService.get_customer_loyalty(
            db=db, organization_id=organization_id, customer_id=customer_id, branch_id=req.branch_id
        )
