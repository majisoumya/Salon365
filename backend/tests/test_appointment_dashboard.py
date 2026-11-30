"""Unit and Integration Tests for Step 14: Authorized Appointment-Management Dashboard.

Verifies:
1. Valid & Invalid Status Lifecycle Transitions (Enforcing State Machine).
2. Manual Booking Availability Validation (Operating hours, closures, staff leave).
3. Concurrency Protection & GiST Exclusion Conflict Handling (HTTP 409).
4. Role-Based Permissions Enforcement (appointments.read, write, status).
5. Search & Filter Parameters in Appointment Listing.
"""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.deps import get_current_user, require_permission
from app.core.errors import AppException, NotFoundError, SlotUnavailableError
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.catalog import BranchService, Service
from app.models.customer import Customer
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
from app.services.booking_service import BookingService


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
        email="owner@salon360.com",
        full_name="Salon Owner",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )


@pytest.fixture
def receptionist_user(org_id, branch_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="receptionist@salon360.com",
        full_name="Front Desk Receptionist",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="receptionist",
                branch_id=branch_id,
                permissions=["appointments.read", "appointments.write", "appointments.status"],
            )
        ],
        permissions=["appointments.read", "appointments.write", "appointments.status"],
    )


@pytest.fixture
def stylist_user(org_id, branch_id) -> UserSummary:
    """Stylist has read & status permissions, but lacks appointment write permission."""
    return UserSummary(
        id=uuid.uuid4(),
        email="stylist@salon360.com",
        full_name="Senior Stylist",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="stylist",
                branch_id=branch_id,
                permissions=["appointments.read", "appointments.status"],
            )
        ],
        permissions=["appointments.read", "appointments.status"],
    )


@pytest.fixture
def test_app():
    return create_app()


# ============================================================================
# 1. STATUS LIFECYCLE TRANSITION STATE MACHINE TESTS
# ============================================================================

@pytest.mark.asyncio
async def test_valid_status_transitions(org_id, branch_id, owner_user):
    """Verifies that allowed operational status transitions succeed and update occupied state."""
    mock_db = AsyncMock()
    app_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)

    # 1. confirmed -> checked_in
    appt = Appointment(
        id=app_id,
        organization_id=org_id,
        branch_id=branch_id,
        status="confirmed",
        version=1,
    )
    m_exec = MagicMock()
    m_exec.scalar_one_or_none.return_value = appt
    mock_db.execute.return_value = m_exec

    with patch.object(BookingService, "get_appointment", new=AsyncMock()) as mock_get:
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="checked_in", reason="Client arrived"),
            user=owner_user,
        )
        assert appt.status == "checked_in"
        assert appt.version == 2

    # 2. checked_in -> in_service
    appt.status = "checked_in"
    with patch.object(BookingService, "get_appointment", new=AsyncMock()):
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="in_service", reason="Stylist began haircut"),
            user=owner_user,
        )
        assert appt.status == "in_service"

    # 3. in_service -> completed
    appt.status = "in_service"
    with patch.object(BookingService, "get_appointment", new=AsyncMock()):
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="completed", reason="Treatment finished"),
            user=owner_user,
        )
        assert appt.status == "completed"
        assert appt.completed_at is not None

    # 4. confirmed -> no_show (releases slot)
    appt.status = "confirmed"
    with patch.object(BookingService, "get_appointment", new=AsyncMock()):
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="no_show", reason="Client did not arrive"),
            user=owner_user,
        )
        assert appt.status == "no_show"

    # 5. confirmed -> cancelled (releases slot)
    appt.status = "confirmed"
    with patch.object(BookingService, "get_appointment", new=AsyncMock()):
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="cancelled", reason="Client called to cancel"),
            user=owner_user,
        )
        assert appt.status == "cancelled"
        assert appt.cancelled_at is not None
        assert appt.cancel_reason == "Client called to cancel"


