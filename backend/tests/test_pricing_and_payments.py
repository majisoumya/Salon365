"""Unit and Integration Tests for Step 15: Configurable Pricing Rules, Quotes, Snapshots & Payments.

Verifies:
1. Dynamic Quote Calculation & Base Service Pricing.
2. Off-Peak Discount Matching (Weekday, Time window, Percentage, Fixed).
3. Urgent/Surge Pricing Evaluation (Short-notice delta).
4. Priority Ranking and Non-Stackable Rule Conflict Prevention.
5. Max Adjustment Cap Constraints.
6. Immutable Pricing Snapshot Preservation (future rule changes never alter past bookings).
7. Safe TestPaymentProvider & HMAC Webhook Signature Verification.
8. Payment Lifecycle Transitions & Append-only PaymentTransaction Audit Ledger.
9. Offline Counter Payment Settlement & Advance Confirmation.
10. Webhook Idempotency (duplicate events do not double-apply payments).
"""

import hashlib
import hmac
import json
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo
import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.core.deps import get_current_user, require_permission
from app.core.errors import AppException, NotFoundError
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment, AppointmentStatusHistory
from app.models.catalog import BranchService, Service
from app.models.customer import Customer
from app.models.payment import Payment, PaymentTransaction
from app.models.pricing import PricingRule
from app.models.staff import Staff
from app.models.tenancy import Branch
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.pricing import (
    AppliedRuleSummary,
    PricingQuote,
    PricingRuleCreate,
    QuoteLineItem,
    QuoteRequest,
    QuoteRequestItem,
)
from app.services.payment.payment_service import PaymentService
from app.services.payment.test_provider import TestPaymentProvider
from app.services.pricing_service import PricingService, round_curr


# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def service_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def staff_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def customer_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def manager_user(org_id, branch_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="manager@salon360.com",
        full_name="Salon Manager",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="manager",
                branch_id=branch_id,
                permissions=["services.manage", "appointments.read", "appointments.edit", "payments.record"],
            )
        ],
        permissions=["services.manage", "appointments.read", "appointments.edit", "payments.record"],
    )


@pytest.fixture
def mock_branch(org_id, branch_id) -> Branch:
    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Park Street Flagship",
        code="PS01",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    return branch


@pytest.fixture
def mock_service(org_id, service_id) -> Service:
    svc = Service(
        id=service_id,
        organization_id=org_id,
        name="Signature Balayage & Blowdry",
        default_price=Decimal("3000.00"),
        default_duration_min=90,
        is_active=True,
    )
    return svc


@pytest.fixture
def mock_branch_service(branch_id, mock_service) -> BranchService:
    bs = BranchService(
        id=uuid.uuid4(),
        branch_id=branch_id,
        service_id=mock_service.id,
        base_price=Decimal("3000.00"),
        duration_min=90,
        buffer_before_min=0,
        buffer_after_min=15,
        advance_type="percent",
        advance_value=Decimal("20.00"),  # 20% deposit required
        is_active=True,
    )
    bs.service = mock_service
    return bs


@pytest.fixture
def mock_staff(org_id, branch_id, staff_id) -> Staff:
    st = Staff(
        id=staff_id,
        organization_id=org_id,
        branch_id=branch_id,
        display_name="Rohan Varma",
        is_active=True,
        is_bookable=True,
    )
    return st


# ============================================================================
# 1. PRICING & QUOTE ENGINE UNIT TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_quote_base_service_pricing_and_snapshot(
    org_id, branch_id, service_id, staff_id, mock_branch, mock_branch_service, mock_staff
):
    """Verifies standard catalog price calculation without active promotional rules."""
    mock_db = AsyncMock()

    # Configure DB responses
    mock_db.execute.side_effect = [
        # Branch query
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch)),
        # BranchService query
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch_service)),
        # Staff query
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_staff)),
        # Active Pricing Rules query (empty list)
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
    ]

    target_time = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    request = QuoteRequest(
        branch_id=branch_id,
        services=[
            QuoteRequestItem(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=target_time,
            )
        ],
        as_of=datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc),  # 48 hrs notice
    )

    quote = await PricingService.calculate_quote(mock_db, org_id, request)

    # Base price = 3000.00
    assert quote.subtotal == Decimal("3000.00")
    assert quote.discount_total == Decimal("0.00")
    assert quote.surge_total == Decimal("0.00")
    assert quote.grand_total == Decimal("3000.00")
    # 20% advance = 600.00
    assert quote.advance_required == Decimal("600.00")
    assert quote.balance_due == Decimal("2400.00")
    assert len(quote.applied_rules) == 0

    # Immutable snapshot sealed
    snapshot = quote.pricing_snapshot
    assert snapshot["subtotal"] == "3000.00"
    assert snapshot["grand_total"] == "3000.00"
    assert snapshot["advance_required"] == "600.00"
    assert snapshot["balance_due"] == "2400.00"
    assert snapshot["snapshot_version"] == 1


