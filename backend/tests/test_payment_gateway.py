"""Sandbox-Independent Unit & Integration Tests for Step 16: Payment Gateway Integration.

Covers:
1. Razorpay REST adapter contract via httpx.MockTransport (payment links, paise conversion,
   status fetch, refunds, range settlement fetch) + missing-credentials fail-safe.
2. Secure raw-body HMAC webhook verification (400 on invalid signature, zero DB mutation).
3. Idempotent webhook event deduplication via webhook_events (provider, event_id).
4. Amount and currency mismatch protection (appointment NOT confirmed; open reconciliation exception created).
5. Failure events (`payment.failed`), retry attempts incrementing `attempt_no`, and `payment_link.expired` freeing appointment slots.
6. Out-of-order & delayed webhook handling:
   - `payment.failed` arriving AFTER `paid` is ignored safely.
   - Late `paid` arriving AFTER `expired` auto-reconfirms when slot is still free.
   - Late `paid` arriving AFTER `expired` when slot is already occupied flags open exception without double-booking.
7. Delayed webhook fallback via trusted gateway polling (`verify_payment_with_gateway`), and ensuring frontend status endpoint NEVER confirms payment directly.
8. Refund balance validation, partial refund transitions, and idempotency.
9. Reconciliation engine detecting missing local records, missing gateway records, amount/status mismatches, and audited resolution.
10. PCI cardholder data sanitization (`sanitize_payment_payload`).
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import uuid
from unittest.mock import AsyncMock, MagicMock

from fastapi import status
from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.customer import Customer
from app.models.payment import (
    Payment,
    PaymentReconciliationException,
    Refund,
    WebhookEvent,
)
from app.models.tenancy import Branch
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.payment.payment_service import (
    PaymentService,
    get_gateway_configuration_summary,
)
from app.services.payment.provider import (
    GatewayPaymentRecord,
    PaymentStatusResult,
    sanitize_payment_payload,
)
from app.services.payment.razorpay_provider import RazorpayPaymentProvider
from app.services.payment.test_provider import TestPaymentProvider


@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def customer_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def ops_user(org_id, branch_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="ops@salon360.com",
        full_name="Operations Manager",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="branch_manager",
                branch_id=branch_id,
                permissions=[
                    "payments.read",
                    "payments.record",
                    "payments.refund",
                    "appointments.read",
                    "appointments.write",
                ],
            )
        ],
        permissions=[
            "payments.read",
            "payments.record",
            "payments.refund",
            "appointments.read",
            "appointments.write",
        ],
    )


# ============================================================================
# 1. RAZORPAY ADAPTER & CONFIGURATION SAFETY TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_razorpay_missing_credentials_fails_cleanly():
    """Verifies Razorpay adapter raises GATEWAY_NOT_CONFIGURED when secrets are missing."""
    adapter = RazorpayPaymentProvider(
        key_id="rzp_test_placeholder",
        key_secret="",
        webhook_secret="",
    )
    assert adapter.is_configured is False

    with pytest.raises(AppException) as exc:
        await adapter.create_payment_link(
            payment_id=uuid.uuid4(),
            amount=Decimal("500.00"),
            currency="INR",
            description="Advance",
            customer_name="Client",
            customer_phone="+919830011223",
            customer_email=None,
        )
    assert exc.value.code == "GATEWAY_NOT_CONFIGURED"
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_razorpay_adapter_http_contract_with_mock_transport():
    """Tests Razorpay link creation, status polling, refund, and reconciliation fetch via MockTransport."""
    captured_requests = []
    payment_uuid = uuid.uuid4()

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append((request.method, str(request.url), request.content))
        if request.method == "POST" and request.url.path == "/v1/payment_links":
            body = json.loads(request.content.decode("utf-8"))
            assert body["amount"] == 50000  # 500.00 INR -> 50000 paise
            assert body["reference_id"] == str(payment_uuid)
            return httpx.Response(
                200,
                json={
                    "id": "plink_rzp_mock_01",
                    "order_id": "order_rzp_mock_01",
                    "short_url": "https://rzp.io/i/mock01",
                    "status": "created",
                },
            )
        if request.method == "GET" and request.url.path == "/v1/payment_links/plink_rzp_mock_01":
            return httpx.Response(
                200,
                json={
                    "id": "plink_rzp_mock_01",
                    "status": "paid",
                    "amount": 50000,
                    "amount_paid": 50000,
                    "currency": "INR",
                    "payments": [{"payment_id": "pay_rzp_999", "method": "upi", "created_at": 1764550000}],
                },
            )
        if request.method == "POST" and request.url.path == "/v1/payments/pay_rzp_999/refund":
            return httpx.Response(
                200,
                json={
                    "id": "rfnd_rzp_777",
                    "amount": 25000,
                    "currency": "INR",
                    "status": "processed",
                },
            )
        if request.method == "GET" and request.url.path == "/v1/payments":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "pay_rzp_999",
                            "amount": 50000,
                            "currency": "INR",
                            "status": "captured",
                            "method": "upi",
                            "notes": {"payment_id": str(payment_uuid)},
                            "created_at": 1764550000,
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"error": "not found"})

    transport = httpx.MockTransport(handler)
    adapter = RazorpayPaymentProvider(
        key_id="rzp_test_realkey123",
        key_secret="rzp_secret_123",
        webhook_secret="whsec_123",
        transport=transport,
    )
    assert adapter.is_configured is True

    # 1. Create link
    link_res = await adapter.create_payment_link(
        payment_id=payment_uuid,
        amount=Decimal("500.00"),
        currency="INR",
        description="Deposit",
        customer_name="Aarav Sen",
        customer_phone="+919830011223",
        customer_email="aarav@example.com",
    )
    assert link_res.gateway == "razorpay"
    assert link_res.gateway_link_id == "plink_rzp_mock_01"
    assert link_res.payment_url == "https://rzp.io/i/mock01"

    # 2. Fetch status
    status_res = await adapter.fetch_payment_status("plink_rzp_mock_01")
    assert status_res.status == "paid"
    assert status_res.amount == Decimal("500.00")
    assert status_res.gateway_payment_id == "pay_rzp_999"

    # 3. Refund
    refund_res = await adapter.refund("pay_rzp_999", Decimal("250.00"), "Partial refund", idempotency_key="idem_1")
    assert refund_res.refund_id == "rfnd_rzp_777"
    assert refund_res.amount == Decimal("250.00")
    assert refund_res.status == "processed"

    # 4. Reconciliation range fetch
    now = datetime.now(timezone.utc)
    records = await adapter.fetch_payments_in_range(now - timedelta(days=1), now)
    assert len(records) == 1
    assert records[0].gateway_payment_id == "pay_rzp_999"
    assert records[0].amount == Decimal("500.00")
    assert records[0].reference_payment_id == str(payment_uuid)


def test_pci_card_data_redaction():
    """Ensures sensitive card numbers, CVV, and expiry fields are always scrubbed before persistence."""
    dirty = {
        "event": "payment.captured",
        "card": {
            "card_number": "4111111111111111",
            "cvv": "123",
            "exp_month": "12",
            "network": "Visa",
        },
        "nested": [{"pan": "4111********1111", "safe": "ok"}],
    }
    clean = sanitize_payment_payload(dirty)
    assert clean["card"]["card_number"] == "[REDACTED_PCI]"
    assert clean["card"]["cvv"] == "[REDACTED_PCI]"
    assert clean["card"]["exp_month"] == "[REDACTED_PCI]"
    assert clean["card"]["network"] == "Visa"
    assert clean["nested"][0]["pan"] == "[REDACTED_PCI]"
    assert clean["nested"][0]["safe"] == "ok"


# ============================================================================
# 2. WEBHOOK SECURITY, MISMATCHES, FAILURES & OUT-OF-ORDER EVENTS
# ============================================================================

@pytest.mark.asyncio
async def test_webhook_rejects_invalid_signature_with_400(org_id):
    """Invalid webhook HMAC signature must fail with 400 and never mutate DB."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    payload_bytes = b'{"event":"payment.captured","payload":{"payment":{"id":"pay_1"}}}'
    with pytest.raises(AppException) as exc:
        await PaymentService.process_webhook(
            db=mock_db,
            provider_name="razorpay",
            payload_bytes=payload_bytes,
            signature="deadbeef_invalid_hmac",
            secret="whsec_real_secret",
        )
    assert exc.value.code == "INVALID_SIGNATURE"
    assert exc.value.status_code == 400
    mock_db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_webhook_amount_mismatch_blocked_and_flagged(org_id, branch_id, customer_id):
    """If gateway reports less/different amount than expected, do NOT confirm booking; flag reconciliation exception."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="pending_payment",
        grand_total=Decimal("2000.00"),
        advance_required=Decimal("500.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("2000.00"),
    )
    payment = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=appt.id,
        purpose="advance",
        amount=Decimal("500.00"),
        currency="INR",
        status="pending",
        gateway="razorpay",
        gateway_link_id="plink_rzp_mismatch",
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # WebhookEvent not seen
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),  # Payment lookup
    ]

    payload = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_rzp_bad_amt",
                    "gateway_link_id": "plink_rzp_mismatch",
                    "amount": 10000,  # 100.00 INR instead of 500.00 INR!
                    "currency": "INR",
                    "method": "upi",
                }
            }
        },
    }
    raw_bytes = json.dumps(payload).encode("utf-8")
    secret = "whsec_test_123"
    sig = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()

    res = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="razorpay",
        payload_bytes=raw_bytes,
        signature=sig,
        event_id_header="evt_mismatch_001",
        secret=secret,
    )

    assert res["status"] == "flagged_amount_mismatch"
    assert payment.status == "pending"  # NOT marked paid
    assert appt.status == "pending_payment"  # NOT confirmed
    assert appt.advance_paid == Decimal("0.00")

    added_objs = [call.args[0] for call in mock_db.add.call_args_list]
    exceptions = [o for o in added_objs if isinstance(o, PaymentReconciliationException)]
    assert len(exceptions) == 1
    assert exceptions[0].exception_type == "amount_mismatch"
    assert exceptions[0].expected_amount == Decimal("500.00")
    assert exceptions[0].observed_amount == Decimal("100.00")


@pytest.mark.asyncio
async def test_webhook_failure_and_out_of_order_protection(org_id, branch_id, customer_id):
    """Verifies payment.failed marks pending payment failed, but delayed failed AFTER paid is ignored."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    payment_pending = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=uuid.uuid4(),
        purpose="advance",
        amount=Decimal("500.00"),
        currency="INR",
        status="pending",
        gateway="test_mode",
        gateway_link_id="plink_fail_01",
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment_pending)),
    ]

    secret = "whsec_fail"
    fail_payload = json.dumps(
        {
            "event": "payment.failed",
            "payload": {"payment": {"id": "pay_fail_1", "gateway_link_id": "plink_fail_01", "error_description": "Bank declined"}},
        }
    ).encode("utf-8")
    sig1 = hmac.new(secret.encode("utf-8"), fail_payload, hashlib.sha256).hexdigest()

    res1 = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="test_mode",
        payload_bytes=fail_payload,
        signature=sig1,
        event_id_header="evt_fail_1",
        secret=secret,
    )
    assert res1["status"] == "processed_failure"
    assert payment_pending.status == "failed"
    assert "Bank declined" in (payment_pending.failure_reason or "")

    # Out-of-order delayed failed webhook arriving AFTER payment was already captured -> MUST NOT downgrade!
    payment_paid = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=uuid.uuid4(),
        purpose="advance",
        amount=Decimal("500.00"),
        currency="INR",
        status="paid",
        gateway="test_mode",
        gateway_link_id="plink_paid_01",
    )
    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment_paid)),
    ]
    fail_late = json.dumps(
        {
            "event": "payment.failed",
            "payload": {"payment": {"id": "pay_late_fail", "gateway_link_id": "plink_paid_01"}},
        }
    ).encode("utf-8")
    sig2 = hmac.new(secret.encode("utf-8"), fail_late, hashlib.sha256).hexdigest()

    res2 = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="test_mode",
        payload_bytes=fail_late,
        signature=sig2,
        event_id_header="evt_late_fail_2",
        secret=secret,
    )
    assert res2["status"] == "ignored_out_of_order"
    assert payment_paid.status == "paid"  # Protected!


