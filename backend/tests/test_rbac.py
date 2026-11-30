"""Comprehensive Unit and Integration Tests for Role-Based Access Control (RBAC)."""

import uuid
from typing import List
import pytest
from fastapi import FastAPI, Depends, Request
from fastapi.testclient import TestClient

from app.core.deps import require_owner, require_permission, require_role, get_current_user
from app.core.errors import AppException, register_error_handlers
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.rbac import RoleUpdatePermissionsRequest
from app.main import app


# ---------------------------------------------------------------------------
# Test Helpers & Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_1() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_2() -> uuid.UUID:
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
def manager_user(org_id, branch_1) -> UserSummary:
    mgr_perms = [
        "settings.manage",
        "staff.manage",
        "services.manage",
        "appointments.read",
        "appointments.write",
        "customers.read",
        "customers.write",
        "payments.record",
        "payments.refund",
        "reports.view",
        "reports.finance",
        "users.manage",
    ]
    return UserSummary(
        id=uuid.uuid4(),
        email="manager@salon.com",
        full_name="Branch Manager",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="branch_manager", branch_id=branch_1, permissions=mgr_perms)],
        permissions=mgr_perms,
    )


@pytest.fixture
def receptionist_user(org_id, branch_1) -> UserSummary:
    rec_perms = [
        "appointments.read",
        "appointments.write",
        "appointments.status",
        "customers.read",
        "customers.write",
        "payments.record",
        "payments.read",
        "wallet.read",
    ]
    return UserSummary(
        id=uuid.uuid4(),
        email="receptionist@salon.com",
        full_name="Front Desk Receptionist",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="receptionist", branch_id=branch_1, permissions=rec_perms)],
        permissions=rec_perms,
    )


@pytest.fixture
def stylist_user(org_id, branch_1) -> UserSummary:
    sty_perms = [
        "appointments.read",
        "appointments.status",
        "commissions.view",
    ]
    return UserSummary(
        id=uuid.uuid4(),
        email="stylist@salon.com",
        full_name="Senior Stylist",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="stylist", branch_id=branch_1, permissions=sty_perms)],
        permissions=sty_perms,
    )


# ---------------------------------------------------------------------------
# 1. UserSummary RBAC Evaluation Unit Tests
# ---------------------------------------------------------------------------

def test_owner_full_privileges(owner_user, branch_1, branch_2):
    """Owner must have '*' and any requested permission across any branch."""
    assert owner_user.has_role("owner") is True
    assert owner_user.has_role("owner", branch_id=branch_1) is True
    assert owner_user.has_permission("branches.manage") is True
    assert owner_user.has_permission("audit.read") is True
    assert owner_user.has_permission("payments.refund", branch_id=branch_1) is True
    assert owner_user.has_permission("payments.refund", branch_id=branch_2) is True


def test_manager_permissions_and_branch_scoping(manager_user, branch_1, branch_2):
    """Manager has allowed permissions on their branch, but not across unassigned branches or owner-only."""
    # Allowed at assigned branch
    assert manager_user.has_role("branch_manager", branch_id=branch_1) is True
    assert manager_user.has_permission("staff.manage", branch_id=branch_1) is True
    assert manager_user.has_permission("payments.refund", branch_id=branch_1) is True

    # Denied at unassigned branch
    assert manager_user.has_permission("staff.manage", branch_id=branch_2) is False
    assert manager_user.has_role("branch_manager", branch_id=branch_2) is False

    # Denied owner-only permissions
    assert manager_user.has_permission("branches.manage") is False
    assert manager_user.has_permission("audit.read") is False
    assert manager_user.has_role("owner") is False


def test_receptionist_restricted_permissions(receptionist_user, branch_1):
    """Receptionist can handle bookings and customer checkouts, but cannot manage staff or issue refunds."""
    assert receptionist_user.has_permission("appointments.read", branch_id=branch_1) is True
    assert receptionist_user.has_permission("appointments.write", branch_id=branch_1) is True
    assert receptionist_user.has_permission("payments.record", branch_id=branch_1) is True

    # Strict restrictions
    assert receptionist_user.has_permission("payments.refund", branch_id=branch_1) is False
    assert receptionist_user.has_permission("staff.manage", branch_id=branch_1) is False
    assert receptionist_user.has_permission("services.manage", branch_id=branch_1) is False
    assert receptionist_user.has_permission("reports.finance", branch_id=branch_1) is False
    assert receptionist_user.has_permission("audit.read") is False