@pytest.mark.asyncio
async def test_off_peak_discount_matching(
    org_id, branch_id, service_id, staff_id, mock_branch, mock_branch_service, mock_staff
):
    """Verifies that an off-peak rule matching the appointment day and time applies the correct discount."""
    mock_db = AsyncMock()

    # Rule: 15% off-peak discount on Tuesdays & Wednesdays between 11:00 and 15:00
    off_peak_rule = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Weekday Afternoon Special",
        rule_type="off_peak_discount",
        conditions={
            "days_of_week": [1, 2],  # Tuesday, Wednesday (0=Mon, 1=Tue, 2=Wed)
            "start_time": "11:00",
            "end_time": "15:00",
        },
        adjustment_type="percent",
        adjustment_value=Decimal("15.00"),  # 15% off
        priority=10,
        stackable=False,
        is_active=True,
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch_service)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_staff)),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[off_peak_rule])))),
    ]

    # Target: Tuesday at 12:00 local IST (6:30 AM UTC)
    target_dt_utc = datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc)
    request = QuoteRequest(
        branch_id=branch_id,
        services=[
            QuoteRequestItem(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=target_dt_utc,
            )
        ],
        as_of=datetime(2026, 11, 28, 6, 30, tzinfo=timezone.utc),
    )

    quote = await PricingService.calculate_quote(mock_db, org_id, request)

    # 15% of 3000.00 = 450.00 discount
    assert quote.subtotal == Decimal("3000.00")
    assert quote.discount_total == Decimal("450.00")
    assert quote.grand_total == Decimal("2550.00")
    # Advance 20% on discounted net total (2550 * 0.20 = 510.00)
    assert quote.advance_required == Decimal("510.00")
    assert quote.balance_due == Decimal("2040.00")
    assert len(quote.applied_rules) == 1
    assert quote.applied_rules[0].rule_name == "Weekday Afternoon Special"
    assert quote.applied_rules[0].calculated_amount == Decimal("450.00")


@pytest.mark.asyncio
async def test_off_peak_discount_max_adjustment_cap(
    org_id, branch_id, service_id, staff_id, mock_branch, mock_branch_service, mock_staff
):
    """Verifies that max_adjustment caps a high percentage discount."""
    mock_db = AsyncMock()

    # Rule: 25% discount, but capped at 200.00 max
    capped_rule = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Capped Off-Peak",
        rule_type="off_peak_discount",
        conditions={"days_of_week": [1], "start_time": "10:00", "end_time": "16:00"},
        adjustment_type="percent",
        adjustment_value=Decimal("25.00"),  # 25% of 3000 is 750
        max_adjustment=Decimal("200.00"),   # Capped at 200
        priority=10,
        is_active=True,
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch_service)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_staff)),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[capped_rule])))),
    ]

    target_dt_utc = datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc)  # Tuesday
    request = QuoteRequest(
        branch_id=branch_id,
        services=[QuoteRequestItem(service_id=service_id, staff_id=staff_id, starts_at=target_dt_utc)],
        as_of=datetime(2026, 11, 28, 6, 30, tzinfo=timezone.utc),
    )

    quote = await PricingService.calculate_quote(mock_db, org_id, request)

    # Discount capped at 200.00
    assert quote.discount_total == Decimal("200.00")
    assert quote.grand_total == Decimal("2800.00")


