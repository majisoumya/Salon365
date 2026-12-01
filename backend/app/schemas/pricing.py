"""Pydantic schemas for Pricing Rules, Dynamic Quote Calculations, and Financial Snapshots."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class PricingRuleBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=150, description="Human-readable rule name")
    branch_id: Optional[uuid.UUID] = Field(
        None, description="Salon branch ID; null applies organization-wide across all branches"
    )
    rule_type: Literal["surge_urgent", "off_peak_discount", "promotional", "custom"] = Field(
        ..., description="Category of pricing rule"
    )
    description: Optional[str] = Field(None, max_length=500)
    conditions: Dict[str, Any] = Field(
        default_factory=dict,
        description="Conditions: weekdays (0-6), time_windows ({start, end}), max_notice_hours, service_ids",
    )
    adjustment_type: Literal["percent", "fixed"] = Field(
        default="percent", description="Whether adjustment is a percentage or fixed amount"
    )
    adjustment_value: Decimal = Field(
        ..., ge=0, description="Value of adjustment (e.g. 15.00 for 15% or ₹150 for fixed)"
    )
    max_adjustment: Optional[Decimal] = Field(
        None, ge=0, description="Cap limit for percentage-based adjustments (e.g. max ₹500 discount)"
    )
    priority: int = Field(
        default=10, description="Evaluation priority (higher values evaluate first)"
    )
    stackable: bool = Field(
        default=False, description="Whether this rule can be stacked with other rules of the same type"
    )
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    is_active: bool = True

    @field_validator("valid_to")
    @classmethod
    def validate_dates(cls, v: Optional[date], info) -> Optional[date]:
        valid_from = info.data.get("valid_from")
        if v and valid_from and v < valid_from:
            raise ValueError("valid_to cannot be earlier than valid_from.")
        return v


class PricingRuleCreate(PricingRuleBase):
    pass


class PricingRuleUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    branch_id: Optional[uuid.UUID] = None
    rule_type: Optional[Literal["surge_urgent", "off_peak_discount", "promotional", "custom"]] = None
    description: Optional[str] = None
    conditions: Optional[Dict[str, Any]] = None
    adjustment_type: Optional[Literal["percent", "fixed"]] = None
    adjustment_value: Optional[Decimal] = Field(None, ge=0)
    max_adjustment: Optional[Decimal] = Field(None, ge=0)
    priority: Optional[int] = None
    stackable: Optional[bool] = None
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    is_active: Optional[bool] = None


class PricingRuleResponse(PricingRuleBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


# ============================================================================
# QUOTE & BREAKDOWN SCHEMAS
# ============================================================================

class QuoteRequestItem(BaseModel):
    service_id: uuid.UUID
    staff_id: Optional[uuid.UUID] = None
    starts_at: datetime


class QuoteRequest(BaseModel):
    branch_id: uuid.UUID
    services: List[QuoteRequestItem] = Field(..., min_length=1)
    customer_id: Optional[uuid.UUID] = None
    use_wallet: bool = False
    promo_code: Optional[str] = None
    as_of: Optional[datetime] = Field(
        None, description="Reference timestamp for calculating surge notice delta; defaults to now"
    )


class QuoteLineItem(BaseModel):
    service_id: uuid.UUID
    service_name: str
    staff_id: Optional[uuid.UUID] = None
    staff_name: Optional[str] = None
    base_price: Decimal
    duration_min: int
    advance_required: Decimal


class AppliedRuleSummary(BaseModel):
    rule_id: Optional[uuid.UUID] = None
    rule_name: str
    rule_type: str
    adjustment_type: str
    adjustment_value: Decimal
    calculated_amount: Decimal
    description: Optional[str] = None


class PricingQuote(BaseModel):
    subtotal: Decimal
    discount_total: Decimal
    surge_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    advance_required: Decimal
    advance_paid: Decimal = Decimal("0.00")
    wallet_available: Decimal = Decimal("0.00")
    wallet_applied: Decimal = Decimal("0.00")
    payable_now: Decimal = Decimal("0.00")
    balance_due: Decimal
    line_items: List[QuoteLineItem]
    applied_rules: List[AppliedRuleSummary]
    pricing_snapshot: Dict[str, Any] = Field(
        ..., description="Immutable snapshot stored on appointment to protect against future rule changes"
    )
