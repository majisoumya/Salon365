"""Pydantic Schemas for Step 27: Dashboard Metrics, Financial Reconciliation & Analytics Reports."""

from datetime import date, datetime
from decimal import Decimal
from typing import Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ReportPeriodBoundary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_date: date
    to_date: date
    timezone: str
    branch_id: Optional[uuid.UUID] = None
    branch_name: Optional[str] = None
    branch_scope_label: str
    authorized_branch_count: int = 1
    start_utc: datetime
    end_utc: datetime
    previous_from_date: date
    previous_to_date: date


class RevenueDefinitionsSummary(BaseModel):
    """Explicitly separates pipeline, accrual recognition, cash collections, refunds, wallet drawdowns, and AR."""

    active_booked_revenue: Decimal = Decimal("0.00")
    cancelled_noshow_booked_value: Decimal = Decimal("0.00")
    expired_hold_value: Decimal = Decimal("0.00")

    recognized_revenue: Decimal = Decimal("0.00")
    recognized_subtotal: Decimal = Decimal("0.00")
    recognized_discount_total: Decimal = Decimal("0.00")
    recognized_surge_total: Decimal = Decimal("0.00")
    recognized_tax_total: Decimal = Decimal("0.00")
    recognized_net_of_tax: Decimal = Decimal("0.00")
    average_completed_ticket: Decimal = Decimal("0.00")

    gross_collected_payments: Decimal = Decimal("0.00")
    refunds_processed: Decimal = Decimal("0.00")
    net_cash_collections: Decimal = Decimal("0.00")
    wallet_applied_completed: Decimal = Decimal("0.00")

    completed_unpaid_balance_due: Decimal = Decimal("0.00")
    upcoming_balance_due: Decimal = Decimal("0.00")

    advance_collected: Decimal = Decimal("0.00")
    pending_deposit_amount: Decimal = Decimal("0.00")


class AppointmentStatusSummary(BaseModel):
    total_valid_bookings: int = 0
    pending_payment_count: int = 0
    confirmed_count: int = 0
    checked_in_count: int = 0
    in_service_count: int = 0
    completed_count: int = 0
    cancelled_count: int = 0
    no_show_count: int = 0
    expired_count: int = 0
    completion_rate_pct: float = 0.0
    cancellation_rate_pct: float = 0.0
    noshow_rate_pct: float = 0.0


class SourceBreakdownItem(BaseModel):
    source: str
    bookings_count: int = 0
    completed_count: int = 0
    cancelled_count: int = 0
    recognized_revenue: Decimal = Decimal("0.00")


class DailyTrendPoint(BaseModel):
    local_date: date
    total_bookings: int = 0
    completed_bookings: int = 0
    cancelled_or_noshow: int = 0
    active_booked_revenue: Decimal = Decimal("0.00")
    recognized_revenue: Decimal = Decimal("0.00")
    collected_cash: Decimal = Decimal("0.00")
    refunded_cash: Decimal = Decimal("0.00")


class PeriodComparisonDelta(BaseModel):
    recognized_revenue_prev: Decimal = Decimal("0.00")
    recognized_revenue_delta_pct: Optional[float] = None
    net_collections_prev: Decimal = Decimal("0.00")
    net_collections_delta_pct: Optional[float] = None
    completed_bookings_prev: int = 0
    completed_bookings_delta_pct: Optional[float] = None


class ReportsOverviewResponse(BaseModel):
    boundary: ReportPeriodBoundary
    revenue: RevenueDefinitionsSummary
    appointments: AppointmentStatusSummary
    source_breakdown: List[SourceBreakdownItem] = Field(default_factory=list)
    daily_trend: List[DailyTrendPoint] = Field(default_factory=list)
    comparison: PeriodComparisonDelta
    definitions_notes: Dict[str, str] = Field(default_factory=dict)


class TenderBreakdownItem(BaseModel):
    method: str
    gateway: str
    payments_count: int = 0
    gross_collected: Decimal = Decimal("0.00")
    refunded_amount: Decimal = Decimal("0.00")
    net_collected: Decimal = Decimal("0.00")


class PurposeBreakdownItem(BaseModel):
    purpose: str
    payments_count: int = 0
    gross_collected: Decimal = Decimal("0.00")
    refunded_amount: Decimal = Decimal("0.00")
    net_collected: Decimal = Decimal("0.00")


class DepositFunnelSummary(BaseModel):
    advance_required_on_valid_bookings: Decimal = Decimal("0.00")
    advance_collected: Decimal = Decimal("0.00")
    pending_payment_links_count: int = 0
    pending_payment_links_amount: Decimal = Decimal("0.00")
    forfeited_deposits: Decimal = Decimal("0.00")
    carried_to_wallet_deposits: Decimal = Decimal("0.00")
    refunded_deposits: Decimal = Decimal("0.00")


class UnpaidCompletedAppointmentItem(BaseModel):
    appointment_id: uuid.UUID
    branch_id: uuid.UUID
    branch_name: str
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str
    start_at: datetime
    grand_total: Decimal
    advance_paid: Decimal
    wallet_applied: Decimal
    balance_due: Decimal


class FinanceReportResponse(BaseModel):
    boundary: ReportPeriodBoundary
    revenue: RevenueDefinitionsSummary
    deposits: DepositFunnelSummary
    by_tender: List[TenderBreakdownItem] = Field(default_factory=list)
    by_purpose: List[PurposeBreakdownItem] = Field(default_factory=list)
    daily_trend: List[DailyTrendPoint] = Field(default_factory=list)
    unpaid_completed_appointments: List[UnpaidCompletedAppointmentItem] = Field(default_factory=list)


