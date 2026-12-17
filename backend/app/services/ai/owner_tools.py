"""Step 28: Validated Tool Layer for Authorized Owner / Manager AI Business Assistant.

Security, Authorization & Grounding Guarantees:
1. All tool inputs enforce Pydantic `extra="forbid"`.
2. Tenant (`organization_id`) and principal (`user.id`) are NEVER accepted from LLM arguments;
   all queries and mutations execute strictly within `OwnerToolScope`.
3. Requested `branch_id` is checked against `ReportingService.resolve_user_branch_access` and
   branch-scoped `UserBranchRole` assignments; unauthorized branches raise 403 / `rejected` log.
4. Mutating tools (`prepare_campaign_offer` -> `confirm_campaign_offer`) require an explicit
   two-step `OwnerAssistantPendingAction` bound to the same org, user, and expiry window,
   delegating directly to `CampaignService` + `SettingsService` discount cap validation.
5. Every invocation records a PII-redacted `AIActionLog` (`actor_kind='owner_assistant'`).
"""

from __future__ import annotations

from datetime import date as dt_date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import logging
import time
from typing import Any, Callable, Coroutine, Dict, List, Literal, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.db.base import generate_uuid
from app.models.ai import AIActionLog, OwnerAssistantPendingAction
from app.models.appointment import Appointment
from app.models.catalog import BranchService, Service, ServiceCategory
from app.models.customer import Customer
from app.models.inventory import InventoryAlert, InventoryProduct
from app.models.marketing import CustomerSegment
from app.models.payment import Payment
from app.models.pricing import PricingRule
from app.models.staff import Staff
from app.models.tenancy import Branch, Organization
from app.schemas.auth import UserSummary
from app.schemas.marketing import CampaignCreate, CampaignOfferSpec, SegmentCriteria
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.commission_service import CommissionService
from app.services.inventory_service import InventoryService
from app.services.marketing.campaign_service import CampaignService
from app.services.marketing.segment_service import SegmentService
from app.services.reporting_service import ReportingService, _local_dates_to_utc_bounds, _safe_zoneinfo
from app.services.settings_service import SettingsService
from app.services.whatsapp.template_registry import validate_and_build_components

logger = logging.getLogger(__name__)

PENDING_OWNER_ACTION_TTL_MINUTES = 15


class OwnerToolScope(BaseModel):
    """Server-verified execution scope derived from the authenticated owner/manager JWT."""

    organization_id: uuid.UUID
    user: UserSummary
    session_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    is_org_wide: bool = False
    allowed_branch_ids: List[uuid.UUID] = Field(default_factory=list)
    timezone: str = "Asia/Kolkata"
    llm_model: str = "fake-owner-v1"
    prompt_version: str = "owner_assistant_v1.0.0"


class _StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ============================================================================
# STRICT TOOL INPUT SCHEMAS
# ============================================================================


class GetDashboardMetricsInput(_StrictInput):
    branch_id: Optional[uuid.UUID] = None


class GetRevenueReportsInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None
    include_wallet_liability: bool = True
    include_staff_performance: bool = True


class GetAppointmentsInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None
    status: Optional[str] = Field(None, max_length=40)
    limit: int = Field(default=15, ge=1, le=50)


class GetCustomerInsightsInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None


class GetInventoryStatusInput(_StrictInput):
    branch_id: Optional[uuid.UUID] = None
    low_stock_only: bool = True
    include_inactive: bool = False


class GetAvailableSlotsInput(_StrictInput):
    branch_id: Optional[uuid.UUID] = None
    service_query: Optional[str] = Field(None, max_length=120)
    service_id: Optional[uuid.UUID] = None
    target_date: Optional[dt_date] = None
    staff_id: Optional[uuid.UUID] = None


