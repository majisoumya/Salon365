"""Comprehensive Unit and Integration Tests for Organization, Branch, and Settings Operations."""

import uuid
from datetime import date, time
import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from app.core.deps import get_current_user, require_owner, require_permission
from app.core.errors import AppException, register_error_handlers
from app.models.tenancy import Branch, BranchClosure, BranchHours
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.tenancy import (
    BranchClosureCreate,
    BranchCreate,
    BranchHoursItem,
    BranchHoursUpdate,
    BranchUpdate,
)
from app.services.settings_service import SettingsService, DEFAULT_SYSTEM_SETTINGS
from app.main import app


# ---------------------------------------------------------------------------
# Test Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_id() -> uuid.UUID:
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
def manager_user(org_id, branch_id) -> UserSummary:
    mgr_perms = ["settings.manage", "staff.manage", "services.manage"]
    return UserSummary(
        id=uuid.uuid4(),
        email="manager@salon.com",
        full_name="Branch Manager",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="branch_manager", branch_id=branch_id, permissions=mgr_perms)],
        permissions=mgr_perms,
    )


@pytest.fixture
def receptionist_user(org_id, branch_id) -> UserSummary:
    rec_perms = ["appointments.read", "appointments.write", "payments.record"]
    return UserSummary(
        id=uuid.uuid4(),
        email="receptionist@salon.com",
        full_name="Front Desk Receptionist",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="receptionist", branch_id=branch_id, permissions=rec_perms)],
        permissions=rec_perms,
    )


# ---------------------------------------------------------------------------
# 1. Validation & Schema Unit Tests
# ---------------------------------------------------------------------------

def test_branch_create_valid():
    """Branch creation schema accepts valid data and valid IANA timezone."""
    payload = BranchCreate(
        name="Kolkata Flagship",
        code="CCU-01",
        address="12 Park Street",
        city="Kolkata",
        phone="+91 98300 12345",
        timezone="Asia/Kolkata",
    )
    assert payload.name == "Kolkata Flagship"
    assert payload.timezone == "Asia/Kolkata"


def test_branch_create_invalid_timezone():
    """Branch creation schema rejects invalid timezone string."""
    with pytest.raises(ValueError) as exc:
        BranchCreate(
            name="Invalid Branch",
            code="INV-01",
            address="123 Test St",
            city="Test City",
            phone="+91 98300 12345",
            timezone="Not/A_Real_Timezone",
        )
    assert "Invalid IANA timezone string" in str(exc.value)


def test_branch_hours_time_validation():
    """Hours items format and validate HH:MM cleanly."""
    valid_item = BranchHoursItem(weekday=0, open_time="09:00", close_time="20:00", is_closed=False)
    assert valid_item.open_time == "09:00:00"
    assert valid_item.close_time == "20:00:00"

    with pytest.raises(ValueError):
        BranchHoursItem(weekday=0, open_time="25:99", close_time="20:00")


def test_closure_date_validation():
    """Closure end_date must be >= start_date."""
    valid_closure = BranchClosureCreate(
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 2),
        reason="Diwali Holiday",
    )
    assert valid_closure.end_date >= valid_closure.start_date

    with pytest.raises(ValueError) as exc:
        BranchClosureCreate(
            start_date=date(2026, 11, 5),
            end_date=date(2026, 11, 1),
            reason="Invalid Holiday",
        )
    assert "end_date cannot be earlier than start_date" in str(exc.value)


# ---------------------------------------------------------------------------
# 2. Hierarchical Settings Resolution Logic Tests
# ---------------------------------------------------------------------------

def test_default_system_settings_structure():
    """Default settings must contain all required operational keys."""
    assert "booking.slot_interval_min" in DEFAULT_SYSTEM_SETTINGS
    assert "booking.min_notice_minutes" in DEFAULT_SYSTEM_SETTINGS
    assert "booking.max_advance_days" in DEFAULT_SYSTEM_SETTINGS
    assert "payment.advance_default_type" in DEFAULT_SYSTEM_SETTINGS
    assert "payment.advance_default_value" in DEFAULT_SYSTEM_SETTINGS
    assert "cancellation.refund_window_hours" in DEFAULT_SYSTEM_SETTINGS
    assert DEFAULT_SYSTEM_SETTINGS["booking.slot_interval_min"] == 15


# ---------------------------------------------------------------------------
# 3. Server Authorization on Branch Endpoints
# ---------------------------------------------------------------------------

def test_branches_list_requires_auth(client: TestClient):
    """Unauthenticated calls to /api/v1/branches must return 401."""
    res = client.get("/api/v1/branches")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"


def test_public_branches_accessible_without_auth(client: TestClient):
    """Public customer branch directory does not require authentication."""
    res = client.get("/api/v1/public/branches")
    assert res.status_code == 200
    assert isinstance(res.json(), list)


def test_branch_create_restricted_to_owner(manager_user, receptionist_user, owner_user):
    """Creating a new branch requires branches.manage or owner privileges."""
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.post("/test-branches")
    async def create_branch_stub(user: UserSummary = Depends(require_permission("branches.manage"))):
        return {"created": True}

    client = TestClient(test_app)

    # Receptionist -> Denied (403)
    test_app.dependency_overrides[get_current_user] = lambda: receptionist_user
    res = client.post("/test-branches")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "PERMISSION_DENIED"

    # Manager (without branches.manage) -> Denied (403)
    test_app.dependency_overrides[get_current_user] = lambda: manager_user
    res = client.post("/test-branches")
    assert res.status_code == 403

    # Owner -> Allowed (200)
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    res = client.post("/test-branches")
    assert res.status_code == 200


def test_clone_settings_owner_only(manager_user, owner_user):
    """Cloning branch settings requires owner privileges."""
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.post("/branches/{b}/clone-settings")
    async def clone_stub(b: str, user: UserSummary = Depends(require_owner)):
        return {"cloned": True}

    client = TestClient(test_app)

    # Manager -> Denied (403)
    test_app.dependency_overrides[get_current_user] = lambda: manager_user
    res = client.post("/branches/b-1/clone-settings")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "OWNER_ACCESS_REQUIRED"

    # Owner -> Allowed (200)
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    res = client.post("/branches/b-1/clone-settings")
    assert res.status_code == 200


def test_delete_branch_requires_branches_delete_or_owner(manager_user, owner_user):
    """Deleting a branch requires branches.delete permission (owner-only by default)."""
    from app.core.deps import require_permission

    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.delete("/branches/{branch_id}")
    async def delete_stub(branch_id: uuid.UUID, user: UserSummary = Depends(require_permission("branches.delete"))):
        return {"deleted": True}

    client = TestClient(test_app)
    target_id = str(uuid.uuid4())

    # Manager (has branches.manage, NOT branches.delete) -> Denied (403)
    test_app.dependency_overrides[get_current_user] = lambda: manager_user
    res = client.delete(f"/branches/{target_id}")
    assert res.status_code == 403

    # Owner -> Allowed (200)
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    res = client.delete(f"/branches/{target_id}")
    assert res.status_code == 200