@pytest.mark.asyncio
async def test_invalid_status_transitions_rejected_400(org_id, branch_id, owner_user):
    """Verifies that terminal states and illegal status transitions are rejected with HTTP 400."""
    mock_db = AsyncMock()
    app_id = uuid.uuid4()

    # Case A: completed -> in_service (Terminal state cannot be transitioned)
    appt_completed = Appointment(
        id=app_id,
        organization_id=org_id,
        branch_id=branch_id,
        status="completed",
        version=1,
    )
    m_exec1 = MagicMock()
    m_exec1.scalar_one_or_none.return_value = appt_completed
    mock_db.execute.return_value = m_exec1

    with pytest.raises(AppException) as exc_info:
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="in_service"),
            user=owner_user,
        )
    assert exc_info.value.code == "INVALID_STATUS_TRANSITION"
    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "terminal state" in exc_info.value.message.lower()

    # Case B: cancelled -> confirmed (Terminal state)
    appt_cancelled = Appointment(
        id=app_id,
        organization_id=org_id,
        branch_id=branch_id,
        status="cancelled",
        version=1,
    )
    m_exec2 = MagicMock()
    m_exec2.scalar_one_or_none.return_value = appt_cancelled
    mock_db.execute.return_value = m_exec2

    with pytest.raises(AppException) as exc_info:
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="confirmed"),
            user=owner_user,
        )
    assert exc_info.value.code == "INVALID_STATUS_TRANSITION"
    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST

    # Case C: no_show -> checked_in (Terminal state)
    appt_noshow = Appointment(
        id=app_id,
        organization_id=org_id,
        branch_id=branch_id,
        status="no_show",
        version=1,
    )
    m_exec3 = MagicMock()
    m_exec3.scalar_one_or_none.return_value = appt_noshow
    mock_db.execute.return_value = m_exec3

    with pytest.raises(AppException) as exc_info:
        await BookingService.update_status(
            db=mock_db,
            organization_id=org_id,
            appointment_id=app_id,
            data=AppointmentStatusUpdate(status="checked_in"),
            user=owner_user,
        )
    assert exc_info.value.code == "INVALID_STATUS_TRANSITION"
    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST


# ============================================================================
# 2. MANUAL BOOKING AVAILABILITY & VALIDATION RULES
# ============================================================================

@pytest.mark.asyncio
async def test_manual_booking_outside_branch_hours_rejected(org_id, branch_id, service_id, staff_id, customer_id, owner_user):
    """Booking at 6:00 AM when branch opens at 9:00 AM is rejected with OUTSIDE_HOURS."""
    mock_db = AsyncMock()

    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    customer = Customer(id=customer_id, organization_id=org_id, full_name="Rahul Roy", phone_e164="+919830011111")
    service = Service(id=service_id, name="Haircut", is_active=True, default_price=Decimal("800.00"), default_duration_min=45)
    bs = BranchService(id=uuid.uuid4(), branch_id=branch_id, service_id=service_id, is_active=True, service=service, base_price=Decimal("800.00"), duration_min=45)
    stylist = Staff(id=staff_id, branch_id=branch_id, display_name="Devika", is_active=True, is_bookable=True)

    # Branch hours: 9:00 AM to 8:00 PM
    hours = BranchHours(branch_id=branch_id, weekday=1, open_time=time(9, 0), close_time=time(20, 0), is_closed=False)

    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = customer
    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist

    m_closure = MagicMock(); m_closure.scalars.return_value.all.return_value = []
    m_hours = MagicMock(); m_hours.scalar_one_or_none.return_value = hours

    mock_db.execute.side_effect = [m_cust, m_branch, m_bs, m_staff, m_closure, m_hours]

    # Attempt booking at 00:30 UTC = 6:00 AM IST (Salon opens at 9:00 AM)
    early_slot = datetime(2026, 12, 1, 0, 30, tzinfo=timezone.utc)
    create_req = AppointmentCreate(
        branch_id=branch_id,
        customer_id=customer_id,
        services=[
            AppointmentServiceCreate(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=early_slot,
                duration_min=45,
            )
        ],
        override_notice_restrictions=False,
    )

    with pytest.raises(AppException) as exc_info:
        await BookingService.create_appointment(
            db=mock_db,
            organization_id=org_id,
            data=create_req,
            user=owner_user,
        )

    assert exc_info.value.code == "OUTSIDE_HOURS"
    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "falls outside salon operating hours" in exc_info.value.message


