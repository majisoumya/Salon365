"""Pricing Engine: Dynamic Quote Calculation, Rule Evaluation & Immutability Snapshots.

Features:
- Base service pricing with branch overrides.
- Off-peak discount rule matching (weekdays, time windows, service scopes).
- Urgent/surge pricing evaluation (short-notice thresholds).
- Priority disambiguation and non-stackable conflict prevention.
- Advance deposit calculation (percentage or fixed per service).
- Comprehensive immutable pricing snapshot generation for auditability.
"""

import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch
from app.core.errors import AppException, NotFoundError
from app.models.catalog import BranchService, Service
from app.models.pricing import PricingRule
from app.models.staff import Staff
from app.models.tenancy import Branch
from app.schemas.pricing import (
    AppliedRuleSummary,
    PricingQuote,
    PricingRuleCreate,
    PricingRuleResponse,
    PricingRuleUpdate,
    QuoteLineItem,
    QuoteRequest,
)

logger = logging.getLogger(__name__)


def round_curr(amount: Decimal) -> Decimal:
    """Rounds currency amounts to 2 decimal places using standard half-up rounding."""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PricingService:
    """Core pricing and quotation calculation service."""

    @staticmethod
    async def calculate_quote(
        db: AsyncSession,
        organization_id: uuid.UUID,
        request: QuoteRequest,
    ) -> PricingQuote:
        """
        Calculates a real-time booking quote, evaluating:
        1. Base service catalog prices.
        2. Configurable Off-Peak discounts with priority ranking.
        3. Configurable Urgent/Surge pricing based on notice hours.
        4. Advance deposit requirements.
        5. Produces an immutable pricing_snapshot.
        """
        now_utc = request.as_of or datetime.now(timezone.utc)

        # 1. Fetch Branch & Timezone (30s TTL cached for real DB sessions)
        async def _load_branch():
            branch_res = await db.execute(
                select(Branch).where(
                    Branch.id == request.branch_id,
                    Branch.organization_id == organization_id,
                    Branch.is_active == True,
                )
            )
            br = branch_res.scalar_one_or_none()
            if not br:
                raise NotFoundError(f"Branch '{request.branch_id}' not found or inactive.")
            return SimpleNamespace(name=br.name, timezone=br.timezone)

        branch = await cached_fetch(
            db, f"pricing:branch:{organization_id}:{request.branch_id}", 30.0, _load_branch
        )

        try:
            tz = ZoneInfo(branch.timezone or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")

        # 2. Process Service Line Items & Base Subtotal
        subtotal = Decimal("0.00")
        fixed_advance_total = Decimal("0.00")
        percent_advance_raw = Decimal("0.00")
        line_items: List[QuoteLineItem] = []
        earliest_start: Optional[datetime] = None
        service_ids_in_quote: List[str] = []

        for item in request.services:
            async def _load_bs(svc_id=item.service_id):
                bs_res = await db.execute(
                    select(BranchService)
                    .options(selectinload(BranchService.service))
                    .where(
                        BranchService.branch_id == request.branch_id,
                        BranchService.service_id == svc_id,
                        BranchService.is_active == True,
                    )
                )
                bs_row = bs_res.scalar_one_or_none()
                if not bs_row or not bs_row.service.is_active:
                    raise NotFoundError(f"Service with ID '{svc_id}' is not active at this branch.")
                return SimpleNamespace(
                    base_price=bs_row.base_price or getattr(bs_row.service, "default_price", Decimal("0.00")),
                    duration_min=bs_row.duration_min or bs_row.service.default_duration_min,
                    advance_type=bs_row.advance_type,
                    advance_value=bs_row.advance_value,
                    service_name=bs_row.service.name,
                )

            bs_info = await cached_fetch(
                db, f"pricing:bs:{request.branch_id}:{item.service_id}", 30.0, _load_bs
            )

            base_price = bs_info.base_price
            duration_min = bs_info.duration_min

            # Calculate advance requirement for this service line
            line_advance = Decimal("0.00")
            if bs_info.advance_type == "fixed" and bs_info.advance_value:
                line_advance = min(bs_info.advance_value, base_price)
                fixed_advance_total += line_advance
            elif bs_info.advance_type == "percent" and bs_info.advance_value:
                line_advance = round_curr((base_price * bs_info.advance_value) / Decimal("100.00"))
                percent_advance_raw += line_advance

            staff_name: Optional[str] = None
            if item.staff_id:
                async def _load_staff_name(st_id=item.staff_id):
                    st_res = await db.execute(select(Staff).where(Staff.id == st_id))
                    st = st_res.scalar_one_or_none()
                    return st.display_name if st else None

                staff_name = await cached_fetch(
                    db, f"pricing:staff_name:{item.staff_id}", 30.0, _load_staff_name
                )

            subtotal += base_price
            service_ids_in_quote.append(str(item.service_id))

            if earliest_start is None or item.starts_at < earliest_start:
                earliest_start = item.starts_at

            line_items.append(
                QuoteLineItem(
                    service_id=item.service_id,
                    service_name=bs_info.service_name,
                    staff_id=item.staff_id,
                    staff_name=staff_name,
                    base_price=round_curr(base_price),
                    duration_min=duration_min,
                    advance_required=round_curr(line_advance),
                )
            )

        if not earliest_start:
            earliest_start = now_utc

        # 3. Determine Local Date & Time for Rule Matching
        local_start = earliest_start.astimezone(tz)
        target_date = local_start.date()
        target_weekday = target_date.weekday()
        target_time = local_start.time()

        notice_hours = Decimal(
            max(0.0, (earliest_start - now_utc).total_seconds() / 3600.0)
        )

        # 4. Fetch Active Pricing Rules (Branch-specific + Org-wide, 30s TTL cached)
        async def _load_rules():
            rules_query = (
                select(PricingRule)
                .where(
                    PricingRule.organization_id == organization_id,
                    or_(
                        PricingRule.branch_id.is_(None),
                        PricingRule.branch_id == request.branch_id,
                    ),
                    PricingRule.is_active == True,
                )
                .order_by(PricingRule.priority.desc(), PricingRule.created_at.asc())
            )
            rules_res = await db.execute(rules_query)
            return [
                SimpleNamespace(
                    id=r.id,
                    name=r.name,
                    rule_type=r.rule_type,
                    description=r.description,
                    conditions=dict(r.conditions or {}),
                    adjustment_type=r.adjustment_type,
                    adjustment_value=r.adjustment_value,
                    max_adjustment=r.max_adjustment,
                    stackable=r.stackable,
                    valid_from=r.valid_from,
                    valid_to=r.valid_to,
                )
                for r in rules_res.scalars().all()
            ]

        all_rules = await cached_fetch(
            db, f"pricing:rules:{organization_id}:{request.branch_id}", 30.0, _load_rules
        )

        # Filter by valid date ranges
        active_rules: List[PricingRule] = []
        for r in all_rules:
            if r.valid_from and target_date < r.valid_from:
                continue
            if r.valid_to and target_date > r.valid_to:
                continue
            active_rules.append(r)

        discount_total = Decimal("0.00")
        surge_total = Decimal("0.00")
        applied_rules: List[AppliedRuleSummary] = []

        # 5. Evaluate Off-Peak Discounts
        off_peak_rules = [r for r in active_rules if r.rule_type == "off_peak_discount"]
        has_applied_off_peak = False

        for rule in off_peak_rules:
            if has_applied_off_peak and not rule.stackable:
                continue

            cond = rule.conditions or {}

            # Weekday condition (e.g. [1, 2] for Tue, Wed)
            if "weekdays" in cond and cond["weekdays"]:
                if target_weekday not in cond["weekdays"]:
                    continue

            # Time windows condition (e.g. [{"start": "10:00", "end": "14:00"}])
            if "time_windows" in cond and cond["time_windows"]:
                in_window = False
                for win in cond["time_windows"]:
                    try:
                        w_start = time.fromisoformat(win["start"])
                        w_end = time.fromisoformat(win["end"])
                        if w_start <= target_time <= w_end:
                            in_window = True
                            break
                    except Exception:
                        continue
                if not in_window:
                    continue

            # Service scope condition
            if "service_ids" in cond and cond["service_ids"]:
                if not any(sid in cond["service_ids"] for sid in service_ids_in_quote):
                    continue

            # Min subtotal condition
            if "min_subtotal" in cond and cond["min_subtotal"]:
                if subtotal < Decimal(str(cond["min_subtotal"])):
                    continue

            # Calculate Discount
            rule_discount = Decimal("0.00")
            if rule.adjustment_type == "percent":
                rule_discount = (subtotal * rule.adjustment_value) / Decimal("100.00")
            elif rule.adjustment_type == "fixed":
                rule_discount = min(rule.adjustment_value, subtotal)

            if rule.max_adjustment and rule_discount > rule.max_adjustment:
                rule_discount = rule.max_adjustment

            rule_discount = round_curr(rule_discount)
            if rule_discount > Decimal("0.00"):
                discount_total += rule_discount
                applied_rules.append(
                    AppliedRuleSummary(
                        rule_id=rule.id,
                        rule_name=rule.name,
                        rule_type=rule.rule_type,
                        adjustment_type=rule.adjustment_type,
                        adjustment_value=rule.adjustment_value,
                        calculated_amount=rule_discount,
                        description=rule.description or f"Off-peak discount: {rule.adjustment_value}{'%' if rule.adjustment_type == 'percent' else '₹'}",
                    )
                )
                has_applied_off_peak = True

        # 6. Evaluate Urgent / Short-Notice Surge Pricing
        surge_rules = [r for r in active_rules if r.rule_type == "surge_urgent"]
        has_applied_surge = False

        for rule in surge_rules:
            if has_applied_surge and not rule.stackable:
                continue

            cond = rule.conditions or {}
            max_notice = Decimal(str(cond.get("max_notice_hours", 2.0)))

            # If appointment is booked on short notice within threshold
            if notice_hours > max_notice:
                continue

            # Weekdays filter
            if "weekdays" in cond and cond["weekdays"]:
                if target_weekday not in cond["weekdays"]:
                    continue

            # Calculate Surge
            rule_surge = Decimal("0.00")
            if rule.adjustment_type == "percent":
                rule_surge = (subtotal * rule.adjustment_value) / Decimal("100.00")
            elif rule.adjustment_type == "fixed":
                rule_surge = rule.adjustment_value

            if rule.max_adjustment and rule_surge > rule.max_adjustment:
                rule_surge = rule.max_adjustment

            rule_surge = round_curr(rule_surge)
            if rule_surge > Decimal("0.00"):
                surge_total += rule_surge
                applied_rules.append(
                    AppliedRuleSummary(
                        rule_id=rule.id,
                        rule_name=rule.name,
                        rule_type=rule.rule_type,
                        adjustment_type=rule.adjustment_type,
                        adjustment_value=rule.adjustment_value,
                        calculated_amount=rule_surge,
                        description=rule.description or f"Urgent booking surge (<{max_notice}h notice)",
                    )
                )
                has_applied_surge = True

        # 6b. Evaluate Approved Promotional Offer Rules (validated promo codes & caps)
        promo_rules = [r for r in active_rules if r.rule_type == "promotional"]
        has_applied_promo = False
        supplied_promo = (request.promo_code or "").strip().upper()

        for rule in promo_rules:
            if has_applied_promo and not rule.stackable:
                continue
            cond = rule.conditions or {}
            rule_code = str(cond.get("promo_code") or "").strip().upper()
            if rule_code:
                if not supplied_promo or supplied_promo != rule_code:
                    continue
            elif not supplied_promo:
                # Non-coded promotional rules require matching service/date criteria below
                pass

            if cond.get("service_ids"):
                allowed_sids = {str(x) for x in cond["service_ids"]}
                if not any(sid in allowed_sids for sid in service_ids_in_quote):
                    continue
            if cond.get("min_subtotal"):
                if subtotal < Decimal(str(cond["min_subtotal"])):
                    continue

            rule_discount = Decimal("0.00")
            if rule.adjustment_type == "percent":
                rule_discount = (subtotal * rule.adjustment_value) / Decimal("100.00")
            elif rule.adjustment_type == "fixed":
                rule_discount = min(rule.adjustment_value, subtotal)

            if rule.max_adjustment is not None and rule_discount > rule.max_adjustment:
                rule_discount = rule.max_adjustment

            rule_discount = round_curr(min(rule_discount, max(Decimal("0.00"), subtotal - discount_total)))
            if rule_discount > Decimal("0.00"):
                discount_total += rule_discount
                applied_rules.append(
                    AppliedRuleSummary(
                        rule_id=rule.id,
                        rule_name=rule.name,
                        rule_type=rule.rule_type,
                        adjustment_type=rule.adjustment_type,
                        adjustment_value=rule.adjustment_value,
                        calculated_amount=rule_discount,
                        description=rule.description or f"Promo offer: {rule.name}",
                    )
                )
                has_applied_promo = True

        if supplied_promo and not has_applied_promo:
            raise AppException(
                "INVALID_PROMO_CODE",
                f"Promotional code '{supplied_promo}' is invalid, expired, or ineligible for these services.",
                status_code=400,
            )

        # 6c. Evaluate Active Customer Membership Discount (Foundation)
        if request.customer_id and isinstance(db, AsyncSession):
            try:
                from app.models.loyalty import CustomerMembership

                mem_res = await db.execute(
                    select(CustomerMembership)
                    .options(selectinload(CustomerMembership.plan))
                    .where(
                        CustomerMembership.organization_id == organization_id,
                        CustomerMembership.customer_id == request.customer_id,
                        CustomerMembership.status == "active",
                        CustomerMembership.starts_at <= now_utc,
                        CustomerMembership.ends_at > now_utc,
                        or_(
                            CustomerMembership.branch_id.is_(None),
                            CustomerMembership.branch_id == request.branch_id,
                        ),
                    )
                    .order_by(CustomerMembership.discount_percent.desc())
                )
                for mem in mem_res.scalars().all():
                    allowed = {str(s) for s in (mem.service_ids or []) if s}
                    if allowed and not any(sid in allowed for sid in service_ids_in_quote):
                        continue
                    remaining_base = max(Decimal("0.00"), subtotal - discount_total)
                    if remaining_base <= Decimal("0.00") or mem.discount_percent <= Decimal("0.00"):
                        break
                    mem_disc = round_curr(
                        min((subtotal * mem.discount_percent) / Decimal("100.00"), remaining_base)
                    )
                    if mem_disc > Decimal("0.00"):
                        discount_total += mem_disc
                        applied_rules.append(
                            AppliedRuleSummary(
                                rule_id=mem.plan_id,
                                rule_name=f"Membership: {mem.plan.name}" if getattr(mem, "plan", None) else "Active Membership",
                                rule_type="membership",
                                adjustment_type="percent",
                                adjustment_value=mem.discount_percent,
                                calculated_amount=mem_disc,
                                description=f"{mem.discount_percent}% member benefit",
                            )
                        )
                    break
            except Exception as exc:
                logger.warning("Failed evaluating membership benefit on quote: %s", exc)

        # 7. Final Calculations
        subtotal = round_curr(subtotal)
        discount_total = round_curr(min(discount_total, subtotal))
        surge_total = round_curr(surge_total)
        tax_total = Decimal("0.00")  # Salons typically display all-inclusive pricing in India

        grand_total = max(Decimal("0.00"), round_curr(subtotal - discount_total + surge_total + tax_total))
        if subtotal > Decimal("0.00") and percent_advance_raw > Decimal("0.00"):
            scaled_percent_advance = round_curr(percent_advance_raw * (grand_total / subtotal))
        else:
            scaled_percent_advance = Decimal("0.00")
        advance_required = round_curr(min(fixed_advance_total + scaled_percent_advance, grand_total))
        advance_paid = Decimal("0.00")

        # Evaluate optional customer wallet credit application
        wallet_available = Decimal("0.00")
        wallet_applied = Decimal("0.00")
        if request.customer_id and (request.use_wallet or isinstance(db, AsyncSession)):
            from app.services.wallet_service import WalletService
            from app.services.cancellation_service import CancellationService

            wallet_available = await WalletService.get_available_balance(
                db=db,
                organization_id=organization_id,
                customer_id=request.customer_id,
                as_of=now_utc,
            )
            if request.use_wallet and wallet_available > Decimal("0.00"):
                policy = await CancellationService.get_policy(
                    db=db, organization_id=organization_id, branch_id=request.branch_id
                )
                max_pct = Decimal(str(policy.wallet_max_apply_percent)) / Decimal("100.00")
                max_applicable = round_curr(grand_total * max_pct)
                wallet_applied = round_curr(min(wallet_available, max_applicable, grand_total))

        payable_now = max(Decimal("0.00"), round_curr(advance_required - wallet_applied))
        balance_due = max(Decimal("0.00"), round_curr(grand_total - advance_required - wallet_applied))

        # 8. Immutable Pricing Snapshot
        pricing_snapshot = {
            "snapshot_version": 1,
            "calculated_at": now_utc.isoformat(),
            "branch_id": str(request.branch_id),
            "branch_name": branch.name,
            "timezone": branch.timezone,
            "subtotal": str(subtotal),
            "discount_total": str(discount_total),
            "surge_total": str(surge_total),
            "tax_total": str(tax_total),
            "grand_total": str(grand_total),
            "advance_required": str(advance_required),
            "advance_paid": str(advance_paid),
            "wallet_applied": str(wallet_applied),
            "payable_now": str(payable_now),
            "balance_due": str(balance_due),
            "notice_hours_at_booking": float(round(notice_hours, 2)),
            "line_items": [
                {
                    "service_id": str(li.service_id),
                    "service_name": li.service_name,
                    "staff_id": str(li.staff_id) if li.staff_id else None,
                    "staff_name": li.staff_name,
                    "base_price": str(li.base_price),
                    "duration_min": li.duration_min,
                    "advance_required": str(li.advance_required),
                }
                for li in line_items
            ],
            "applied_rules": [
                {
                    "rule_id": str(r.rule_id) if r.rule_id else None,
                    "rule_name": r.rule_name,
                    "rule_type": r.rule_type,
                    "adjustment_type": r.adjustment_type,
                    "adjustment_value": str(r.adjustment_value),
                    "calculated_amount": str(r.calculated_amount),
                    "description": r.description,
                }
                for r in applied_rules
            ],
        }

        return PricingQuote(
            subtotal=subtotal,
            discount_total=discount_total,
            surge_total=surge_total,
            tax_total=tax_total,
            grand_total=grand_total,
            advance_required=advance_required,
            advance_paid=advance_paid,
            wallet_available=wallet_available,
            wallet_applied=wallet_applied,
            payable_now=payable_now,
            balance_due=balance_due,
            line_items=line_items,
            applied_rules=applied_rules,
            pricing_snapshot=pricing_snapshot,
        )

    # ========================================================================
    # PRICING RULES CRUD
    # ========================================================================

    @staticmethod
    async def list_rules(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID] = None,
        rule_type: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> List[PricingRuleResponse]:
        """Queries pricing rules for an organization with optional branch scope."""
        query = select(PricingRule).where(PricingRule.organization_id == organization_id)
        if branch_id:
            query = query.where(
                or_(PricingRule.branch_id.is_(None), PricingRule.branch_id == branch_id)
            )
        if rule_type:
            query = query.where(PricingRule.rule_type == rule_type)
        if is_active is not None:
            query = query.where(PricingRule.is_active == is_active)

        query = query.order_by(PricingRule.priority.desc(), PricingRule.created_at.desc())
        res = await db.execute(query)
        rules = res.scalars().all()
        return [PricingRuleResponse.model_validate(r) for r in rules]

    @staticmethod
    async def create_rule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        data: PricingRuleCreate,
    ) -> PricingRuleResponse:
        """Creates a new dynamic pricing rule."""
        rule = PricingRule(
            organization_id=organization_id,
            branch_id=data.branch_id,
            name=data.name.strip(),
            rule_type=data.rule_type,
            description=data.description.strip() if data.description else None,
            conditions=data.conditions or {},
            adjustment_type=data.adjustment_type,
            adjustment_value=data.adjustment_value,
            max_adjustment=data.max_adjustment,
            priority=data.priority,
            stackable=data.stackable,
            valid_from=data.valid_from,
            valid_to=data.valid_to,
            is_active=data.is_active,
        )
        db.add(rule)
        await db.commit()
        await db.refresh(rule)
        return PricingRuleResponse.model_validate(rule)

    @staticmethod
    async def update_rule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        rule_id: uuid.UUID,
        data: PricingRuleUpdate,
    ) -> PricingRuleResponse:
        """Modifies an existing pricing rule."""
        res = await db.execute(
            select(PricingRule).where(
                PricingRule.id == rule_id,
                PricingRule.organization_id == organization_id,
            )
        )
        rule = res.scalar_one_or_none()
        if not rule:
            raise NotFoundError(f"Pricing rule '{rule_id}' not found.")

        update_data = data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(rule, field, value)

        await db.commit()
        await db.refresh(rule)
        return PricingRuleResponse.model_validate(rule)

    @staticmethod
    async def delete_rule(
        db: AsyncSession,
        organization_id: uuid.UUID,
        rule_id: uuid.UUID,
    ) -> None:
        """Deletes a pricing rule."""
        res = await db.execute(
            select(PricingRule).where(
                PricingRule.id == rule_id,
                PricingRule.organization_id == organization_id,
            )
        )
        rule = res.scalar_one_or_none()
        if not rule:
            raise NotFoundError(f"Pricing rule '{rule_id}' not found.")

        await db.delete(rule)
        await db.commit()
