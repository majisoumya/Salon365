"""Pydantic Schemas for Step 24: Loyalty, Memberships, Prepaid Packages & Referrals."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


# ============================================================================
# LOYALTY SETTINGS & LEDGER
# ============================================================================


class LoyaltySettingsSchema(BaseModel):
    enabled: bool = True
    spend_unit_amount: int = Field(default=100, ge=1)
    points_per_unit: int = Field(default=10, ge=0)
    point_value_inr: Decimal = Field(default=Decimal("1.00"), gt=0)
    min_redeem_points: int = Field(default=50, ge=1)
    max_redeem_percent_of_bill: int = Field(default=25, ge=1, le=100)
    points_expiry_days: int = Field(default=365, ge=0)
    referral_enabled: bool = True
    referrer_reward_amount: Decimal = Field(default=Decimal("200.00"), ge=0)
    referee_reward_amount: Decimal = Field(default=Decimal("100.00"), ge=0)
    referral_reward_expiry_days: int = Field(default=90, ge=1)


class LoyaltySettingsUpdate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    enabled: Optional[bool] = None
    spend_unit_amount: Optional[int] = Field(None, ge=1)
    points_per_unit: Optional[int] = Field(None, ge=0)
    point_value_inr: Optional[Decimal] = Field(None, gt=0)
    min_redeem_points: Optional[int] = Field(None, ge=1)
    max_redeem_percent_of_bill: Optional[int] = Field(None, ge=1, le=100)
    points_expiry_days: Optional[int] = Field(None, ge=0)
    referral_enabled: Optional[bool] = None
    referrer_reward_amount: Optional[Decimal] = Field(None, ge=0)
    referee_reward_amount: Optional[Decimal] = Field(None, ge=0)
    referral_reward_expiry_days: Optional[int] = Field(None, ge=1)


class LoyaltyTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    loyalty_account_id: uuid.UUID
    customer_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    tx_type: str
    points_delta: int
    monetary_value: Decimal
    appointment_id: Optional[uuid.UUID] = None
    payment_id: Optional[uuid.UUID] = None
    actor_type: str
    reason: Optional[str] = None
    created_at: datetime


class LoyaltySummaryResponse(BaseModel):
    customer_id: uuid.UUID
    customer_name: Optional[str] = None
    points_balance: int = 0
    lifetime_earned: int = 0
    lifetime_redeemed: int = 0
    tier: str = "standard"
    estimated_monetary_value: Decimal = Decimal("0.00")
    rules: LoyaltySettingsSchema
    transactions: List[LoyaltyTransactionResponse] = Field(default_factory=list)


class LoyaltyRedeemRequest(BaseModel):
    points: int = Field(..., gt=0)
    bill_amount: Optional[Decimal] = Field(None, gt=0)
    appointment_id: Optional[uuid.UUID] = None
    branch_id: Optional[uuid.UUID] = None
    reason: Optional[str] = Field(None, max_length=250)
    idempotency_key: Optional[str] = Field(None, max_length=120)


class LoyaltyRedeemResponse(BaseModel):
    transaction: LoyaltyTransactionResponse
    points_redeemed: int
    discount_amount: Decimal
    remaining_points: int
    appointment_id: Optional[uuid.UUID] = None


class LoyaltyAdjustRequest(BaseModel):
    points_delta: int = Field(..., description="Positive to grant, negative to deduct")
    branch_id: Optional[uuid.UUID] = None
    reason: str = Field(..., min_length=3, max_length=250)
    idempotency_key: Optional[str] = Field(None, max_length=120)


# ============================================================================
# MEMBERSHIPS
# ============================================================================


class MembershipPlanCreate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    duration_days: int = Field(default=30, ge=1, le=1095)
    price: Decimal = Field(..., ge=0)
    discount_percent: Decimal = Field(..., ge=0, le=100)
    service_ids: List[uuid.UUID] = Field(default_factory=list)
    is_active: bool = True


class MembershipPlanUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    duration_days: Optional[int] = Field(None, ge=1, le=1095)
    price: Optional[Decimal] = Field(None, ge=0)
    discount_percent: Optional[Decimal] = Field(None, ge=0, le=100)
    service_ids: Optional[List[uuid.UUID]] = None
    is_active: Optional[bool] = None


class MembershipPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    name: str
    description: Optional[str] = None
    duration_days: int
    price: Decimal
    discount_percent: Decimal
    service_ids: List[Any] = Field(default_factory=list)
    is_active: bool
    created_at: datetime


class MembershipEnrollRequest(BaseModel):
    plan_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    starts_at: Optional[datetime] = None
    payment_reference: Optional[str] = Field(None, max_length=120)
    idempotency_key: Optional[str] = Field(None, max_length=120)


class MembershipCancelRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=250)


class CustomerMembershipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    customer_id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: Optional[str] = None
    status: str
    starts_at: datetime
    ends_at: datetime
    discount_percent: Decimal
    service_ids: List[Any] = Field(default_factory=list)
    payment_reference: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancel_reason: Optional[str] = None
    created_at: datetime


# ============================================================================
# PREPAID PACKAGES
# ============================================================================


class PackagePlanCreate(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    price: Decimal = Field(..., ge=0)
    total_sessions: int = Field(..., ge=1, le=200)
    validity_days: int = Field(default=180, ge=1, le=1825)
    service_ids: List[uuid.UUID] = Field(default_factory=list)
    is_active: bool = True


class PackagePlanUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    description: Optional[str] = Field(None, max_length=500)
    price: Optional[Decimal] = Field(None, ge=0)
    total_sessions: Optional[int] = Field(None, ge=1, le=200)
    validity_days: Optional[int] = Field(None, ge=1, le=1825)
    service_ids: Optional[List[uuid.UUID]] = None
    is_active: Optional[bool] = None


class PackagePlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    name: str
    description: Optional[str] = None
    price: Decimal
    total_sessions: int
    validity_days: int
    service_ids: List[Any] = Field(default_factory=list)
    is_active: bool
    created_at: datetime


class PackagePurchaseRequest(BaseModel):
    plan_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    payment_reference: Optional[str] = Field(None, max_length=120)
    idempotency_key: Optional[str] = Field(None, max_length=120)


class PackageConsumeRequest(BaseModel):
    sessions: int = Field(default=1, ge=1, le=20)
    service_id: Optional[uuid.UUID] = None
    appointment_id: Optional[uuid.UUID] = None
    branch_id: Optional[uuid.UUID] = None
    reason: Optional[str] = Field(None, max_length=250)
    idempotency_key: Optional[str] = Field(None, max_length=120)


class PackageReverseRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=250)
    idempotency_key: Optional[str] = Field(None, max_length=120)


class PackageTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_package_id: uuid.UUID
    tx_type: str
    sessions_delta: int
    appointment_id: Optional[uuid.UUID] = None
    service_id: Optional[uuid.UUID] = None
    reason: Optional[str] = None
    created_at: datetime


class CustomerPackageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    customer_id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: Optional[str] = None
    status: str
    sessions_total: int
    sessions_remaining: int
    service_ids: List[Any] = Field(default_factory=list)
    purchased_at: datetime
    expires_at: datetime
    payment_reference: Optional[str] = None
    transactions: List[PackageTransactionResponse] = Field(default_factory=list)
    created_at: datetime


# ============================================================================
# REFERRALS
# ============================================================================


class ReferralValidateRequest(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    code: str = Field(..., min_length=3, max_length=50)
    referee_phone: Optional[str] = None
    referee_customer_id: Optional[uuid.UUID] = None


class ReferralValidateResponse(BaseModel):
    valid: bool
    code: str
    referrer_customer_id: Optional[uuid.UUID] = None
    referrer_first_name: Optional[str] = None
    referrer_reward_amount: Decimal = Decimal("0.00")
    referee_reward_amount: Decimal = Decimal("0.00")
    message: str


class ReferralRegisterRequest(BaseModel):
    branch_id: Optional[uuid.UUID] = None
    code: str = Field(..., min_length=3, max_length=50)
    referred_customer_id: uuid.UUID
    source: Literal["web", "whatsapp", "dashboard", "walk_in"] = "dashboard"


class ReferralResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    referrer_customer_id: uuid.UUID
    referred_customer_id: uuid.UUID
    referrer_name: Optional[str] = None
    referred_name: Optional[str] = None
    referral_code: str
    source: str
    status: str
    qualifying_appointment_id: Optional[uuid.UUID] = None
    qualified_at: Optional[datetime] = None
    rewarded_at: Optional[datetime] = None
    reward_amount: Decimal
    referee_reward_amount: Decimal
    reward_wallet_txn_id: Optional[uuid.UUID] = None
    referee_wallet_txn_id: Optional[uuid.UUID] = None
    rejection_reason: Optional[str] = None
    created_at: datetime


class CustomerReferralSummaryResponse(BaseModel):
    customer_id: uuid.UUID
    referral_code: str
    total_referrals: int = 0
    pending_count: int = 0
    rewarded_count: int = 0
    total_wallet_rewards_earned: Decimal = Decimal("0.00")
    referrals: List[ReferralResponse] = Field(default_factory=list)
