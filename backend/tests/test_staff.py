"""Unit and Integration Tests for Staff Profiles, Schedules, Breaks, Leave and Service Skills."""

import uuid
from datetime import date, datetime, time, timedelta
import pytest
from fastapi import FastAPI, Depends, status
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from app.core.deps import get_current_user, require_permission
from app.main import create_app
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.staff import (
    PublicStaffItem,
    ScheduleItem,
    StaffAssignedServiceResponse,
    StaffCreate,
    StaffDetailResponse,
    StaffLeaveCreate,
    StaffLeaveResponse,
    StaffServicesUpdate,
    StaffSummaryResponse,
    WeeklyScheduleUpdate,
)
from app.services.staff_service import StaffManagementService


# ---------------------------------------------------------------------------
# Test Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_a_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_b_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def owner_user(org_id) -> UserSummary:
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
def manager_branch_a(org_id, branch_a_id) -> UserSummary:
    mgr_perms = ["staff.manage", "services.manage", "tenancy.branches.manage"]
    return UserSummary(
        id=uuid.uuid4(),
        email="manager.a@salon.com",
        full_name="Branch A Manager",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="branch_manager",
                branch_id=branch_a_id,
                permissions=mgr_perms,
            )
        ],
        permissions=mgr_perms,
    )


@pytest.fixture
def stylist_user(org_id, branch_a_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="stylist@salon.com",
        full_name="Hair Stylist",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="stylist",
                branch_id=branch_a_id,
                permissions=["appointments.read", "appointments.status"],
            )
        ],
        permissions=["appointments.read", "appointments.status"],
    )


# ---------------------------------------------------------------------------
# 1. Schedule & Validation Unit Tests
# ---------------------------------------------------------------------------

def test_schedule_item_valid():
    """ScheduleItem accepts valid HH:MM time and formats to HH:MM:SS."""
    item = ScheduleItem(
        weekday=0,
        start_time="10:00",
        end_time="19:00",
        kind="work",
    )
    assert item.start_time == "10:00:00"
    assert item.end_time == "19:00:00"
    assert item.kind == "work"


def test_schedule_item_rejects_end_before_start():
    """ScheduleItem rejects end_time <= start_time."""
    with pytest.raises(ValueError) as exc:
        ScheduleItem(
            weekday=1,
            start_time="19:00",
            end_time="10:00",
        )
    assert "end_time" in str(exc.value)


def test_weekly_schedule_rejects_overlapping_work_shifts():
    """WeeklyScheduleUpdate detects and rejects overlapping work shifts on the same weekday."""
    with pytest.raises(ValueError) as exc:
        WeeklyScheduleUpdate(
            schedules=[
                ScheduleItem(weekday=0, start_time="09:00", end_time="14:00", kind="work"),
                ScheduleItem(weekday=0, start_time="12:00", end_time="18:00", kind="work"),
            ]
        )
    assert "Overlapping work shifts detected on weekday 0" in str(exc.value)


def test_staff_leave_create_valid_and_invalid_interval():
    """StaffLeaveCreate validates that end_time > start_time."""
    now = datetime.utcnow()
    valid_leave = StaffLeaveCreate(
        start_time=now,
        end_time=now + timedelta(days=2),
        reason="Family function",
    )
    assert valid_leave.reason == "Family function"

    with pytest.raises(ValueError) as exc:
        StaffLeaveCreate(
            start_time=now,
            end_time=now - timedelta(hours=1),
            reason="Invalid dates",
        )
    assert "end_time must be strictly after start_time" in str(exc.value)


# ---------------------------------------------------------------------------
# 2. Authorization & Branch Scoping Tests
# ---------------------------------------------------------------------------

@pytest.fixture
def test_app():
    return create_app()


def test_unauthenticated_request_rejected(test_app, branch_a_id):
    """Staff endpoints require authentication."""
    client = TestClient(test_app)
    res = client.get(f"/api/v1/branches/{branch_a_id}/staff")
    assert res.status_code == status.HTTP_401_UNAUTHORIZED


def test_staff_lacking_permission_rejected(test_app, stylist_user, branch_a_id):
    """Staff without 'staff.manage' (stylist) receives 403 Forbidden."""
    test_app.dependency_overrides[get_current_user] = lambda: stylist_user
    client = TestClient(test_app)

    res = client.get(f"/api/v1/branches/{branch_a_id}/staff")
    assert res.status_code == status.HTTP_403_FORBIDDEN
    err_msg = res.json().get("error", {}).get("message", "")
    assert "staff.manage" in err_msg

    test_app.dependency_overrides.clear()


def test_branch_scoping_manager_cannot_manage_other_branch(
    test_app, manager_branch_a, branch_b_id
):
    """Branch A Manager cannot access or manage staff assigned to Branch B."""
    test_app.dependency_overrides[get_current_user] = lambda: manager_branch_a
    client = TestClient(test_app)

    # Manager of Branch A attempts to list staff for Branch B
    res = client.get(f"/api/v1/branches/{branch_b_id}/staff")
    assert res.status_code == status.HTTP_403_FORBIDDEN
    err_msg = res.json().get("error", {}).get("message", "")
    assert "staff.manage" in err_msg

    test_app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 3. Public WhatsApp & Booking API Tests