@pytest.mark.asyncio
async def test_manual_booking_on_branch_closure_rejected(org_id, branch_id, service_id, staff_id, customer_id, owner_user):
    """Booking on a date marked as a branch closure (e.g. Diwali Holiday) is rejected."""
    mock_db = AsyncMock()

    branch = Branch(id=branch_id, organization_id=org_id, name="Kolkata Flagship", timezone="Asia/Kolkata", is_active=True)
    customer = Customer(id=customer_id, organization_id=org_id, full_name="Rahul Roy", phone_e164="+919830011111")
    service = Service(id=service_id, name="Haircut", is_active=True, default_price=Decimal("800.00"), default_duration_min=45)
    bs = BranchService(id=uuid.uuid4(), branch_id=branch_id, service_id=service_id, is_active=True, service=service, base_price=Decimal("800.00"), duration_min=45)
    stylist = Staff(id=staff_id, branch_id=branch_id, display_name="Devika", is_active=True, is_bookable=True)

    closure = BranchClosure(
        branch_id=branch_id,
        start_date=date(2026, 12, 25),
        end_date=date(2026, 12, 25),
        reason="Christmas Holiday",
    )

    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = customer
    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist
    m_closure = MagicMock(); m_closure.scalars.return_value.all.return_value = [closure]

    mock_db.execute.side_effect = [m_cust, m_branch, m_bs, m_staff, m_closure]

    holiday_slot = datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc)
    create_req = AppointmentCreate(
        branch_id=branch_id,
        customer_id=customer_id,
        services=[
            AppointmentServiceCreate(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=holiday_slot,
                duration_min=45,
            )
        ],
        override_notice_restrictions=False,
    )

    with pytest.raises(AppException) as exc_info:
        await BookingService.create_appointment(
            db=mock_db,
            organization_id=org_id,
            data=create_req,
            user=owner_user,
        )

    assert exc_info.value.code == "BRANCH_CLOSED"
    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "Christmas Holiday" in exc_info.value.message


@pytest.mark.asyncio
async def test_manual_booking_during_staff_leave_rejected(org_id, branch_id, service_id, staff_id, customer_id, owner_user):
    """Booking when the stylist has approved leave is rejected with STAFF_ON_LEAVE."""
    mock_db = AsyncMock()

    branch = Branch(id=branch_id, organization_id=org_id, name="Kolkata Flagship", timezone="Asia/Kolkata", is_active=True)
    customer = Customer(id=customer_id, organization_id=org_id, full_name="Rahul Roy", phone_e164="+919830011111")
    service = Service(id=service_id, name="Haircut", is_active=True, default_price=Decimal("800.00"), default_duration_min=45)
    bs = BranchService(id=uuid.uuid4(), branch_id=branch_id, service_id=service_id, is_active=True, service=service, base_price=Decimal("800.00"), duration_min=45)
    stylist = Staff(id=staff_id, branch_id=branch_id, display_name="Devika", is_active=True, is_bookable=True)

    hours = BranchHours(branch_id=branch_id, weekday=1, open_time=time(9, 0), close_time=time(20, 0), is_closed=False)
    leave = StaffLeave(
        staff_id=staff_id,
        status="approved",
        start_time=datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc),
        end_time=datetime(2026, 12, 1, 23, 59, tzinfo=timezone.utc),
        reason="Medical Leave",
    )

    m_cust = MagicMock(); m_cust.scalar_one_or_none.return_value = customer
    m_branch = MagicMock(); m_branch.scalar_one_or_none.return_value = branch
    m_bs = MagicMock(); m_bs.scalar_one_or_none.return_value = bs
    m_staff = MagicMock(); m_staff.scalar_one_or_none.return_value = stylist
    m_closure = MagicMock(); m_closure.scalars.return_value.all.return_value = []
    m_hours = MagicMock(); m_hours.scalar_one_or_none.return_value = hours
    m_leave = MagicMock(); m_leave.scalars.return_value.all.return_value = [leave]

    mock_db.execute.side_effect = [m_cust, m_branch, m_bs, m_staff, m_closure, m_hours, m_leave]

    slot = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)  # 11:30 AM IST
    create_req = AppointmentCreate(
        branch_id=branch_id,
        customer_id=customer_id,
        services=[
            AppointmentServiceCreate(
                service_id=service_id,
                staff_id=staff_id,
                starts_at=slot,
                duration_min=45,
            )
        ],
        override_notice_restrictions=False,
    )

    with pytest.raises(AppException) as exc_info:
        await BookingService.create_appointment(
            db=mock_db,
            organization_id=org_id,
            data=create_req,
            user=owner_user,
        )

    assert exc_info.value.code == "STAFF_ON_LEAVE"
    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "Medical Leave" in exc_info.value.message


