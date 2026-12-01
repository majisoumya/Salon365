"""Pydantic Schemas for Configurable Cancellation Policies, Eligibility Preview & Audit Records."""

from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field, field_validator


class CancellationWindowRule(BaseModel):
    hours_before_min: int = Field(..., ge=0, le=720, description="Minimum hours prior to appointment start")
    outcome: Literal["wallet_credit", "refund_to_source", "forfeit", "partial"]
    credit_percent: int = Field(default=100, ge=0, le=100)


class CancellationPolicyConfig(BaseModel):
    windows: List[CancellationWindowRule] = Field(
        default_factory=lambda: [
            CancellationWindowRule(hours_before_min=24, outcome="wallet_credit", credit_percent=100),
            CancellationWindowRule(hours_before_min=4, outcome="wallet_credit", credit_percent=50),
            CancellationWindowRule(hours_before_min=0, outcome="forfeit", credit_percent=0),
        ],
        min_length=1,
    )
    refund_to_source_allowed: bool = True
    no_show_outcome: Literal["forfeit", "wallet_credit"] = "forfeit"
    salon_cancellation_outcome: Literal[
        "customer_choice_refund_or_credit", "refund_to_source", "wallet_credit"
    ] = "customer_choice_refund_or_credit"
    credit_validity_days: int = Field(default=90, ge=0, le=730)
    allow_wallet_credit: bool = True
    wallet_auto_apply: bool = True
    wallet_max_apply_percent: int = Field(default=100, ge=1, le=100)
    max_extension_days: int = Field(default=90, ge=1, le=365)

    @field_validator("windows")
    @classmethod
    def sort_windows_descending(cls, v: List[CancellationWindowRule]) -> List[CancellationWindowRule]:
        return sorted(v, key=lambda w: w.hours_before_min, reverse=True)


class CancellationEvaluateRequest(BaseModel):
    appointment_id: uuid.UUID
    initiated_by: Literal["customer", "staff", "salon", "system"] = "customer"
    preferred_resolution: Literal["wallet_credit", "refund_to_source"] = "wallet_credit"
    force_majeure_override: bool = False
    mark_no_show: bool = False
    as_of: Optional[datetime] = None


class CancellationEligibilityResponse(BaseModel):
    appointment_id: uuid.UUID
    appointment_status: str
    can_cancel: bool
    hours_before_start: Decimal
    matched_window_hours: int
    outcome: Literal["wallet_credit", "refund_to_source", "forfeit", "partial", "no_advance_paid"]
    advance_paid_amount: Decimal
    wallet_applied_amount: Decimal
    total_committed_amount: Decimal
    credited_amount: Decimal
    refunded_amount: Decimal
    forfeited_amount: Decimal
    credit_expires_at: Optional[datetime] = None
    explanation: str
    policy_snapshot: dict


class CancellationExecuteRequest(BaseModel):
    appointment_id: uuid.UUID
    initiated_by: Literal["customer", "staff", "salon", "system"] = "staff"
    preferred_resolution: Literal["wallet_credit", "refund_to_source"] = "wallet_credit"
    force_majeure_override: bool = False
    mark_no_show: bool = False
    reason: str = Field(..., min_length=3, max_length=500)


class CancellationRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    appointment_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: Optional[str] = None
    initiated_by: str
    hours_before_start: Decimal
    outcome: str
    advance_paid_amount: Decimal
    credited_amount: Decimal
    refunded_amount: Decimal
    forfeited_amount: Decimal
    wallet_tx_id: Optional[uuid.UUID] = None
    refund_id: Optional[uuid.UUID] = None
    force_majeure_override: bool
    reason: Optional[str] = None
    created_at: datetime
