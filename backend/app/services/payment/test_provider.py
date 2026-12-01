"""Safe Test Mode Payment Provider.

Acts as a safe integration boundary without requiring real or invented third-party credentials.
Supports deterministic checkout links, status overrides for simulated paid/failed/expired flows,
HMAC webhook validation, refunds, and mock settlement records for reconciliation tests.
"""

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
import uuid

from app.services.payment.provider import (
    GatewayPaymentRecord,
    PaymentLinkResult,
    PaymentProvider,
    PaymentStatusResult,
    RefundResult,
)


class TestPaymentProvider(PaymentProvider):
    """
    In-memory / safe simulated payment provider for local development,
    sandboxed testing, and test environments.
    """

    __test__ = False
    provider_name = "test_mode"

    def __init__(self, webhook_secret: str = "test_webhook_secret_key_123"):
        self.webhook_secret = webhook_secret
        self._simulated_links: Dict[str, PaymentStatusResult] = {}
        self._simulated_settlements: List[GatewayPaymentRecord] = []

    def seed_link_status(self, gateway_link_id: str, result: PaymentStatusResult) -> None:
        """Test helper to control what fetch_payment_status returns for a given link."""
        self._simulated_links[gateway_link_id] = result

    def seed_settlement_records(self, records: List[GatewayPaymentRecord]) -> None:
        """Test helper to seed gateway records returned by fetch_payments_in_range."""
        self._simulated_settlements = records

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
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=expire_minutes)
        short_id = str(payment_id)[:8]
        link_id = f"plink_test_{short_id}"
        order_id = f"order_test_{short_id}"
        # Safe local checkout/return URL
        payment_url = f"/payments/checkout?payment_id={payment_id}&link_id={link_id}"

        # Default initial status on gateway is pending until settled
        self._simulated_links.setdefault(
            link_id,
            PaymentStatusResult(
                gateway_payment_id=f"pay_test_{short_id}",
                gateway_link_id=link_id,
                status="paid",
                amount=amount,
                currency=currency,
                method="upi",
                paid_at=now,
                raw_response={"simulated": True, "gateway_link_id": link_id},
            ),
        )

        return PaymentLinkResult(
            payment_id=payment_id,
            gateway="test_mode",
            gateway_order_id=order_id,
            gateway_link_id=link_id,
            payment_url=payment_url,
            status="pending",
            expires_at=expires_at,
            raw_response={"simulated": True, "order_id": order_id, "link_id": link_id},
        )

    async def fetch_payment_status(self, gateway_link_id: str) -> PaymentStatusResult:
        if gateway_link_id in self._simulated_links:
            return self._simulated_links[gateway_link_id]
        return PaymentStatusResult(
            gateway_payment_id=f"pay_test_{gateway_link_id.replace('plink_test_', '')}",
            gateway_link_id=gateway_link_id,
            status="paid",
            amount=Decimal("500.00"),
            currency="INR",
            method="upi",
            paid_at=datetime.now(timezone.utc),
            raw_response={"simulated": True, "gateway_link_id": gateway_link_id},
        )

    def verify_webhook_signature(
        self,
        payload_bytes: bytes,
        signature: str,
        secret: str,
    ) -> bool:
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
        refund_id = f"rfnd_test_{str(uuid.uuid4())[:8]}"
        return RefundResult(
            refund_id=refund_id,
            amount=amount,
            currency="INR",
            status="processed",
            gateway_payment_id=gateway_payment_id,
            raw_response={"simulated": True, "reason": reason or "Customer refund"},
        )

    async def fetch_payments_in_range(
        self,
        from_dt: datetime,
        to_dt: datetime,
    ) -> List[GatewayPaymentRecord]:
        return list(self._simulated_settlements)
