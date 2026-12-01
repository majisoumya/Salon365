"""Razorpay Payment Gateway Adapter.

Implements Razorpay Payment Links API, Payment Status Fetching,
HMAC-SHA256 Webhook Signature Verification, Refunds, and Settlement Reconciliation.

Security & PCI Posture:
- Hosted payment links only (PCI SAQ-A); zero raw card data processed or persisted.
- Credentials loaded solely from environment configuration (RAZORPAY_KEY_ID,
  RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET).
- Live HTTP calls fail cleanly with GATEWAY_NOT_CONFIGURED if credentials are missing.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import logging
from typing import Any, Dict, List, Optional
import uuid

import httpx

from app.core.errors import AppException
from app.services.payment.provider import (
    GatewayPaymentRecord,
    PaymentLinkResult,
    PaymentProvider,
    PaymentStatusResult,
    RefundResult,
    sanitize_payment_payload,
)

logger = logging.getLogger(__name__)


def _to_subunits(amount: Decimal) -> int:
    """Converts decimal currency amount (INR) to integer minor units (paise)."""
    return int((amount * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _from_subunits(subunits: Any) -> Decimal:
    """Converts minor currency units (paise) back to 2-decimal Rupee amount."""
    if subunits is None:
        return Decimal("0.00")
    return (Decimal(str(subunits)) / Decimal("100")).quantize(Decimal("0.01"))


class RazorpayPaymentProvider(PaymentProvider):
    """Production/Sandbox adapter for Razorpay REST API v1."""

    provider_name = "razorpay"
    BASE_URL = "https://api.razorpay.com/v1"

    def __init__(
        self,
        key_id: str,
        key_secret: str,
        webhook_secret: str = "",
        transport: Optional[httpx.AsyncBaseTransport] = None,
        timeout_seconds: float = 15.0,
    ):
        self.key_id = key_id
        self.key_secret = key_secret
        self.webhook_secret = webhook_secret
        self._transport = transport
        self._timeout = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(
            self.key_id
            and self.key_secret
            and not self.key_id.endswith("_placeholder")
        )

    def _require_credentials(self) -> None:
        if not self.is_configured:
            raise AppException(
                code="GATEWAY_NOT_CONFIGURED",
                message=(
                    "Razorpay credentials are not configured. Set RAZORPAY_KEY_ID and "
                    "RAZORPAY_KEY_SECRET in your environment or switch PAYMENT_PROVIDER=fake."
                ),
                status_code=503,
            )

    def _client(self) -> httpx.AsyncClient:
        kwargs: Dict[str, Any] = {
            "base_url": self.BASE_URL,
            "auth": (self.key_id, self.key_secret),
            "timeout": self._timeout,
            "headers": {"Content-Type": "application/json"},
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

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
        self._require_credentials()
        now_utc = datetime.now(timezone.utc)
        expires_at = now_utc + timedelta(minutes=max(16, expire_minutes))  # Razorpay min expire_by >= 15m

        payload: Dict[str, Any] = {
            "amount": _to_subunits(amount),
            "currency": currency.upper(),
            "accept_partial": False,
            "reference_id": str(payment_id),
            "description": description[:250],
            "expire_by": int(expires_at.timestamp()),
            "customer": {
                "name": customer_name[:100] if customer_name else "Client",
                "contact": customer_phone,
            },
            "notify": {"sms": False, "email": False},
            "notes": {
                "payment_id": str(payment_id),
                **(notes or {}),
            },
        }
        if customer_email:
            payload["customer"]["email"] = customer_email
        if callback_url:
            payload["callback_url"] = callback_url
            payload["callback_method"] = "get"

        async with self._client() as client:
            resp = await client.post("/payment_links", json=payload)

        if resp.status_code >= 400:
            logger.error(f"Razorpay create_payment_link error {resp.status_code}: {resp.text}")
            raise AppException(
                code="GATEWAY_ERROR",
                message="Payment gateway failed to create payment link.",
                status_code=502,
                details={"gateway_status": resp.status_code},
            )

        data = resp.json()
        return PaymentLinkResult(
            payment_id=payment_id,
            gateway="razorpay",
            gateway_order_id=data.get("order_id"),
            gateway_link_id=data.get("id"),
            payment_url=data.get("short_url", ""),
            status="pending",
            expires_at=expires_at,
            raw_response=sanitize_payment_payload(data),
        )

    async def fetch_payment_status(self, gateway_link_id: str) -> PaymentStatusResult:
        self._require_credentials()
        async with self._client() as client:
            resp = await client.get(f"/payment_links/{gateway_link_id}")

        if resp.status_code >= 400:
            raise AppException(
                code="GATEWAY_ERROR",
                message=f"Unable to fetch status from Razorpay for link '{gateway_link_id}'.",
                status_code=502,
                details={"gateway_status": resp.status_code},
            )

        data = resp.json()
        rzp_status = str(data.get("status", "created")).lower()
        status_map = {
            "paid": "paid",
            "partially_paid": "pending",
            "created": "pending",
            "issued": "pending",
            "expired": "expired",
            "cancelled": "cancelled",
            "failed": "failed",
        }
        mapped_status = status_map.get(rzp_status, "pending")

        payments = data.get("payments") or []
        latest_payment = payments[-1] if isinstance(payments, list) and payments else {}
        gw_payment_id = latest_payment.get("payment_id") or latest_payment.get("id")
        method = latest_payment.get("method")

        amount_paid_sub = data.get("amount_paid") if mapped_status == "paid" else data.get("amount")
        paid_at = None
        if mapped_status == "paid":
            paid_ts = latest_payment.get("created_at") or data.get("updated_at")
            if isinstance(paid_ts, (int, float)):
                paid_at = datetime.fromtimestamp(paid_ts, tz=timezone.utc)
            else:
                paid_at = datetime.now(timezone.utc)

        return PaymentStatusResult(
            gateway_payment_id=gw_payment_id,
            gateway_link_id=data.get("id", gateway_link_id),
            status=mapped_status,
            amount=_from_subunits(amount_paid_sub),
            currency=str(data.get("currency", "INR")).upper(),
            method=method,
            paid_at=paid_at,
            raw_response=sanitize_payment_payload(data),
        )

    def verify_webhook_signature(
        self,
        payload_bytes: bytes,
        signature: str,
        secret: str,
    ) -> bool:
        """Verifies Razorpay X-Razorpay-Signature HMAC-SHA256 digest."""
        effective_secret = secret or self.webhook_secret
        if not signature or not effective_secret:
            return False
        computed = hmac.new(
            effective_secret.encode("utf-8"),
            payload_bytes,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(computed, signature.strip())

    async def refund(
        self,
        gateway_payment_id: str,
        amount: Decimal,
        reason: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> RefundResult:
        self._require_credentials()
        payload: Dict[str, Any] = {
            "amount": _to_subunits(amount),
            "notes": {"reason": reason or "Booking refund"},
        }
        headers: Dict[str, str] = {}
        if idempotency_key:
            headers["X-Razorpay-Idempotency-Key"] = idempotency_key

        async with self._client() as client:
            resp = await client.post(
                f"/payments/{gateway_payment_id}/refund",
                json=payload,
                headers=headers,
            )

        if resp.status_code >= 400:
            raise AppException(
                code="GATEWAY_REFUND_FAILED",
                message="Razorpay refund initiation failed.",
                status_code=502,
                details={"gateway_status": resp.status_code},
            )

        data = resp.json()
        rzp_refund_status = str(data.get("status", "processed")).lower()
        status_map = {
            "processed": "processed",
            "pending": "processing",
            "failed": "failed",
        }
        return RefundResult(
            refund_id=data.get("id", f"rfnd_{uuid.uuid4().hex[:10]}"),
            amount=_from_subunits(data.get("amount", _to_subunits(amount))),
            currency=str(data.get("currency", "INR")).upper(),
            status=status_map.get(rzp_refund_status, "processing"),
            gateway_payment_id=gateway_payment_id,
            raw_response=sanitize_payment_payload(data),
        )

    async def fetch_payments_in_range(
        self,
        from_dt: datetime,
        to_dt: datetime,
    ) -> List[GatewayPaymentRecord]:
        self._require_credentials()
        params = {
            "from": int(from_dt.timestamp()),
            "to": int(to_dt.timestamp()),
            "count": 100,
        }
        async with self._client() as client:
            resp = await client.get("/payments", params=params)

        if resp.status_code >= 400:
            raise AppException(
                code="GATEWAY_RECONCILIATION_ERROR",
                message="Unable to fetch payments from Razorpay for reconciliation.",
                status_code=502,
            )

        items = resp.json().get("items") or []
        records: List[GatewayPaymentRecord] = []
        for item in items:
            rzp_status = str(item.get("status", "")).lower()
            mapped = "paid" if rzp_status == "captured" else (
                "refunded" if rzp_status == "refunded" else "failed"
            )
            notes = item.get("notes") or {}
            created_ts = item.get("created_at")
            records.append(
                GatewayPaymentRecord(
                    gateway_payment_id=item["id"],
                    gateway_link_id=item.get("payment_link_id"),
                    reference_payment_id=notes.get("payment_id"),
                    amount=_from_subunits(item.get("amount")),
                    currency=str(item.get("currency", "INR")).upper(),
                    status=mapped,
                    method=item.get("method"),
                    created_at=(
                        datetime.fromtimestamp(created_ts, tz=timezone.utc)
                        if isinstance(created_ts, (int, float))
                        else None
                    ),
                )
            )
        return records
