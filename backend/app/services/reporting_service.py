"""Step 27: Production Database Analytics & Financial Reporting Service."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import io
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid
import zoneinfo

from sqlalchemy import and_, case, desc, distinct, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cached_fetch, user_scope_key
from app.core.errors import AppException
from app.db.base import generate_uuid
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.audit import AuditLog
from app.models.catalog import Service, ServiceCategory
from app.models.customer import Customer
from app.models.payment import Payment, Refund
from app.models.tenancy import Branch, Organization
from app.models.wallet import CancellationRecord, Wallet, WalletTransaction
from app.schemas.auth import UserSummary
from app.schemas.reports import (
    AppointmentStatusSummary,
    CancellationInitiatorItem,
    CancellationOutcomeItem,
    CancellationReportResponse,
    CategoryAnalyticsItem,
    CustomerSourceItem,
    CustomerTrendsResponse,
    DailyCustomerVisitPoint,
    DailyTrendPoint,
    DepositFunnelSummary,
    FinanceReportResponse,
    PeriodComparisonDelta,
    PurposeBreakdownItem,
    RecentCancellationItem,
    ReportPeriodBoundary,
    ReportsOverviewResponse,
    RevenueDefinitionsSummary,
    ServiceAnalyticsItem,
    ServiceAnalyticsResponse,
    SourceBreakdownItem,
    TenderBreakdownItem,
    TopCustomerItem,
    TopWalletHolderItem,
    UnpaidCompletedAppointmentItem,
    WalletFlowSummary,
    WalletLiabilityResponse,
)

DECIMAL_ZERO = Decimal("0.00")
Q2 = Decimal("0.01")

ACTIVE_BOOKED_STATUSES = (
    "pending_payment",
    "confirmed",
    "checked_in",
    "in_service",
    "completed",
)
LOST_BOOKING_STATUSES = ("cancelled", "no_show")
VALID_BOOKING_STATUSES = ACTIVE_BOOKED_STATUSES + LOST_BOOKING_STATUSES
CAPTURED_PAYMENT_STATUSES = ("paid", "partially_refunded", "refunded")
SETTLED_REFUND_STATUSES = ("processed", "manual")
OPEN_AR_STATUSES = ("pending_payment", "confirmed", "checked_in", "in_service")


@dataclass
class ResolvedReportScope:
    organization_id: uuid.UUID
    branch_ids: Optional[List[uuid.UUID]]  # None => all branches in org (org-wide access)
    boundary: ReportPeriodBoundary
    prev_start_utc: datetime
    prev_end_utc: datetime
    tz_name: str


def _q2(value: Any) -> Decimal:
    if value is None:
        return DECIMAL_ZERO
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(Q2, rounding=ROUND_HALF_UP)


def _pct(numerator: int | Decimal | float, denominator: int | Decimal | float) -> float:
    den = float(denominator or 0)
    if den <= 0:
        return 0.0
    return round((float(numerator or 0) / den) * 100.0, 2)


def _delta_pct(current: int | Decimal, previous: int | Decimal) -> Optional[float]:
    prev_f = float(previous or 0)
    curr_f = float(current or 0)
    if prev_f == 0:
        return None if curr_f == 0 else 100.0
    return round(((curr_f - prev_f) / prev_f) * 100.0, 2)


def _csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def _safe_zoneinfo(tz_name: Optional[str]) -> Tuple[str, zoneinfo.ZoneInfo]:
    for candidate in (tz_name, "Asia/Kolkata", "UTC"):
        if not candidate:
            continue
        try:
            return candidate, zoneinfo.ZoneInfo(candidate)
        except Exception:
            continue
    return "UTC", zoneinfo.ZoneInfo("UTC")


def _local_dates_to_utc_bounds(
    from_date: date,
    to_date: date,
    tz_name: Optional[str],
) -> Tuple[str, datetime, datetime]:
    """Converts inclusive local dates [from_date, to_date] to half-open UTC [start_utc, end_utc)."""
    resolved_name, tz = _safe_zoneinfo(tz_name)
    local_start = datetime.combine(from_date, time.min, tzinfo=tz)
    local_end_excl = datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=tz)
    return (
        resolved_name,
        local_start.astimezone(timezone.utc),
        local_end_excl.astimezone(timezone.utc),
    )


class ReportingService:
    """Optimized PostgreSQL aggregate reporting engine with strict financial boundary clarity."""

    @staticmethod
    def resolve_user_branch_access(
        user: UserSummary,
        permission_code: str,
        requested_branch_id: Optional[uuid.UUID] = None,
    ) -> Tuple[bool, List[uuid.UUID]]:
        """
        Determines whether user has org-wide permission or a restricted list of branch IDs.
        Returns (is_org_wide, allowed_branch_ids). Raises 403 if requested branch is unauthorized.
        """
        if user.is_owner or "*" in user.permissions:
            return True, []

        org_wide = False
        allowed: List[uuid.UUID] = []
        for assignment in user.roles:
            has_perm = "*" in assignment.permissions or permission_code in assignment.permissions
            if not has_perm:
                continue
            if assignment.branch_id is None:
                org_wide = True
            elif assignment.branch_id not in allowed:
                allowed.append(assignment.branch_id)

        if org_wide:
            return True, []

        if not allowed:
            raise AppException(
                "PERMISSION_DENIED",
                f"Missing required permission '{permission_code}'.",
                status_code=403,
            )

        if requested_branch_id is not None and requested_branch_id not in allowed:
            raise AppException(
                "PERMISSION_DENIED",
                "Access denied for requested branch scope.",
                status_code=403,
            )

        return False, allowed

    @staticmethod
    async def _resolve_scope_and_window(
        db: AsyncSession,
        user: UserSummary,
        permission_code: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> ResolvedReportScope:
        is_org_wide, allowed_branches = ReportingService.resolve_user_branch_access(
            user=user,
            permission_code=permission_code,
            requested_branch_id=branch_id,
        )

        # Fetch organization + relevant active branches
        org_row = (
            await db.execute(select(Organization).where(Organization.id == user.organization_id))
        ).scalar_one_or_none()
        org_tz = org_row.timezone if org_row else "Asia/Kolkata"

        selected_branch: Optional[Branch] = None
        scoped_branch_ids: Optional[List[uuid.UUID]] = None
        scope_label = "All Branches"
        authorized_branch_count = 0

        if branch_id is not None:
            selected_branch = (
                await db.execute(
                    select(Branch).where(
                        Branch.id == branch_id,
                        Branch.organization_id == user.organization_id,
                        Branch.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if not selected_branch:
                raise AppException(
                    "BRANCH_NOT_FOUND",
                    f"Branch '{branch_id}' was not found in your organization.",
                    status_code=404,
                )
            scoped_branch_ids = [selected_branch.id]
            scope_label = f"{selected_branch.name} ({selected_branch.code})"
            authorized_branch_count = 1
            raw_tz = selected_branch.timezone or org_tz
        elif not is_org_wide:
            scoped_branch_ids = allowed_branches
            branches_res = (
                await db.execute(
                    select(Branch).where(
                        Branch.organization_id == user.organization_id,
                        Branch.id.in_(allowed_branches),
                        Branch.deleted_at.is_(None),
                    )
                )
            ).scalars().all()
            authorized_branch_count = len(branches_res) or len(allowed_branches)
            if len(branches_res) == 1:
                selected_branch = branches_res[0]
                scope_label = f"{selected_branch.name} ({selected_branch.code})"
                raw_tz = selected_branch.timezone or org_tz
            else:
                scope_label = f"{authorized_branch_count} Assigned Branches"
                raw_tz = branches_res[0].timezone if branches_res else org_tz
        else:
            count_res = (
                await db.execute(
                    select(func.count(Branch.id)).where(
                        Branch.organization_id == user.organization_id,
                        Branch.deleted_at.is_(None),
                    )
                )
            ).scalar()
            authorized_branch_count = int(count_res or 0)
            raw_tz = org_tz

        resolved_tz_name, tz = _safe_zoneinfo(raw_tz)
        today_local = datetime.now(tz).date()
        eff_to = to_date or today_local
        eff_from = from_date or (eff_to - timedelta(days=29))

        if eff_from > eff_to:
            raise AppException(
                "INVALID_DATE_RANGE",
                "from_date cannot be after to_date.",
                status_code=400,
            )
        span_days = (eff_to - eff_from).days + 1
        if span_days > 366:
            raise AppException(
                "DATE_RANGE_TOO_LARGE",
                "Report date range cannot exceed 366 days.",
                status_code=400,
            )

        _, start_utc, end_utc = _local_dates_to_utc_bounds(eff_from, eff_to, resolved_tz_name)
        prev_to = eff_from - timedelta(days=1)
        prev_from = prev_to - timedelta(days=span_days - 1)
        _, prev_start_utc, prev_end_utc = _local_dates_to_utc_bounds(
            prev_from, prev_to, resolved_tz_name
        )

        boundary = ReportPeriodBoundary(
            from_date=eff_from,
            to_date=eff_to,
            timezone=resolved_tz_name,
            branch_id=selected_branch.id if selected_branch else None,
            branch_name=selected_branch.name if selected_branch else None,
            branch_scope_label=scope_label,
            authorized_branch_count=authorized_branch_count,
            start_utc=start_utc,
            end_utc=end_utc,
            previous_from_date=prev_from,
            previous_to_date=prev_to,
        )
        return ResolvedReportScope(
            organization_id=user.organization_id,
            branch_ids=scoped_branch_ids,
            boundary=boundary,
            prev_start_utc=prev_start_utc,
            prev_end_utc=prev_end_utc,
            tz_name=resolved_tz_name,
        )

    @staticmethod
    def _branch_filter(col: Any, branch_ids: Optional[Sequence[uuid.UUID]]) -> List[Any]:
        if branch_ids is None:
            return []
        if len(branch_ids) == 1:
            return [col == branch_ids[0]]
        return [col.in_(branch_ids)]

    @staticmethod
    def build_revenue_summary(
        *,
        active_booked_revenue: Any,
        cancelled_noshow_booked_value: Any,
        expired_hold_value: Any,
        recognized_revenue: Any,
        recognized_subtotal: Any,
        recognized_discount_total: Any,
        recognized_surge_total: Any,
        recognized_tax_total: Any,
        completed_count: int,
        gross_collected_payments: Any,
        refunds_processed: Any,
        wallet_applied_completed: Any,
        completed_unpaid_balance_due: Any,
        upcoming_balance_due: Any,
        advance_collected: Any,
        pending_deposit_amount: Any,
    ) -> RevenueDefinitionsSummary:
        rec_rev = _q2(recognized_revenue)
        rec_tax = _q2(recognized_tax_total)
        gross_coll = _q2(gross_collected_payments)
        refunds = _q2(refunds_processed)
        avg_ticket = _q2(rec_rev / completed_count) if completed_count > 0 else DECIMAL_ZERO
        return RevenueDefinitionsSummary(
            active_booked_revenue=_q2(active_booked_revenue),
            cancelled_noshow_booked_value=_q2(cancelled_noshow_booked_value),
            expired_hold_value=_q2(expired_hold_value),
            recognized_revenue=rec_rev,
            recognized_subtotal=_q2(recognized_subtotal),
            recognized_discount_total=_q2(recognized_discount_total),
            recognized_surge_total=_q2(recognized_surge_total),
            recognized_tax_total=rec_tax,
            recognized_net_of_tax=_q2(rec_rev - rec_tax),
            average_completed_ticket=avg_ticket,
            gross_collected_payments=gross_coll,
            refunds_processed=refunds,
            net_cash_collections=_q2(gross_coll - refunds),
            wallet_applied_completed=_q2(wallet_applied_completed),
            completed_unpaid_balance_due=_q2(completed_unpaid_balance_due),
            upcoming_balance_due=_q2(upcoming_balance_due),
            advance_collected=_q2(advance_collected),
            pending_deposit_amount=_q2(pending_deposit_amount),
        )

    @staticmethod
    async def _query_window_aggregates(
        db: AsyncSession,
        scope: ResolvedReportScope,
        start_utc: datetime,
        end_utc: datetime,
        source_filter: Optional[str] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> Tuple[RevenueDefinitionsSummary, AppointmentStatusSummary]:
        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)

        appt_filters: List[Any] = [
            Appointment.organization_id == scope.organization_id,
            Appointment.start_at >= start_utc,
            Appointment.start_at < end_utc,
            *b_filter_appt,
        ]
        if source_filter:
            appt_filters.append(Appointment.source == source_filter)
        if staff_id:
            staff_appt_sub = (
                select(distinct(DBAppointmentService.appointment_id))
                .where(
                    DBAppointmentService.staff_id == staff_id,
                    DBAppointmentService.appointment_id.is_not(None),
                )
            )
            appt_filters.append(Appointment.id.in_(staff_appt_sub))

        appt_stmt = select(
            func.count(case((Appointment.status != "expired", 1))).label("total_valid"),
            func.count(case((Appointment.status == "pending_payment", 1))).label("pending_payment"),
            func.count(case((Appointment.status == "confirmed", 1))).label("confirmed"),
            func.count(case((Appointment.status == "checked_in", 1))).label("checked_in"),
            func.count(case((Appointment.status == "in_service", 1))).label("in_service"),
            func.count(case((Appointment.status == "completed", 1))).label("completed"),
            func.count(case((Appointment.status == "cancelled", 1))).label("cancelled"),
            func.count(case((Appointment.status == "no_show", 1))).label("no_show"),
            func.count(case((Appointment.status == "expired", 1))).label("expired"),
            func.coalesce(
                func.sum(
                    case(
                        (Appointment.status.in_(ACTIVE_BOOKED_STATUSES), Appointment.grand_total),
                        else_=0,
                    )
                ),
                0,
            ).label("active_booked_rev"),
            func.coalesce(
                func.sum(
                    case(
                        (Appointment.status.in_(LOST_BOOKING_STATUSES), Appointment.grand_total),
                        else_=0,
                    )
                ),
                0,
            ).label("lost_booked_rev"),
            func.coalesce(
                func.sum(case((Appointment.status == "expired", Appointment.grand_total), else_=0)),
                0,
            ).label("expired_hold_val"),
            func.coalesce(
                func.sum(case((Appointment.status == "completed", Appointment.grand_total), else_=0)),
                0,
            ).label("recognized_rev"),
            func.coalesce(
                func.sum(case((Appointment.status == "completed", Appointment.subtotal), else_=0)),
                0,
            ).label("recognized_sub"),
            func.coalesce(
                func.sum(case((Appointment.status == "completed", Appointment.discount_total), else_=0)),
                0,
            ).label("recognized_disc"),
            func.coalesce(
                func.sum(case((Appointment.status == "completed", Appointment.surge_total), else_=0)),
                0,
            ).label("recognized_surge"),
            func.coalesce(
                func.sum(case((Appointment.status == "completed", Appointment.tax_total), else_=0)),
                0,
            ).label("recognized_tax"),
            func.coalesce(
                func.sum(
                    case((Appointment.status == "completed", Appointment.wallet_applied), else_=0)
                ),
                0,
            ).label("wallet_applied"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(Appointment.status == "completed", Appointment.balance_due > 0),
                            Appointment.balance_due,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("completed_ar"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(Appointment.status.in_(OPEN_AR_STATUSES), Appointment.balance_due > 0),
                            Appointment.balance_due,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("upcoming_due"),
        ).where(*appt_filters)

        appt_row = (await db.execute(appt_stmt)).one()

        # Cash collections in window (by payment capture timestamp)
        pay_ts = func.coalesce(Payment.paid_at, Payment.created_at)
        b_filter_pay = ReportingService._branch_filter(Payment.branch_id, scope.branch_ids)
        pay_filters: List[Any] = [
            Payment.organization_id == scope.organization_id,
            pay_ts >= start_utc,
            pay_ts < end_utc,
            *b_filter_pay,
        ]
        pay_stmt = select(
            func.coalesce(
                func.sum(
                    case((Payment.status.in_(CAPTURED_PAYMENT_STATUSES), Payment.amount), else_=0)
                ),
                0,
            ).label("gross_collected"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Payment.status.in_(CAPTURED_PAYMENT_STATUSES),
                                Payment.purpose == "advance",
                            ),
                            Payment.amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("advance_collected"),
        ).where(*pay_filters)
        pay_row = (await db.execute(pay_stmt)).one()

        # Pending advance deposits currently awaiting payment (created within window)
        pending_stmt = select(
            func.coalesce(func.sum(Payment.amount), 0)
        ).where(
            Payment.organization_id == scope.organization_id,
            Payment.status.in_(("created", "pending")),
            Payment.purpose == "advance",
            Payment.created_at >= start_utc,
            Payment.created_at < end_utc,
            *b_filter_pay,
        )
        pending_dep_amt = (await db.execute(pending_stmt)).scalar() or 0

        # Refunds processed in window (joined with Payment for branch filter)
        ref_ts = func.coalesce(Refund.processed_at, Refund.created_at)
        ref_filters: List[Any] = [
            Refund.organization_id == scope.organization_id,
            Refund.status.in_(SETTLED_REFUND_STATUSES),
            ref_ts >= start_utc,
            ref_ts < end_utc,
            *b_filter_pay,
        ]
        ref_stmt = (
            select(func.coalesce(func.sum(Refund.amount), 0))
            .select_from(Refund)
            .join(Payment, Payment.id == Refund.payment_id)
            .where(*ref_filters)
        )
        refunds_amt = (await db.execute(ref_stmt)).scalar() or 0

        total_valid = int(appt_row.total_valid or 0)
        completed_cnt = int(appt_row.completed or 0)
        cancelled_cnt = int(appt_row.cancelled or 0)
        noshow_cnt = int(appt_row.no_show or 0)

        appt_summary = AppointmentStatusSummary(
            total_valid_bookings=total_valid,
            pending_payment_count=int(appt_row.pending_payment or 0),
            confirmed_count=int(appt_row.confirmed or 0),
            checked_in_count=int(appt_row.checked_in or 0),
            in_service_count=int(appt_row.in_service or 0),
            completed_count=completed_cnt,
            cancelled_count=cancelled_cnt,
            no_show_count=noshow_cnt,
            expired_count=int(appt_row.expired or 0),
            completion_rate_pct=_pct(completed_cnt, total_valid),
            cancellation_rate_pct=_pct(cancelled_cnt, total_valid),
            noshow_rate_pct=_pct(noshow_cnt, total_valid),
        )

        rev_summary = ReportingService.build_revenue_summary(
            active_booked_revenue=appt_row.active_booked_rev,
            cancelled_noshow_booked_value=appt_row.lost_booked_rev,
            expired_hold_value=appt_row.expired_hold_val,
            recognized_revenue=appt_row.recognized_rev,
            recognized_subtotal=appt_row.recognized_sub,
            recognized_discount_total=appt_row.recognized_disc,
            recognized_surge_total=appt_row.recognized_surge,
            recognized_tax_total=appt_row.recognized_tax,
            completed_count=completed_cnt,
            gross_collected_payments=pay_row.gross_collected,
            refunds_processed=refunds_amt,
            wallet_applied_completed=appt_row.wallet_applied,
            completed_unpaid_balance_due=appt_row.completed_ar,
            upcoming_balance_due=appt_row.upcoming_due,
            advance_collected=pay_row.advance_collected,
            pending_deposit_amount=pending_dep_amt,
        )
        return rev_summary, appt_summary

    @staticmethod
    async def _query_daily_trend(
        db: AsyncSession,
        scope: ResolvedReportScope,
        source_filter: Optional[str] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> List[DailyTrendPoint]:
        start_utc = scope.boundary.start_utc
        end_utc = scope.boundary.end_utc
        tz_name = scope.tz_name

        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)
        appt_local_day = func.date(func.timezone(tz_name, Appointment.start_at)).label("d")
        appt_filters: List[Any] = [
            Appointment.organization_id == scope.organization_id,
            Appointment.start_at >= start_utc,
            Appointment.start_at < end_utc,
            *b_filter_appt,
        ]
        if source_filter:
            appt_filters.append(Appointment.source == source_filter)
        if staff_id:
            appt_filters.append(
                Appointment.id.in_(
                    select(distinct(DBAppointmentService.appointment_id)).where(
                        DBAppointmentService.staff_id == staff_id,
                        DBAppointmentService.appointment_id.is_not(None),
                    )
                )
            )

        appt_daily_rows = (
            await db.execute(
                select(
                    appt_local_day,
                    func.count(case((Appointment.status != "expired", 1))).label("total"),
                    func.count(case((Appointment.status == "completed", 1))).label("completed"),
                    func.count(case((Appointment.status.in_(LOST_BOOKING_STATUSES), 1))).label("lost"),
                    func.coalesce(
                        func.sum(
                            case(
                                (Appointment.status.in_(ACTIVE_BOOKED_STATUSES), Appointment.grand_total),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("active_booked"),
                    func.coalesce(
                        func.sum(
                            case((Appointment.status == "completed", Appointment.grand_total), else_=0)
                        ),
                        0,
                    ).label("recognized"),
                )
                .where(*appt_filters)
                .group_by(literal_column("1"))
            )
        ).all()

        pay_ts = func.coalesce(Payment.paid_at, Payment.created_at)
        pay_local_day = func.date(func.timezone(tz_name, pay_ts)).label("d")
        b_filter_pay = ReportingService._branch_filter(Payment.branch_id, scope.branch_ids)
        pay_daily_rows = (
            await db.execute(
                select(
                    pay_local_day,
                    func.coalesce(func.sum(Payment.amount), 0).label("collected"),
                )
                .where(
                    Payment.organization_id == scope.organization_id,
                    Payment.status.in_(CAPTURED_PAYMENT_STATUSES),
                    pay_ts >= start_utc,
                    pay_ts < end_utc,
                    *b_filter_pay,
                )
                .group_by(literal_column("1"))
            )
        ).all()

        ref_ts = func.coalesce(Refund.processed_at, Refund.created_at)
        ref_local_day = func.date(func.timezone(tz_name, ref_ts)).label("d")
        ref_daily_rows = (
            await db.execute(
                select(
                    ref_local_day,
                    func.coalesce(func.sum(Refund.amount), 0).label("refunded"),
                )
                .select_from(Refund)
                .join(Payment, Payment.id == Refund.payment_id)
                .where(
                    Refund.organization_id == scope.organization_id,
                    Refund.status.in_(SETTLED_REFUND_STATUSES),
                    ref_ts >= start_utc,
                    ref_ts < end_utc,
                    *b_filter_pay,
                )
                .group_by(literal_column("1"))
            )
        ).all()

        buckets: Dict[date, DailyTrendPoint] = {}
        cursor = scope.boundary.from_date
        while cursor <= scope.boundary.to_date:
            buckets[cursor] = DailyTrendPoint(local_date=cursor)
            cursor += timedelta(days=1)

        for r in appt_daily_rows:
            d = r.d
            if isinstance(d, datetime):
                d = d.date()
            if d in buckets:
                buckets[d].total_bookings = int(r.total or 0)
                buckets[d].completed_bookings = int(r.completed or 0)
                buckets[d].cancelled_or_noshow = int(r.lost or 0)
                buckets[d].active_booked_revenue = _q2(r.active_booked)
                buckets[d].recognized_revenue = _q2(r.recognized)

        for r in pay_daily_rows:
            d = r.d
            if isinstance(d, datetime):
                d = d.date()
            if d in buckets:
                buckets[d].collected_cash = _q2(r.collected)

        for r in ref_daily_rows:
            d = r.d
            if isinstance(d, datetime):
                d = d.date()
            if d in buckets:
                buckets[d].refunded_cash = _q2(r.refunded)

        return [buckets[k] for k in sorted(buckets.keys())]

    @staticmethod
    async def get_overview_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
        source_filter: Optional[str] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> ReportsOverviewResponse:
        cache_key = (
            f"reports:overview:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{branch_id}:{source_filter}:{staff_id}"
        )

        async def _load() -> ReportsOverviewResponse:
            return await ReportingService._compute_overview_report(
                db=db,
                user=user,
                from_date=from_date,
                to_date=to_date,
                branch_id=branch_id,
                source_filter=source_filter,
                staff_id=staff_id,
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_overview_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
        source_filter: Optional[str] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> ReportsOverviewResponse:
        scope = await ReportingService._resolve_scope_and_window(
            db=db,
            user=user,
            permission_code="reports.view",
            from_date=from_date,
            to_date=to_date,
            branch_id=branch_id,
        )

        rev, appts = await ReportingService._query_window_aggregates(
            db=db,
            scope=scope,
            start_utc=scope.boundary.start_utc,
            end_utc=scope.boundary.end_utc,
            source_filter=source_filter,
            staff_id=staff_id,
        )
        prev_rev, prev_appts = await ReportingService._query_window_aggregates(
            db=db,
            scope=scope,
            start_utc=scope.prev_start_utc,
            end_utc=scope.prev_end_utc,
            source_filter=source_filter,
            staff_id=staff_id,
        )

        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)
        src_filters: List[Any] = [
            Appointment.organization_id == scope.organization_id,
            Appointment.start_at >= scope.boundary.start_utc,
            Appointment.start_at < scope.boundary.end_utc,
            Appointment.status != "expired",
            *b_filter_appt,
        ]
        if source_filter:
            src_filters.append(Appointment.source == source_filter)
        if staff_id:
            src_filters.append(
                Appointment.id.in_(
                    select(distinct(DBAppointmentService.appointment_id)).where(
                        DBAppointmentService.staff_id == staff_id,
                        DBAppointmentService.appointment_id.is_not(None),
                    )
                )
            )

        src_rows = (
            await db.execute(
                select(
                    Appointment.source,
                    func.count(Appointment.id).label("cnt"),
                    func.count(case((Appointment.status == "completed", 1))).label("completed"),
                    func.count(case((Appointment.status.in_(LOST_BOOKING_STATUSES), 1))).label("lost"),
                    func.coalesce(
                        func.sum(
                            case((Appointment.status == "completed", Appointment.grand_total), else_=0)
                        ),
                        0,
                    ).label("recognized"),
                )
                .where(*src_filters)
                .group_by(Appointment.source)
                .order_by(desc("recognized"), desc("cnt"))
            )
        ).all()

        sources = [
            SourceBreakdownItem(
                source=r.source or "unknown",
                bookings_count=int(r.cnt or 0),
                completed_count=int(r.completed or 0),
                cancelled_count=int(r.lost or 0),
                recognized_revenue=_q2(r.recognized),
            )
            for r in src_rows
        ]

        daily_trend = await ReportingService._query_daily_trend(
            db=db, scope=scope, source_filter=source_filter, staff_id=staff_id
        )

        comparison = PeriodComparisonDelta(
            recognized_revenue_prev=prev_rev.recognized_revenue,
            recognized_revenue_delta_pct=_delta_pct(
                rev.recognized_revenue, prev_rev.recognized_revenue
            ),
            net_collections_prev=prev_rev.net_cash_collections,
            net_collections_delta_pct=_delta_pct(
                rev.net_cash_collections, prev_rev.net_cash_collections
            ),
            completed_bookings_prev=prev_appts.completed_count,
            completed_bookings_delta_pct=_delta_pct(
                appts.completed_count, prev_appts.completed_count
            ),
        )

        notes = {
            "active_booked_revenue": "Scheduled appointment value (pending_payment, confirmed, checked_in, in_service, completed); excludes expired holds.",
            "recognized_revenue": "Accrual revenue strictly from completed appointments (grand_total) scheduled within the local date range.",
            "net_cash_collections": "Verified captured payments (paid_at/created_at in range) minus processed/manual refunds.",
            "wallet_applied_completed": "Prepaid customer wallet credits redeemed on completed visits; shown separately from new cash inflow.",
            "completed_unpaid_balance_due": "True accounts receivable: unpaid balance_due remaining on completed appointments.",
        }

        return ReportsOverviewResponse(
            boundary=scope.boundary,
            revenue=rev,
            appointments=appts,
            source_breakdown=sources,
            daily_trend=daily_trend,
            comparison=comparison,
            definitions_notes=notes,
        )

    @staticmethod
    async def get_finance_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> FinanceReportResponse:
        cache_key = (
            f"reports:finance:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{branch_id}"
        )

        async def _load() -> FinanceReportResponse:
            return await ReportingService._compute_finance_report(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_finance_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> FinanceReportResponse:
        scope = await ReportingService._resolve_scope_and_window(
            db=db,
            user=user,
            permission_code="reports.finance",
            from_date=from_date,
            to_date=to_date,
            branch_id=branch_id,
        )
        rev, _ = await ReportingService._query_window_aggregates(
            db=db,
            scope=scope,
            start_utc=scope.boundary.start_utc,
            end_utc=scope.boundary.end_utc,
        )
        daily_trend = await ReportingService._query_daily_trend(db=db, scope=scope)

        start_utc = scope.boundary.start_utc
        end_utc = scope.boundary.end_utc
        pay_ts = func.coalesce(Payment.paid_at, Payment.created_at)
        b_filter_pay = ReportingService._branch_filter(Payment.branch_id, scope.branch_ids)

        tender_rows = (
            await db.execute(
                select(
                    Payment.method.label("method"),
                    Payment.gateway.label("gateway"),
                    func.count(Payment.id).label("cnt"),
                    func.coalesce(func.sum(Payment.amount), 0).label("gross"),
                    func.coalesce(func.sum(Payment.refunded_amount), 0).label("refunded"),
                )
                .where(
                    Payment.organization_id == scope.organization_id,
                    Payment.status.in_(CAPTURED_PAYMENT_STATUSES),
                    pay_ts >= start_utc,
                    pay_ts < end_utc,
                    *b_filter_pay,
                )
                .group_by(Payment.method, Payment.gateway)
                .order_by(desc("gross"))
            )
        ).all()

        by_tender = [
            TenderBreakdownItem(
                method=r.method or "unspecified",
                gateway=r.gateway,
                payments_count=int(r.cnt or 0),
                gross_collected=_q2(r.gross),
                refunded_amount=_q2(r.refunded),
                net_collected=_q2(_q2(r.gross) - _q2(r.refunded)),
            )
            for r in tender_rows
        ]

        purpose_rows = (
            await db.execute(
                select(
                    Payment.purpose,
                    func.count(Payment.id).label("cnt"),
                    func.coalesce(func.sum(Payment.amount), 0).label("gross"),
                    func.coalesce(func.sum(Payment.refunded_amount), 0).label("refunded"),
                )
                .where(
                    Payment.organization_id == scope.organization_id,
                    Payment.status.in_(CAPTURED_PAYMENT_STATUSES),
                    pay_ts >= start_utc,
                    pay_ts < end_utc,
                    *b_filter_pay,
                )
                .group_by(Payment.purpose)
                .order_by(desc("gross"))
            )
        ).all()

        by_purpose = [
            PurposeBreakdownItem(
                purpose=r.purpose,
                payments_count=int(r.cnt or 0),
                gross_collected=_q2(r.gross),
                refunded_amount=_q2(r.refunded),
                net_collected=_q2(_q2(r.gross) - _q2(r.refunded)),
            )
            for r in purpose_rows
        ]

        # Deposit funnel: advance required on valid bookings + pending payment links + cancellation dispositions
        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)
        adv_required = (
            await db.execute(
                select(func.coalesce(func.sum(Appointment.advance_required), 0)).where(
                    Appointment.organization_id == scope.organization_id,
                    Appointment.status != "expired",
                    Appointment.start_at >= start_utc,
                    Appointment.start_at < end_utc,
                    *b_filter_appt,
                )
            )
        ).scalar() or 0

        pending_links_row = (
            await db.execute(
                select(
                    func.count(Payment.id).label("cnt"),
                    func.coalesce(func.sum(Payment.amount), 0).label("amt"),
                ).where(
                    Payment.organization_id == scope.organization_id,
                    Payment.status.in_(("created", "pending")),
                    Payment.purpose == "advance",
                    Payment.created_at >= start_utc,
                    Payment.created_at < end_utc,
                    *b_filter_pay,
                )
            )
        ).one()

        b_filter_cancel = ReportingService._branch_filter(
            CancellationRecord.branch_id, scope.branch_ids
        )
        cancel_dep_row = (
            await db.execute(
                select(
                    func.coalesce(func.sum(CancellationRecord.forfeited_amount), 0).label("forfeited"),
                    func.coalesce(func.sum(CancellationRecord.credited_amount), 0).label("credited"),
                    func.coalesce(func.sum(CancellationRecord.refunded_amount), 0).label("refunded"),
                ).where(
                    CancellationRecord.organization_id == scope.organization_id,
                    CancellationRecord.created_at >= start_utc,
                    CancellationRecord.created_at < end_utc,
                    *b_filter_cancel,
                )
            )
        ).one()

        deposits = DepositFunnelSummary(
            advance_required_on_valid_bookings=_q2(adv_required),
            advance_collected=rev.advance_collected,
            pending_payment_links_count=int(pending_links_row.cnt or 0),
            pending_payment_links_amount=_q2(pending_links_row.amt),
            forfeited_deposits=_q2(cancel_dep_row.forfeited),
            carried_to_wallet_deposits=_q2(cancel_dep_row.credited),
            refunded_deposits=_q2(cancel_dep_row.refunded),
        )

        # Outstanding completed AR list (for follow-up)
        ar_rows = (
            await db.execute(
                select(
                    Appointment.id,
                    Appointment.branch_id,
                    Branch.name.label("branch_name"),
                    Appointment.customer_id,
                    Customer.full_name.label("customer_name"),
                    Customer.phone_e164.label("customer_phone"),
                    Appointment.start_at,
                    Appointment.grand_total,
                    Appointment.advance_paid,
                    Appointment.wallet_applied,
                    Appointment.balance_due,
                )
                .join(Branch, Branch.id == Appointment.branch_id)
                .join(Customer, Customer.id == Appointment.customer_id)
                .where(
                    Appointment.organization_id == scope.organization_id,
                    Appointment.status == "completed",
                    Appointment.balance_due > 0,
                    Appointment.start_at >= start_utc,
                    Appointment.start_at < end_utc,
                    *b_filter_appt,
                )
                .order_by(desc(Appointment.balance_due), desc(Appointment.start_at))
                .limit(25)
            )
        ).all()

        unpaid_items = [
            UnpaidCompletedAppointmentItem(
                appointment_id=r.id,
                branch_id=r.branch_id,
                branch_name=r.branch_name,
                customer_id=r.customer_id,
                customer_name=r.customer_name,
                customer_phone=r.customer_phone,
                start_at=r.start_at,
                grand_total=_q2(r.grand_total),
                advance_paid=_q2(r.advance_paid),
                wallet_applied=_q2(r.wallet_applied),
                balance_due=_q2(r.balance_due),
            )
            for r in ar_rows
        ]

        return FinanceReportResponse(
            boundary=scope.boundary,
            revenue=rev,
            deposits=deposits,
            by_tender=by_tender,
            by_purpose=by_purpose,
            daily_trend=daily_trend,
            unpaid_completed_appointments=unpaid_items,
        )

    @staticmethod
    async def get_cancellation_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> CancellationReportResponse:
        cache_key = (
            f"reports:cancel:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{branch_id}"
        )

        async def _load() -> CancellationReportResponse:
            return await ReportingService._compute_cancellation_report(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_cancellation_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> CancellationReportResponse:
        scope = await ReportingService._resolve_scope_and_window(
            db=db,
            user=user,
            permission_code="reports.view",
            from_date=from_date,
            to_date=to_date,
            branch_id=branch_id,
        )
        start_utc = scope.boundary.start_utc
        end_utc = scope.boundary.end_utc
        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)

        appt_row = (
            await db.execute(
                select(
                    func.count(case((Appointment.status != "expired", 1))).label("valid"),
                    func.count(case((Appointment.status == "cancelled", 1))).label("cancelled"),
                    func.count(case((Appointment.status == "no_show", 1))).label("no_show"),
                    func.coalesce(
                        func.sum(
                            case(
                                (Appointment.status.in_(LOST_BOOKING_STATUSES), Appointment.grand_total),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("lost_value"),
                ).where(
                    Appointment.organization_id == scope.organization_id,
                    Appointment.start_at >= start_utc,
                    Appointment.start_at < end_utc,
                    *b_filter_appt,
                )
            )
        ).one()

        b_filter_cancel = ReportingService._branch_filter(
            CancellationRecord.branch_id, scope.branch_ids
        )
        cancel_filters: List[Any] = [
            CancellationRecord.organization_id == scope.organization_id,
            CancellationRecord.created_at >= start_utc,
            CancellationRecord.created_at < end_utc,
            *b_filter_cancel,
        ]

        outcome_rows = (
            await db.execute(
                select(
                    CancellationRecord.outcome,
                    func.count(CancellationRecord.id).label("cnt"),
                    func.coalesce(func.sum(CancellationRecord.advance_paid_amount), 0).label("adv"),
                    func.coalesce(func.sum(CancellationRecord.forfeited_amount), 0).label("forfeited"),
                    func.coalesce(func.sum(CancellationRecord.credited_amount), 0).label("credited"),
                    func.coalesce(func.sum(CancellationRecord.refunded_amount), 0).label("refunded"),
                )
                .where(*cancel_filters)
                .group_by(CancellationRecord.outcome)
                .order_by(desc("cnt"))
            )
        ).all()

        init_rows = (
            await db.execute(
                select(
                    CancellationRecord.initiated_by,
                    func.count(CancellationRecord.id).label("cnt"),
                    func.coalesce(func.sum(CancellationRecord.forfeited_amount), 0).label("forfeited"),
                    func.coalesce(func.sum(CancellationRecord.credited_amount), 0).label("credited"),
                    func.coalesce(func.sum(CancellationRecord.refunded_amount), 0).label("refunded"),
                )
                .where(*cancel_filters)
                .group_by(CancellationRecord.initiated_by)
                .order_by(desc("cnt"))
            )
        ).all()

        fm_cnt = (
            await db.execute(
                select(func.count(CancellationRecord.id)).where(
                    *cancel_filters,
                    CancellationRecord.force_majeure_override.is_(True),
                )
            )
        ).scalar() or 0

        recent_rows = (
            await db.execute(
                select(
                    CancellationRecord,
                    Customer.full_name.label("customer_name"),
                )
                .join(Customer, Customer.id == CancellationRecord.customer_id)
                .where(*cancel_filters)
                .order_by(desc(CancellationRecord.created_at))
                .limit(20)
            )
        ).all()

        by_outcome = [
            CancellationOutcomeItem(
                outcome=r.outcome,
                count=int(r.cnt or 0),
                advance_paid_amount=_q2(r.adv),
                forfeited_amount=_q2(r.forfeited),
                credited_amount=_q2(r.credited),
                refunded_amount=_q2(r.refunded),
            )
            for r in outcome_rows
        ]
        by_initiator = [
            CancellationInitiatorItem(
                initiated_by=r.initiated_by,
                count=int(r.cnt or 0),
                forfeited_amount=_q2(r.forfeited),
                credited_amount=_q2(r.credited),
                refunded_amount=_q2(r.refunded),
            )
            for r in init_rows
        ]

        total_valid = int(appt_row.valid or 0)
        cancelled_cnt = int(appt_row.cancelled or 0)
        noshow_cnt = int(appt_row.no_show or 0)

        return CancellationReportResponse(
            boundary=scope.boundary,
            total_valid_bookings=total_valid,
            cancelled_count=cancelled_cnt,
            noshow_count=noshow_cnt,
            cancellation_rate_pct=_pct(cancelled_cnt, total_valid),
            noshow_rate_pct=_pct(noshow_cnt, total_valid),
            lost_booking_value=_q2(appt_row.lost_value),
            policy_records_count=sum(item.count for item in by_outcome),
            force_majeure_count=int(fm_cnt),
            total_forfeited=_q2(sum((i.forfeited_amount for i in by_outcome), DECIMAL_ZERO)),
            total_credited_to_wallet=_q2(sum((i.credited_amount for i in by_outcome), DECIMAL_ZERO)),
            total_refunded_to_source=_q2(sum((i.refunded_amount for i in by_outcome), DECIMAL_ZERO)),
            by_outcome=by_outcome,
            by_initiator=by_initiator,
            recent_records=[
                RecentCancellationItem(
                    id=rec.id,
                    appointment_id=rec.appointment_id,
                    branch_id=rec.branch_id,
                    customer_name=cust_name,
                    initiated_by=rec.initiated_by,
                    outcome=rec.outcome,
                    hours_before_start=_q2(rec.hours_before_start),
                    advance_paid_amount=_q2(rec.advance_paid_amount),
                    forfeited_amount=_q2(rec.forfeited_amount),
                    credited_amount=_q2(rec.credited_amount),
                    refunded_amount=_q2(rec.refunded_amount),
                    force_majeure_override=bool(rec.force_majeure_override),
                    reason=rec.reason,
                    created_at=rec.created_at,
                )
                for rec, cust_name in recent_rows
            ],
        )

    @staticmethod
    async def get_wallet_liability_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> WalletLiabilityResponse:
        cache_key = (
            f"reports:wallet_liab:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{branch_id}"
        )

        async def _load() -> WalletLiabilityResponse:
            return await ReportingService._compute_wallet_liability_report(
                db=db,
                user=user,
                from_date=from_date,
                to_date=to_date,
                branch_id=branch_id,
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_wallet_liability_report(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> WalletLiabilityResponse:
        scope = await ReportingService._resolve_scope_and_window(
            db=db,
            user=user,
            permission_code="reports.finance",
            from_date=from_date,
            to_date=to_date,
            branch_id=branch_id,
        )
        now_utc = datetime.now(timezone.utc)
        in_14d = now_utc + timedelta(days=14)
        in_30d = now_utc + timedelta(days=30)

        wallet_agg = (
            await db.execute(
                select(
                    func.coalesce(func.sum(Wallet.cached_balance), 0).label("total_liability"),
                    func.count(Wallet.id).label("total_wallets"),
                    func.count(case((Wallet.cached_balance > 0, 1))).label("funded_wallets"),
                ).where(Wallet.organization_id == scope.organization_id)
            )
        ).one()

        lots_agg = (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    or_(
                                        WalletTransaction.expires_at.is_(None),
                                        WalletTransaction.expires_at > now_utc,
                                    ),
                                    WalletTransaction.remaining_amount,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("open_lots"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    and_(
                                        WalletTransaction.expires_at.is_not(None),
                                        WalletTransaction.expires_at > now_utc,
                                        WalletTransaction.expires_at <= in_14d,
                                    ),
                                    WalletTransaction.remaining_amount,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("exp_14d"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    and_(
                                        WalletTransaction.expires_at.is_not(None),
                                        WalletTransaction.expires_at > now_utc,
                                        WalletTransaction.expires_at <= in_30d,
                                    ),
                                    WalletTransaction.remaining_amount,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("exp_30d"),
                ).where(
                    WalletTransaction.organization_id == scope.organization_id,
                    WalletTransaction.remaining_amount > 0,
                )
            )
        ).one()

        b_filter_tx = ReportingService._branch_filter(WalletTransaction.branch_id, scope.branch_ids)
        flow_agg = (
            await db.execute(
                select(
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    and_(
                                        WalletTransaction.tx_type.in_(
                                            (
                                                "credit_advance_carry",
                                                "credit_refund",
                                                "credit_goodwill",
                                                "credit_referral",
                                                "extension",
                                            )
                                        ),
                                        WalletTransaction.amount > 0,
                                    ),
                                    WalletTransaction.amount,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("credits_issued"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    WalletTransaction.tx_type == "debit_booking",
                                    func.abs(WalletTransaction.amount),
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("redeemed"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    WalletTransaction.tx_type == "debit_expiry",
                                    func.abs(WalletTransaction.amount),
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("expired"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    WalletTransaction.tx_type.in_(("debit_manual", "reversal")),
                                    WalletTransaction.amount,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("manual_net"),
                ).where(
                    WalletTransaction.organization_id == scope.organization_id,
                    WalletTransaction.created_at >= scope.boundary.start_utc,
                    WalletTransaction.created_at < scope.boundary.end_utc,
                    *b_filter_tx,
                )
            )
        ).one()

        credits_issued = _q2(flow_agg.credits_issued)
        redeemed = _q2(flow_agg.redeemed)
        expired = _q2(flow_agg.expired)
        manual_net = _q2(flow_agg.manual_net)
        net_change = _q2(credits_issued - redeemed - expired + manual_net)

        top_rows = (
            await db.execute(
                select(
                    Wallet,
                    Customer.full_name.label("cust_name"),
                    Customer.phone_e164.label("cust_phone"),
                )
                .join(Customer, Customer.id == Wallet.customer_id)
                .where(
                    Wallet.organization_id == scope.organization_id,
                    Wallet.cached_balance > 0,
                )
                .order_by(desc(Wallet.cached_balance))
                .limit(15)
            )
        ).all()

        total_liab = _q2(wallet_agg.total_liability)
        open_lots = _q2(lots_agg.open_lots)

        return WalletLiabilityResponse(
            boundary=scope.boundary,
            org_scope_note=(
                "Customer wallet liability is an organization-level balance-sheet figure; "
                "period inflows/outflows reflect the active branch filter when transaction branch_id is recorded."
            ),
            total_outstanding_liability=total_liab,
            open_lots_remaining_sum=open_lots,
            audit_discrepancy=_q2(total_liab - open_lots),
            total_wallets_count=int(wallet_agg.total_wallets or 0),
            funded_wallets_count=int(wallet_agg.funded_wallets or 0),
            expiring_14d_amount=_q2(lots_agg.exp_14d),
            expiring_30d_amount=_q2(lots_agg.exp_30d),
            period_flows=WalletFlowSummary(
                credits_issued=credits_issued,
                redeemed_amount=redeemed,
                expired_amount=expired,
                manual_adjustments_net=manual_net,
                net_period_change=net_change,
            ),
            top_holders=[
                TopWalletHolderItem(
                    wallet_id=w.id,
                    customer_id=w.customer_id,
                    customer_name=cust_name,
                    customer_phone=cust_phone,
                    cached_balance=_q2(w.cached_balance),
                    currency=w.currency,
                    updated_at=w.updated_at,
                )
                for w, cust_name, cust_phone in top_rows
            ],
        )

    @staticmethod
    async def get_service_analytics(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> ServiceAnalyticsResponse:
        cache_key = (
            f"reports:services:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{branch_id}:{staff_id}"
        )

        async def _load() -> ServiceAnalyticsResponse:
            return await ReportingService._compute_service_analytics(
                db=db,
                user=user,
                from_date=from_date,
                to_date=to_date,
                branch_id=branch_id,
                staff_id=staff_id,
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_service_analytics(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
        staff_id: Optional[uuid.UUID] = None,
    ) -> ServiceAnalyticsResponse:
        scope = await ReportingService._resolve_scope_and_window(
            db=db,
            user=user,
            permission_code="reports.view",
            from_date=from_date,
            to_date=to_date,
            branch_id=branch_id,
        )
        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)

        filters: List[Any] = [
            Appointment.organization_id == scope.organization_id,
            Appointment.start_at >= scope.boundary.start_utc,
            Appointment.start_at < scope.boundary.end_utc,
            Appointment.status != "expired",
            *b_filter_appt,
        ]
        if staff_id:
            filters.append(DBAppointmentService.staff_id == staff_id)

        rows = (
            await db.execute(
                select(
                    Service.id.label("service_id"),
                    Service.name.label("service_name"),
                    ServiceCategory.name.label("category_name"),
                    func.count(DBAppointmentService.id).label("booked_lines"),
                    func.count(case((Appointment.status == "completed", 1))).label("completed_lines"),
                    func.count(
                        case((Appointment.status.in_(LOST_BOOKING_STATUSES), 1))
                    ).label("lost_lines"),
                    func.coalesce(
                        func.sum(
                            case(
                                (Appointment.status == "completed", DBAppointmentService.price),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("recognized_revenue"),
                    func.coalesce(
                        func.avg(
                            case(
                                (Appointment.status == "completed", DBAppointmentService.duration_min),
                                else_=None,
                            )
                        ),
                        func.avg(DBAppointmentService.duration_min),
                    ).label("avg_duration"),
                )
                .select_from(DBAppointmentService)
                .join(Appointment, Appointment.id == DBAppointmentService.appointment_id)
                .join(Service, Service.id == DBAppointmentService.service_id)
                .outerjoin(ServiceCategory, ServiceCategory.id == Service.category_id)
                .where(*filters)
                .group_by(Service.id, Service.name, ServiceCategory.name)
                .order_by(desc("recognized_revenue"), desc("booked_lines"))
            )
        ).all()

        total_line_rev = _q2(sum((_q2(r.recognized_revenue) for r in rows), DECIMAL_ZERO))

        service_items: List[ServiceAnalyticsItem] = []
        cat_buckets: Dict[str, Dict[str, Any]] = {}

        for r in rows:
            cat_name = r.category_name or "Uncategorized"
            rec_rev = _q2(r.recognized_revenue)
            comp = int(r.completed_lines or 0)
            booked = int(r.booked_lines or 0)
            avg_price = _q2(rec_rev / comp) if comp > 0 else DECIMAL_ZERO
            service_items.append(
                ServiceAnalyticsItem(
                    service_id=r.service_id,
                    service_name=r.service_name,
                    category_name=cat_name,
                    booked_lines=booked,
                    completed_lines=comp,
                    cancelled_or_noshow_lines=int(r.lost_lines or 0),
                    recognized_revenue=rec_rev,
                    revenue_share_pct=_pct(rec_rev, total_line_rev),
                    avg_price=avg_price,
                    avg_duration_min=round(float(r.avg_duration or 0), 1),
                )
            )
            cb = cat_buckets.setdefault(
                cat_name,
                {"booked": 0, "completed": 0, "rev": DECIMAL_ZERO},
            )
            cb["booked"] += booked
            cb["completed"] += comp
            cb["rev"] += rec_rev

        categories = [
            CategoryAnalyticsItem(
                category_name=cat_name,
                booked_lines=vals["booked"],
                completed_lines=vals["completed"],
                recognized_revenue=_q2(vals["rev"]),
                revenue_share_pct=_pct(vals["rev"], total_line_rev),
            )
            for cat_name, vals in sorted(
                cat_buckets.items(), key=lambda kv: kv[1]["rev"], reverse=True
            )
        ]

        return ServiceAnalyticsResponse(
            boundary=scope.boundary,
            total_recognized_line_revenue=total_line_rev,
            categories=categories,
            services=service_items,
        )

    @staticmethod
    async def get_customer_trends(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> CustomerTrendsResponse:
        cache_key = (
            f"reports:cust_trends:{user.organization_id}:{user_scope_key(user)}:"
            f"{from_date}:{to_date}:{branch_id}"
        )

        async def _load() -> CustomerTrendsResponse:
            return await ReportingService._compute_customer_trends(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def _compute_customer_trends(
        db: AsyncSession,
        user: UserSummary,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> CustomerTrendsResponse:
        scope = await ReportingService._resolve_scope_and_window(
            db=db,
            user=user,
            permission_code="reports.view",
            from_date=from_date,
            to_date=to_date,
            branch_id=branch_id,
        )
        start_utc = scope.boundary.start_utc
        end_utc = scope.boundary.end_utc
        tz_name = scope.tz_name
        b_filter_appt = ReportingService._branch_filter(Appointment.branch_id, scope.branch_ids)

        cust_org_agg = (
            await db.execute(
                select(
                    func.count(Customer.id).label("total_org"),
                    func.count(
                        case(
                            (
                                and_(Customer.created_at >= start_utc, Customer.created_at < end_utc),
                                1,
                            )
                        )
                    ).label("new_profiles"),
                    func.count(case((Customer.whatsapp_opt_in.is_(True), 1))).label("wa_opt_in"),
                    func.count(
                        case(
                            (
                                and_(
                                    Customer.marketing_opt_in.is_(True),
                                    Customer.marketing_opt_out_at.is_(None),
                                ),
                                1,
                            )
                        )
                    ).label("mkt_opt_in"),
                ).where(
                    Customer.organization_id == scope.organization_id,
                    Customer.deleted_at.is_(None),
                )
            )
        ).one()

        total_org = int(cust_org_agg.total_org or 0)

        source_rows = (
            await db.execute(
                select(
                    Customer.source,
                    func.count(Customer.id).label("cnt"),
                )
                .where(
                    Customer.organization_id == scope.organization_id,
                    Customer.deleted_at.is_(None),
                )
                .group_by(Customer.source)
                .order_by(desc("cnt"))
            )
        ).all()

        acquisition_sources = [
            CustomerSourceItem(
                source=r.source or "unknown",
                profiles_count=int(r.cnt or 0),
                share_pct=_pct(int(r.cnt or 0), total_org),
            )
            for r in source_rows
        ]

        # Prior active visitors (before start_utc across org so returning clients across branches count cleanly)
        prior_visitors_sq = (
            select(distinct(Appointment.customer_id).label("cid"))
            .where(
                Appointment.organization_id == scope.organization_id,
                Appointment.start_at < start_utc,
                Appointment.status.in_(("confirmed", "checked_in", "in_service", "completed")),
            )
            .subquery()
        )

        # Unique visiting customers in window + new vs returning split
        visitor_rows = (
            await db.execute(
                select(
                    Appointment.customer_id,
                    func.min(func.date(func.timezone(tz_name, Appointment.start_at))).label("first_day"),
                    case(
                        (prior_visitors_sq.c.cid.is_not(None), True),
                        else_=False,
                    ).label("is_returning"),
                )
                .select_from(Appointment)
                .outerjoin(prior_visitors_sq, prior_visitors_sq.c.cid == Appointment.customer_id)
                .where(
                    Appointment.organization_id == scope.organization_id,
                    Appointment.start_at >= start_utc,
                    Appointment.start_at < end_utc,
                    Appointment.status.in_(("confirmed", "checked_in", "in_service", "completed")),
                    *b_filter_appt,
                )
                .group_by(Appointment.customer_id, prior_visitors_sq.c.cid)
            )
        ).all()

        # Also daily visit breakdown by appointment date
        appt_day_expr = func.date(func.timezone(tz_name, Appointment.start_at)).label("d")
        daily_visit_rows = (
            await db.execute(
                select(
                    appt_day_expr,
                    func.count(
                        distinct(
                            case((prior_visitors_sq.c.cid.is_(None), Appointment.customer_id))
                        )
                    ).label("new_v"),
                    func.count(
                        distinct(
                            case((prior_visitors_sq.c.cid.is_not(None), Appointment.customer_id))
                        )
                    ).label("ret_v"),
                )
                .select_from(Appointment)
                .outerjoin(prior_visitors_sq, prior_visitors_sq.c.cid == Appointment.customer_id)
                .where(
                    Appointment.organization_id == scope.organization_id,
                    Appointment.start_at >= start_utc,
                    Appointment.start_at < end_utc,
                    Appointment.status.in_(("confirmed", "checked_in", "in_service", "completed")),
                    *b_filter_appt,
                )
                .group_by(literal_column("1"))
            )
        ).all()

        daily_map: Dict[date, DailyCustomerVisitPoint] = {}
        cursor = scope.boundary.from_date
        while cursor <= scope.boundary.to_date:
            daily_map[cursor] = DailyCustomerVisitPoint(local_date=cursor)
            cursor += timedelta(days=1)

        for r in daily_visit_rows:
            d = r.d
            if isinstance(d, datetime):
                d = d.date()
            if d in daily_map:
                daily_map[d].new_visitors = int(r.new_v or 0)
                daily_map[d].returning_visitors = int(r.ret_v or 0)

        unique_visitors = len(visitor_rows)
        returning_visitors = sum(1 for r in visitor_rows if r.is_returning)
        new_visitors = unique_visitors - returning_visitors

        top_cust_rows = (
            await db.execute(
                select(
                    Customer.id,
                    Customer.full_name,
                    Customer.phone_e164,
                    func.count(Appointment.id).label("visits"),
                    func.coalesce(func.sum(Appointment.grand_total), 0).label("spend"),
                    func.max(Appointment.start_at).label("last_visit"),
                )
                .select_from(Appointment)
                .join(Customer, Customer.id == Appointment.customer_id)
                .where(
                    Appointment.organization_id == scope.organization_id,
                    Appointment.status == "completed",
                    Appointment.start_at >= start_utc,
                    Appointment.start_at < end_utc,
                    *b_filter_appt,
                )
                .group_by(Customer.id, Customer.full_name, Customer.phone_e164)
                .order_by(desc("spend"), desc("visits"))
                .limit(15)
            )
        ).all()

        wa_cnt = int(cust_org_agg.wa_opt_in or 0)
        mkt_cnt = int(cust_org_agg.mkt_opt_in or 0)

        return CustomerTrendsResponse(
            boundary=scope.boundary,
            total_org_customers=total_org,
            new_profiles_created=int(cust_org_agg.new_profiles or 0),
            unique_visiting_customers=unique_visitors,
            new_visiting_customers=new_visitors,
            returning_visiting_customers=returning_visitors,
            repeat_visitor_share_pct=_pct(returning_visitors, unique_visitors),
            whatsapp_opt_in_count=wa_cnt,
            whatsapp_opt_in_rate_pct=_pct(wa_cnt, total_org),
            marketing_opt_in_count=mkt_cnt,
            marketing_opt_in_rate_pct=_pct(mkt_cnt, total_org),
            acquisition_sources=acquisition_sources,
            daily_visits=[daily_map[k] for k in sorted(daily_map.keys())],
            top_customers=[
                TopCustomerItem(
                    customer_id=r.id,
                    full_name=r.full_name,
                    phone_e164=r.phone_e164,
                    completed_visits=int(r.visits or 0),
                    recognized_spend=_q2(r.spend),
                    last_visit_at=r.last_visit,
                )
                for r in top_cust_rows
            ],
        )

    @staticmethod
    async def export_report_csv(
        db: AsyncSession,
        user: UserSummary,
        report_type: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
        branch_id: Optional[uuid.UUID] = None,
    ) -> str:
        """Generates CSV-injection-safe exports and logs an immutable audit event."""
        buf = io.StringIO()
        writer = csv.writer(buf)

        if report_type == "overview":
            rep = await ReportingService.get_overview_report(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )
            writer.writerow(
                [
                    "Date",
                    "Total Bookings",
                    "Completed Bookings",
                    "Cancelled/No-Show",
                    "Active Booked Revenue",
                    "Recognized Revenue",
                    "Collected Cash",
                    "Refunded Cash",
                ]
            )
            for p in rep.daily_trend:
                writer.writerow(
                    [
                        _csv_safe(p.local_date.isoformat()),
                        p.total_bookings,
                        p.completed_bookings,
                        p.cancelled_or_noshow,
                        str(p.active_booked_revenue),
                        str(p.recognized_revenue),
                        str(p.collected_cash),
                        str(p.refunded_cash),
                    ]
                )
            scope_branch_id = rep.boundary.branch_id
            boundary_meta = rep.boundary
        elif report_type == "finance":
            rep = await ReportingService.get_finance_report(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )
            writer.writerow(
                [
                    "Section",
                    "Category",
                    "Subcategory",
                    "Count",
                    "Gross Amount",
                    "Refunded Amount",
                    "Net Amount",
                ]
            )
            for t in rep.by_tender:
                writer.writerow(
                    [
                        "Tender",
                        _csv_safe(t.method),
                        _csv_safe(t.gateway),
                        t.payments_count,
                        str(t.gross_collected),
                        str(t.refunded_amount),
                        str(t.net_collected),
                    ]
                )
            for p in rep.by_purpose:
                writer.writerow(
                    [
                        "Purpose",
                        _csv_safe(p.purpose),
                        "",
                        p.payments_count,
                        str(p.gross_collected),
                        str(p.refunded_amount),
                        str(p.net_collected),
                    ]
                )
            scope_branch_id = rep.boundary.branch_id
            boundary_meta = rep.boundary
        elif report_type == "cancellations":
            rep = await ReportingService.get_cancellation_report(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )
            writer.writerow(
                [
                    "Created At",
                    "Customer",
                    "Initiated By",
                    "Outcome",
                    "Hours Before Start",
                    "Advance Paid",
                    "Forfeited",
                    "Credited to Wallet",
                    "Refunded to Source",
                    "Force Majeure",
                    "Reason",
                ]
            )
            for rec in rep.recent_records:
                writer.writerow(
                    [
                        _csv_safe(rec.created_at.isoformat()),
                        _csv_safe(rec.customer_name),
                        _csv_safe(rec.initiated_by),
                        _csv_safe(rec.outcome),
                        str(rec.hours_before_start),
                        str(rec.advance_paid_amount),
                        str(rec.forfeited_amount),
                        str(rec.credited_amount),
                        str(rec.refunded_amount),
                        str(rec.force_majeure_override),
                        _csv_safe(rec.reason or ""),
                    ]
                )
            scope_branch_id = rep.boundary.branch_id
            boundary_meta = rep.boundary
        elif report_type == "services":
            rep = await ReportingService.get_service_analytics(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )
            writer.writerow(
                [
                    "Service",
                    "Category",
                    "Booked Lines",
                    "Completed Lines",
                    "Cancelled/No-Show",
                    "Recognized Revenue",
                    "Share %",
                    "Avg Price",
                    "Avg Duration (min)",
                ]
            )
            for s in rep.services:
                writer.writerow(
                    [
                        _csv_safe(s.service_name),
                        _csv_safe(s.category_name),
                        s.booked_lines,
                        s.completed_lines,
                        s.cancelled_or_noshow_lines,
                        str(s.recognized_revenue),
                        str(s.revenue_share_pct),
                        str(s.avg_price),
                        str(s.avg_duration_min),
                    ]
                )
            scope_branch_id = rep.boundary.branch_id
            boundary_meta = rep.boundary
        elif report_type == "customers":
            rep = await ReportingService.get_customer_trends(
                db=db, user=user, from_date=from_date, to_date=to_date, branch_id=branch_id
            )
            writer.writerow(
                ["Customer Name", "Phone", "Completed Visits", "Recognized Spend", "Last Visit"]
            )
            for c in rep.top_customers:
                writer.writerow(
                    [
                        _csv_safe(c.full_name),
                        _csv_safe(c.phone_e164),
                        c.completed_visits,
                        str(c.recognized_spend),
                        _csv_safe(c.last_visit_at.isoformat() if c.last_visit_at else ""),
                    ]
                )
            scope_branch_id = rep.boundary.branch_id
            boundary_meta = rep.boundary
        else:
            raise AppException(
                "INVALID_REPORT_TYPE",
                f"Unsupported export report_type '{report_type}'.",
                status_code=400,
            )

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=user.organization_id,
                branch_id=scope_branch_id,
                actor_type="user",
                actor_id=str(user.id),
                action="report.exported",
                entity_type="report",
                entity_id=report_type,
                after_state={
                    "report_type": report_type,
                    "from_date": boundary_meta.from_date.isoformat(),
                    "to_date": boundary_meta.to_date.isoformat(),
                    "branch_scope": boundary_meta.branch_scope_label,
                    "timezone": boundary_meta.timezone,
                },
            )
        )
        await db.commit()
        return buf.getvalue()