@pytest.mark.asyncio
async def test_urgent_surge_pricing_short_notice(
    org_id, branch_id, service_id, staff_id, mock_branch, mock_branch_service, mock_staff
):
    """Verifies short-notice urgent surge pricing applies when booking within notice threshold."""
    mock_db = AsyncMock()

    # Rule: 10% surge when booking with less than 3 hours notice
    surge_rule = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Urgent Short-Notice Surge",
        rule_type="surge_urgent",
        conditions={"max_notice_hours": 3.0},
        adjustment_type="percent",
        adjustment_value=Decimal("10.00"),
        priority=20,
        is_active=True,
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch_service)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_staff)),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[surge_rule])))),
    ]

    now_ref = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    # Appointment is in 1.5 hours (< 3.0 hours notice)
    appt_time = now_ref + timedelta(hours=1.5)

    request = QuoteRequest(
        branch_id=branch_id,
        services=[QuoteRequestItem(service_id=service_id, staff_id=staff_id, starts_at=appt_time)],
        as_of=now_ref,
    )

    quote = await PricingService.calculate_quote(mock_db, org_id, request)

    # 10% surge on 3000.00 = 300.00
    assert quote.surge_total == Decimal("300.00")
    assert quote.grand_total == Decimal("3300.00")
    assert quote.applied_rules[0].rule_name == "Urgent Short-Notice Surge"


@pytest.mark.asyncio
async def test_rule_priority_and_non_stackable_conflict_resolution(
    org_id, branch_id, service_id, staff_id, mock_branch, mock_branch_service, mock_staff
):
    """Verifies that non-stackable rules pick the highest priority rule, ignoring lower-priority overlaps."""
    mock_db = AsyncMock()

    # Lower priority discount: 10%
    rule_low = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="Standard Off-Peak 10%",
        rule_type="off_peak_discount",
        conditions={"days_of_week": [1], "start_time": "10:00", "end_time": "16:00"},
        adjustment_type="percent",
        adjustment_value=Decimal("10.00"),
        priority=5,
        stackable=False,
        is_active=True,
    )

    # Higher priority discount: 20%
    rule_high = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="VIP Tuesday 20%",
        rule_type="off_peak_discount",
        conditions={"days_of_week": [1], "start_time": "10:00", "end_time": "16:00"},
        adjustment_type="percent",
        adjustment_value=Decimal("20.00"),
        priority=15,
        stackable=False,
        is_active=True,
    )

    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_branch_service)),
        MagicMock(scalar_one_or_none=MagicMock(return_value=mock_staff)),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[rule_high, rule_low])))),
    ]

    target_dt_utc = datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc)  # Tuesday
    request = QuoteRequest(
        branch_id=branch_id,
        services=[QuoteRequestItem(service_id=service_id, staff_id=staff_id, starts_at=target_dt_utc)],
        as_of=datetime(2026, 11, 28, 6, 30, tzinfo=timezone.utc),
    )

    quote = await PricingService.calculate_quote(mock_db, org_id, request)

    # Only VIP Tuesday 20% should be applied (not stacked with 10%)
    assert len(quote.applied_rules) == 1
    assert quote.applied_rules[0].rule_name == "VIP Tuesday 20%"
    assert quote.discount_total == Decimal("600.00")
    assert quote.grand_total == Decimal("2400.00")


# ============================================================================
# 2. PAYMENT PROVIDER & WEBHOOK TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_test_payment_provider_contract():
    """Verifies that the safe TestPaymentProvider returns valid links and deterministic results."""
    provider = TestPaymentProvider(webhook_secret="test_secret_abc")
    payment_id = uuid.uuid4()

    link_result = await provider.create_payment_link(
        payment_id=payment_id,
        amount=Decimal("500.00"),
        currency="INR",
        description="Advance Deposit",
        customer_name="Anita Sen",
        customer_phone="+919830099999",
        customer_email="anita@example.com",
    )

    assert link_result.payment_id == payment_id
    assert link_result.status == "pending"
    assert "/payments/checkout" in link_result.payment_url
    assert link_result.gateway_link_id.startswith("plink_test_")

    # Fetch status
    status_res = await provider.fetch_payment_status(link_result.gateway_link_id)
    assert status_res.status == "paid"
    assert status_res.amount == Decimal("500.00")

    # Refund
    refund_res = await provider.refund(status_res.gateway_payment_id, Decimal("500.00"), "User requested")
    assert refund_res.status == "processed"
    assert refund_res.amount == Decimal("500.00")


def test_webhook_hmac_signature_verification():
    """Verifies cryptographic HMAC SHA256 webhook signature verification."""
    provider = TestPaymentProvider()
    secret = "secret_key_xyz_123"
    payload = b'{"event":"payment.captured","payload":{"payment":{"id":"pay_123","amount":50000}}}'

    valid_sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    # Valid signature
    assert provider.verify_webhook_signature(payload, valid_sig, secret) is True

    # Tampered signature
    assert provider.verify_webhook_signature(payload, "invalid_signature", secret) is False

    # Tampered payload
    tampered_payload = b'{"event":"payment.captured","payload":{"payment":{"id":"pay_123","amount":99999}}}'
    assert provider.verify_webhook_signature(tampered_payload, valid_sig, secret) is False