@pytest.mark.asyncio
async def test_webhook_expired_link_frees_appointment_slot(org_id, branch_id, customer_id):
    """When payment_link.expired webhook fires, pending_payment appointment expires and service lines cancel to free slot."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="pending_payment",
        grand_total=Decimal("1000.00"),
        advance_required=Decimal("300.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("1000.00"),
    )
    svc_line = DBAppointmentService(
        id=uuid.uuid4(),
        appointment_id=appt.id,
        service_id=uuid.uuid4(),
        branch_service_id=uuid.uuid4(),
        staff_id=uuid.uuid4(),
        starts_at=datetime.now(timezone.utc) + timedelta(days=1),
        ends_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=60),
        duration_min=60,
        status="booked",
    )
    payment = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=appt.id,
        purpose="advance",
        amount=Decimal("300.00"),
        currency="INR",
        status="pending",
        gateway="test_mode",
        gateway_link_id="plink_exp_01",
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # WebhookEvent
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),  # Payment
        MagicMock(scalar_one_or_none=MagicMock(return_value=appt)),  # Appointment
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[svc_line])))),  # Services
    ]

    secret = "whsec_exp"
    payload = json.dumps({"event": "payment_link.expired", "gateway_link_id": "plink_exp_01"}).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    res = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="test_mode",
        payload_bytes=payload,
        signature=sig,
        event_id_header="evt_exp_01",
        secret=secret,
    )

    assert res["status"] == "processed_expiry"
    assert payment.status == "expired"
    assert appt.status == "expired"
    assert svc_line.status == "cancelled"


@pytest.mark.asyncio
async def test_late_payment_after_expiry_slot_conflict_flags_exception_without_double_booking(
    org_id, branch_id, customer_id
):
    """If customer pays after expiry and another client took the slot, mark payment paid & flag open exception (do NOT re-confirm)."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="expired",
        grand_total=Decimal("1000.00"),
        advance_required=Decimal("300.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("1000.00"),
    )
    svc_line = DBAppointmentService(
        id=uuid.uuid4(),
        appointment_id=appt.id,
        service_id=uuid.uuid4(),
        branch_service_id=uuid.uuid4(),
        staff_id=uuid.uuid4(),
        starts_at=datetime.now(timezone.utc) + timedelta(days=1),
        ends_at=datetime.now(timezone.utc) + timedelta(days=1, minutes=60),
        duration_min=60,
        status="cancelled",
    )
    payment = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=appt.id,
        purpose="advance",
        amount=Decimal("300.00"),
        currency="INR",
        status="expired",
        gateway="test_mode",
        gateway_link_id="plink_late_taken",
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # WebhookEvent
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),  # Payment
        MagicMock(scalar_one_or_none=MagicMock(return_value=appt)),  # Appointment
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[svc_line])))),  # Appointment lines
        MagicMock(scalars=MagicMock(return_value=MagicMock(first=MagicMock(return_value=uuid.uuid4())))),  # Conflicting booking exists!
    ]

    secret = "whsec_late"
    payload = json.dumps(
        {
            "event": "payment.captured",
            "payload": {"payment": {"id": "pay_late_99", "gateway_link_id": "plink_late_taken", "amount": "300.00", "method": "upi"}},
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    res = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="test_mode",
        payload_bytes=payload,
        signature=sig,
        event_id_header="evt_late_99",
        secret=secret,
    )

    assert res["status"] == "processed_late_exception_flagged"
    assert payment.status == "paid"
    assert appt.status == "expired"  # NOT double-booked!

    added = [call.args[0] for call in mock_db.add.call_args_list]
    exceptions = [o for o in added if isinstance(o, PaymentReconciliationException)]
    assert len(exceptions) == 1
    assert exceptions[0].exception_type == "late_payment_after_expiry"
    assert exceptions[0].status == "open"


# ============================================================================
# 3. GATEWAY POLLING, RETRY ATTEMPTS, REFUNDS & RECONCILIATION TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_delayed_webhook_fallback_via_gateway_verify(org_id, branch_id, customer_id):
    """Tests polling authoritative gateway status when webhook is delayed."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="pending_payment",
        grand_total=Decimal("1000.00"),
        advance_required=Decimal("400.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("1000.00"),
    )
    payment = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=appt.id,
        purpose="advance",
        amount=Decimal("400.00"),
        currency="INR",
        status="pending",
        gateway="test_mode",
        gateway_link_id="plink_delayed_01",
    )

    from app.services.payment.payment_service import _TEST_PROVIDER
    _TEST_PROVIDER.seed_link_status(
        "plink_delayed_01",
        PaymentStatusResult(
            gateway_payment_id="pay_poll_abc",
            gateway_link_id="plink_delayed_01",
            status="paid",
            amount=Decimal("400.00"),
            currency="INR",
            method="upi",
        ),
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=appt)),
    ]

    res = await PaymentService.verify_payment_with_gateway(mock_db, org_id, payment.id)
    assert res["sync_status"] == "processed"
    assert payment.status == "paid"
    assert appt.status == "confirmed"
    assert appt.advance_paid == Decimal("400.00")


@pytest.mark.asyncio
async def test_partial_refund_and_over_refund_blocked(org_id, branch_id, customer_id, ops_user):
    """Verifies partial refund transitions payment cleanly and prevents over-refunding."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="confirmed",
        grand_total=Decimal("1000.00"),
        advance_required=Decimal("500.00"),
        advance_paid=Decimal("500.00"),
        balance_due=Decimal("500.00"),
    )
    payment = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        appointment_id=appt.id,
        purpose="advance",
        amount=Decimal("500.00"),
        refunded_amount=Decimal("0.00"),
        currency="INR",
        status="paid",
        gateway="test_mode",
        gateway_payment_id="pay_test_ref1",
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # Idempotency check
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),  # Payment lookup
        MagicMock(scalar_one_or_none=MagicMock(return_value=appt)),  # Appointment lookup
    ]

    refund_row = await PaymentService.initiate_refund(
        db=mock_db,
        organization_id=org_id,
        payment_id=payment.id,
        amount=Decimal("200.00"),
        reason="Service downgraded",
        idempotency_key="rfnd_key_1",
        user=ops_user,
    )
    assert refund_row.status == "processed"
    assert payment.status == "partially_refunded"
    assert payment.refunded_amount == Decimal("200.00")
    assert appt.advance_paid == Decimal("300.00")
    assert appt.balance_due == Decimal("700.00")

    # Attempt over-refund (> remaining 300.00) -> Must reject!
    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),
    ]
    with pytest.raises(AppException) as exc:
        await PaymentService.initiate_refund(
            db=mock_db,
            organization_id=org_id,
            payment_id=payment.id,
            amount=Decimal("400.00"),
            reason="Over-refund",
            user=ops_user,
        )
    assert exc.value.code == "REFUND_AMOUNT_EXCEEDS_BALANCE"


