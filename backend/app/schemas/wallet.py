"""Pydantic Schemas for Customer Wallet Ledger, Credit Lots, Adjustments, Extensions & Liability."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field


class WalletTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    wallet_id: uuid.UUID
    customer_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    tx_type: str
    amount: Decimal
    remaining_amount: Decimal
    expires_at: Optional[datetime] = None
    source_appointment_id: Optional[uuid.UUID] = None
    source_tx_id: Optional[uuid.UUID] = None
    lot_allocations: List[Dict[str, Any]] = Field(default_factory=list)
    actor_type: str
    actor_id: Optional[uuid.UUID] = None
    reason: Optional[str] = None
    created_at: datetime


class WalletSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    cached_balance: Decimal
    carry_forward_balance: Decimal = Decimal("0.00")
    expiring_balance: Decimal = Decimal("0.00")
    expired_balance: Decimal = Decimal("0.00")
    currency: str = "INR"
    version: int = 1
    active_lots: List[WalletTransactionResponse] = Field(default_factory=list)
    expired_lots: List[WalletTransactionResponse] = Field(default_factory=list)
    transactions: List[WalletTransactionResponse] = Field(default_factory=list)


class WalletCreditAdjustmentRequest(BaseModel):
    adjustment_type: Literal["credit_goodwill", "credit_referral", "debit_manual"]
    amount: Decimal = Field(..., gt=0, le=Decimal("50000.00"))
    reason: str = Field(..., min_length=3, max_length=500)
    expires_in_days: Optional[int] = Field(None, ge=1, le=730)
    branch_id: Optional[uuid.UUID] = None


class WalletLotExtendRequest(BaseModel):
    new_expires_at: datetime
    reason: str = Field(..., min_length=3, max_length=500)


class ExpiringLotItem(BaseModel):
    lot_id: uuid.UUID
    wallet_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str
    tx_type: str
    original_amount: Decimal
    remaining_amount: Decimal
    expires_at: datetime
    days_remaining: int


class LiabilityBucket(BaseModel):
    bucket: str
    lots_count: int
    total_amount: Decimal


class WalletLiabilityReport(BaseModel):
    total_wallets_with_balance: int
    total_outstanding_liability: Decimal
    expiring_within_14_days: Decimal
    ledger_sum: Decimal
    cache_matches_ledger: bool
    buckets: List[LiabilityBucket]
    expiring_lots: List[ExpiringLotItem] = Field(default_factory=list)


class BranchWalletCustomerItem(BaseModel):
    wallet_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    customer_phone: str
    preferred_branch_id: Optional[uuid.UUID] = None
    preferred_branch_name: Optional[str] = None
    available_balance: Decimal
    cached_balance: Decimal
    carry_forward_credits: Decimal
    expiring_credits: Decimal
    expired_credits: Decimal
    next_expiry_at: Optional[datetime] = None
    last_transaction_at: Optional[datetime] = None
    last_transaction_type: Optional[str] = None
    wallet_status: Literal["active", "expiring_soon", "expired", "empty"]
    currency: str = "INR"


class BranchWalletsSummary(BaseModel):
    total_wallet_customers: int
    wallets_with_balance: int
    total_wallet_balance: Decimal
    total_available_credits: Decimal
    total_carry_forward_credits: Decimal
    total_expiring_credits: Decimal
    wallets_with_expiring_or_expired: int


class BranchWalletsListResponse(BaseModel):
    summary: BranchWalletsSummary
    items: List[BranchWalletCustomerItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