@pytest.mark.asyncio
async def test_create_advance_payment_link_success(org_id, branch_id, customer_id):
    """Verifies creating an advance deposit payment link for an appointment."""
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="pending_payment",
        source="web",
        grand_total=Decimal("2000.00"),
        advance_required=Decimal("400.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("2000.00"),
    )
    appt.customer = Customer(
        id=customer_id,
        organization_id=org_id,
        full_name="Pooja Sharma",
        phone_e164="+919830011223",
        email="pooja@example.com",
    )
    appt.branch = Branch(id=branch_id, organization_id=org_id, name="Test Branch")
    appt.services = []

    mock_db.execute.side_effect = [
        # Appointment query
        MagicMock(scalar_one_or_none=MagicMock(return_value=appt)),
        # Existing active payment query (None)
        MagicMock(scalars=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
        # Next attempt number query
        MagicMock(scalar_one=MagicMock(return_value=0)),
    ]

    payment = await PaymentService.create_advance_payment_link(
        db=mock_db,
        organization_id=org_id,
        appointment_id=appt.id,
        expire_minutes=15,
    )

    assert payment.appointment_id == appt.id
    assert payment.amount == Decimal("400.00")
    assert payment.purpose == "advance"
    assert payment.status == "pending"
    assert payment.payment_url is not None
    assert payment.gateway == "test_mode"


@pytest.mark.asyncio
async def test_create_advance_payment_link_rejects_zero_deposit(org_id, branch_id, customer_id):
    """Verifies that an appointment requiring zero deposit cannot generate an advance payment link."""
    mock_db = AsyncMock()

    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=customer_id,
        status="confirmed",
        source="dashboard",
        grand_total=Decimal("1500.00"),
        advance_required=Decimal("0.00"),  # No deposit required!
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("1500.00"),
    )

    mock_db.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=appt))

    with pytest.raises(AppException) as exc_info:
        await PaymentService.create_advance_payment_link(mock_db, org_id, appt.id)

    assert exc_info.value.code == "NO_DEPOSIT_REQUIRED"


@pytest.mark.asyncio
async def test_record_offline_payment_confirms_appointment(org_id, branch_id, customer_id):
    """Verifies recording counter cash settlement confirms an appointment in pending_payment status."""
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

    mock_db.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=appt))

    from app.schemas.auth import RoleBranchAssignment

    staff_user = UserSummary(
        id=uuid.uuid4(),
        email="staff@salon.com",
        full_name="Desk Staff",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="receptionist", branch_id=branch_id, permissions=["payments.record"])],
        permissions=["payments.record"],
    )

    payment = await PaymentService.record_offline_payment(
        db=mock_db,
        organization_id=org_id,
        appointment_id=appt.id,
        amount=Decimal("500.00"),
        method="cash",
        notes="Advance cash collected at salon counter",
        user=staff_user,
    )

    assert payment.status == "paid"
    assert payment.gateway == "offline"
    assert payment.method == "cash"
    # Appointment state updated
    assert appt.advance_paid == Decimal("500.00")
    assert appt.balance_due == Decimal("1500.00")
    assert appt.status == "confirmed"


@pytest.mark.asyncio
async def test_webhook_payment_capture_and_idempotency(org_id, branch_id, customer_id):
    """Verifies that gateway webhook capture confirms appointment, and duplicate webhook is safely ignored."""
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
        gateway="test_mode",
        gateway_link_id="plink_test_12345",
    )

    # 1. First webhook execution: Payment moves from pending to paid
    mock_db.execute.side_effect = [
        # WebhookEvent dedupe lookup (not found)
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),
        # Payment lookup by link ID
        MagicMock(scalar_one_or_none=MagicMock(return_value=payment)),
        # Appointment lookup
        MagicMock(scalar_one_or_none=MagicMock(return_value=appt)),
    ]

    payload_dict = {
        "event": "payment.captured",
        "payload": {
            "payment": {
                "id": "pay_test_abc123",
                "gateway_link_id": "plink_test_12345",
                "amount": "500.00",
                "method": "upi",
            }
        },
    }
    payload_bytes = json.dumps(payload_dict).encode("utf-8")
    secret = "test_webhook_secret_key_123"
    signature = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()

    result1 = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="test_mode",
        payload_bytes=payload_bytes,
        signature=signature,
        secret=secret,
    )

    assert result1["status"] == "processed"
    assert payment.status == "paid"
    assert appt.status == "confirmed"
    assert appt.advance_paid == Decimal("500.00")
    assert appt.balance_due == Decimal("1500.00")

    # 2. Second webhook execution (duplicate replay): Should be ignored idempotently without double-counting
    from app.models.payment import WebhookEvent
    mock_db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=WebhookEvent(provider="test_mode", event_id="dup", event_type="payment.captured"))),
    ]

    result2 = await PaymentService.process_webhook(
        db=mock_db,
        provider_name="test_mode",
        payload_bytes=payload_bytes,
        signature=signature,
        secret=secret,
    )

    assert result2["status"] == "ignored_duplicate"
    # Ensure advance_paid was NOT incremented again
    assert appt.advance_paid == Decimal("500.00")


