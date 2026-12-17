"""Unit and Integration Tests for Public Customer Self-Booking Flow."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo
import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.core.errors import SlotUnavailableError
from app.db.session import get_db
from app.main import create_app
from app.models.catalog import BranchService, Service
from app.models.customer import Customer
from app.models.staff import Staff
from app.models.tenancy import Branch
from app.schemas.public_booking import PublicBookingCreate, PublicBookingResponse, PublicBookingServiceItem
from app.services.public_booking_service import PublicBookingService, generate_ics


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
def test_app():
    return create_app()


# ============================================================================
# 1. ICALENDAR GENERATOR TESTS
# ============================================================================

def test_generate_ics_format():
    """Verifies that generate_ics produces standard RFC 5545 iCalendar content."""
    start_dt = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    end_dt = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)

    ics = generate_ics(
        summary="Hair Spa at Kolkata Flagship",
        description="Stylist: Devika\nService: Hair Spa",
        location="Park Street, Kolkata",
        start_dt=start_dt,
        end_dt=end_dt,
        uid="test-appointment-123",
    )

    assert "BEGIN:VCALENDAR" in ics
    assert "BEGIN:VEVENT" in ics
    assert "UID:test-appointment-123@salon360.app" in ics
    assert "SUMMARY:Hair Spa at Kolkata Flagship" in ics
    assert "LOCATION:Park Street, Kolkata" in ics
    assert "DTSTART:20261210T100000Z" in ics
    assert "DTEND:20261210T110000Z" in ics
    assert "END:VEVENT" in ics
    assert "END:VCALENDAR" in ics


# ============================================================================
# 2. PUBLIC BOOKING SERVICE TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_public_booking_zero_advance_confirmed(org_id, branch_id, service_id, staff_id):
    """
    When branch service has zero advance required, appointment is confirmed
    with advance_paid = 0 (never falsely marked as paid).
    """
    mock_db = AsyncMock()
    tz = ZoneInfo("Asia/Kolkata")
    slot_time = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)  # 11:00 AM IST

    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        code="KOL01",
        address="Park Street",
        city="Kolkata",
        phone="+919830012345",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    service = Service(
        id=service_id,
        name="Signature Haircut",
        default_price=Decimal("800.00"),
        default_duration_min=45,
        is_active=True,
    )
    bs = BranchService(
        id=uuid.uuid4(),
        branch_id=branch_id,
        service_id=service_id,
        base_price=Decimal("800.00"),
        duration_min=45,
        buffer_before_min=0,
        buffer_after_min=0,
        advance_type="none",
        advance_value=Decimal("0.00"),
        is_active=True,
        service=service,
    )
    stylist = Staff(
        id=staff_id,
        branch_id=branch_id,
        display_name="Devika Chatterjee",
        designation="Senior Stylist",
        is_active=True,
        is_bookable=True,
    )

    # Database query mocks in PublicBookingService:
    # 1. Branch lookup
    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    # 2. Customer lookup (new customer)
    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = None
    # 3. BranchService lookup
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    # 4. Staff verification
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist

    # 5. Reloaded appointment mock
    from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
    mock_app = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="confirmed",
        source="web",
        start_at=slot_time,
        end_at=slot_time + timedelta(minutes=45),
        subtotal=Decimal("800.00"),
        grand_total=Decimal("800.00"),
        advance_required=Decimal("0.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("800.00"),
        branch=branch,
    )
    db_srv = DBAppointmentService(
        appointment_id=mock_app.id,
        branch_service_id=bs.id,
        service_id=service_id,
        staff_id=staff_id,
        starts_at=slot_time,
        ends_at=slot_time + timedelta(minutes=45),
        buffer_before_min=0,
        buffer_after_min=0,
        duration_min=45,
        price=Decimal("800.00"),
        status="booked",
        service=service,
        staff=stylist,
    )
    mock_app.services = [db_srv]
    m_app = MagicMock(); m_app.scalar_one.return_value = mock_app
    m_rules = MagicMock(); m_rules.scalars.return_value.all.return_value = []
    m_pay_appt = MagicMock(); m_pay_appt.scalar_one_or_none.return_value = mock_app
    m_pay_existing = MagicMock(); m_pay_existing.scalars.return_value.first.return_value = None
    m_pay_attempts = MagicMock(); m_pay_attempts.scalar_one.return_value = 0

    mock_db.add = MagicMock()
    mock_db.execute.side_effect = [
        m_branch,
        m_cust,
        m_bs,
        m_staff,
        # PricingService.calculate_quote
        m_branch,
        m_bs,
        m_staff,
        m_rules,
        # CancellationService.get_policy (org + branch settings)
        m_rules,
        m_rules,
        # Release expired / active holds before inserting booked slots
        m_rules,
        # Reloaded appointment
        m_app,
        # PaymentService.create_advance_payment_link
        m_pay_appt,
        m_pay_existing,
        m_pay_attempts,
    ]

    payload = PublicBookingCreate(
        branch_id=branch_id,
        full_name="Priyanka Sen",
        phone="+919830012399",
        email="priyanka@example.com",
        services=[
            PublicBookingServiceItem(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=slot_time,
            )
        ],
        marketing_opt_in=True,
        whatsapp_opt_in=True,
    )

    res = await PublicBookingService.create_booking(db=mock_db, data=payload)

    assert res.status == "confirmed"
    assert res.status_label == "Booking Confirmed"
    assert res.advance_required == Decimal("0.00")
    assert res.advance_paid == Decimal("0.00")
    assert res.balance_due == Decimal("800.00")
    assert "S360-KOL01-" in res.booking_reference
    assert "No advance payment required" in res.deposit_policy_note


@pytest.mark.asyncio
async def test_public_booking_advance_required_pending_payment(org_id, branch_id, service_id, staff_id):
    """
    When branch service requires an advance deposit, appointment is marked
    as pending_payment with advance_required set, and advance_paid = 0.
    """
    mock_db = AsyncMock()
    slot_time = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)

    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        code="KOL01",
        address="Park Street",
        city="Kolkata",
        phone="+919830012345",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    service = Service(
        id=service_id,
        name="Keratin Smoothing",
        default_price=Decimal("5000.00"),
        default_duration_min=120,
        is_active=True,
    )
    # Fixed deposit of ₹1000
    bs = BranchService(
        id=uuid.uuid4(),
        branch_id=branch_id,
        service_id=service_id,
        base_price=Decimal("5000.00"),
        duration_min=120,
        buffer_before_min=0,
        buffer_after_min=0,
        advance_type="fixed",
        advance_value=Decimal("1000.00"),
        is_active=True,
        service=service,
    )
    stylist = Staff(
        id=staff_id,
        branch_id=branch_id,
        display_name="Devika",
        designation="Senior Stylist",
        is_active=True,
        is_bookable=True,
    )

    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = None
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist

    from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
    mock_app = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="pending_payment",
        source="web",
        start_at=slot_time,
        end_at=slot_time + timedelta(minutes=120),
        subtotal=Decimal("5000.00"),
        grand_total=Decimal("5000.00"),
        advance_required=Decimal("1000.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("5000.00"),
        branch=branch,
    )
    db_srv = DBAppointmentService(
        appointment_id=mock_app.id,
        branch_service_id=bs.id,
        service_id=service_id,
        staff_id=staff_id,
        starts_at=slot_time,
        ends_at=slot_time + timedelta(minutes=120),
        duration_min=120,
        price=Decimal("5000.00"),
        status="booked",
        service=service,
        staff=stylist,
    )
    mock_app.services = [db_srv]
    m_app = MagicMock(); m_app.scalar_one.return_value = mock_app
    m_rules = MagicMock(); m_rules.scalars.return_value.all.return_value = []
    m_pay_appt = MagicMock(); m_pay_appt.scalar_one_or_none.return_value = mock_app
    m_pay_existing = MagicMock(); m_pay_existing.scalars.return_value.first.return_value = None
    m_pay_attempts = MagicMock(); m_pay_attempts.scalar_one.return_value = 0

    mock_db.add = MagicMock()
    mock_db.execute.side_effect = [
        m_branch,
        m_cust,
        m_bs,
        m_staff,
        # PricingService.calculate_quote
        m_branch,
        m_bs,
        m_staff,
        m_rules,
        # CancellationService.get_policy (org + branch settings)
        m_rules,
        m_rules,
        # Release expired / active holds before inserting booked slots
        m_rules,
        # Reloaded appointment
        m_app,
        # PaymentService.create_advance_payment_link
        m_pay_appt,
        m_pay_existing,
        m_pay_attempts,
    ]

    payload = PublicBookingCreate(
        branch_id=branch_id,
        full_name="Ananya Roy",
        phone="+919830012345",
        services=[
            PublicBookingServiceItem(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=slot_time,
            )
        ],
    )

    res = await PublicBookingService.create_booking(db=mock_db, data=payload)

    assert res.status == "pending_payment"
    assert res.status_label == "Pending Advance Deposit"
    assert res.advance_required == Decimal("1000.00")
    assert res.advance_paid == Decimal("0.00")
    assert "advance deposit of ₹1000" in res.deposit_policy_note


@pytest.mark.asyncio
async def test_public_booking_conflict_rejected_409(org_id, branch_id, service_id, staff_id):
    """
    When a concurrent client books the same stylist slot,
    the GiST exclusion constraint raises SlotUnavailableError (HTTP 409).
    """
    mock_db = AsyncMock()
    slot_time = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)

    branch = Branch(id=branch_id, organization_id=org_id, timezone="Asia/Kolkata", is_active=True)
    service = Service(id=service_id, name="Haircut", default_price=Decimal("800.00"), default_duration_min=45, is_active=True)
    bs = BranchService(id=uuid.uuid4(), branch_id=branch_id, service_id=service_id, base_price=Decimal("800.00"), duration_min=45, buffer_before_min=0, buffer_after_min=0, is_active=True, service=service)
    stylist = Staff(id=staff_id, branch_id=branch_id, display_name="Devika", designation="Stylist", is_active=True, is_bookable=True)

    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = None
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist
    m_rules = MagicMock(); m_rules.scalars.return_value.all.return_value = []

    mock_db.add = MagicMock()
    mock_db.execute.side_effect = [
        m_branch,
        m_cust,
        m_bs,
        m_staff,
        # PricingService.calculate_quote before commit
        m_branch,
        m_bs,
        m_staff,
        m_rules,
        # CancellationService.get_policy (org + branch settings)
        m_rules,
        m_rules,
        # Release expired / active holds before inserting booked slots
        m_rules,
    ]

    from sqlalchemy.exc import IntegrityError
    mock_db.commit.side_effect = IntegrityError(
        statement="INSERT INTO appointment_services",
        params={},
        orig=Exception('conflicting key value violates exclusion constraint "no_staff_overlap"'),
    )

    payload = PublicBookingCreate(
        branch_id=branch_id,
        full_name="Competing Client",
        phone="+919830011223",
        services=[
            PublicBookingServiceItem(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=slot_time,
            )
        ],
    )

    with pytest.raises(SlotUnavailableError) as exc_info:
        await PublicBookingService.create_booking(db=mock_db, data=payload)

    assert exc_info.value.code == "SLOT_UNAVAILABLE"
    assert exc_info.value.status_code == status.HTTP_409_CONFLICT


# ============================================================================
# 3. FASTAPI ENDPOINT INTEGRATION TESTS
# ============================================================================

def test_api_public_booking_endpoint(test_app, branch_id, service_id, staff_id):
    """Verifies POST /api/v1/public/bookings returns 201 Created with confirmation."""
    client = TestClient(test_app)
    app_id = uuid.uuid4()
    slot_time = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)

    mock_conf = PublicBookingResponse(
        booking_reference="S360-KOL01-7F474D67",
        appointment_id=app_id,
        status="confirmed",
        status_label="Booking Confirmed",
        branch_name="Kolkata Flagship",
        branch_address="Park Street, Kolkata",
        branch_phone="+919830012345",
        stylist_name="Devika Chatterjee",
        service_name="Signature Haircut",
        duration_min=45,
        start_at=slot_time,
        end_at=slot_time + timedelta(minutes=45),
        local_start_time="11:00 AM",
        local_end_time="11:45 AM",
        local_date="Thursday, 10 December 2026",
        subtotal=Decimal("800.00"),
        advance_required=Decimal("0.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("800.00"),
        deposit_policy_note="No advance payment required. Please pay at counter.",
        calendar_ics="BEGIN:VCALENDAR\r\nEND:VCALENDAR",
    )

    with patch.object(
        PublicBookingService, "create_booking", new=AsyncMock(return_value=mock_conf)
    ):
        body = {
            "branch_id": str(branch_id),
            "full_name": "Devika Mukherjee",
            "phone": "+919830012345",
            "email": "devika@example.com",
            "services": [
                {
                    "service_id": str(service_id),
                    "staff_id": str(staff_id),
                    "starts_at": slot_time.isoformat(),
                }
            ],
            "marketing_opt_in": True,
            "whatsapp_opt_in": True,
        }
        res = client.post("/api/v1/public/bookings", json=body)
        assert res.status_code == status.HTTP_201_CREATED
        data = res.json()
        assert data["booking_reference"] == "S360-KOL01-7F474D67"
        assert data["status"] == "confirmed"
        assert data["advance_paid"] == "0.00"


def test_api_calendar_ics_download(test_app, branch_id, service_id, staff_id):
    """Verifies GET /api/v1/public/bookings/{id}/calendar.ics returns text/calendar."""
    mock_db = AsyncMock()
    test_app.dependency_overrides[get_db] = lambda: mock_db

    from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
    app_id = uuid.uuid4()
    slot_time = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)
    branch = Branch(id=branch_id, name="Kolkata Flagship", address="Park Street", city="Kolkata")
    service = Service(id=service_id, name="Haircut")
    stylist = Staff(id=staff_id, display_name="Devika")

    mock_app = Appointment(
        id=app_id,
        branch_id=branch_id,
        status="confirmed",
        start_at=slot_time,
        end_at=slot_time + timedelta(minutes=45),
        branch=branch,
    )
    db_srv = DBAppointmentService(
        appointment_id=app_id,
        branch_service_id=uuid.uuid4(),
        service_id=service_id,
        staff_id=staff_id,
        starts_at=slot_time,
        ends_at=slot_time + timedelta(minutes=45),
        service=service,
        staff=stylist,
    )
    mock_app.services = [db_srv]

    m_exec = MagicMock()
    m_exec.scalar_one_or_none.return_value = mock_app
    mock_db.execute.return_value = m_exec

    client = TestClient(test_app)
    res = client.get(f"/api/v1/public/bookings/{app_id}/calendar.ics")
    assert res.status_code == status.HTTP_200_OK
    assert "text/calendar" in res.headers["content-type"]
    assert "BEGIN:VCALENDAR" in res.text
    assert f"attachment; filename=appointment-{str(app_id)[:8]}.ics" in res.headers["content-disposition"]

    test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_public_booking_releases_checkout_hold_id(org_id, branch_id, service_id, staff_id):
    """Passing hold_id releases the caller's checkout hold in the same transaction before insert."""
    from app.models.appointment import Appointment, AppointmentService as DBAppointmentService

    mock_db = AsyncMock()
    slot_time = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)
    hold_id = uuid.uuid4()

    branch = Branch(id=branch_id, organization_id=org_id, name="Kolkata Flagship", code="KOL01", timezone="Asia/Kolkata", is_active=True)
    service = Service(id=service_id, name="Haircut", default_price=Decimal("800.00"), default_duration_min=45, is_active=True)
    bs = BranchService(id=uuid.uuid4(), branch_id=branch_id, service_id=service_id, base_price=Decimal("800.00"), duration_min=45, buffer_before_min=0, buffer_after_min=0, advance_type="none", advance_value=Decimal("0.00"), is_active=True, service=service)
    stylist = Staff(id=staff_id, branch_id=branch_id, display_name="Devika", designation="Stylist", is_active=True, is_bookable=True)
    customer = Customer(id=uuid.uuid4(), organization_id=org_id, full_name="Ritika", phone_e164="+919830012398", source="web")

    mock_app = Appointment(id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, customer_id=customer.id, status="confirmed", source="web", start_at=slot_time, end_at=slot_time + timedelta(minutes=45), subtotal=Decimal("800.00"), advance_required=Decimal("0.00"), advance_paid=Decimal("0.00"), balance_due=Decimal("800.00"), customer=customer, branch=branch)
    mock_app.services = [DBAppointmentService(appointment_id=mock_app.id, branch_service_id=bs.id, service_id=service_id, staff_id=staff_id, starts_at=slot_time, ends_at=slot_time + timedelta(minutes=45), duration_min=45, price=Decimal("800.00"), service=service, staff=stylist)]

    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = customer
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist
    m_rules = MagicMock(); m_rules.scalars.return_value.all.return_value = []
    m_app = MagicMock(); m_app.scalar_one.return_value = mock_app

    mock_db.add = MagicMock()
    mock_db.execute.side_effect = [
        m_branch, m_cust, m_bs, m_staff,
        m_branch, m_bs, m_staff, m_rules,
        m_rules, m_rules,
        m_rules,  # release hold UPDATE statement
        m_app,
    ]

    payload = PublicBookingCreate(
        branch_id=branch_id,
        full_name="Ritika",
        phone="+919830012398",
        hold_id=hold_id,
        services=[PublicBookingServiceItem(service_id=service_id, staff_id=staff_id, starts_at=slot_time)],
    )

    res = await PublicBookingService.create_booking(db=mock_db, data=payload)
    assert res.status == "confirmed"
    executed_sqls = [str(call.args[0]) for call in mock_db.execute.call_args_list]
    release_sqls = [s for s in executed_sqls if "UPDATE appointment_services" in s]
    assert len(release_sqls) == 1
    assert "appointment_services.id =" in release_sqls[0]