class PrepareCampaignOfferInput(_StrictInput):
    name: str = Field(..., min_length=2, max_length=150)
    campaign_type: Literal[
        "festive_offer",
        "birthday_offer",
        "inactive_winback",
        "repeat_service_reminder",
    ] = "festive_offer"
    template_key: Literal[
        "festive_offer",
        "inactive_winback",
        "birthday_offer",
        "repeat_service_reminder",
    ] = "festive_offer"
    offer_text: str = Field(..., min_length=4, max_length=220)
    discount_type: Literal["percent", "fixed"] = "percent"
    discount_value: Decimal = Field(..., gt=0)
    promo_code: Optional[str] = Field(None, min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    max_discount: Optional[Decimal] = Field(None, gt=0)
    valid_days: int = Field(default=14, ge=1, le=90)
    min_subtotal: Optional[Decimal] = Field(None, ge=0)
    branch_id: Optional[uuid.UUID] = None
    segment_id: Optional[uuid.UUID] = None
    submit_for_approval: bool = True


class ConfirmCampaignOfferInput(_StrictInput):
    confirmation_id: uuid.UUID
    submit_for_approval: bool = True


class GetBranchPerformanceInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None


class GetServiceAnalyticsInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None


class GetStaffPerformanceInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None


class GetAppointmentAnalyticsInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None


class GetPaymentAnalyticsInput(_StrictInput):
    from_date: Optional[dt_date] = None
    to_date: Optional[dt_date] = None
    branch_id: Optional[uuid.UUID] = None


class CompareBusinessPeriodsInput(_StrictInput):
    current_from: dt_date
    current_to: dt_date
    previous_from: dt_date
    previous_to: dt_date
    branch_id: Optional[uuid.UUID] = None


# ============================================================================
# PII REDACTION & AUDIT HELPERS
# ============================================================================

SENSITIVE_KEYS = {
    "phone",
    "phone_e164",
    "customer_phone",
    "recipient_phone",
    "email",
    "password",
    "token",
    "secret",
    "api_key",
}


def redact_for_ai_log(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in SENSITIVE_KEYS or "secret" in kl or "password" in kl:
                s = str(v or "")
                cleaned[k] = f"***{s[-4:]}" if len(s) >= 4 else "***"
            else:
                cleaned[k] = redact_for_ai_log(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_for_ai_log(item) for item in obj[:20]]
    if isinstance(obj, (uuid.UUID, Decimal, dt_date, datetime)):
        return str(obj)
    return obj


def _mask_phone(phone: Optional[str]) -> str:
    s = (phone or "").strip()
    if len(s) <= 4:
        return "****"
    return f"***{s[-4:]}"


async def _resolve_tool_branches(
    db: AsyncSession,
    scope: OwnerToolScope,
    permission_code: str,
    requested_branch_id: Optional[uuid.UUID],
) -> List[Branch]:
    """Resolves authorized Branch objects using real RBAC assignments."""
    eff_branch = requested_branch_id if requested_branch_id is not None else scope.branch_id
    is_org_wide, allowed_ids = ReportingService.resolve_user_branch_access(
        user=scope.user,
        permission_code=permission_code,
        requested_branch_id=eff_branch,
    )
    stmt = select(Branch).where(
        Branch.organization_id == scope.organization_id,
        Branch.deleted_at.is_(None),
        Branch.is_active.is_(True),
    )
    if eff_branch is not None:
        stmt = stmt.where(Branch.id == eff_branch)
    elif not is_org_wide:
        stmt = stmt.where(Branch.id.in_(allowed_ids))
    branches = list((await db.execute(stmt.order_by(Branch.name.asc()))).scalars().all())
    if eff_branch is not None and not branches:
        raise AppException(
            "BRANCH_NOT_FOUND",
            f"Active branch '{eff_branch}' not found in your organization.",
            status_code=404,
        )
    return branches


# ============================================================================
# TOOL IMPLEMENTATIONS
# ============================================================================


async def _tool_get_dashboard_metrics(
    db: AsyncSession, scope: OwnerToolScope, args: GetDashboardMetricsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    branches = await _resolve_tool_branches(db, scope, "reports.view", eff_branch)
    tz_name = (branches[0].timezone if len(branches) == 1 else scope.timezone) or "Asia/Kolkata"
    _, tz = _safe_zoneinfo(tz_name)
    today_local = datetime.now(tz).date()

    overview = await ReportingService.get_overview_report(
        db=db,
        user=scope.user,
        from_date=today_local,
        to_date=today_local,
        branch_id=eff_branch,
    )

    branch_ids = [b.id for b in branches]
    staff_count = (
        await db.execute(
            select(func.count(Staff.id)).where(
                Staff.organization_id == scope.organization_id,
                Staff.deleted_at.is_(None),
                Staff.is_active.is_(True),
                *([Staff.branch_id.in_(branch_ids)] if branch_ids and eff_branch else []),
            )
        )
    ).scalar() or 0
    customers_count = (
        await db.execute(
            select(func.count(Customer.id)).where(
                Customer.organization_id == scope.organization_id,
                Customer.deleted_at.is_(None),
            )
        )
    ).scalar() or 0
    services_count = (
        await db.execute(
            select(func.count(Service.id)).where(
                Service.organization_id == scope.organization_id,
                Service.deleted_at.is_(None),
                Service.is_active.is_(True),
            )
        )
    ).scalar() or 0

    return {
        "ok": True,
        "scope": {
            "branch_scope": overview.boundary.branch_scope_label,
            "timezone": overview.boundary.timezone,
            "local_date": today_local.isoformat(),
        },
        "directory_counts": {
            "authorized_active_branches": len(branches),
            "active_staff_count": int(staff_count),
            "active_services_count": int(services_count),
            "organization_customers_count": int(customers_count),
        },
        "today_appointments": overview.appointments.model_dump(mode="json"),
        "today_revenue": {
            "active_booked_revenue": str(overview.revenue.active_booked_revenue),
            "recognized_revenue_completed": str(overview.revenue.recognized_revenue),
            "gross_collected_payments": str(overview.revenue.gross_collected_payments),
            "refunds_processed": str(overview.revenue.refunds_processed),
            "net_cash_collections": str(overview.revenue.net_cash_collections),
            "wallet_applied_completed": str(overview.revenue.wallet_applied_completed),
            "completed_unpaid_balance_due": str(overview.revenue.completed_unpaid_balance_due),
            "upcoming_balance_due": str(overview.revenue.upcoming_balance_due),
        },
        "limitations": [
            "Directory customer count is organization-wide because clients can visit multiple branches.",
            "Profit margins / COGS are not computed here unless inventory consumption costs are recorded.",
        ],
    }


async def _tool_get_revenue_reports(
    db: AsyncSession, scope: OwnerToolScope, args: GetRevenueReportsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    overview = await ReportingService.get_overview_report(
        db=db,
        user=scope.user,
        from_date=args.from_date,
        to_date=args.to_date,
        branch_id=eff_branch,
    )
    cancellations = await ReportingService.get_cancellation_report(
        db=db,
        user=scope.user,
        from_date=overview.boundary.from_date,
        to_date=overview.boundary.to_date,
        branch_id=eff_branch,
    )
    services = await ReportingService.get_service_analytics(
        db=db,
        user=scope.user,
        from_date=overview.boundary.from_date,
        to_date=overview.boundary.to_date,
        branch_id=eff_branch,
    )

    limitations: List[str] = []
    finance_section: Optional[Dict[str, Any]] = None
    wallet_section: Optional[Dict[str, Any]] = None

    has_finance_perm = scope.user.has_permission("reports.finance", branch_id=eff_branch)
    if has_finance_perm:
        fin = await ReportingService.get_finance_report(
            db=db,
            user=scope.user,
            from_date=overview.boundary.from_date,
            to_date=overview.boundary.to_date,
            branch_id=eff_branch,
        )
        finance_section = {
            "by_tender": [t.model_dump(mode="json") for t in fin.by_tender],
            "by_purpose": [p.model_dump(mode="json") for p in fin.by_purpose],
            "deposits": fin.deposits.model_dump(mode="json"),
            "unpaid_completed_count": len(fin.unpaid_completed_appointments),
        }
        if args.include_wallet_liability:
            wal = await ReportingService.get_wallet_liability_report(
                db=db,
                user=scope.user,
                from_date=overview.boundary.from_date,
                to_date=overview.boundary.to_date,
                branch_id=eff_branch,
            )
            wallet_section = {
                "total_outstanding_liability": str(wal.total_outstanding_liability),
                "funded_wallets_count": wal.funded_wallets_count,
                "expiring_30d_amount": str(wal.expiring_30d_amount),
                "audit_discrepancy": str(wal.audit_discrepancy),
            }
            limitations.append(wal.org_scope_note)
    else:
        limitations.append(
            "Detailed tender breakdowns, deposit reconciliation, and wallet liability require 'reports.finance' permission."
        )

    staff_top: List[Dict[str, Any]] = []
    if args.include_staff_performance and (
        scope.user.has_permission("reports.staff", branch_id=eff_branch)
        or scope.user.has_permission("commissions.view", branch_id=eff_branch)
    ):
        perf = await CommissionService.get_staff_performance(
            db=db,
            user=scope.user,
            from_date=overview.boundary.from_date,
            to_date=overview.boundary.to_date,
            branch_id=eff_branch,
        )
        staff_top = [
            {
                "staff_name": p.staff_name,
                "completed_appointments": p.completed_appointments,
                "revenue_attributed": str(p.revenue_attributed),
                "utilisation_pct": p.utilisation_pct,
                "repeat_rate_pct": p.repeat_rate_pct,
                "net_commission": str(p.net_commission),
            }
            for p in perf[:8]
        ]

    if overview.appointments.total_valid_bookings == 0 and overview.revenue.gross_collected_payments == Decimal("0.00"):
        limitations.append(
            f"No non-expired bookings or verified payments recorded between {overview.boundary.from_date} and {overview.boundary.to_date}."
        )

    return {
        "ok": True,
        "boundary": {
            "from_date": overview.boundary.from_date.isoformat(),
            "to_date": overview.boundary.to_date.isoformat(),
            "timezone": overview.boundary.timezone,
            "branch_scope": overview.boundary.branch_scope_label,
        },
        "revenue_definitions": overview.revenue.model_dump(mode="json"),
        "comparison": overview.comparison.model_dump(mode="json"),
        "appointments": overview.appointments.model_dump(mode="json"),
        "cancellations": {
            "cancelled_count": cancellations.cancelled_count,
            "noshow_count": cancellations.noshow_count,
            "cancellation_rate_pct": cancellations.cancellation_rate_pct,
            "noshow_rate_pct": cancellations.noshow_rate_pct,
            "lost_booking_value": str(cancellations.lost_booking_value),
            "total_forfeited": str(cancellations.total_forfeited),
            "total_credited_to_wallet": str(cancellations.total_credited_to_wallet),
            "total_refunded_to_source": str(cancellations.total_refunded_to_source),
        },
        "top_services": [s.model_dump(mode="json") for s in services.services[:6]],
        "finance": finance_section,
        "wallet_liability": wallet_section,
        "staff_performance": staff_top,
        "limitations": limitations,
    }


async def _tool_get_appointments(
    db: AsyncSession, scope: OwnerToolScope, args: GetAppointmentsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    # Enforce both branch RBAC and appointments.read / reports.view
    if not (
        scope.user.has_permission("appointments.read", branch_id=eff_branch)
        or scope.user.has_permission("reports.view", branch_id=eff_branch)
    ):
        raise AppException("PERMISSION_DENIED", "Missing 'appointments.read' or 'reports.view'.", 403)

    branches = await _resolve_tool_branches(db, scope, "reports.view", eff_branch)
    branch_ids = [b.id for b in branches]
    tz_name = (branches[0].timezone if len(branches) == 1 else scope.timezone) or "Asia/Kolkata"
    _, tz = _safe_zoneinfo(tz_name)
    today_local = datetime.now(tz).date()
    f_date = args.from_date or today_local
    t_date = args.to_date or f_date
    if f_date > t_date:
        raise AppException("INVALID_DATE_RANGE", "from_date cannot exceed to_date.", 400)
    resolved_tz, start_utc, end_utc = _local_dates_to_utc_bounds(f_date, t_date, tz_name)

    stmt = (
        select(
            Appointment.id,
            Appointment.branch_id,
            Branch.name.label("branch_name"),
            Appointment.status,
            Appointment.source,
            Appointment.start_at,
            Appointment.grand_total,
            Appointment.balance_due,
            Customer.full_name.label("customer_name"),
        )
        .join(Branch, Branch.id == Appointment.branch_id)
        .join(Customer, Customer.id == Appointment.customer_id)
        .where(
            Appointment.organization_id == scope.organization_id,
            Appointment.branch_id.in_(branch_ids) if branch_ids else True,
            Appointment.start_at >= start_utc,
            Appointment.start_at < end_utc,
        )
    )
    if args.status:
        stmt = stmt.where(Appointment.status == args.status)

    rows = (await db.execute(stmt.order_by(Appointment.start_at.asc()).limit(args.limit))).all()
    _, local_tz = _safe_zoneinfo(resolved_tz)

    items = [
        {
            "appointment_id": str(r.id),
            "branch_name": r.branch_name,
            "customer_name": r.customer_name,
            "status": r.status,
            "source": r.source,
            "local_start": r.start_at.astimezone(local_tz).strftime("%Y-%m-%d %I:%M %p"),
            "grand_total": str(r.grand_total),
            "balance_due": str(r.balance_due),
        }
        for r in rows
    ]

    status_counts: Dict[str, int] = {}
    for item in items:
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1

    limitations = []
    if len(items) == args.limit:
        limitations.append(f"Result truncated to {args.limit} appointments; narrow dates or status for full list.")

    return {
        "ok": True,
        "window": {"from_date": f_date.isoformat(), "to_date": t_date.isoformat(), "timezone": resolved_tz},
        "returned_count": len(items),
        "status_counts_in_sample": status_counts,
        "appointments": items,
        "limitations": limitations,
    }


async def _tool_get_customer_insights(
    db: AsyncSession, scope: OwnerToolScope, args: GetCustomerInsightsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    if not (
        scope.user.has_permission("customers.read", branch_id=eff_branch)
        or scope.user.has_permission("reports.view", branch_id=eff_branch)
    ):
        raise AppException("PERMISSION_DENIED", "Missing 'customers.read' or 'reports.view'.", 403)

    trends = await ReportingService.get_customer_trends(
        db=db,
        user=scope.user,
        from_date=args.from_date,
        to_date=args.to_date,
        branch_id=eff_branch,
    )

    # Inactive 60d+ count preview via SegmentService (read-only count, privacy-masked)
    inactive_criteria = SegmentCriteria(
        match_mode="all",
        rules=[{"field": "last_visit_days_ago", "op": ">=", "value": 60}],
    )
    inactive_preview = await SegmentService.preview_segment(
        db=db,
        organization_id=scope.organization_id,
        criteria=inactive_criteria,
        branch_id=eff_branch,
        limit=5,
    )

    return {
        "ok": True,
        "boundary": {
            "from_date": trends.boundary.from_date.isoformat(),
            "to_date": trends.boundary.to_date.isoformat(),
            "branch_scope": trends.boundary.branch_scope_label,
            "timezone": trends.boundary.timezone,
        },
        "summary": {
            "total_org_customers": trends.total_org_customers,
            "new_profiles_created": trends.new_profiles_created,
            "unique_visiting_customers": trends.unique_visiting_customers,
            "new_visiting_customers": trends.new_visiting_customers,
            "returning_visiting_customers": trends.returning_visiting_customers,
            "repeat_visitor_share_pct": trends.repeat_visitor_share_pct,
            "whatsapp_opt_in_count": trends.whatsapp_opt_in_count,
            "whatsapp_opt_in_rate_pct": trends.whatsapp_opt_in_rate_pct,
            "marketing_opt_in_count": trends.marketing_opt_in_count,
            "marketing_opt_in_rate_pct": trends.marketing_opt_in_rate_pct,
        },
        "inactive_60d_plus": {
            "total_matched": inactive_preview.total_matched,
            "eligible_opted_in_count": inactive_preview.eligible_opted_in_count,
            "excluded_opt_out_count": inactive_preview.excluded_opt_out_count,
        },
        "top_customers": [
            {
                "full_name": c.full_name,
                "masked_phone": _mask_phone(c.phone_e164),
                "completed_visits": c.completed_visits,
                "recognized_spend": str(c.recognized_spend),
            }
            for c in trends.top_customers[:5]
        ],
        "limitations": [
            "Phone numbers are masked in AI context for client privacy.",
            "Customer directory totals and inactive counts exclude soft-deleted profiles.",
        ],
    }


async def _tool_get_inventory_status(
    db: AsyncSession, scope: OwnerToolScope, args: GetInventoryStatusInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    branches = await _resolve_tool_branches(db, scope, "inventory.manage", eff_branch)

    all_products = []
    open_alerts = []
    for br in branches:
        prods = await InventoryService.list_branch_products(
            db=db,
            organization_id=scope.organization_id,
            branch_id=br.id,
            low_stock_only=False,
            include_inactive=args.include_inactive,
        )
        for p in prods:
            all_products.append((br.name, p))
        alerts = await InventoryService.list_low_stock_alerts(
            db=db,
            organization_id=scope.organization_id,
            branch_id=br.id,
            include_resolved=False,
        )
        for a in alerts:
            open_alerts.append((br.name, a))

    low_stock_items = [
        {
            "branch_name": bname,
            "sku": p.sku,
            "name": p.name,
            "unit": p.unit,
            "current_stock": str(p.current_stock),
            "reorder_level": str(p.reorder_level),
            "cost_price": str(p.cost_price),
        }
        for bname, p in all_products
        if p.is_low_stock
    ]
    out_of_stock_count = sum(1 for _, p in all_products if p.current_stock <= Decimal("0"))
    stock_cost_value = sum(
        (max(Decimal("0"), p.current_stock) * p.cost_price for _, p in all_products),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))

    shown_items = low_stock_items if args.low_stock_only else [
        {
            "branch_name": bname,
            "sku": p.sku,
            "name": p.name,
            "unit": p.unit,
            "current_stock": str(p.current_stock),
            "reorder_level": str(p.reorder_level),
            "is_low_stock": p.is_low_stock,
        }
        for bname, p in all_products[:25]
    ]

    limitations = []
    if not all_products:
        limitations.append("No inventory products have been configured yet for the selected branch scope.")

    return {
        "ok": True,
        "branch_count": len(branches),
        "total_active_skus": len(all_products),
        "low_stock_count": len(low_stock_items),
        "out_of_stock_count": out_of_stock_count,
        "open_alerts_count": len(open_alerts),
        "estimated_stock_cost_value": str(stock_cost_value),
        "items": shown_items[:25],
        "limitations": limitations,
    }


async def _tool_get_available_slots(
    db: AsyncSession, scope: OwnerToolScope, args: GetAvailableSlotsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    branches = await _resolve_tool_branches(db, scope, "reports.view", eff_branch)
    branch = branches[0]

    _, tz = _safe_zoneinfo(branch.timezone or scope.timezone)
    target_d = args.target_date or datetime.now(tz).date()

    # Resolve BranchService -> Service
    bs_stmt = (
        select(BranchService, Service)
        .join(Service, Service.id == BranchService.service_id)
        .where(
            BranchService.branch_id == branch.id,
            BranchService.is_active.is_(True),
            Service.deleted_at.is_(None),
            Service.is_active.is_(True),
        )
    )
    if args.service_id:
        bs_stmt = bs_stmt.where(Service.id == args.service_id)
    elif args.service_query:
        q = f"%{args.service_query.strip()}%"
        bs_stmt = bs_stmt.where(Service.name.ilike(q))

    svc_rows = (await db.execute(bs_stmt.order_by(Service.name.asc()).limit(5))).all()
    if not svc_rows:
        return {
            "ok": True,
            "branch_name": branch.name,
            "target_date": target_d.isoformat(),
            "timezone": branch.timezone,
            "slots": [],
            "limitations": ["No matching active branch service found for slot lookup."],
        }

    chosen_bs, chosen_svc = svc_rows[0]
    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=branch.id
    )
    avail = await AvailabilityService.get_day_availability(
        db=db,
        organization_id=scope.organization_id,
        branch_id=branch.id,
        service_id=chosen_svc.id,
        target_date=target_d,
        staff_id=args.staff_id,
        slot_interval_min=int(settings.get("booking.slot_interval_min", 15)),
        min_notice_minutes=int(settings.get("booking.min_notice_minutes", 60)),
        max_advance_days=int(settings.get("booking.max_advance_days", 30)),
    )

    slots_out = [
        {
            "local_time": s.starts_at.astimezone(tz).strftime("%I:%M %p"),
            "starts_at": s.starts_at.isoformat(),
            "staff_name": s.staff_name,
            "staff_id": str(s.staff_id),
        }
        for s in avail.slots[:20]
    ]
    limitations = []
    if len(branches) > 1 and eff_branch is None:
        limitations.append(f"Showing availability for '{branch.name}'; specify branch_id for another branch.")
    if not avail.is_open:
        limitations.append(f"Branch is closed on {target_d.isoformat()} ({avail.closure_reason or 'Weekly schedule'}).")
    elif not slots_out:
        limitations.append(f"No open slots remain for {chosen_svc.name} on {target_d.isoformat()}.")

    return {
        "ok": True,
        "branch_id": str(branch.id),
        "branch_name": branch.name,
        "service_name": chosen_svc.name,
        "duration_min": chosen_bs.duration_min,
        "target_date": target_d.isoformat(),
        "timezone": branch.timezone,
        "is_open": avail.is_open,
        "total_slots_available": len(avail.slots),
        "slots": slots_out,
        "limitations": limitations,
    }


async def _tool_prepare_campaign_offer(
    db: AsyncSession, scope: OwnerToolScope, args: PrepareCampaignOfferInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    # Require explicit marketing.manage permission + branch access
    _ = await _resolve_tool_branches(db, scope, "marketing.manage", eff_branch)

    # Validate discount against SettingsService caps WITHOUT creating DB rules yet
    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=eff_branch
    )
    max_percent = Decimal(str(settings.get("marketing.max_discount_percent", 40) or 40))
    max_fixed = Decimal(str(settings.get("marketing.max_discount_fixed", 2500) or 2500))

    if args.discount_type == "percent" and args.discount_value > max_percent:
        raise AppException(
            "DISCOUNT_EXCEEDS_MAX_CAP",
            f"Requested discount ({args.discount_value}%) exceeds approved ceiling ({max_percent}%).",
            status_code=400,
        )
    if args.discount_type == "fixed" and args.discount_value > max_fixed:
        raise AppException(
            "DISCOUNT_EXCEEDS_MAX_CAP",
            f"Requested fixed discount (₹{args.discount_value}) exceeds approved ceiling (₹{max_fixed}).",
            status_code=400,
        )

    promo_code = (args.promo_code or f"AI{uuid.uuid4().hex[:6].upper()}").strip().upper()
    promo_suffix = f" (Code: {promo_code})"
    tvars = {"offer_text": f"{args.offer_text.strip()}{promo_suffix}"[:250]}
    if args.template_key == "repeat_service_reminder":
        tvars["service_name"] = args.name.strip()
    validate_and_build_components(args.template_key, {"customer_name": "Guest", **tvars})

    # Resolve target segment + preview real eligible opted-in count
    seg_id = args.segment_id
    criteria = SegmentCriteria(match_mode="all", rules=[])
    segment_name = "All Opted-In Customers"
    if seg_id:
        seg = (
            await db.execute(
                select(CustomerSegment).where(
                    CustomerSegment.id == seg_id,
                    CustomerSegment.organization_id == scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if not seg:
            raise AppException("SEGMENT_NOT_FOUND", f"Segment '{seg_id}' not found.", 404)
        segment_name = seg.name
        criteria = SegmentCriteria.model_validate(seg.criteria)
    elif args.campaign_type == "inactive_winback":
        criteria = SegmentCriteria(
            match_mode="all",
            rules=[{"field": "last_visit_days_ago", "op": ">=", "value": 60}],
        )
        segment_name = "Inactive Clients (60+ Days)"

    preview = await SegmentService.preview_segment(
        db=db,
        organization_id=scope.organization_id,
        criteria=criteria,
        branch_id=eff_branch,
        limit=5,
    )

    _, tz = _safe_zoneinfo(scope.timezone)
    today_local = datetime.now(tz).date()
    valid_to = today_local + timedelta(days=args.valid_days)
    now_utc = datetime.now(timezone.utc)
    expires_at = now_utc + timedelta(minutes=PENDING_OWNER_ACTION_TTL_MINUTES)

    payload = {
        "name": args.name.strip(),
        "campaign_type": args.campaign_type,
        "template_key": args.template_key,
        "offer_text": args.offer_text.strip(),
        "branch_id": str(eff_branch) if eff_branch else None,
        "segment_id": str(seg_id) if seg_id else None,
        "submit_for_approval": args.submit_for_approval,
        "offer": {
            "promo_code": promo_code,
            "discount_type": args.discount_type,
            "discount_value": str(args.discount_value),
            "max_discount": str(args.max_discount) if args.max_discount is not None else None,
            "valid_from": today_local.isoformat(),
            "valid_to": valid_to.isoformat(),
            "min_subtotal": str(args.min_subtotal) if args.min_subtotal is not None else None,
        },
    }
    preview_summary = {
        "campaign_name": args.name.strip(),
        "campaign_type": args.campaign_type,
        "template_key": args.template_key,
        "segment_name": segment_name,
        "eligible_opted_in_count": preview.eligible_opted_in_count,
        "excluded_opt_out_count": preview.excluded_opt_out_count,
        "promo_code": promo_code,
        "discount_label": (
            f"{args.discount_value}% off"
            if args.discount_type == "percent"
            else f"₹{args.discount_value} off"
        ),
        "valid_from": today_local.isoformat(),
        "valid_to": valid_to.isoformat(),
        "policy_cap_validated": True,
        "resulting_campaign_status": "pending_approval" if args.submit_for_approval else "draft",
        "note": "No live campaign or promo rule has been activated yet. Confirm explicitly to create.",
    }
    summary_hash = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    pending = OwnerAssistantPendingAction(
        id=generate_uuid(),
        organization_id=scope.organization_id,
        user_id=scope.user.id,
        session_id=scope.session_id,
        branch_id=eff_branch,
        action_type="create_campaign_offer",
        idempotency_key=f"owner_camp_{uuid.uuid4().hex}",
        payload=payload,
        preview_summary=preview_summary,
        summary_hash=summary_hash,
        status="pending",
        expires_at=expires_at,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(pending)
    await db.commit()
    await db.refresh(pending)

    return {
        "ok": True,
        "confirmation_required": True,
        "confirmation_id": str(pending.id),
        "expires_at": expires_at.isoformat(),
        "preview": preview_summary,
    }


async def execute_confirmed_campaign_action(
    db: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user: UserSummary,
    confirmation_id: uuid.UUID,
    submit_for_approval: bool = True,
) -> Tuple[OwnerAssistantPendingAction, Dict[str, Any]]:
    """Shared execution path for both chat tool confirmation and REST confirmation button."""
    now_utc = datetime.now(timezone.utc)
    pending = (
        await db.execute(
            select(OwnerAssistantPendingAction).where(
                OwnerAssistantPendingAction.id == confirmation_id,
                OwnerAssistantPendingAction.organization_id == organization_id,
                OwnerAssistantPendingAction.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if not pending:
        raise AppException(
            "PENDING_ACTION_NOT_FOUND",
            "Confirmation record not found for your account.",
            status_code=404,
        )
    if pending.status != "pending":
        raise AppException(
            "PENDING_ACTION_ALREADY_CONSUMED",
            f"Pending action is already '{pending.status}'.",
            status_code=409,
        )
    if pending.expires_at <= now_utc:
        pending.status = "expired"
        await db.commit()
        raise AppException(
            "PENDING_ACTION_EXPIRED",
            "Confirmation window expired. Please prepare the campaign draft again.",
            status_code=409,
        )

    eff_branch = pending.branch_id
    if not user.has_permission("marketing.manage", branch_id=eff_branch):
        raise AppException(
            "PERMISSION_DENIED",
            "You do not hold 'marketing.manage' permission for this branch.",
            status_code=403,
        )

    p = dict(pending.payload or {})
    off = dict(p.get("offer") or {})
    camp_type_map = {
        "winback": "inactive_winback",
        "festive": "festive_offer",
        "promotional": "festive_offer",
        "birthday": "birthday_offer",
    }
    resolved_camp_type = camp_type_map.get(p.get("campaign_type", ""), p.get("campaign_type", "festive_offer"))
    create_req = CampaignCreate(
        branch_id=uuid.UUID(p["branch_id"]) if p.get("branch_id") else None,
        segment_id=uuid.UUID(p["segment_id"]) if p.get("segment_id") else None,
        name=p["name"],
        description="Created via AI Business Assistant (validated pricing rule)",
        campaign_type=resolved_camp_type,
        template_key=p["template_key"],
        offer_text=p["offer_text"],
        offer=CampaignOfferSpec(
            promo_code=off.get("promo_code"),
            discount_type=off.get("discount_type", "percent"),
            discount_value=Decimal(str(off["discount_value"])),
            max_discount=Decimal(str(off["max_discount"])) if off.get("max_discount") else None,
            valid_from=dt_date.fromisoformat(off["valid_from"]) if off.get("valid_from") else None,
            valid_to=dt_date.fromisoformat(off["valid_to"]) if off.get("valid_to") else None,
            min_subtotal=Decimal(str(off["min_subtotal"])) if off.get("min_subtotal") else None,
        ),
        submit_for_approval=submit_for_approval,
    )

    camp = await CampaignService.create_campaign(
        db=db,
        organization_id=organization_id,
        data=create_req,
        actor_user=user,
    )
    snap = {
        "campaign_id": str(camp.id),
        "name": camp.name,
        "status": camp.status,
        "approval_status": camp.approval_status,
        "pricing_rule_id": str(camp.pricing_rule_id) if camp.pricing_rule_id else None,
        "promo_code": (camp.offer_details or {}).get("promo_code"),
    }
    pending.status = "confirmed"
    pending.confirmed_at = now_utc
    pending.result_snapshot = snap
    pending.updated_at = now_utc
    await db.commit()
    await db.refresh(pending)
    return pending, snap


async def _tool_confirm_campaign_offer(
    db: AsyncSession, scope: OwnerToolScope, args: ConfirmCampaignOfferInput
) -> Dict[str, Any]:
    _, snap = await execute_confirmed_campaign_action(
        db=db,
        organization_id=scope.organization_id,
        user=scope.user,
        confirmation_id=args.confirmation_id,
        submit_for_approval=args.submit_for_approval,
    )
    return {"ok": True, **snap}


async def _tool_get_branch_performance(
    db: AsyncSession, scope: OwnerToolScope, args: GetBranchPerformanceInput
) -> Dict[str, Any]:
    stmt = select(Branch).where(
        Branch.organization_id == scope.organization_id,
        Branch.deleted_at.is_(None),
        Branch.is_active.is_(True),
    )
    if not scope.is_org_wide:
        if not scope.allowed_branch_ids:
            return {"ok": True, "branches": [], "top_branch": None}
        stmt = stmt.where(Branch.id.in_(scope.allowed_branch_ids))
    elif scope.branch_id is not None:
        stmt = stmt.where(Branch.id == scope.branch_id)

    branches = list((await db.execute(stmt.order_by(Branch.name))).scalars().all())
    rows: List[Dict[str, Any]] = []
    boundary_meta: Optional[Dict[str, Any]] = None
    for br in branches:
        ov = await ReportingService.get_overview_report(
            db=db,
            user=scope.user,
            from_date=args.from_date,
            to_date=args.to_date,
            branch_id=br.id,
        )
        if boundary_meta is None:
            boundary_meta = ov.boundary.model_dump(mode="json")
        rows.append(
            {
                "branch_id": str(br.id),
                "branch_name": br.name,
                "branch_code": br.code,
                "recognized_revenue": str(ov.revenue.recognized_revenue),
                "active_booked_revenue": str(ov.revenue.active_booked_revenue),
                "net_cash_collections": str(ov.revenue.net_cash_collections),
                "average_completed_ticket": str(ov.revenue.average_completed_ticket),
                "completed_appointments": ov.appointments.completed_count,
                "cancelled_appointments": ov.appointments.cancelled_count,
                "total_appointments": ov.appointments.total_valid_bookings,
                "completion_rate_pct": ov.appointments.completion_rate_pct,
                "cancellation_rate_pct": ov.appointments.cancellation_rate_pct,
            }
        )
    rows.sort(key=lambda r: Decimal(r["recognized_revenue"]), reverse=True)
    return {
        "ok": True,
        "boundary": boundary_meta,
        "branches": rows,
        "top_branch": rows[0] if rows else None,
    }


async def _tool_get_service_analytics(
    db: AsyncSession, scope: OwnerToolScope, args: GetServiceAnalyticsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    svc_report = await ReportingService.get_service_analytics(
        db=db,
        user=scope.user,
        from_date=args.from_date,
        to_date=args.to_date,
        branch_id=eff_branch,
    )
    items = [s.model_dump(mode="json") for s in svc_report.services]
    by_rev = sorted(items, key=lambda x: Decimal(str(x.get("recognized_revenue") or "0")), reverse=True)
    by_booked = sorted(items, key=lambda x: int(x.get("bookings_count") or 0), reverse=True)
    least_booked = sorted(items, key=lambda x: int(x.get("bookings_count") or 0))
    return {
        "ok": True,
        "boundary": svc_report.boundary.model_dump(mode="json"),
        "total_services_tracked": len(items),
        "top_services_by_revenue": by_rev[:10],
        "most_booked_services": by_booked[:10],
        "least_booked_services": least_booked[:5],
    }


async def _tool_get_staff_performance(
    db: AsyncSession, scope: OwnerToolScope, args: GetStaffPerformanceInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    if not (
        scope.user.is_owner
        or scope.user.has_permission("reports.staff", branch_id=eff_branch)
        or scope.user.has_permission("reports.finance", branch_id=eff_branch)
    ):
        return {
            "ok": False,
            "code": "PERMISSION_DENIED",
            "message_for_ai": "Staff performance requires 'reports.staff' or 'reports.finance' permission.",
        }
    ov = await ReportingService.get_overview_report(
        db=db,
        user=scope.user,
        from_date=args.from_date,
        to_date=args.to_date,
        branch_id=eff_branch,
    )
    perf = await CommissionService.get_staff_performance(
        db=db,
        user=scope.user,
        from_date=ov.boundary.from_date,
        to_date=ov.boundary.to_date,
        branch_id=eff_branch,
    )
    staff_rows = sorted(
        [
            {
                "staff_id": str(p.staff_id),
                "staff_name": p.staff_name,
                "completed_appointments": p.completed_appointments,
                "revenue_attributed": str(p.revenue_attributed),
                "utilisation_pct": p.utilisation_pct,
                "repeat_rate_pct": p.repeat_rate_pct,
                "net_commission": str(p.net_commission),
            }
            for p in perf
        ],
        key=lambda x: Decimal(str(x.get("revenue_attributed") or "0")),
        reverse=True,
    )
    return {
        "ok": True,
        "boundary": ov.boundary.model_dump(mode="json"),
        "staff_count": len(staff_rows),
        "staff_performance": staff_rows[:15],
        "top_stylist": staff_rows[0] if staff_rows else None,
    }


async def _tool_get_appointment_analytics(
    db: AsyncSession, scope: OwnerToolScope, args: GetAppointmentAnalyticsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    ov = await ReportingService.get_overview_report(
        db=db,
        user=scope.user,
        from_date=args.from_date,
        to_date=args.to_date,
        branch_id=eff_branch,
    )
    _, tz = _safe_zoneinfo(ov.boundary.timezone)
    _, start_utc, end_utc = _local_dates_to_utc_bounds(
        ov.boundary.from_date, ov.boundary.to_date, ov.boundary.timezone
    )
    conds = [
        Appointment.organization_id == scope.organization_id,
        Appointment.start_at >= start_utc,
        Appointment.start_at < end_utc,
    ]
    if eff_branch is not None:
        conds.append(Appointment.branch_id == eff_branch)
    elif not scope.is_org_wide:
        if not scope.allowed_branch_ids:
            return {"ok": True, "boundary": ov.boundary.model_dump(mode="json"), "total": 0}
        conds.append(Appointment.branch_id.in_(scope.allowed_branch_ids))

    rows = (
        await db.execute(select(Appointment.status, Appointment.start_at).where(*conds))
    ).all()
    status_counts: Dict[str, int] = {}
    hour_counts: Dict[int, int] = {}
    day_counts: Dict[str, int] = {}
    for st, starts_at in rows:
        status_counts[st] = status_counts.get(st, 0) + 1
        if starts_at is not None:
            local_dt = starts_at.astimezone(tz)
            hour_counts[local_dt.hour] = hour_counts.get(local_dt.hour, 0) + 1
            day_name = local_dt.strftime("%A")
            day_counts[day_name] = day_counts.get(day_name, 0) + 1

    peak_hours = [
        {"hour_24": h, "label": f"{h:02d}:00", "appointments": cnt}
        for h, cnt in sorted(hour_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
    ]
    popular_days = [
        {"day": d, "appointments": cnt}
        for d, cnt in sorted(day_counts.items(), key=lambda kv: kv[1], reverse=True)
    ]
    return {
        "ok": True,
        "boundary": ov.boundary.model_dump(mode="json"),
        "summary": ov.appointments.model_dump(mode="json"),
        "status_breakdown": status_counts,
        "peak_booking_hours": peak_hours,
        "popular_booking_days": popular_days,
        "daily_trend": [d.model_dump(mode="json") for d in ov.daily_trend[-14:]],
    }


async def _tool_get_payment_analytics(
    db: AsyncSession, scope: OwnerToolScope, args: GetPaymentAnalyticsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    if not (scope.user.is_owner or scope.user.has_permission("reports.finance", branch_id=eff_branch)):
        return {
            "ok": False,
            "code": "PERMISSION_DENIED",
            "message_for_ai": "Payment analytics require 'reports.finance' permission.",
        }
    fin = await ReportingService.get_finance_report(
        db=db,
        user=scope.user,
        from_date=args.from_date,
        to_date=args.to_date,
        branch_id=eff_branch,
    )
    _, start_utc, end_utc = _local_dates_to_utc_bounds(
        fin.boundary.from_date, fin.boundary.to_date, fin.boundary.timezone
    )
    conds = [
        Payment.organization_id == scope.organization_id,
        Payment.created_at >= start_utc,
        Payment.created_at < end_utc,
    ]
    if eff_branch is not None:
        conds.append(Payment.branch_id == eff_branch)
    elif not scope.is_org_wide and scope.allowed_branch_ids:
        conds.append(Payment.branch_id.in_(scope.allowed_branch_ids))

    pay_rows = (
        await db.execute(
            select(
                Payment.status,
                func.count(Payment.id),
                func.coalesce(func.sum(Payment.amount), 0),
                func.coalesce(func.sum(Payment.refunded_amount), 0),
            )
            .where(*conds)
            .group_by(Payment.status)
        )
    ).all()

    by_status = {
        st: {
            "count": int(cnt),
            "amount": str(Decimal(str(amt)).quantize(Decimal("0.01"))),
            "refunded_amount": str(Decimal(str(ref_amt)).quantize(Decimal("0.01"))),
        }
        for st, cnt, amt, ref_amt in pay_rows
    }
    paid_info = by_status.get("paid", {"count": 0, "amount": "0.00"})
    paid_count = paid_info["count"]
    avg_txn = (
        (Decimal(paid_info["amount"]) / Decimal(paid_count)).quantize(Decimal("0.01"))
        if paid_count > 0
        else Decimal("0.00")
    )
    return {
        "ok": True,
        "boundary": fin.boundary.model_dump(mode="json"),
        "revenue_summary": fin.revenue.model_dump(mode="json"),
        "by_tender": [t.model_dump(mode="json") for t in fin.by_tender],
        "by_purpose": [p.model_dump(mode="json") for p in fin.by_purpose],
        "by_status": by_status,
        "average_transaction_value": str(avg_txn),
        "deposits": fin.deposits.model_dump(mode="json"),
        "unpaid_completed_count": len(fin.unpaid_completed_appointments),
    }


async def _tool_compare_business_periods(
    db: AsyncSession, scope: OwnerToolScope, args: CompareBusinessPeriodsInput
) -> Dict[str, Any]:
    eff_branch = args.branch_id if args.branch_id is not None else scope.branch_id
    if args.current_to < args.current_from or args.previous_to < args.previous_from:
        return {"ok": False, "code": "INVALID_RANGE", "message_for_ai": "End date must be on or after start date."}

    curr = await ReportingService.get_overview_report(
        db=db,
        user=scope.user,
        from_date=args.current_from,
        to_date=args.current_to,
        branch_id=eff_branch,
    )
    prev = await ReportingService.get_overview_report(
        db=db,
        user=scope.user,
        from_date=args.previous_from,
        to_date=args.previous_to,
        branch_id=eff_branch,
    )

    def _pct_change(c: Decimal, p: Decimal) -> Optional[float]:
        if p == 0:
            return None
        return float(((c - p) / p * Decimal("100")).quantize(Decimal("0.1")))

    rev_curr = curr.revenue.recognized_revenue
    rev_prev = prev.revenue.recognized_revenue
    col_curr = curr.revenue.net_cash_collections
    col_prev = prev.revenue.net_cash_collections
    return {
        "ok": True,
        "current_period": {"from": str(args.current_from), "to": str(args.current_to)},
        "previous_period": {"from": str(args.previous_from), "to": str(args.previous_to)},
        "current_revenue": str(rev_curr),
        "previous_revenue": str(rev_prev),
        "revenue_delta": str((rev_curr - rev_prev).quantize(Decimal("0.01"))),
        "revenue_growth_pct": _pct_change(rev_curr, rev_prev),
        "current_net_collections": str(col_curr),
        "previous_net_collections": str(col_prev),
        "current_completed_appointments": curr.appointments.completed_count,
        "previous_completed_appointments": prev.appointments.completed_count,
        "completed_appointments_delta": curr.appointments.completed_count - prev.appointments.completed_count,
        "current_cancelled_appointments": curr.appointments.cancelled_count,
        "previous_cancelled_appointments": prev.appointments.cancelled_count,
        "current_average_ticket": str(curr.revenue.average_completed_ticket),
        "previous_average_ticket": str(prev.revenue.average_completed_ticket),
    }


# ============================================================================
# TOOL REGISTRY & EXECUTOR
# ============================================================================

ToolFn = Callable[[AsyncSession, OwnerToolScope, Any], Coroutine[Any, Any, Dict[str, Any]]]

OWNER_TOOL_REGISTRY: Dict[str, Tuple[type[BaseModel], ToolFn, Dict[str, Any]]] = {
    "get_dashboard_metrics": (
        GetDashboardMetricsInput,
        _tool_get_dashboard_metrics,
        {
            "description": "Retrieve live today snapshot metrics and directory counts for authorized branches.",
            "parameters": {
                "type": "object",
                "properties": {"branch_id": {"type": "string", "description": "Optional branch UUID"}},
                "additionalProperties": False,
            },
        },
    ),
    "get_revenue_reports": (
        GetRevenueReportsInput,
        _tool_get_revenue_reports,
        {
            "description": "Retrieve revenue definitions (active booked, completed recognized, cash collected, refunds, AR), cancellations, wallet liability, services, and staff performance.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "to_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "branch_id": {"type": "string"},
                    "include_wallet_liability": {"type": "boolean"},
                    "include_staff_performance": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_appointments": (
        GetAppointmentsInput,
        _tool_get_appointments,
        {
            "description": "Retrieve live appointments and booking statuses for authorized branch(es) over a local date range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string"},
                    "to_date": {"type": "string"},
                    "branch_id": {"type": "string"},
                    "status": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_customer_insights": (
        GetCustomerInsightsInput,
        _tool_get_customer_insights,
        {
            "description": "Retrieve customer acquisition, new vs returning visits, repeat share, opt-in rates, inactive 60+ day count, and top spenders.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string"},
                    "to_date": {"type": "string"},
                    "branch_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_inventory_status": (
        GetInventoryStatusInput,
        _tool_get_inventory_status,
        {
            "description": "Retrieve branch-scoped inventory stock levels, low-stock alerts, out-of-stock SKUs, and stock cost value.",
            "parameters": {
                "type": "object",
                "properties": {
                    "branch_id": {"type": "string"},
                    "low_stock_only": {"type": "boolean"},
                    "include_inactive": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_available_slots": (
        GetAvailableSlotsInput,
        _tool_get_available_slots,
        {
            "description": "Check live unconflicted staff booking slots for a branch service and date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "branch_id": {"type": "string"},
                    "service_query": {"type": "string"},
                    "service_id": {"type": "string"},
                    "target_date": {"type": "string"},
                    "staff_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "prepare_campaign_offer": (
        PrepareCampaignOfferInput,
        _tool_prepare_campaign_offer,
        {
            "description": "Validate offer discount caps, WhatsApp template, and audience reach to prepare a campaign draft requiring explicit confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "campaign_type": {"type": "string", "enum": ["festive_offer", "birthday_offer", "inactive_winback", "repeat_service_reminder"]},
                    "template_key": {"type": "string", "enum": ["festive_offer", "inactive_winback", "birthday_offer", "repeat_service_reminder"]},
                    "offer_text": {"type": "string"},
                    "discount_type": {"type": "string", "enum": ["percent", "fixed"]},
                    "discount_value": {"type": "number"},
                    "promo_code": {"type": "string"},
                    "max_discount": {"type": "number"},
                    "valid_days": {"type": "integer"},
                    "min_subtotal": {"type": "number"},
                    "branch_id": {"type": "string"},
                    "segment_id": {"type": "string"},
                    "submit_for_approval": {"type": "boolean"},
                },
                "required": ["name", "offer_text", "discount_value"],
                "additionalProperties": False,
            },
        },
    ),
    "confirm_campaign_offer": (
        ConfirmCampaignOfferInput,
        _tool_confirm_campaign_offer,
        {
            "description": "Confirm and persist a previously prepared campaign/offer pending action after explicit owner confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "confirmation_id": {"type": "string"},
                    "submit_for_approval": {"type": "boolean"},
                },
                "required": ["confirmation_id"],
                "additionalProperties": False,
            },
        },
    ),
    "get_branch_performance": (
        GetBranchPerformanceInput,
        _tool_get_branch_performance,
        {
            "description": "Compare revenue, completed/cancelled appointments, and average ticket across all authorized branches.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "to_date": {"type": "string", "description": "YYYY-MM-DD"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_service_analytics": (
        GetServiceAnalyticsInput,
        _tool_get_service_analytics,
        {
            "description": "Retrieve most booked, least booked, and highest-revenue services plus cancellation counts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "to_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "branch_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_staff_performance": (
        GetStaffPerformanceInput,
        _tool_get_staff_performance,
        {
            "description": "Retrieve ranked stylist performance, completed appointments, attributed revenue, and net commission.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "to_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "branch_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_appointment_analytics": (
        GetAppointmentAnalyticsInput,
        _tool_get_appointment_analytics,
        {
            "description": "Retrieve appointment status breakdown, completion/cancellation/no-show rates, peak booking hours, popular days, and daily trends.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "to_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "branch_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "get_payment_analytics": (
        GetPaymentAnalyticsInput,
        _tool_get_payment_analytics,
        {
            "description": "Retrieve payment method breakdown, paid/pending/failed/refunded counts and amounts, and average transaction value.",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "to_date": {"type": "string", "description": "YYYY-MM-DD"},
                    "branch_id": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    ),
    "compare_business_periods": (
        CompareBusinessPeriodsInput,
        _tool_compare_business_periods,
        {
            "description": "Compare revenue, net collections, completed/cancelled appointments, and average ticket between two date ranges.",
            "parameters": {
                "type": "object",
                "properties": {
                    "current_from": {"type": "string", "description": "YYYY-MM-DD"},
                    "current_to": {"type": "string", "description": "YYYY-MM-DD"},
                    "previous_from": {"type": "string", "description": "YYYY-MM-DD"},
                    "previous_to": {"type": "string", "description": "YYYY-MM-DD"},
                    "branch_id": {"type": "string"},
                },
                "required": ["current_from", "current_to", "previous_from", "previous_to"],
                "additionalProperties": False,
            },
        },
    ),
}


def _nullable_optional_params(params: Dict[str, Any]) -> Dict[str, Any]:
    required = set(params.get("required") or [])
    props = {}
    for k, v in (params.get("properties") or {}).items():
        spec = dict(v)
        if k not in required and isinstance(spec.get("type"), str):
            spec["type"] = [spec["type"], "null"]
        props[k] = spec
    return {**params, "properties": props}


def get_owner_tool_schemas() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": meta["description"],
                "parameters": _nullable_optional_params(meta["parameters"]),
            },
        }
        for name, (_, _, meta) in OWNER_TOOL_REGISTRY.items()
    ]


async def execute_owner_tool(
    db: AsyncSession,
    scope: OwnerToolScope,
    tool_name: str,
    raw_arguments: Dict[str, Any],
) -> Dict[str, Any]:
    """Validates tool input, checks permissions, executes handler, and logs safely to `ai_action_logs`."""
    started = time.perf_counter()
    entry = OWNER_TOOL_REGISTRY.get(tool_name)
    safe_args = redact_for_ai_log(raw_arguments or {})

    if not entry:
        latency_ms = int((time.perf_counter() - started) * 1000)
        out = {"ok": False, "error": "UNKNOWN_TOOL", "message": f"Tool '{tool_name}' is not registered."}
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=None,
                actor_kind="owner_assistant",
                tool_name=tool_name,
                arguments=safe_args,
                result_summary=out,
                status="rejected",
                latency_ms=latency_ms,
                llm_model=scope.llm_model,
                prompt_version=scope.prompt_version,
            )
        )
        await db.commit()
        return out

    schema_cls, fn, _ = entry
    try:
        validated = schema_cls.model_validate(raw_arguments or {})
    except ValidationError as ve:
        latency_ms = int((time.perf_counter() - started) * 1000)
        out = {
            "ok": False,
            "error": "INVALID_TOOL_ARGUMENTS",
            "message": f"Validation error: {ve.errors()[0]['msg'] if ve.errors() else str(ve)}",
        }
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=None,
                actor_kind="owner_assistant",
                tool_name=tool_name,
                arguments=safe_args,
                result_summary=out,
                status="rejected",
                latency_ms=latency_ms,
                llm_model=scope.llm_model,
                prompt_version=scope.prompt_version,
            )
        )
        await db.commit()
        return out

    try:
        result = await fn(db, scope, validated)
        log_status = "ok"
    except AppException as ae:
        result = {"ok": False, "error": ae.code, "message": ae.message, "status_code": ae.status_code}
        log_status = "rejected" if ae.status_code in (400, 403, 404, 409) else "error"
    except Exception as exc:
        logger.exception("Owner AI tool '%s' failed unexpectedly", tool_name)
        result = {"ok": False, "error": "TOOL_EXECUTION_ERROR", "message": str(exc)[:300]}
        log_status = "error"

    latency_ms = int((time.perf_counter() - started) * 1000)
    db.add(
        AIActionLog(
            id=generate_uuid(),
            organization_id=scope.organization_id,
            branch_id=scope.branch_id,
            conversation_id=None,
            actor_kind="owner_assistant",
            tool_name=tool_name,
            arguments=safe_args,
            result_summary=redact_for_ai_log(
                {"ok": result.get("ok"), "error": result.get("error"), "keys": list(result.keys())}
            ),
            status=log_status,
            latency_ms=latency_ms,
            llm_model=scope.llm_model,
            prompt_version=scope.prompt_version,
        )
    )
    await db.commit()
    return result
