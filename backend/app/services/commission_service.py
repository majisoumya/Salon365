"""Commission Service: Configurable Rules, Immutable Accruals, Reversals, Adjustments & Performance."""

import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import io
import logging
from typing import Dict, List, Optional, Tuple
import uuid

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate, user_scope_key
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.audit import AuditLog
from app.models.commission import CommissionRule, StaffCommission
from app.models.staff import Staff, StaffLeave, StaffSchedule
from app.schemas.auth import UserSummary
from app.schemas.commission import (
    CommissionAdjustmentRequest,
    CommissionRuleCreate,
    CommissionRuleResponse,
    CommissionRuleUpdate,
    CommissionStatusUpdateRequest,
    StaffCommissionResponse,
    StaffCommissionSummaryItem,
    StaffPerformanceMetricItem,
)
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


def _round_curr(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _to_rule_resp(r: CommissionRule) -> CommissionRuleResponse:
    return CommissionRuleResponse(
        id=r.id,
        organization_id=r.organization_id,
        branch_id=r.branch_id,
        staff_id=r.staff_id,
        staff_name=r.staff.display_name if getattr(r, "staff", None) else None,
        service_id=r.service_id,
        service_name=r.service.name if getattr(r, "service", None) else None,
        name=r.name,
        description=r.description,
        rule_type=r.rule_type,
        rate_or_amount=r.rate_or_amount,
        applies_after_discount=r.applies_after_discount,
        exclude_wallet_portion=r.exclude_wallet_portion,
        min_service_price=r.min_service_price,
        effective_from=r.effective_from,
        effective_to=r.effective_to,
        is_active=r.is_active,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _to_comm_resp(c: StaffCommission) -> StaffCommissionResponse:
    return StaffCommissionResponse(
        id=c.id,
        organization_id=c.organization_id,
        branch_id=c.branch_id,
        staff_id=c.staff_id,
        staff_name=c.staff.display_name if getattr(c, "staff", None) else None,
        appointment_id=c.appointment_id,
        appointment_service_id=c.appointment_service_id,
        rule_id=c.rule_id,
        parent_commission_id=c.parent_commission_id,
        entry_type=c.entry_type,
        status=c.status,
        rule_name_snapshot=c.rule_name_snapshot,
        rule_type_snapshot=c.rule_type_snapshot,
        rate_snapshot=c.rate_snapshot,
        gross_service_amount=c.gross_service_amount,
        discount_share=c.discount_share,
        wallet_share=c.wallet_share,
        eligible_base_amount=c.eligible_base_amount,
        commission_amount=c.commission_amount,
        calculation_notes=c.calculation_notes,
        calculation_snapshot=c.calculation_snapshot or {},
        period_month=c.period_month,
        service_completed_at=c.service_completed_at,
        approved_by=c.approved_by,
        approved_at=c.approved_at,
        paid_by=c.paid_by,
        paid_at=c.paid_at,
        payout_date=c.payout_date,
        payout_reference=c.payout_reference,
        created_at=c.created_at,
    )


class CommissionService:
    """Manages commission rules, immutable accruals/reversals/adjustments, and staff performance."""

    @staticmethod
    def _is_manager_scope(user: UserSummary, branch_id: Optional[uuid.UUID] = None) -> bool:
        return (
            user.is_owner
            or user.has_permission("commissions.manage", branch_id=branch_id)
            or user.has_permission("reports.staff", branch_id=branch_id)
        )

    @staticmethod
    async def _resolve_viewing_scope(
        db: AsyncSession,
        user: UserSummary,
        requested_branch_id: Optional[uuid.UUID] = None,
        requested_staff_id: Optional[uuid.UUID] = None,
    ) -> Tuple[Optional[uuid.UUID], Optional[uuid.UUID]]:
        """Enforces self-only access for stylists and branch isolation for managers."""
        if CommissionService._is_manager_scope(user, branch_id=requested_branch_id):
            return requested_branch_id, requested_staff_id

        # Non-manager (e.g., stylist with commissions.view only) -> restricted to own Staff record
        own_staff = (
            await db.execute(
                select(Staff).where(
                    Staff.organization_id == user.organization_id,
                    Staff.user_id == user.id,
                    Staff.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not own_staff:
            raise AppException(
                "STAFF_PROFILE_NOT_LINKED",
                "Your login is not linked to a staff profile for self-service commission access.",
                status_code=403,
            )
        if requested_staff_id and requested_staff_id != own_staff.id:
            raise AppException(
                "PERMISSION_DENIED",
                "Stylists can only view their own commission and performance records.",
                status_code=403,
            )
        if requested_branch_id and requested_branch_id != own_staff.branch_id:
            raise AppException(
                "PERMISSION_DENIED",
                "Access denied for requested branch.",
                status_code=403,
            )
        return own_staff.branch_id, own_staff.id

    # =========================================================================
    # COMMISSION RULES MANAGEMENT
    # =========================================================================

    @staticmethod
    async def list_rules(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
        include_inactive: bool = False,
    ) -> List[CommissionRuleResponse]:
        cache_key = f"commissions:rules:{organization_id}:{branch_id}:{staff_id}:{include_inactive}"

        async def _load() -> List[CommissionRuleResponse]:
            stmt = (
                select(CommissionRule)
                .options(selectinload(CommissionRule.staff), selectinload(CommissionRule.service))
                .where(CommissionRule.organization_id == organization_id)
            )
            if branch_id:
                stmt = stmt.where(or_(CommissionRule.branch_id.is_(None), CommissionRule.branch_id == branch_id))
            if staff_id:
                stmt = stmt.where(CommissionRule.staff_id == staff_id)
            if not include_inactive:
                stmt = stmt.where(CommissionRule.is_active.is_(True))
            rows = (await db.execute(stmt.order_by(CommissionRule.created_at.desc()))).scalars().all()
            return [_to_rule_resp(r) for r in rows]

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def create_rule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: CommissionRuleCreate,
        actor_user: UserSummary,
    ) -> CommissionRuleResponse:
        if not actor_user.has_permission("commissions.manage", branch_id=data.branch_id):
            raise AppException("PERMISSION_DENIED", "Missing commissions.manage permission.", 403)
        if not data.branch_id and not actor_user.is_owner:
            # Verify branch-restricted managers cannot publish org-wide rules
            has_org_wildcard = any(r.branch_id is None for r in actor_user.roles if "*" in (r.permissions or []) or "commissions.manage" in (r.permissions or []))
            if not has_org_wildcard:
                raise AppException(
                    "BRANCH_SCOPE_REQUIRED",
                    "Branch-scoped managers must specify a branch_id when creating commission rules.",
                    status_code=403,
                )

        if data.staff_id:
            st = (
                await db.execute(
                    select(Staff).where(
                        Staff.id == data.staff_id,
                        Staff.organization_id == organization_id,
                        Staff.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if not st:
                raise NotFoundError(f"Staff '{data.staff_id}' not found.")
            if data.branch_id and st.branch_id != data.branch_id:
                raise AppException("BRANCH_SCOPE_MISMATCH", "Staff member belongs to a different branch.", 400)

        now_utc = datetime.now(timezone.utc)
        rule = CommissionRule(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=data.branch_id,
            staff_id=data.staff_id,
            service_id=data.service_id,
            name=data.name.strip(),
            description=data.description.strip() if data.description else None,
            rule_type=data.rule_type,
            rate_or_amount=data.rate_or_amount,
            applies_after_discount=data.applies_after_discount,
            exclude_wallet_portion=data.exclude_wallet_portion,
            min_service_price=data.min_service_price,
            effective_from=data.effective_from,
            effective_to=data.effective_to,
            is_active=data.is_active,
            config={},
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(rule)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=data.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="commission.rule_created",
                entity_type="commission_rules",
                entity_id=str(rule.id),
                after_state={"name": rule.name, "rule_type": rule.rule_type, "rate": str(rule.rate_or_amount)},
            )
        )
        await commit_and_invalidate(db, "commissions:", "reports:")
        await db.refresh(rule)
        return _to_rule_resp(rule)

    @staticmethod
    async def update_rule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        rule_id: uuid.UUID,
        data: CommissionRuleUpdate,
        actor_user: UserSummary,
    ) -> CommissionRuleResponse:
        rule = (
            await db.execute(
                select(CommissionRule)
                .options(selectinload(CommissionRule.staff), selectinload(CommissionRule.service))
                .where(CommissionRule.id == rule_id, CommissionRule.organization_id == organization_id)
            )
        ).scalar_one_or_none()
        if not rule:
            raise NotFoundError(f"Commission rule '{rule_id}' not found.")
        if not actor_user.has_permission("commissions.manage", branch_id=rule.branch_id):
            raise AppException("PERMISSION_DENIED", "Missing permission for this rule's branch.", 403)

        if data.name is not None:
            rule.name = data.name.strip()
        if data.description is not None:
            rule.description = data.description.strip()
        if data.rule_type is not None:
            rule.rule_type = data.rule_type
        if data.rate_or_amount is not None:
            if (data.rule_type or rule.rule_type) == "percent_of_service" and data.rate_or_amount > Decimal("100"):
                raise AppException("INVALID_RATE", "Percentage commission rate cannot exceed 100%.", 400)
            rule.rate_or_amount = data.rate_or_amount
        if data.applies_after_discount is not None:
            rule.applies_after_discount = data.applies_after_discount
        if data.exclude_wallet_portion is not None:
            rule.exclude_wallet_portion = data.exclude_wallet_portion
        if data.min_service_price is not None:
            rule.min_service_price = data.min_service_price
        if data.effective_from is not None:
            rule.effective_from = data.effective_from
        if data.effective_to is not None:
            rule.effective_to = data.effective_to
        if data.is_active is not None:
            rule.is_active = data.is_active

        rule.updated_at = datetime.now(timezone.utc)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=rule.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="commission.rule_updated",
                entity_type="commission_rules",
                entity_id=str(rule.id),
                after_state={"name": rule.name, "rate": str(rule.rate_or_amount), "is_active": rule.is_active},
            )
        )
        await commit_and_invalidate(db, "commissions:", "reports:")
        await db.refresh(rule)
        return _to_rule_resp(rule)

    # =========================================================================
    # ELIGIBLE RULE RESOLUTION & ACCRUAL MATH
    # =========================================================================

    @staticmethod
    def _rank_rule(
        rule: CommissionRule,
        *,
        branch_id: uuid.UUID,
        staff_id: uuid.UUID,
        service_id: uuid.UUID,
        staff_default_rule_id: Optional[uuid.UUID],
    ) -> Optional[Tuple[int, int]]:
        """Returns specificity rank tuple or None if incompatible."""
        if rule.branch_id and rule.branch_id != branch_id:
            return None
        if rule.staff_id and rule.staff_id != staff_id:
            return None
        if rule.service_id and rule.service_id != service_id:
            return None

        branch_bonus = 1 if rule.branch_id == branch_id else 0
        if rule.staff_id == staff_id and rule.service_id == service_id:
            return (5, branch_bonus)
        if rule.staff_id == staff_id and rule.service_id is None:
            return (4, branch_bonus)
        if staff_default_rule_id and rule.id == staff_default_rule_id:
            return (3, branch_bonus)
        if rule.staff_id is None and rule.service_id == service_id:
            return (2, branch_bonus)
        if rule.branch_id == branch_id:
            return (1, 1)
        return (0, 0)

    @staticmethod
    def calculate_line_commission(
        *,
        rule: CommissionRule,
        gross_price: Decimal,
        discount_share: Decimal,
        wallet_share: Decimal,
    ) -> Tuple[Decimal, Decimal]:
        """Returns (eligible_base, commission_amount) respecting discount, wallet & minimum rules."""
        eligible_base = gross_price
        if rule.applies_after_discount:
            eligible_base = max(Decimal("0.00"), eligible_base - discount_share)
        if rule.exclude_wallet_portion:
            eligible_base = max(Decimal("0.00"), eligible_base - wallet_share)

        if rule.min_service_price is not None and eligible_base < rule.min_service_price:
            return eligible_base, Decimal("0.00")

        if rule.rule_type == "percent_of_service":
            comm = _round_curr((eligible_base * rule.rate_or_amount) / Decimal("100.00"))
        else:
            # Fixed commission does not exceed zeroed complimentary services when discount applies
            if rule.applies_after_discount and eligible_base <= Decimal("0.00"):
                comm = Decimal("0.00")
            else:
                comm = _round_curr(rule.rate_or_amount)
        return _round_curr(eligible_base), comm

    @staticmethod
    async def accrue_for_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        auto_commit: bool = True,
    ) -> List[StaffCommissionResponse]:
        """Idempotently accrues staff commissions for eligible completed & settled appointment service lines."""
        appt = (
            await db.execute(
                select(Appointment)
                .options(selectinload(Appointment.services))
                .where(Appointment.id == appointment_id, Appointment.organization_id == organization_id)
            )
        ).scalar_one_or_none()
        if not appt or appt.status != "completed":
            return []

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=appt.branch_id
        )
        if not bool(settings.get("commissions.enabled", True)):
            return []
        require_settled = bool(settings.get("commissions.require_payment_settled", True))
        if require_settled and (appt.balance_due or Decimal("0.00")) > Decimal("0.00"):
            return []

        completed_at = appt.completed_at or datetime.now(timezone.utc)
        on_date = completed_at.date()
        period_month = completed_at.strftime("%Y-%m")

        active_rules = (
            await db.execute(
                select(CommissionRule).where(
                    CommissionRule.organization_id == organization_id,
                    CommissionRule.is_active.is_(True),
                    or_(CommissionRule.branch_id.is_(None), CommissionRule.branch_id == appt.branch_id),
                )
            )
        ).scalars().all()
        valid_rules = [
            r
            for r in active_rules
            if (not r.effective_from or on_date >= r.effective_from)
            and (not r.effective_to or on_date <= r.effective_to)
        ]
        if not valid_rules:
            return []

        lines = [l for l in appt.services if l.status == "completed"]
        if not lines:
            return []

        total_gross = sum((l.price or Decimal("0.00")) for l in appt.services)
        disc_total = appt.discount_total or Decimal("0.00")
        wallet_total = appt.wallet_applied or Decimal("0.00")

        accrued_rows: List[StaffCommission] = []
        for line in lines:
            idem_key = f"accrue:{line.id}"
            existing = (
                await db.execute(
                    select(StaffCommission).where(
                        StaffCommission.organization_id == organization_id,
                        StaffCommission.idempotency_key == idem_key,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                accrued_rows.append(existing)
                continue

            staff_row = (
                await db.execute(select(Staff).where(Staff.id == line.staff_id))
            ).scalar_one_or_none()
            staff_rule_id = staff_row.commission_rule_id if staff_row else None

            ranked: List[Tuple[Tuple[int, int], CommissionRule]] = []
            for r in valid_rules:
                rk = CommissionService._rank_rule(
                    r,
                    branch_id=appt.branch_id,
                    staff_id=line.staff_id,
                    service_id=line.service_id,
                    staff_default_rule_id=staff_rule_id,
                )
                if rk is not None:
                    ranked.append((rk, r))
            if not ranked:
                continue

            ranked.sort(key=lambda pair: (pair[0][0], pair[0][1], pair[1].created_at), reverse=True)
            chosen_rule = ranked[0][1]

            gross = _round_curr(line.price or Decimal("0.00"))
            ratio = (gross / total_gross) if total_gross > Decimal("0.00") else Decimal("0.00")
            disc_share = _round_curr(disc_total * ratio)
            wallet_share = _round_curr(wallet_total * ratio)

            eligible_base, comm_amt = CommissionService.calculate_line_commission(
                rule=chosen_rule,
                gross_price=gross,
                discount_share=disc_share,
                wallet_share=wallet_share,
            )
            if comm_amt <= Decimal("0.00"):
                continue

            now_utc = datetime.now(timezone.utc)
            row = StaffCommission(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=appt.branch_id,
                staff_id=line.staff_id,
                appointment_id=appt.id,
                appointment_service_id=line.id,
                rule_id=chosen_rule.id,
                entry_type="accrual",
                status="accrued",
                rule_name_snapshot=chosen_rule.name,
                rule_type_snapshot=chosen_rule.rule_type,
                rate_snapshot=chosen_rule.rate_or_amount,
                gross_service_amount=gross,
                discount_share=disc_share,
                wallet_share=wallet_share,
                eligible_base_amount=eligible_base,
                commission_amount=comm_amt,
                calculation_notes=(
                    f"{chosen_rule.rule_type}: rate={chosen_rule.rate_or_amount} "
                    f"on base ₹{eligible_base} (gross ₹{gross}, disc -₹{disc_share}, wallet ₹{wallet_share})"
                ),
                calculation_snapshot={
                    "gross_price": str(gross),
                    "discount_share": str(disc_share),
                    "wallet_share": str(wallet_share),
                    "applies_after_discount": chosen_rule.applies_after_discount,
                    "exclude_wallet_portion": chosen_rule.exclude_wallet_portion,
                    "eligible_base": str(eligible_base),
                    "balance_due_at_accrual": str(appt.balance_due),
                },
                period_month=period_month,
                service_completed_at=completed_at,
                idempotency_key=idem_key,
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.add(row)
            accrued_rows.append(row)

        if accrued_rows:
            if auto_commit:
                await commit_and_invalidate(db, "commissions:", "reports:")
            else:
                await db.flush()
        return [_to_comm_resp(r) for r in accrued_rows]

    # =========================================================================
    # REVERSALS ON REFUND / CANCELLATION & MANUAL ADJUSTMENTS
    # =========================================================================

    @staticmethod
    async def reverse_for_appointment_refund(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
        reference_id: str,
        refund_amount: Optional[Decimal] = None,
        reason: str = "Appointment refunded/cancelled after completion",
        actor_user: Optional[UserSummary] = None,
        auto_commit: bool = True,
    ) -> List[StaffCommissionResponse]:
        """Appends idempotent reversal rows against accrued commissions without rewriting historic values."""
        appt = (
            await db.execute(
                select(Appointment).where(
                    Appointment.id == appointment_id,
                    Appointment.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not appt:
            return []

        accruals = (
            await db.execute(
                select(StaffCommission).where(
                    StaffCommission.organization_id == organization_id,
                    StaffCommission.appointment_id == appointment_id,
                    StaffCommission.entry_type == "accrual",
                )
            )
        ).scalars().all()
        if not accruals:
            return []

        grand_total = max(appt.grand_total or Decimal("0.00"), Decimal("0.01"))
        refund_ratio = (
            min(Decimal("1.00"), (refund_amount / grand_total))
            if refund_amount is not None
            else Decimal("1.00")
        )

        now_utc = datetime.now(timezone.utc)
        reversals: List[StaffCommission] = []
        for orig in accruals:
            idem_key = f"reverse:{orig.id}:{reference_id}"
            existing_rev = (
                await db.execute(
                    select(StaffCommission).where(
                        StaffCommission.organization_id == organization_id,
                        StaffCommission.idempotency_key == idem_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_rev:
                reversals.append(existing_rev)
                continue

            prior_revs = (
                await db.execute(
                    select(StaffCommission).where(
                        StaffCommission.organization_id == organization_id,
                        StaffCommission.parent_commission_id == orig.id,
                        StaffCommission.entry_type == "reversal",
                    )
                )
            ).scalars().all()
            already_rev = sum((abs(r.commission_amount) for r in prior_revs), Decimal("0.00"))
            remaining_reversible = max(Decimal("0.00"), orig.commission_amount - already_rev)
            if remaining_reversible <= Decimal("0.00"):
                continue

            rev_delta = min(remaining_reversible, _round_curr(orig.commission_amount * refund_ratio))
            if rev_delta <= Decimal("0.00"):
                continue

            rev_row = StaffCommission(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=orig.branch_id,
                staff_id=orig.staff_id,
                appointment_id=orig.appointment_id,
                appointment_service_id=orig.appointment_service_id,
                rule_id=orig.rule_id,
                parent_commission_id=orig.id,
                entry_type="reversal",
                status="approved" if orig.status in ("approved", "paid") else "accrued",
                rule_name_snapshot=orig.rule_name_snapshot,
                rule_type_snapshot=orig.rule_type_snapshot,
                rate_snapshot=orig.rate_snapshot,
                gross_service_amount=orig.gross_service_amount,
                discount_share=orig.discount_share,
                wallet_share=orig.wallet_share,
                eligible_base_amount=orig.eligible_base_amount,
                commission_amount=-rev_delta,
                calculation_notes=reason,
                calculation_snapshot={
                    "refund_ratio": str(refund_ratio),
                    "original_commission_id": str(orig.id),
                    "reference_id": reference_id,
                },
                period_month=now_utc.strftime("%Y-%m"),
                service_completed_at=orig.service_completed_at,
                created_by=actor_user.id if actor_user else None,
                idempotency_key=idem_key,
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.add(rev_row)
            reversals.append(rev_row)

            # Mark unpaid/unapproved full reversals cleanly without modifying orig.commission_amount
            if orig.status == "accrued" and (already_rev + rev_delta) >= orig.commission_amount:
                orig.status = "reversed"
                orig.updated_at = now_utc

        if reversals:
            db.add(
                AuditLog(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=appt.branch_id,
                    actor_type="user" if actor_user else "system",
                    actor_id=str(actor_user.id) if actor_user else None,
                    action="commission.reversed_on_refund",
                    entity_type="appointments",
                    entity_id=str(appointment_id),
                    after_state={"reversals_count": len(reversals), "reason": reason},
                )
            )
            if auto_commit:
                await commit_and_invalidate(db, "commissions:", "reports:")
            else:
                await db.flush()
        return [_to_comm_resp(r) for r in reversals]

    @staticmethod
    async def create_adjustment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        req: CommissionAdjustmentRequest,
        actor_user: UserSummary,
    ) -> StaffCommissionResponse:
        staff = (
            await db.execute(
                select(Staff).where(
                    Staff.id == req.staff_id,
                    Staff.organization_id == organization_id,
                    Staff.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not staff:
            raise NotFoundError(f"Staff '{req.staff_id}' not found.")

        target_branch = req.branch_id or staff.branch_id
        if target_branch != staff.branch_id:
            raise AppException("BRANCH_SCOPE_MISMATCH", "Staff belongs to a different branch.", 400)
        if not actor_user.has_permission("commissions.manage", branch_id=target_branch):
            raise AppException("PERMISSION_DENIED", "Missing commissions.manage permission for branch.", 403)

        if req.idempotency_key:
            existing = (
                await db.execute(
                    select(StaffCommission).where(
                        StaffCommission.organization_id == organization_id,
                        StaffCommission.idempotency_key == req.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return _to_comm_resp(existing)

        parent: Optional[StaffCommission] = None
        if req.parent_commission_id:
            parent = (
                await db.execute(
                    select(StaffCommission).where(
                        StaffCommission.id == req.parent_commission_id,
                        StaffCommission.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if not parent or parent.staff_id != staff.id:
                raise NotFoundError("Referenced parent commission entry not found for staff.")

        now_utc = datetime.now(timezone.utc)
        row = StaffCommission(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=target_branch,
            staff_id=staff.id,
            appointment_id=parent.appointment_id if parent else None,
            appointment_service_id=parent.appointment_service_id if parent else None,
            parent_commission_id=parent.id if parent else None,
            entry_type="adjustment",
            status="accrued",
            rule_name_snapshot="Manual Commission Adjustment",
            rule_type_snapshot="manual_adjustment",
            rate_snapshot=Decimal("0.00"),
            gross_service_amount=parent.gross_service_amount if parent else Decimal("0.00"),
            discount_share=Decimal("0.00"),
            wallet_share=Decimal("0.00"),
            eligible_base_amount=Decimal("0.00"),
            commission_amount=_round_curr(req.amount),
            calculation_notes=req.reason.strip(),
            calculation_snapshot={"manual_reason": req.reason.strip(), "actor_id": str(actor_user.id)},
            period_month=req.period_month or now_utc.strftime("%Y-%m"),
            created_by=actor_user.id,
            idempotency_key=req.idempotency_key,
            staff=staff,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(row)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=target_branch,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="commission.adjustment_created",
                entity_type="staff_commissions",
                entity_id=str(row.id),
                after_state={"staff_id": str(staff.id), "amount": str(row.commission_amount), "reason": req.reason},
            )
        )
        await commit_and_invalidate(db, "commissions:", "reports:")
        return _to_comm_resp(row)

    @staticmethod
    async def update_commission_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
        commission_id: uuid.UUID,
        req: CommissionStatusUpdateRequest,
        actor_user: UserSummary,
    ) -> StaffCommissionResponse:
        row = (
            await db.execute(
                select(StaffCommission)
                .options(selectinload(StaffCommission.staff))
                .where(StaffCommission.id == commission_id, StaffCommission.organization_id == organization_id)
            )
        ).scalar_one_or_none()
        if not row:
            raise NotFoundError(f"Commission entry '{commission_id}' not found.")
        if not actor_user.has_permission("commissions.manage", branch_id=row.branch_id):
            raise AppException("PERMISSION_DENIED", "Missing commissions.manage permission for branch.", 403)

        if row.status in ("reversed", "voided", "paid"):
            raise AppException("INVALID_COMMISSION_TRANSITION", f"Entry in '{row.status}' state cannot transition.", 400)
        if req.status == "paid" and row.status != "approved":
            raise AppException("APPROVAL_REQUIRED", "Commission must be approved before marking paid.", 400)
        if req.status == "approved" and row.status != "accrued":
            raise AppException("INVALID_COMMISSION_TRANSITION", "Only accrued entries can be approved.", 400)

        now_utc = datetime.now(timezone.utc)
        old_status = row.status
        row.status = req.status
        row.updated_at = now_utc

        if req.status == "approved":
            row.approved_by = actor_user.id
            row.approved_at = now_utc
        elif req.status == "paid":
            row.paid_by = actor_user.id
            row.paid_at = now_utc
            row.payout_date = req.payout_date or now_utc.date()
            row.payout_reference = req.payout_reference.strip() if req.payout_reference else None
        elif req.status == "voided" and req.reason:
            row.calculation_notes = f"{row.calculation_notes or ''} | Voided: {req.reason.strip()}".strip(" |")

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=row.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action=f"commission.status_{req.status}",
                entity_type="staff_commissions",
                entity_id=str(row.id),
                before_state={"status": old_status},
                after_state={"status": req.status, "payout_reference": row.payout_reference},
            )
        )
        await commit_and_invalidate(db, "commissions:", "reports:")
        return _to_comm_resp(row)

    # =========================================================================
    # QUERIES, SUMMARIES, CSV EXPORT & STAFF PERFORMANCE REPORT
    # =========================================================================

    @staticmethod
    async def list_commissions(
        db: AsyncSession,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
        period_month: Optional[str] = None,
        status_filter: Optional[str] = None,
        limit: int = 200,
    ) -> List[StaffCommissionResponse]:
        eff_branch, eff_staff = await CommissionService._resolve_viewing_scope(
            db=db, user=user, requested_branch_id=branch_id, requested_staff_id=staff_id
        )
        cache_key = (
            f"commissions:list:{user.organization_id}:{user_scope_key(user)}:"
            f"{eff_branch}:{eff_staff}:{period_month}:{status_filter}:{limit}"
        )

        async def _load() -> List[StaffCommissionResponse]:
            stmt = (
                select(StaffCommission)
                .options(selectinload(StaffCommission.staff))
                .where(StaffCommission.organization_id == user.organization_id)
            )
            if eff_branch:
                stmt = stmt.where(StaffCommission.branch_id == eff_branch)
            if eff_staff:
                stmt = stmt.where(StaffCommission.staff_id == eff_staff)
            if period_month:
                stmt = stmt.where(StaffCommission.period_month == period_month)
            if status_filter:
                stmt = stmt.where(StaffCommission.status == status_filter)

            rows = (await db.execute(stmt.order_by(desc(StaffCommission.created_at)).limit(limit))).scalars().all()
            return [_to_comm_resp(r) for r in rows]

        return await cached_fetch(db, cache_key, 20.0, _load)

    @staticmethod
    async def get_commission_summaries(
        db: AsyncSession,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
        period_month: Optional[str] = None,
    ) -> List[StaffCommissionSummaryItem]:
        rows = await CommissionService.list_commissions(
            db=db,
            user=user,
            branch_id=branch_id,
            staff_id=staff_id,
            period_month=period_month,
            limit=2000,
        )
        grouped: Dict[uuid.UUID, StaffCommissionSummaryItem] = {}
        for r in rows:
            item = grouped.get(r.staff_id)
            if not item:
                item = StaffCommissionSummaryItem(
                    staff_id=r.staff_id,
                    staff_name=r.staff_name or "Stylist",
                    branch_id=r.branch_id,
                )
                grouped[r.staff_id] = item
            item.entries_count += 1
            if r.entry_type == "reversal":
                item.reversed_amount += r.commission_amount
            elif r.entry_type == "adjustment":
                item.adjustment_amount += r.commission_amount
            if r.status == "accrued":
                item.accrued_amount += r.commission_amount
            elif r.status == "approved":
                item.approved_amount += r.commission_amount
            elif r.status == "paid":
                item.paid_amount += r.commission_amount
            if r.status not in ("reversed", "voided") or r.entry_type == "reversal":
                # Net payroll obligation counts active accruals, reversals against approved/paid, and adjustments
                if r.status != "reversed" and r.status != "voided":
                    item.net_commission += r.commission_amount
        return list(grouped.values())

    @staticmethod
    async def export_commissions_csv(
        db: AsyncSession,
        user: UserSummary,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
        period_month: Optional[str] = None,
    ) -> str:
        if not CommissionService._is_manager_scope(user, branch_id=branch_id) and not user.has_permission("reports.finance", branch_id=branch_id):
            # Allow staff with commissions.view to export only their own statement
            pass
        rows = await CommissionService.list_commissions(
            db=db, user=user, branch_id=branch_id, staff_id=staff_id, period_month=period_month, limit=5000
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "commission_id",
            "period_month",
            "staff_name",
            "entry_type",
            "status",
            "rule_name",
            "rule_type",
            "rate",
            "gross_service_amount",
            "discount_share",
            "wallet_share",
            "eligible_base_amount",
            "commission_amount",
            "payout_date",
            "payout_reference",
            "notes",
            "created_at",
        ])
        for r in rows:
            writer.writerow([
                str(r.id),
                r.period_month,
                r.staff_name or "",
                r.entry_type,
                r.status,
                r.rule_name_snapshot,
                r.rule_type_snapshot,
                str(r.rate_snapshot),
                str(r.gross_service_amount),
                str(r.discount_share),
                str(r.wallet_share),
                str(r.eligible_base_amount),
                str(r.commission_amount),
                str(r.payout_date or ""),
                r.payout_reference or "",
                r.calculation_notes or "",
                r.created_at.isoformat(),
            ])
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=user.organization_id,
                branch_id=branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="commissions.exported_csv",
                entity_type="staff_commissions",
                entity_id=period_month or "all",
                after_state={"rows_exported": len(rows)},
            )
        )
        await commit_and_invalidate(db, "commissions:", "reports:")
        return buf.getvalue()

    @staticmethod
    async def get_staff_performance(
        db: AsyncSession,
        user: UserSummary,
        from_date: date,
        to_date: date,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> List[StaffPerformanceMetricItem]:
        """Computes completed appointments, net attributed revenue, utilisation, cancellation rate & net commissions."""
        if to_date < from_date:
            raise AppException("INVALID_DATE_RANGE", "to_date cannot precede from_date.", 400)

        eff_branch, eff_staff = await CommissionService._resolve_viewing_scope(
            db=db, user=user, requested_branch_id=branch_id, requested_staff_id=staff_id
        )
        cache_key = (
            f"reports:staff_perf:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{eff_branch}:{eff_staff}"
        )

        async def _load() -> List[StaffPerformanceMetricItem]:
            return await CommissionService._compute_staff_performance(
                db=db,
                user=user,
                from_date=from_date,
                to_date=to_date,
                eff_branch=eff_branch,
                eff_staff=eff_staff,
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_staff_performance(
        db: AsyncSession,
        user: UserSummary,
        from_date: date,
        to_date: date,
        eff_branch: Optional[uuid.UUID],
        eff_staff: Optional[uuid.UUID],
    ) -> List[StaffPerformanceMetricItem]:

        staff_stmt = select(Staff).where(
            Staff.organization_id == user.organization_id,
            Staff.deleted_at.is_(None),
            Staff.is_active.is_(True),
        )
        if eff_branch:
            staff_stmt = staff_stmt.where(Staff.branch_id == eff_branch)
        if eff_staff:
            staff_stmt = staff_stmt.where(Staff.id == eff_staff)
        staff_members = (await db.execute(staff_stmt.order_by(Staff.display_name.asc()))).scalars().all()
        if not staff_members:
            return []

        start_dt = datetime.combine(from_date, datetime.min.time(), tzinfo=timezone.utc)
        end_dt = datetime.combine(to_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        staff_ids = [s.id for s in staff_members]

        svc_lines = (
            await db.execute(
                select(DBAppointmentService)
                .options(selectinload(DBAppointmentService.appointment).selectinload(Appointment.services))
                .where(
                    DBAppointmentService.staff_id.in_(staff_ids),
                    DBAppointmentService.starts_at >= start_dt,
                    DBAppointmentService.starts_at < end_dt,
                )
            )
        ).scalars().all()

        comm_rows = (
            await db.execute(
                select(StaffCommission).where(
                    StaffCommission.organization_id == user.organization_id,
                    StaffCommission.staff_id.in_(staff_ids),
                    StaffCommission.created_at >= start_dt,
                    StaffCommission.created_at < end_dt,
                )
            )
        ).scalars().all()

        sched_rows = (
            await db.execute(
                select(StaffSchedule).where(StaffSchedule.staff_id.in_(staff_ids))
            )
        ).scalars().all()
        leave_rows = (
            await db.execute(
                select(StaffLeave).where(
                    StaffLeave.staff_id.in_(staff_ids),
                    StaffLeave.status == "approved",
                    StaffLeave.end_time > start_dt,
                    StaffLeave.start_time < end_dt,
                )
            )
        ).scalars().all()

        results: List[StaffPerformanceMetricItem] = []
        for s in staff_members:
            s_lines = [l for l in svc_lines if l.staff_id == s.id]
            comp_lines = [l for l in s_lines if l.status == "completed"]
            canc_lines = [l for l in s_lines if l.status in ("cancelled", "no_show")]
            comp_appts = {l.appointment_id for l in comp_lines if l.appointment_id}
            cust_ids = {l.appointment.customer_id for l in comp_lines if l.appointment}

            # Net attributed revenue = line.price minus proportional appointment discount
            rev_total = Decimal("0.00")
            booked_min = 0
            for l in comp_lines:
                booked_min += int(l.duration_min or 0)
                gross = l.price or Decimal("0.00")
                disc_share = Decimal("0.00")
                if l.appointment and (l.appointment.discount_total or Decimal("0.00")) > Decimal("0.00"):
                    appt_gross = sum((x.price or Decimal("0.00")) for x in l.appointment.services)
                    if appt_gross > Decimal("0.00"):
                        disc_share = _round_curr(l.appointment.discount_total * (gross / appt_gross))
                rev_total += max(Decimal("0.00"), gross - disc_share)

            # Scheduled working minutes across [from_date, to_date] minus break & leave minutes
            s_scheds = [sc for sc in sched_rows if sc.staff_id == s.id]
            sched_min = 0
            cur_d = from_date
            while cur_d <= to_date:
                wd = cur_d.weekday()
                work_m = 0
                brk_m = 0
                for sc in s_scheds:
                    if sc.weekday != wd or sc.valid_from > cur_d or (sc.valid_to and sc.valid_to < cur_d):
                        continue
                    mins = int(
                        (
                            datetime.combine(cur_d, sc.end_time) - datetime.combine(cur_d, sc.start_time)
                        ).total_seconds()
                        // 60
                    )
                    if sc.kind == "work":
                        work_m += max(0, mins)
                    elif sc.kind == "break":
                        brk_m += max(0, mins)
                sched_min += max(0, work_m - brk_m)
                cur_d += timedelta(days=1)

            for lv in [lv for lv in leave_rows if lv.staff_id == s.id]:
                ov_start = max(lv.start_time, start_dt)
                ov_end = min(lv.end_time, end_dt)
                if ov_end > ov_start:
                    sched_min = max(0, sched_min - int((ov_end - ov_start).total_seconds() // 60))

            # Repeat customer check within 60 days prior to period start
            repeat_cnt = 0
            if cust_ids:
                prior_start = start_dt - timedelta(days=60)
                prior_custs = set(
                    (
                        await db.execute(
                            select(Appointment.customer_id).where(
                                Appointment.organization_id == user.organization_id,
                                Appointment.customer_id.in_(list(cust_ids)),
                                Appointment.status == "completed",
                                Appointment.start_at >= prior_start,
                                Appointment.start_at < start_dt,
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                repeat_cnt = len(prior_custs)

            s_comms = [c for c in comm_rows if c.staff_id == s.id and c.status not in ("reversed", "voided")]
            pending_c = sum((c.commission_amount for c in s_comms if c.status == "accrued"), Decimal("0.00"))
            app_c = sum((c.commission_amount for c in s_comms if c.status == "approved"), Decimal("0.00"))
            paid_c = sum((c.commission_amount for c in s_comms if c.status == "paid"), Decimal("0.00"))
            net_c = pending_c + app_c + paid_c

            total_l = len(s_lines)
            avg_ticket = _round_curr(rev_total / Decimal(len(comp_appts))) if comp_appts else Decimal("0.00")
            util_pct = round((booked_min / sched_min) * 100.0, 2) if sched_min > 0 else 0.0
            canc_rate = round((len(canc_lines) / total_l) * 100.0, 2) if total_l > 0 else 0.0
            rep_rate = round((repeat_cnt / len(cust_ids)) * 100.0, 2) if cust_ids else 0.0

            results.append(
                StaffPerformanceMetricItem(
                    staff_id=s.id,
                    staff_name=s.display_name,
                    designation=s.designation,
                    branch_id=s.branch_id,
                    completed_appointments=len(comp_appts),
                    completed_service_lines=len(comp_lines),
                    cancelled_or_noshow_lines=len(canc_lines),
                    total_lines=total_l,
                    cancellation_noshow_rate_pct=canc_rate,
                    revenue_attributed=_round_curr(rev_total),
                    average_ticket=avg_ticket,
                    booked_minutes=booked_min,
                    scheduled_minutes=sched_min,
                    utilisation_pct=util_pct,
                    repeat_customers_count=repeat_cnt,
                    repeat_rate_pct=rep_rate,
                    net_commission=_round_curr(net_c),
                    pending_approval_commission=_round_curr(pending_c),
                    approved_unpaid_commission=_round_curr(app_c),
                    paid_commission=_round_curr(paid_c),
                )
            )
        return results
