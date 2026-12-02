"""Unit and Integration Tests for Availability Engine, Scheduling, and Double-Booking Guarantees."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.deps import get_current_user
from app.core.errors import SlotUnavailableError
from app.db.session import get_db
from app.main import create_app
from app.models.catalog import BranchService, Service
from app.models.customer import Customer
from app.models.appointment import AppointmentService as DBAppointmentService
from app.models.staff import Staff, StaffLeave, StaffSchedule, StaffService
from app.models.tenancy import Branch, BranchClosure, BranchHours
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentDetailResponse,
    AppointmentReschedule,
    AppointmentServiceCreate,
    AppointmentServiceSummary,
    AppointmentStatusUpdate,
    AppointmentSummaryResponse,
    StatusHistoryEntry,
)
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.availability import (
    AvailabilityDayResponse,
    AvailabilitySlot,
    EligibleStaffSummary,
    SlotHoldCreate,
    SlotHoldResponse,
)
from app.services.availability_service import AvailabilityService, subtract_interval
from app.services.booking_service import BookingService


# ---------------------------------------------------------------------------
# FIXTURES
# ---------------------------------------------------------------------------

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
def owner_user(org_id, branch_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="owner@salon.com",
        full_name="Salon Owner",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )


@pytest.fixture
def test_app():
    return create_app()


# ============================================================================
# 1. MATHEMATICAL INTERVAL SUBTRACTION UNIT TESTS
# ============================================================================

def test_interval_subtraction_exact_math():
    """Verifies interval subtraction across all boundary conditions."""
    base_t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    base_t1 = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)
    intervals = [(base_t0, base_t1)]

    # 1. Cut completely outside (before or after)
    before_cut = (base_t0 - timedelta(hours=2), base_t0 - timedelta(hours=1))
    assert subtract_interval(intervals, before_cut) == [(base_t0, base_t1)]

    after_cut = (base_t1 + timedelta(hours=1), base_t1 + timedelta(hours=2))
    assert subtract_interval(intervals, after_cut) == [(base_t0, base_t1)]

    # 2. Cut right in the middle (e.g. Lunch break 13:00 - 14:00)
    lunch_cut = (
        datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
    )
    lunch_result = subtract_interval(intervals, lunch_cut)
    assert len(lunch_result) == 2
    assert lunch_result[0] == (base_t0, datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc))
    assert lunch_result[1] == (datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc), base_t1)

    # 3. Cut from the start (e.g. 10:00 - 11:30)
    start_cut = (
        base_t0,
        datetime(2026, 12, 1, 11, 30, tzinfo=timezone.utc),
    )
    start_result = subtract_interval(intervals, start_cut)
    assert len(start_result) == 1
    assert start_result[0] == (datetime(2026, 12, 1, 11, 30, tzinfo=timezone.utc), base_t1)

    # 4. Cut from the end (e.g. 17:00 - 18:00)
    end_cut = (
        datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc),
        base_t1,
    )
    end_result = subtract_interval(intervals, end_cut)
    assert len(end_result) == 1
    assert end_result[0] == (base_t0, datetime(2026, 12, 1, 17, 0, tzinfo=timezone.utc))

    # 5. Cut entire interval (e.g. 09:00 - 19:00)
    full_cut = (base_t0 - timedelta(hours=1), base_t1 + timedelta(hours=1))
    assert subtract_interval(intervals, full_cut) == []


# ============================================================================
# 2. TIMEZONE & DAYLIGHT HANDLING
# ============================================================================

def test_timezone_conversion_and_boundaries():
    """
    Verifies that salon operating hours specified in branch timezone
    (Asia/Kolkata +05:30) map deterministically to UTC without offset drift.
    """
    tz_kolkata = ZoneInfo("Asia/Kolkata")
    target_d = date(2026, 12, 5)

    # Salon opening time: 10:00 AM IST -> 04:30 AM UTC
    local_open = datetime.combine(target_d, time(10, 0), tzinfo=tz_kolkata)
    utc_open = local_open.astimezone(timezone.utc)
    assert utc_open.hour == 4
    assert utc_open.minute == 30

    # Salon closing time: 08:30 PM IST -> 03:00 PM (15:00) UTC
    local_close = datetime.combine(target_d, time(20, 30), tzinfo=tz_kolkata)
    utc_close = local_close.astimezone(timezone.utc)
    assert utc_close.hour == 15
    assert utc_close.minute == 0

    # Roundtrip conversion
    roundtrip = utc_open.astimezone(tz_kolkata)
    assert roundtrip.strftime("%I:%M %p") == "10:00 AM"

    # Daylight saving generic test: verify UTC roundtrip with New York (EDT/EST)
    tz_ny = ZoneInfo("America/New_York")
    ny_local = datetime(2026, 7, 15, 14, 0, tzinfo=tz_ny)  # Summer EDT (UTC-4)
    ny_utc = ny_local.astimezone(timezone.utc)
    assert ny_utc.hour == 18
    assert ny_utc.astimezone(tz_ny).strftime("%I:%M %p") == "02:00 PM"


# ============================================================================
# 3. AVAILABILITY ENGINE BOUNDARY TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_branch_closed_yields_zero_slots(org_id, branch_id, service_id):
    """When a branch is scheduled closed or holiday closure exists, returns is_open=False with 0 slots."""
    mock_db = AsyncMock()

    closure = BranchClosure(
        id=uuid.uuid4(),
        branch_id=branch_id,
        start_date=date(2026, 12, 25),
        end_date=date(2026, 12, 25),
        reason="Christmas Holiday",
        override_open_time=None,
        override_close_time=None,
    )
    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        code="CCU-01",
        timezone="Asia/Kolkata",
        is_active=True,
    )

    res_branch = MagicMock()
    res_branch.scalar_one_or_none.return_value = branch

    res_closure = MagicMock()
    res_closure.scalars.return_value.all.return_value = [closure]

    mock_db.execute.side_effect = [res_branch, res_closure]

    res = await AvailabilityService.get_day_availability(
        db=mock_db,
        organization_id=org_id,
        branch_id=branch_id,
        service_id=service_id,
        target_date=date(2026, 12, 25),
    )

    assert res.is_open is False
    assert "Christmas Holiday" in (res.closed_reason or "")
    assert len(res.slots) == 0


@pytest.mark.asyncio
async def test_staff_leave_and_break_subtraction(org_id, branch_id, service_id, staff_id):
    """
    Staff work shift: 10:00 - 18:00
    Break: 13:00 - 14:00 (lunch)
    Leave: 16:00 - 17:00 (personal emergency)
    Verifies that slots overlapping 13:00-14:00 and 16:00-17:00 are excluded.
    """
    tz = ZoneInfo("Asia/Kolkata")
    target_d = date(2026, 12, 2)  # Wednesday

    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    branch_hour = BranchHours(
        branch_id=branch_id,
        weekday=2,
        open_time=time(10, 0),
        close_time=time(18, 0),
        is_closed=False,
    )
    service = Service(
        id=service_id,
        organization_id=org_id,
        name="Signature Hair Spa",
        default_duration_min=60,
        default_price=Decimal("1500.00"),
        is_active=True,
    )
    bs = BranchService(
        id=uuid.uuid4(),
        branch_id=branch_id,
        service_id=service_id,
        base_price=Decimal("1500.00"),
        duration_min=60,
        buffer_before_min=0,
        buffer_after_min=0,
        is_active=True,
        service=service,
    )
    stylist = Staff(
        id=staff_id,
        organization_id=org_id,
        branch_id=branch_id,
        display_name="Devika Chatterjee",
        designation="Senior Stylist",
        is_active=True,
        is_bookable=True,
    )
    work_shift = StaffSchedule(
        staff_id=staff_id,
        weekday=2,
        start_time=time(10, 0),
        end_time=time(18, 0),
        kind="work",
    )
    lunch_break = StaffSchedule(
        staff_id=staff_id,
        weekday=2,
        start_time=time(13, 0),
        end_time=time(14, 0),
        kind="break",
    )
    # Approved leave in UTC
    leave_start = datetime.combine(target_d, time(16, 0), tzinfo=tz).astimezone(timezone.utc)
    leave_end = datetime.combine(target_d, time(17, 0), tzinfo=tz).astimezone(timezone.utc)
    leave = StaffLeave(
        staff_id=staff_id,
        start_time=leave_start,
        end_time=leave_end,
        status="approved",
    )

    mock_db = AsyncMock()

    m1 = MagicMock(); m1.scalar_one_or_none.return_value = branch
    m2 = MagicMock(); m2.scalars.return_value.all.return_value = []
    m3 = MagicMock(); m3.scalar_one_or_none.return_value = branch_hour
    m4 = MagicMock(); m4.scalar_one_or_none.return_value = bs
    m5 = MagicMock(); m5.scalars.return_value.all.return_value = [stylist]
    m6 = MagicMock(); m6.scalars.return_value.all.return_value = [work_shift, lunch_break]
    m7 = MagicMock(); m7.scalars.return_value.all.return_value = [leave]
    m8 = MagicMock(); m8.scalars.return_value.all.return_value = []
    m9 = MagicMock(); m9.scalar_one_or_none.return_value = None

    mock_db.execute.side_effect = [m1, m2, m3, m4, m5, m6, m7, m8, m9]

    ref_now = datetime.combine(target_d, time(6, 0), tzinfo=tz).astimezone(timezone.utc)

    res = await AvailabilityService.get_day_availability(
        db=mock_db,
        organization_id=org_id,
        branch_id=branch_id,
        service_id=service_id,
        target_date=target_d,
        staff_id=staff_id,
        slot_interval_min=30,
        min_notice_minutes=0,
        current_time_utc=ref_now,
    )

    assert res.is_open is True
    assert len(res.slots) > 0

    local_slot_starts = [s.local_start_time for s in res.slots]

    # Morning slots available
    assert "10:00 AM" in local_slot_starts
    assert "11:00 AM" in local_slot_starts
    assert "12:00 PM" in local_slot_starts

    # Lunch break (13:00 - 14:00) excluded
    assert "12:30 PM" not in local_slot_starts
    assert "01:00 PM" not in local_slot_starts
    assert "01:30 PM" not in local_slot_starts

    # Post-lunch slots available
    assert "02:00 PM" in local_slot_starts
    assert "03:00 PM" in local_slot_starts

    # Leave window (16:00 - 17:00) excluded
    assert "03:30 PM" not in local_slot_starts
    assert "04:00 PM" not in local_slot_starts
    assert "04:30 PM" not in local_slot_starts

    # After leave available
    assert "05:00 PM" in local_slot_starts
    assert "05:30 PM" not in local_slot_starts


@pytest.mark.asyncio
async def test_service_buffers_block_adjacent_slots(org_id, branch_id, service_id, staff_id):
    """
    Service with buffer_before=15 min and buffer_after=15 min.
    Existing booking from 11:00 AM to 12:00 PM occupies 10:45 AM - 12:15 PM.
    Verifies that slots starting at 10:00 AM or 11:30 AM are properly blocked.
    """
    tz = ZoneInfo("Asia/Kolkata")
    target_d = date(2026, 12, 3)

    branch = Branch(id=branch_id, organization_id=org_id, name="Kolkata Flagship", timezone="Asia/Kolkata", is_active=True)
    branch_hour = BranchHours(branch_id=branch_id, weekday=3, open_time=time(10, 0), close_time=time(16, 0), is_closed=False)
    service = Service(
        id=service_id,
        name="Balayage Color",
        default_duration_min=60,
        default_price=Decimal("4500.00"),
        is_active=True,
    )
    bs = BranchService(
        id=uuid.uuid4(),
        branch_id=branch_id,
        service_id=service_id,
        duration_min=60,
        buffer_before_min=15,
        buffer_after_min=15,
        base_price=Decimal("4500.00"),
        is_active=True,
        service=service,
    )
    stylist = Staff(id=staff_id, display_name="Devika", designation="Stylist", is_active=True, is_bookable=True)
    work_shift = StaffSchedule(staff_id=staff_id, weekday=3, start_time=time(10, 0), end_time=time(16, 0), kind="work")

    book_start = datetime.combine(target_d, time(11, 0), tzinfo=tz).astimezone(timezone.utc)
    book_end = datetime.combine(target_d, time(12, 0), tzinfo=tz).astimezone(timezone.utc)
    existing_booking = DBAppointmentService(
        staff_id=staff_id,
        starts_at=book_start,
        ends_at=book_end,
        buffer_before_min=15,
        buffer_after_min=15,
        status="booked",
    )

    mock_db = AsyncMock()
    m1 = MagicMock(); m1.scalar_one_or_none.return_value = branch
    m2 = MagicMock(); m2.scalars.return_value.all.return_value = []
    m3 = MagicMock(); m3.scalar_one_or_none.return_value = branch_hour
    m4 = MagicMock(); m4.scalar_one_or_none.return_value = bs
    m5 = MagicMock(); m5.scalars.return_value.all.return_value = [stylist]
    m6 = MagicMock(); m6.scalars.return_value.all.return_value = [work_shift]
    m7 = MagicMock(); m7.scalars.return_value.all.return_value = []
    m8 = MagicMock(); m8.scalars.return_value.all.return_value = [existing_booking]
    m9 = MagicMock(); m9.scalar_one_or_none.return_value = None
    mock_db.execute.side_effect = [m1, m2, m3, m4, m5, m6, m7, m8, m9]

    ref_now = datetime.combine(target_d, time(6, 0), tzinfo=tz).astimezone(timezone.utc)

    res = await AvailabilityService.get_day_availability(
        db=mock_db,
        organization_id=org_id,
        branch_id=branch_id,
        service_id=service_id,
        target_date=target_d,
        staff_id=staff_id,
        slot_interval_min=15,
        min_notice_minutes=0,
        current_time_utc=ref_now,
    )

    starts = [s.local_start_time for s in res.slots]

    # Blocked due to buffers
    assert "10:00 AM" not in starts
    assert "10:30 AM" not in starts
    assert "11:00 AM" not in starts
    assert "11:30 AM" not in starts
    assert "12:00 PM" not in starts

    # Available after buffer
    assert "12:30 PM" in starts


# ============================================================================
# 4. CONCURRENT BOOKING & DOUBLE-BOOKING EXCLUSION CONSTRAINT
# ============================================================================

@pytest.mark.asyncio
async def test_slot_unavailable_conflict_handling(org_id, branch_id, service_id, staff_id, customer_id, owner_user):
    """
    Verifies that when two booking transactions conflict on the same staff time slot,
    the database GiST exclusion constraint translates to SlotUnavailableError (HTTP 409).
    """
    mock_db = AsyncMock()

    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = Customer(id=customer_id, organization_id=org_id, full_name="Client A")
    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = Branch(id=branch_id, organization_id=org_id, is_active=True)
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = BranchService(
        id=uuid.uuid4(),
        branch_id=branch_id,
        service_id=service_id,
        base_price=Decimal("800.00"),
        duration_min=45,
        is_active=True,
        service=Service(id=service_id, name="Haircut", is_active=True, default_price=Decimal("800.00")),
    )
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = Staff(id=staff_id, branch_id=branch_id, is_active=True, is_bookable=True)

    m_closure = MagicMock(); m_closure.scalars.return_value.all.return_value = []
    m_hours = MagicMock(); m_hours.scalar_one_or_none.return_value = None
    m_leave = MagicMock(); m_leave.scalars.return_value.all.return_value = []
    m_sched = MagicMock(); m_sched.scalars.return_value.all.return_value = []
    m_rules = MagicMock(); m_rules.scalars.return_value.all.return_value = []

    mock_db.execute.side_effect = [
        m_cust,
        m_branch,
        m_bs,
        m_staff,
        m_closure,
        m_hours,
        m_leave,
        m_sched,
        # PricingService.calculate_quote queries:
        m_branch,
        m_bs,
        m_staff,
        m_rules,
        # CancellationService.get_policy (org + branch BusinessSetting)
        m_rules,
        m_rules,
        # Purge expired holds before insert
        m_rules,
    ]

    # Simulate Postgres GiST Exclusion Violation on commit
    mock_db.commit.side_effect = IntegrityError(
        statement="INSERT INTO appointment_services",
        params={},
        orig=Exception('conflicting key value violates exclusion constraint "no_staff_overlap"'),
    )

    slot_time = datetime(2026, 12, 1, 11, 0, tzinfo=timezone.utc)
    create_req = AppointmentCreate(
        branch_id=branch_id,
        customer_id=customer_id,
        services=[
            AppointmentServiceCreate(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=slot_time,
                duration_min=45,
            )
        ],
    )

    with pytest.raises(SlotUnavailableError) as exc_info:
        await BookingService.create_appointment(
            db=mock_db,
            organization_id=org_id,
            data=create_req,
            user=owner_user,
        )

    assert exc_info.value.code == "SLOT_UNAVAILABLE"
    assert exc_info.value.status_code == status.HTTP_409_CONFLICT
    assert "conflicts" in exc_info.value.message.lower()


# ============================================================================
# 5. FASTAPI API INTEGRATION TESTS
# ============================================================================

def test_api_availability_endpoint(test_app, branch_id, service_id, staff_id):
    """Verifies GET /api/v1/availability returns 200 with structured slots."""
    mock_db = AsyncMock()
    m_branch = MagicMock()
    m_branch.scalar_one_or_none.return_value = Branch(
        id=branch_id, organization_id=uuid.uuid4(), name="Kolkata Flagship", timezone="Asia/Kolkata", is_active=True
    )
    mock_db.execute.return_value = m_branch
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_res = AvailabilityDayResponse(
        branch_id=branch_id,
        branch_name="Kolkata Flagship",
        timezone="Asia/Kolkata",
        date=date(2026, 12, 5),
        is_open=True,
        eligible_staff=[
            EligibleStaffSummary(
                staff_id=staff_id,
                display_name="Devika",
                designation="Stylist",
            )
        ],
        slots=[
            AvailabilitySlot(
                start_at=datetime(2026, 12, 5, 5, 30, tzinfo=timezone.utc),
                end_at=datetime(2026, 12, 5, 6, 15, tzinfo=timezone.utc),
                local_start_time="11:00 AM",
                local_end_time="11:45 AM",
                staff_id=staff_id,
                staff_name="Devika",
                service_id=service_id,
                service_name="Haircut",
                duration_min=45,
                price=Decimal("800.00"),
            )
        ],
    )

    with patch.object(
        AvailabilityService, "get_day_availability", new=AsyncMock(return_value=mock_res)
    ):
        client = TestClient(test_app)
        res = client.get(
            f"/api/v1/availability?branch_id={branch_id}&service_id={service_id}&date=2026-12-05"
        )
        assert res.status_code == status.HTTP_200_OK
        data = res.json()
        assert data["is_open"] is True
        assert len(data["slots"]) == 1
        assert data["slots"][0]["local_start_time"] == "11:00 AM"

    test_app.dependency_overrides.clear()


def test_api_slot_holds(test_app, branch_id, service_id, staff_id):
    """Verifies POST /api/v1/availability/holds and DELETE /api/v1/availability/holds/{id}."""
    mock_db = AsyncMock()
    m_branch = MagicMock()
    m_branch.scalar_one_or_none.return_value = Branch(
        id=branch_id, organization_id=uuid.uuid4(), name="Kolkata Flagship", timezone="Asia/Kolkata", is_active=True
    )
    mock_db.execute.return_value = m_branch
    test_app.dependency_overrides[get_db] = lambda: mock_db

    hold_id = uuid.uuid4()
    mock_hold = SlotHoldResponse(
        hold_id=hold_id,
        staff_id=staff_id,
        starts_at=datetime(2026, 12, 5, 5, 30, tzinfo=timezone.utc),
        ends_at=datetime(2026, 12, 5, 6, 15, tzinfo=timezone.utc),
        expires_at=datetime(2026, 12, 5, 5, 38, tzinfo=timezone.utc),
        status="held",
    )

    with patch.object(
        BookingService, "create_slot_hold", new=AsyncMock(return_value=mock_hold)
    ), patch.object(
        BookingService, "release_slot_hold", new=AsyncMock(return_value=True)
    ):
        client = TestClient(test_app)
        hold_payload = {
            "branch_id": str(branch_id),
            "service_id": str(service_id),
            "staff_id": str(staff_id),
            "starts_at": "2026-12-05T05:30:00Z",
            "duration_min": 45,
        }
        res_hold = client.post("/api/v1/availability/holds", json=hold_payload)
        assert res_hold.status_code == status.HTTP_201_CREATED
        assert res_hold.json()["status"] == "held"

        res_del = client.delete(f"/api/v1/availability/holds/{hold_id}")
        assert res_del.status_code == status.HTTP_204_NO_CONTENT

    test_app.dependency_overrides.clear()


def test_api_appointments_crud_and_status(test_app, owner_user, branch_id, customer_id, staff_id, service_id):
    """Verifies full appointment lifecycle through authorized endpoints."""
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    client = TestClient(test_app)

    app_id = uuid.uuid4()
    start_dt = datetime(2026, 12, 5, 5, 30, tzinfo=timezone.utc)
    end_dt = datetime(2026, 12, 5, 6, 15, tzinfo=timezone.utc)

    mock_detail = AppointmentDetailResponse(
        id=app_id,
        organization_id=owner_user.organization_id,
        branch_id=branch_id,
        branch_name="Kolkata Flagship",
        customer_id=customer_id,
        customer_name="Ananya Roy",
        customer_phone="+919830022334",
        status="confirmed",
        source="dashboard",
        start_at=start_dt,
        end_at=end_dt,
        subtotal=Decimal("800.00"),
        discount_total=Decimal("0.00"),
        surge_total=Decimal("0.00"),
        tax_total=Decimal("0.00"),
        grand_total=Decimal("800.00"),
        advance_required=Decimal("0.00"),
        advance_paid=Decimal("0.00"),
        wallet_applied=Decimal("0.00"),
        balance_due=Decimal("800.00"),
        pricing_snapshot={},
        cancellation_policy_snapshot={},
        version=1,
        services_count=1,
        services=[
            AppointmentServiceSummary(
                id=uuid.uuid4(),
                service_id=service_id,
                service_name="Haircut",
                staff_id=staff_id,
                staff_name="Devika",
                starts_at=start_dt,
                ends_at=end_dt,
                buffer_before_min=0,
                buffer_after_min=0,
                duration_min=45,
                price=Decimal("800.00"),
                status="booked",
            )
        ],
        status_history=[
            StatusHistoryEntry(
                id=uuid.uuid4(),
                from_status=None,
                to_status="confirmed",
                changed_by_type="user",
                reason="Created",
                created_at=datetime.utcnow(),
            )
        ],
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    with patch.object(
        BookingService, "create_appointment", new=AsyncMock(return_value=mock_detail)
    ), patch.object(
        BookingService, "get_appointment", new=AsyncMock(return_value=mock_detail)
    ), patch.object(
        BookingService, "reschedule_appointment", new=AsyncMock(return_value=mock_detail)
    ), patch.object(
        BookingService, "update_status", new=AsyncMock(return_value=mock_detail)
    ):
        # 1. Create Appointment
        create_payload = {
            "branch_id": str(branch_id),
            "customer_id": str(customer_id),
            "services": [
                {
                    "service_id": str(service_id),
                    "staff_id": str(staff_id),
                    "starts_at": start_dt.isoformat(),
                    "duration_min": 45,
                }
            ],
            "source": "dashboard",
        }
        res_create = client.post("/api/v1/appointments", json=create_payload)
        assert res_create.status_code == status.HTTP_201_CREATED
        assert res_create.json()["customer_name"] == "Ananya Roy"

        # 2. Get Appointment
        res_get = client.get(f"/api/v1/appointments/{app_id}")
        assert res_get.status_code == status.HTTP_200_OK
        assert res_get.json()["id"] == str(app_id)

        # 3. Reschedule Appointment
        reschedule_payload = {
            "new_starts_at": (start_dt + timedelta(hours=2)).isoformat(),
            "reason": "Client requested later time",
        }
        res_resched = client.patch(f"/api/v1/appointments/{app_id}/reschedule", json=reschedule_payload)
        assert res_resched.status_code == status.HTTP_200_OK

        # 4. Status Update (Checked-In)
        status_payload = {"status": "checked_in", "reason": "Client arrived at salon"}
        res_status = client.patch(f"/api/v1/appointments/{app_id}/status", json=status_payload)
        assert res_status.status_code == status.HTTP_200_OK

        # 5. Cancellation
        res_cancel = client.delete(f"/api/v1/appointments/{app_id}?reason=Client+cancelled")
        assert res_cancel.status_code == status.HTTP_204_NO_CONTENT

    test_app.dependency_overrides.clear()