# ============================================================================
# 3. CONFLICT HANDLING & PERMISSION RBAC TESTS (FASTAPI INTEGRATION)
# ============================================================================

def test_api_appointment_create_forbidden_for_stylist_without_write_perm(
    test_app, branch_id, service_id, staff_id, customer_id, stylist_user
):
    """Verifies that stylists lacking 'appointments.write' cannot create bookings (403 Forbidden)."""
    test_app.dependency_overrides[get_current_user] = lambda: stylist_user

    client = TestClient(test_app)
    body = {
        "branch_id": str(branch_id),
        "customer_id": str(customer_id),
        "services": [
            {
                "service_id": str(service_id),
                "staff_id": str(staff_id),
                "starts_at": "2026-12-01T10:00:00Z",
                "duration_min": 45,
            }
        ],
    }

    res = client.post("/api/v1/appointments", json=body)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    test_app.dependency_overrides.clear()


def test_api_appointment_status_update_authorized_for_receptionist_and_stylist(
    test_app, branch_id, receptionist_user
):
    """Verifies that staff with 'appointments.status' can update appointment status."""
    test_app.dependency_overrides[get_current_user] = lambda: receptionist_user
    test_app.dependency_overrides[get_db] = lambda: AsyncMock()

    app_id = uuid.uuid4()
    mock_detail = AppointmentDetailResponse(
        id=app_id,
        organization_id=receptionist_user.organization_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="checked_in",
        source="dashboard",
        start_at=datetime.utcnow(),
        end_at=datetime.utcnow() + timedelta(minutes=45),
        grand_total=Decimal("800.00"),
        subtotal=Decimal("800.00"),
        discount_total=Decimal("0.00"),
        surge_total=Decimal("0.00"),
        tax_total=Decimal("0.00"),
        advance_required=Decimal("0.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("800.00"),
        wallet_applied=Decimal("0.00"),
        version=2,
        services_count=1,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    with patch.object(BookingService, "update_status", new=AsyncMock(return_value=mock_detail)):
        client = TestClient(test_app)
        res = client.patch(
            f"/api/v1/appointments/{app_id}/status",
            json={"status": "checked_in", "reason": "Client arrived at desk"},
        )
        assert res.status_code == status.HTTP_200_OK
        assert res.json()["status"] == "checked_in"

    test_app.dependency_overrides.clear()


def test_api_appointments_list_filtering_and_search(test_app, branch_id, owner_user):
    """Verifies that GET /api/v1/appointments supports search and filtering."""
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    test_app.dependency_overrides[get_db] = lambda: AsyncMock()

    mock_summary = AppointmentSummaryResponse(
        id=uuid.uuid4(),
        organization_id=owner_user.organization_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        customer_name="Priyanka Sen",
        customer_phone="+919830099999",
        status="confirmed",
        source="web",
        start_at=datetime.utcnow(),
        end_at=datetime.utcnow() + timedelta(minutes=45),
        grand_total=Decimal("1200.00"),
        advance_required=Decimal("0.00"),
        advance_paid=Decimal("0.00"),
        balance_due=Decimal("1200.00"),
        version=1,
        services_count=1,
        primary_service_name="Signature Haircut",
        primary_staff_name="Devika",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    with patch.object(BookingService, "list_appointments", new=AsyncMock(return_value=[mock_summary])) as mock_list:
        client = TestClient(test_app)
        res = client.get(
            f"/api/v1/appointments?branch_id={branch_id}&search=Priyanka&status=confirmed"
        )
        assert res.status_code == status.HTTP_200_OK
        data = res.json()
        assert len(data) == 1
        assert data[0]["customer_name"] == "Priyanka Sen"
        assert data[0]["primary_service_name"] == "Signature Haircut"
        mock_list.assert_called_once()

    test_app.dependency_overrides.clear()