class CancellationOutcomeItem(BaseModel):
    outcome: str
    count: int = 0
    advance_paid_amount: Decimal = Decimal("0.00")
    forfeited_amount: Decimal = Decimal("0.00")
    credited_amount: Decimal = Decimal("0.00")
    refunded_amount: Decimal = Decimal("0.00")


class CancellationInitiatorItem(BaseModel):
    initiated_by: str
    count: int = 0
    forfeited_amount: Decimal = Decimal("0.00")
    credited_amount: Decimal = Decimal("0.00")
    refunded_amount: Decimal = Decimal("0.00")


class RecentCancellationItem(BaseModel):
    id: uuid.UUID
    appointment_id: uuid.UUID
    branch_id: uuid.UUID
    customer_name: str
    initiated_by: str
    outcome: str
    hours_before_start: Decimal
    advance_paid_amount: Decimal
    forfeited_amount: Decimal
    credited_amount: Decimal
    refunded_amount: Decimal
    force_majeure_override: bool
    reason: Optional[str] = None
    created_at: datetime


class CancellationReportResponse(BaseModel):
    boundary: ReportPeriodBoundary
    total_valid_bookings: int = 0
    cancelled_count: int = 0
    noshow_count: int = 0
    cancellation_rate_pct: float = 0.0
    noshow_rate_pct: float = 0.0
    lost_booking_value: Decimal = Decimal("0.00")
    policy_records_count: int = 0
    force_majeure_count: int = 0
    total_forfeited: Decimal = Decimal("0.00")
    total_credited_to_wallet: Decimal = Decimal("0.00")
    total_refunded_to_source: Decimal = Decimal("0.00")
    by_outcome: List[CancellationOutcomeItem] = Field(default_factory=list)
    by_initiator: List[CancellationInitiatorItem] = Field(default_factory=list)
    recent_records: List[RecentCancellationItem] = Field(default_factory=list)


class WalletFlowSummary(BaseModel):
    credits_issued: Decimal = Decimal("0.00")
    redeemed_amount: Decimal = Decimal("0.00")
    expired_amount: Decimal = Decimal("0.00")
    manual_adjustments_net: Decimal = Decimal("0.00")
    net_period_change: Decimal = Decimal("0.00")


class TopWalletHolderItem(BaseModel):
    wallet_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str
    cached_balance: Decimal
    currency: str
    updated_at: datetime


class WalletLiabilityResponse(BaseModel):
    boundary: ReportPeriodBoundary
    org_scope_note: str
    total_outstanding_liability: Decimal = Decimal("0.00")
    open_lots_remaining_sum: Decimal = Decimal("0.00")
    audit_discrepancy: Decimal = Decimal("0.00")
    total_wallets_count: int = 0
    funded_wallets_count: int = 0
    expiring_14d_amount: Decimal = Decimal("0.00")
    expiring_30d_amount: Decimal = Decimal("0.00")
    period_flows: WalletFlowSummary
    top_holders: List[TopWalletHolderItem] = Field(default_factory=list)


class ServiceAnalyticsItem(BaseModel):
    service_id: uuid.UUID
    service_name: str
    category_name: str
    booked_lines: int = 0
    completed_lines: int = 0
    cancelled_or_noshow_lines: int = 0
    recognized_revenue: Decimal = Decimal("0.00")
    revenue_share_pct: float = 0.0
    avg_price: Decimal = Decimal("0.00")
    avg_duration_min: float = 0.0


class CategoryAnalyticsItem(BaseModel):
    category_name: str
    booked_lines: int = 0
    completed_lines: int = 0
    recognized_revenue: Decimal = Decimal("0.00")
    revenue_share_pct: float = 0.0


class ServiceAnalyticsResponse(BaseModel):
    boundary: ReportPeriodBoundary
    total_recognized_line_revenue: Decimal = Decimal("0.00")
    categories: List[CategoryAnalyticsItem] = Field(default_factory=list)
    services: List[ServiceAnalyticsItem] = Field(default_factory=list)


class CustomerSourceItem(BaseModel):
    source: str
    profiles_count: int = 0
    share_pct: float = 0.0


class DailyCustomerVisitPoint(BaseModel):
    local_date: date
    new_visitors: int = 0
    returning_visitors: int = 0


class TopCustomerItem(BaseModel):
    customer_id: uuid.UUID
    full_name: str
    phone_e164: str
    completed_visits: int = 0
    recognized_spend: Decimal = Decimal("0.00")
    last_visit_at: Optional[datetime] = None


class CustomerTrendsResponse(BaseModel):
    boundary: ReportPeriodBoundary
    total_org_customers: int = 0
    new_profiles_created: int = 0
    unique_visiting_customers: int = 0
    new_visiting_customers: int = 0
    returning_visiting_customers: int = 0
    repeat_visitor_share_pct: float = 0.0
    whatsapp_opt_in_count: int = 0
    whatsapp_opt_in_rate_pct: float = 0.0
    marketing_opt_in_count: int = 0
    marketing_opt_in_rate_pct: float = 0.0
    acquisition_sources: List[CustomerSourceItem] = Field(default_factory=list)
    daily_visits: List[DailyCustomerVisitPoint] = Field(default_factory=list)
    top_customers: List[TopCustomerItem] = Field(default_factory=list)