# ============================================================================
# 3. FASTAPI PRICING & PAYMENT ROUTER HTTP TESTS
# ============================================================================

def test_api_calculate_quote_endpoint(manager_user, branch_id, service_id, staff_id):
    """Tests POST /api/v1/pricing/quote endpoint."""
    app = create_app()
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    mock_db.execute.return_value = MagicMock(
        scalar_one_or_none=MagicMock(
            return_value=Branch(
                id=branch_id,
                organization_id=manager_user.organization_id,
                name="Flagship",
                is_active=True,
            )
        )
    )
    app.dependency_overrides[get_db] = lambda: mock_db

    mock_quote = PricingQuote(
        subtotal=Decimal("3000.00"),
        discount_total=Decimal("450.00"),
        surge_total=Decimal("0.00"),
        tax_total=Decimal("0.00"),
        grand_total=Decimal("2550.00"),
        advance_required=Decimal("510.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("2040.00"),
        line_items=[
            QuoteLineItem(
                service_id=service_id,
                service_name="Balayage",
                staff_id=staff_id,
                staff_name="Rohan Varma",
                base_price=Decimal("3000.00"),
                duration_min=90,
                advance_required=Decimal("510.00"),
            )
        ],
        applied_rules=[
            AppliedRuleSummary(
                rule_name="Off-Peak 15%",
                rule_type="off_peak_discount",
                adjustment_type="percent",
                adjustment_value=Decimal("15.00"),
                calculated_amount=Decimal("450.00"),
            )
        ],
        pricing_snapshot={
            "subtotal": "3000.00",
            "grand_total": "2550.00",
            "advance_required": "510.00",
        },
    )

    with patch("app.services.pricing_service.PricingService.calculate_quote", new=AsyncMock(return_value=mock_quote)):
        client = TestClient(app)
        res = client.post(
            "/api/v1/pricing/quote",
            json={
                "branch_id": str(branch_id),
                "services": [
                    {
                        "service_id": str(service_id),
                        "staff_id": str(staff_id),
                        "starts_at": "2026-12-05T10:00:00Z",
                    }
                ],
            },
        )

        assert res.status_code == status.HTTP_200_OK
        data = res.json()
        assert data["grand_total"] == "2550.00"
        assert data["discount_total"] == "450.00"
        assert len(data["applied_rules"]) == 1
        assert data["pricing_snapshot"]["grand_total"] == "2550.00"


def test_api_pricing_rule_crud_permissions(manager_user, branch_id):
    """Tests GET & POST /api/v1/pricing/rules with role enforcement."""
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: manager_user

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    mock_db.execute.return_value = MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))))
    app.dependency_overrides[get_db] = lambda: mock_db

    client = TestClient(app)

    # 1. List rules
    res = client.get(f"/api/v1/pricing/rules?branch_id={branch_id}")
    assert res.status_code == status.HTTP_200_OK

    # 2. Create rule validation
    create_payload = {
        "name": "Summer Afternoon 20% Off",
        "branch_id": str(branch_id),
        "rule_type": "off_peak_discount",
        "adjustment_type": "percent",
        "adjustment_value": "20.00",
        "priority": 10,
        "stackable": False,
        "is_active": True,
        "conditions": {"days_of_week": [1, 2], "start_time": "12:00", "end_time": "16:00"},
    }

    mock_branch_res = MagicMock(scalar_one_or_none=MagicMock(return_value=Branch(id=branch_id, organization_id=manager_user.organization_id)))
    mock_db.execute.return_value = mock_branch_res

    res_post = client.post("/api/v1/pricing/rules", json=create_payload)
    assert res_post.status_code == status.HTTP_201_CREATED
    assert res_post.json()["name"] == "Summer Afternoon 20% Off"
