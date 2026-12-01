"""Payment Provider Interface & Safe Integration Contract.

Defines the pluggable PaymentProvider contract for gateways (Razorpay, etc.)
and safe test-mode simulation, plus PCI/PII data scrubbing helpers.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel


SENSITIVE_CARD_KEYS = {
    "card_number",
    "pan",
    "cvv",
    "cvc",
    "security_code",
    "card_cvv",
    "expiry",
    "exp_month",
    "exp_year",
    "track_data",
    "pin",
}


def sanitize_payment_payload(data: Any) -> Any:
    """
    Recursively strips sensitive cardholder credentials (PAN, CVV, expiry, PIN)
    before storing raw gateway responses or metadata in DB (PCI SAQ-A posture).
    """
    if isinstance(data, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in data.items():
            key_lower = str(k).lower()
            if any(s in key_lower for s in SENSITIVE_CARD_KEYS):
                sanitized[k] = "[REDACTED_PCI]"
            else:
                sanitized[k] = sanitize_payment_payload(v)
        return sanitized
    if isinstance(data, list):
        return [sanitize_payment_payload(item) for item in data]
    return data


class PaymentLinkResult(BaseModel):
    payment_id: uuid.UUID
    gateway: str = "test_mode"
    gateway_order_id: Optional[str] = None
    gateway_link_id: Optional[str] = None
    payment_url: str
    status: str = "pending"
    expires_at: Optional[datetime] = None
    raw_response: Dict[str, Any] = {}


class PaymentStatusResult(BaseModel):
    gateway_payment_id: Optional[str] = None
    gateway_link_id: Optional[str] = None
    status: str  # 'paid', 'failed', 'expired', 'pending', 'cancelled'
    amount: Decimal
    currency: str = "INR"
    method: Optional[str] = None
    failure_reason: Optional[str] = None
    paid_at: Optional[datetime] = None
    raw_response: Dict[str, Any] = {}


class RefundResult(BaseModel):
    refund_id: str
    amount: Decimal
    currency: str = "INR"
    status: str  # 'processed', 'processing', 'failed', 'manual'
    gateway_payment_id: str
    raw_response: Dict[str, Any] = {}


class GatewayPaymentRecord(BaseModel):
    """Normalized gateway record returned during reconciliation fetches."""

    gateway_payment_id: str
    gateway_link_id: Optional[str] = None
    reference_payment_id: Optional[str] = None
    amount: Decimal
    currency: str = "INR"
    status: str  # 'paid', 'failed', 'refunded'
    method: Optional[str] = None
    created_at: Optional[datetime] = None


class PaymentProvider(ABC):
    """Abstract interface defining required gateway operations."""

    provider_name: str = "base"

    @abstractmethod
    async def create_payment_link(
        self,
        payment_id: uuid.UUID,
        amount: Decimal,
        currency: str,
        description: str,
        customer_name: str,
        customer_phone: str,
        customer_email: Optional[str],
        callback_url: Optional[str] = None,
        expire_minutes: int = 15,
        notes: Optional[Dict[str, str]] = None,
    ) -> PaymentLinkResult:
        """Generates a hosted payment link for advance deposit or balance settlement."""
        pass

    @abstractmethod
    async def fetch_payment_status(self, gateway_link_id: str) -> PaymentStatusResult:
        """Queries current payment link/payment status directly from gateway API."""
        pass

    @abstractmethod
    def verify_webhook_signature(
        self,
        payload_bytes: bytes,
        signature: str,
        secret: str,
    ) -> bool:
        """Cryptographically verifies webhook signature HMAC against raw request body."""
        pass

    @abstractmethod
    async def refund(
        self,
        gateway_payment_id: str,
        amount: Decimal,
        reason: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> RefundResult:
        """Initiates a partial or full refund for a captured payment."""
        pass

    @abstractmethod
    async def fetch_payments_in_range(
        self,
        from_dt: datetime,
        to_dt: datetime,
    ) -> List[GatewayPaymentRecord]:
        """Fetches captured/settled gateway payments in a time window for reconciliation."""
        pass