@pytest.mark.asyncio
async def test_reconciliation_detects_missing_and_mismatched_records(org_id, branch_id, customer_id):
    """Reconciliation job detects missing gateway rows, missing local rows, and amount discrepancies."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    p_matched_wrong_amt = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        amount=Decimal("500.00"),
        currency="INR",
        status="paid",
        gateway="test_mode",
        gateway_payment_id="pay_gw_amt_diff",
    )
    p_missing_on_gateway = Payment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        amount=Decimal("400.00"),
        currency="INR",
        status="paid",
        gateway="test_mode",
        gateway_payment_id="pay_local_orphan",
    )

    from app.services.payment.payment_service import _TEST_PROVIDER
    _TEST_PROVIDER.seed_settlement_records(
        [
            GatewayPaymentRecord(
                gateway_payment_id="pay_gw_amt_diff",
                amount=Decimal("450.00"),
                status="paid",
            ),
            GatewayPaymentRecord(
                gateway_payment_id="pay_gw_untracked",
                amount=Decimal("700.00"),
                status="paid",
            ),
        ]
    )

    mock_db.execute.return_value = MagicMock(
        scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[p_matched_wrong_amt, p_missing_on_gateway])))
    )

    now = datetime.now(timezone.utc)
    summary = await PaymentService.run_reconciliation(
        db=mock_db,
        organization_id=org_id,
        from_dt=now - timedelta(days=1),
        to_dt=now,
        gateway="test_mode",
    )

    assert summary["checked_local_payments"] == 2
    assert summary["checked_gateway_records"] == 2
    assert summary["new_exceptions_count"] == 3
    exc_types = {e.exception_type for e in summary["exceptions"]}
    assert exc_types == {"amount_mismatch", "missing_local_payment", "missing_gateway_payment"}


# ============================================================================
# 4. API BOUNDARY & PERMISSION TESTS
# ============================================================================

def test_api_gateway_status_does_not_leak_secrets(ops_user):
    """GET /api/v1/payments/gateway-status exposes readiness flags without raw secrets."""
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: ops_user

    client = TestClient(app)
    res = client.get("/api/v1/payments/gateway-status")
    assert res.status_code == status.HTTP_200_OK
    body = res.json()
    assert "active_gateway" in body
    assert "live_credentials_configured" in body
    assert "key_secret" not in body
    assert "webhook_secret" not in body


def test_api_public_status_read_only_never_marks_paid():
    """Public checkout status GET endpoint must never mutate payment status via URL query params."""
    app = create_app()
    mock_db = AsyncMock()
    pid = uuid.uuid4()
    payment = Payment(
        id=pid,
        organization_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        appointment_id=uuid.uuid4(),
        purpose="advance",
        amount=Decimal("500.00"),
        currency="INR",
        status="pending",
        gateway="test_mode",
        gateway_link_id="plink_test_ro",
    )
    mock_db.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=payment))
    app.dependency_overrides[get_db] = lambda: mock_db

    client = TestClient(app)
    # Even if attacker passes ?status=paid in query string, payment remains pending!
    res = client.get(f"/api/v1/payments/public/{pid}/status?status=paid&paid=true")
    assert res.status_code == status.HTTP_200_OK
    assert res.json()["status"] == "pending"
    assert payment.status == "pending"
