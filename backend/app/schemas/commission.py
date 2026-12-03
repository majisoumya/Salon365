"""Pydantic Schemas for Step 26: Staff Commission Rules, Ledger & Performance Reports."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CommissionRuleCreate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    staff_id: Optional[uuid.UUID] = None
    service_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=500)
    rule_type: Literal["percent_of_service", "fixed_per_service"] = "percent_of_service"
    rate_or_amount: Decimal = Field(..., ge=0)
    applies_after_discount: bool = True
    exclude_wallet_portion: bool = False
    min_service_price: Optional[Decimal] = Field(None, ge=0)
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    is_active: bool = True

    @model_validator(mode="after")
    def validate_rule_bounds(self):
        if self.rule_type == "percent_of_service" and self.rate_or_amount > Decimal("100"):
            raise ValueError("Percentage commission rate cannot exceed 100%.")
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from.")
        return self


class CommissionRuleUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=500)
    rule_type: Optional[Literal["percent_of_service", "fixed_per_service"]] = None
    rate_or_amount: Optional[Decimal] = Field(None, ge=0)
    applies_after_discount: Optional[bool] = None
    exclude_wallet_portion: Optional[bool] = None
    min_service_price: Optional[Decimal] = Field(None, ge=0)
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    is_active: Optional[bool] = None


class CommissionRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    staff_id: Optional[uuid.UUID] = None
    staff_name: Optional[str] = None
    service_id: Optional[uuid.UUID] = None
    service_name: Optional[str] = None
    name: str
    description: Optional[str] = None
    rule_type: str
    rate_or_amount: Decimal
    applies_after_discount: bool
    exclude_wallet_portion: bool
    min_service_price: Optional[Decimal] = None
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class StaffCommissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    staff_id: uuid.UUID
    staff_name: Optional[str] = None
    appointment_id: Optional[uuid.UUID] = None
    appointment_service_id: Optional[uuid.UUID] = None
    rule_id: Optional[uuid.UUID] = None
    parent_commission_id: Optional[uuid.UUID] = None
    entry_type: str
    status: str
    rule_name_snapshot: str
    rule_type_snapshot: str
    rate_snapshot: Decimal
    gross_service_amount: Decimal
    discount_share: Decimal
    wallet_share: Decimal
    eligible_base_amount: Decimal
    commission_amount: Decimal
    calculation_notes: Optional[str] = None
    calculation_snapshot: Dict[str, Any] = Field(default_factory=dict)
    period_month: str
    service_completed_at: Optional[datetime] = None
    approved_by: Optional[uuid.UUID] = None
    approved_at: Optional[datetime] = None
    paid_by: Optional[uuid.UUID] = None
    paid_at: Optional[datetime] = None
    payout_date: Optional[date] = None
    payout_reference: Optional[str] = None
    created_at: datetime


class CommissionStatusUpdateRequest(BaseModel):
    status: Literal["approved", "paid", "voided"]
    payout_date: Optional[date] = None
    payout_reference: Optional[str] = Field(None, max_length=120)
    reason: Optional[str] = Field(None, max_length=300)


class CommissionAdjustmentRequest(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    staff_id: uuid.UUID
    parent_commission_id: Optional[uuid.UUID] = None
    amount: Decimal = Field(..., description="Signed correction amount (positive bonus or negative clawback)")
    period_month: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}$")
    reason: str = Field(..., min_length=3, max_length=300)
    idempotency_key: Optional[str] = Field(None, max_length=120)

    @model_validator(mode="after")
    def validate_non_zero(self):
        if self.amount == Decimal("0"):
            raise ValueError("Adjustment amount cannot be zero.")
        return self


class StaffCommissionSummaryItem(BaseModel):
    staff_id: uuid.UUID
    staff_name: str
    branch_id: uuid.UUID
    entries_count: int = 0
    accrued_amount: Decimal = Decimal("0.00")
    approved_amount: Decimal = Decimal("0.00")
    paid_amount: Decimal = Decimal("0.00")
    reversed_amount: Decimal = Decimal("0.00")
    adjustment_amount: Decimal = Decimal("0.00")
    net_commission: Decimal = Decimal("0.00")


class StaffPerformanceMetricItem(BaseModel):
    staff_id: uuid.UUID
    staff_name: str
    designation: str
    branch_id: uuid.UUID
    completed_appointments: int = 0
    completed_service_lines: int = 0
    cancelled_or_noshow_lines: int = 0
    total_lines: int = 0
    cancellation_noshow_rate_pct: float = 0.0
    revenue_attributed: Decimal = Decimal("0.00")
    average_ticket: Decimal = Decimal("0.00")
    booked_minutes: int = 0
    scheduled_minutes: int = 0
    utilisation_pct: float = 0.0
    repeat_customers_count: int = 0
    repeat_rate_pct: float = 0.0
    net_commission: Decimal = Decimal("0.00")
    pending_approval_commission: Decimal = Decimal("0.00")
    approved_unpaid_commission: Decimal = Decimal("0.00")
    paid_commission: Decimal = Decimal("0.00")
