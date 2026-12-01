"""Schemas for Payments, Payment Links, Transactions, Refunds, Webhooks, and Reconciliation."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field


class PaymentCreateAdvanceLinkRequest(BaseModel):
    appointment_id: uuid.UUID
    callback_url: Optional[str] = None
    expire_minutes: Optional[int] = Field(15, ge=5, le=120)
    retry_failed: bool = False


class PaymentRecordOfflineRequest(BaseModel):
    appointment_id: uuid.UUID
    amount: Decimal = Field(..., gt=0)
    method: Literal["cash", "card", "pos", "upi"] = "cash"
    notes: Optional[str] = Field(None, max_length=500)


class PaymentTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_type: str
    amount: Decimal
    currency: str = "INR"
    status_before: Optional[str] = None
    status_after: Optional[str] = None
    gateway_event_id: Optional[str] = None
    created_at: datetime


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    appointment_id: Optional[uuid.UUID] = None
    amount: Decimal
    currency: str = "INR"
    reason: Optional[str] = None
    status: str
    gateway_refund_id: Optional[str] = None
    processed_at: Optional[datetime] = None
    created_at: datetime


class RefundCreateRequest(BaseModel):
    amount: Decimal = Field(..., gt=0)
    reason: Optional[str] = Field(None, max_length=500)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    customer_id: uuid.UUID
    appointment_id: Optional[uuid.UUID] = None
    purpose: str
    attempt_no: int = 1
    amount: Decimal
    refunded_amount: Decimal = Decimal("0.00")
    currency: str
    status: str
    gateway: str
    gateway_order_id: Optional[str] = None
    gateway_link_id: Optional[str] = None
    gateway_payment_id: Optional[str] = None
    method: Optional[str] = None
    payment_url: Optional[str] = None
    failure_reason: Optional[str] = None
    expires_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    last_synced_at: Optional[datetime] = None
    metadata_json: Dict[str, Any] = {}
    created_at: datetime
    updated_at: datetime
    transactions: List[PaymentTransactionResponse] = []
    refunds: List[RefundResponse] = []


class PaymentListResponse(BaseModel):
    items: List[PaymentResponse]
    total: int
    limit: int
    offset: int


class PaymentPublicStatusResponse(BaseModel):
    """Safe return/checkout page status projection without leaking sensitive fields."""

    payment_id: uuid.UUID
    appointment_id: Optional[uuid.UUID] = None
    status: str
    amount: Decimal
    currency: str
    gateway: str
    gateway_link_id: Optional[str] = None
    payment_url: Optional[str] = None
    expires_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    failure_reason: Optional[str] = None
    sync_status: Optional[str] = None


class GatewayStatusSummary(BaseModel):
    configured_provider: str
    active_gateway: str
    live_credentials_configured: bool
    webhook_secret_configured: bool
    sandbox_mode: bool
    pci_mode: str


class ReconciliationRunRequest(BaseModel):
    from_dt: datetime
    to_dt: datetime
    gateway: Optional[str] = None


class ReconciliationExceptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    payment_id: Optional[uuid.UUID] = None
    appointment_id: Optional[uuid.UUID] = None
    gateway: str
    gateway_payment_id: Optional[str] = None
    gateway_link_id: Optional[str] = None
    exception_type: str
    expected_amount: Optional[Decimal] = None
    observed_amount: Optional[Decimal] = None
    details: Dict[str, Any] = {}
    status: str
    resolution_note: Optional[str] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class ReconciliationRunResponse(BaseModel):
    gateway: str
    checked_local_payments: int
    checked_gateway_records: int
    new_exceptions_count: int
    exceptions: List[ReconciliationExceptionResponse] = []


class ReconciliationResolveRequest(BaseModel):
    resolution_note: str = Field(..., min_length=3, max_length=1000)
    status: Literal["resolved", "ignored"] = "resolved"