def test_stylist_least_privilege(stylist_user, branch_1):
    """Stylist is restricted to schedule viewing and commission tracking only."""
    assert stylist_user.has_permission("appointments.read", branch_id=branch_1) is True
    assert stylist_user.has_permission("appointments.status", branch_id=branch_1) is True
    assert stylist_user.has_permission("commissions.view", branch_id=branch_1) is True

    # Denied all other actions
    assert stylist_user.has_permission("appointments.write") is False
    assert stylist_user.has_permission("customers.write") is False
    assert stylist_user.has_permission("payments.record") is False
    assert stylist_user.has_permission("staff.manage") is False


# ---------------------------------------------------------------------------
# 2. Server-side Dependency Authorization Tests
# ---------------------------------------------------------------------------

def test_require_permission_dependency_allowed(manager_user, branch_1):
    """Verify require_permission succeeds when permission is present."""
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.get("/test-staff")
    async def staff_endpoint(user: UserSummary = Depends(require_permission("staff.manage"))):
        return {"ok": True, "user": user.email}

    # Override current user
    test_app.dependency_overrides[get_current_user] = lambda: manager_user

    client = TestClient(test_app)
    # Header with branch_1
    res = client.get("/test-staff", headers={"X-Branch-ID": str(branch_1)})
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_require_permission_dependency_denied(receptionist_user, branch_1):
    """Verify require_permission returns 403 Forbidden when caller lacks permission."""
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.get("/test-refund")
    async def refund_endpoint(user: UserSummary = Depends(require_permission("payments.refund"))):
        return {"ok": True}

    test_app.dependency_overrides[get_current_user] = lambda: receptionist_user

    client = TestClient(test_app)
    res = client.get("/test-refund", headers={"X-Branch-ID": str(branch_1)})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "PERMISSION_DENIED"


def test_require_permission_branch_mismatch_denied(manager_user, branch_2):
    """Verify require_permission returns 403 when manager attempts operation on unassigned branch."""
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.get("/branches/{branch_id}/staff")
    async def branch_staff(branch_id: str, user: UserSummary = Depends(require_permission("staff.manage"))):
        return {"ok": True}

    test_app.dependency_overrides[get_current_user] = lambda: manager_user

    client = TestClient(test_app)
    res = client.get(f"/branches/{branch_2}/staff")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "PERMISSION_DENIED"


def test_require_owner_dependency(owner_user, manager_user):
    """Verify require_owner allows owner and denies non-owner."""
    test_app = FastAPI()
    register_error_handlers(test_app)

    @test_app.get("/test-owner-only")
    async def owner_endpoint(user: UserSummary = Depends(require_owner)):
        return {"ok": True}

    client = TestClient(test_app)

    # Allowed for Owner
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    res = client.get("/test-owner-only")
    assert res.status_code == 200

    # Denied for Manager
    test_app.dependency_overrides[get_current_user] = lambda: manager_user
    res = client.get("/test-owner-only")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "OWNER_ACCESS_REQUIRED"


# ---------------------------------------------------------------------------
# 3. RBAC API Endpoints Authentication & Guard Tests
# ---------------------------------------------------------------------------

def test_roles_endpoint_requires_auth(client: TestClient):
    """Unauthenticated calls to /api/v1/roles must return 401."""
    res = client.get("/api/v1/roles")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"


def test_permissions_endpoint_requires_auth(client: TestClient):
    """Unauthenticated calls to /api/v1/permissions must return 401."""
    res = client.get("/api/v1/permissions")
    assert res.status_code == 401


def test_audit_logs_requires_auth(client: TestClient):
    """Unauthenticated calls to /api/v1/audit/logs must return 401."""
    res = client.get("/api/v1/audit/logs")
    assert res.status_code == 401