# ---------------------------------------------------------------------------

def test_public_staff_endpoint_no_auth_required(test_app, branch_a_id):
    """
    Public staff endpoint for WhatsApp receptionist bot / booking widget
    requires NO authentication and returns bookable staff.
    """
    mock_staff_list = [
        PublicStaffItem(
            staff_id=uuid.uuid4(),
            display_name="Pooja Banerjee",
            designation="Senior Master Stylist",
            photo_url="https://example.com/pooja.jpg",
            bio="Balayage specialist",
            supported_branch_service_ids=[uuid.uuid4()],
        )
    ]

    with patch.object(
        StaffManagementService, "get_public_staff", new=AsyncMock(return_value=mock_staff_list)
    ):
        client = TestClient(test_app)
        res = client.get(f"/api/v1/public/branches/{branch_a_id}/staff")
        assert res.status_code == status.HTTP_200_OK
        data = res.json()
        assert len(data) == 1
        assert data[0]["display_name"] == "Pooja Banerjee"
        assert data[0]["designation"] == "Senior Master Stylist"


def test_authorized_owner_staff_lifecycle(test_app, owner_user, org_id, branch_a_id):
    """Owner can list, create, update, and soft-delete a staff profile."""
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    client = TestClient(test_app)

    staff_id = uuid.uuid4()
    mock_summary = StaffSummaryResponse(
        id=staff_id,
        organization_id=org_id,
        branch_id=branch_a_id,
        branch_name="Kolkata Flagship",
        display_name="Amit Sharma",
        phone="+91 98301 33444",
        photo_url=None,
        bio="Color expert",
        designation="Creative Colorist",
        is_bookable=True,
        is_active=True,
        services_count=2,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    with patch.object(
        StaffManagementService, "list_staff", new=AsyncMock(return_value=[mock_summary])
    ):
        res = client.get(f"/api/v1/branches/{branch_a_id}/staff")
        assert res.status_code == status.HTTP_200_OK
        assert len(res.json()) == 1
        assert res.json()[0]["display_name"] == "Amit Sharma"

    with patch.object(
        StaffManagementService, "create_staff", new=AsyncMock(return_value=mock_summary)
    ):
        payload = {
            "branch_id": str(branch_a_id),
            "display_name": "Amit Sharma",
            "phone": "+91 98301 33444",
            "designation": "Creative Colorist",
            "is_bookable": True,
            "is_active": True,
        }
        res_create = client.post(f"/api/v1/branches/{branch_a_id}/staff", json=payload)
        assert res_create.status_code == status.HTTP_201_CREATED
        assert res_create.json()["display_name"] == "Amit Sharma"

    with patch.object(StaffManagementService, "delete_staff", new=AsyncMock(return_value=None)):
        res_del = client.delete(f"/api/v1/staff/{staff_id}")
        assert res_del.status_code == status.HTTP_204_NO_CONTENT

    test_app.dependency_overrides.clear()


def test_list_organization_staff_endpoint(test_app, owner_user, org_id, branch_a_id):
    """GET /api/v1/staff supports ?limit=100 for customer/staff directory and rejects unauthorized callers."""
    client = TestClient(test_app)
    mock_summary = StaffSummaryResponse(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_a_id,
        branch_name="Kolkata Flagship",
        display_name="Priya Sen",
        phone="+91 98301 00001",
        designation="Senior Stylist",
        is_bookable=True,
        is_active=True,
        services_count=3,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    # 1. Customer desk role (has customers.read) can list staff options
    cust_reader = UserSummary(
        id=uuid.uuid4(),
        email="desk@salon.com",
        full_name="Front Desk",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="receptionist",
                branch_id=branch_a_id,
                permissions=["customers.read"],
            )
        ],
        permissions=["customers.read"],
    )
    test_app.dependency_overrides[get_current_user] = lambda: cust_reader
    with patch.object(
        StaffManagementService, "list_staff", new=AsyncMock(return_value=[mock_summary])
    ):
        res_ok = client.get("/api/v1/staff?limit=100")
        assert res_ok.status_code == status.HTTP_200_OK
        assert res_ok.json()[0]["display_name"] == "Priya Sen"

    # 2. User lacking staff.manage / customers.read / appointments.read gets 403
    unauth_user = UserSummary(
        id=uuid.uuid4(),
        email="guest@salon.com",
        full_name="Limited User",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="viewer", branch_id=branch_a_id, permissions=["inventory.read"])],
        permissions=["inventory.read"],
    )
    test_app.dependency_overrides[get_current_user] = lambda: unauth_user
    res_forbidden = client.get("/api/v1/staff?limit=100")
    assert res_forbidden.status_code == status.HTTP_403_FORBIDDEN

    test_app.dependency_overrides.clear()
