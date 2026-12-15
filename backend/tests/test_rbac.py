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


# ---------------------------------------------------------------------------
# 4. Central Permission Registry, Baseline Counts & Deny-Override Tests
# ---------------------------------------------------------------------------

def test_central_permission_registry_exact_baseline_counts():
    """Verify exact baseline counts (30/24/10/3), known keys, and no Owner-only leak."""
    from pathlib import Path
    import re
    from app.core.permissions import (
        ALL_PERMISSION_CODES,
        BASELINE_ROLE_PERMISSIONS,
        OWNER_ONLY_PERMISSIONS,
        PERMISSION_REGISTRY,
        is_known_permission,
        resolve_effective_permissions,
        validate_permission_codes,
    )

    assert len(PERMISSION_REGISTRY) == 30
    assert len(ALL_PERMISSION_CODES) == 30
    assert len(BASELINE_ROLE_PERMISSIONS["owner"]) == 30
    assert len(BASELINE_ROLE_PERMISSIONS["branch_manager"]) == 24
    assert len(BASELINE_ROLE_PERMISSIONS["receptionist"]) == 10
    assert len(BASELINE_ROLE_PERMISSIONS["stylist"]) == 3

    for role_name, perms in BASELINE_ROLE_PERMISSIONS.items():
        for code in perms:
            assert is_known_permission(code), f"Unknown permission {code} in {role_name}"
        if role_name != "owner":
            overlap = perms & OWNER_ONLY_PERMISSIONS
            assert not overlap, f"Non-owner role {role_name} has Owner-only permissions: {overlap}"

    # Every require_permission(...) in API routes must resolve to a known permission key
    api_dir = Path(__file__).resolve().parent.parent / "app" / "api" / "v1"
    for py_file in api_dir.glob("*.py"):
        txt = py_file.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r'require_permission\(\s*["\']([^"\']+)["\']\s*\)', txt):
            assert is_known_permission(match.group(1)), f"Unregistered permission {match.group(1)} in {py_file.name}"

    # Validation rejects unknown and owner-only keys when allow_owner_only=False
    valid, unknown, restricted = validate_permission_codes(
        ["appointments.read", "fake.permission", "roles.manage"],
        allow_owner_only=False,
    )
    assert valid == ["appointments.read"]
    assert unknown == ["fake.permission"]
    assert restricted == ["roles.manage"]

    # Default-deny & explicit deny precedence
    eff = resolve_effective_permissions(
        role_grants=["appointments.read", "appointments.write", "unknown.key"],
        allow_overrides=["wallet.read"],
        deny_overrides=["appointments.write"],
    )
    assert eff == {"appointments.read", "wallet.read"}


def test_explicit_deny_override_precedence_and_default_deny(branch_1, branch_2):
    """Explicit deny overrides take precedence over both role grants and Owner wildcard '*'."""
    from app.models.identity import Permission, Role, User, UserBranchRole, UserPermissionOverride
    from app.services.auth_service import AuthService

    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    perm_read = Permission(id=uuid.uuid4(), code="appointments.read", module="appointments")
    perm_write = Permission(id=uuid.uuid4(), code="appointments.write", module="appointments")
    perm_refund = Permission(id=uuid.uuid4(), code="payments.refund", module="payments")

    mgr_role = Role(id=uuid.uuid4(), name="branch_manager", permissions=[perm_read, perm_write])
    ubr = UserBranchRole(id=uuid.uuid4(), user_id=user_id, role_id=mgr_role.id, branch_id=branch_1, role=mgr_role)

    # Grant payments.refund via allow override, deny appointments.write at branch_1
    ov_allow = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=user_id, permission_id=perm_refund.id,
        branch_id=branch_1, effect="allow", permission=perm_refund,
    )
    ov_deny = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=user_id, permission_id=perm_write.id,
        branch_id=branch_1, effect="deny", permission=perm_write,
    )
    user = User(
        id=user_id, organization_id=org_id, email="mgr@salon360.com",
        password_hash="hash", full_name="Branch Manager", is_active=True,
        branch_roles=[ubr], permission_overrides=[ov_allow, ov_deny],
    )

    summary = AuthService._build_user_summary(user)
    assert summary.has_permission("appointments.read", branch_1) is True
    assert summary.has_permission("appointments.write", branch_1) is False  # explicit deny wins
    assert summary.has_permission("roles.manage", branch_1) is False       # default deny
    assert summary.has_permission("appointments.read", branch_2) is False  # unassigned branch deny


@pytest.mark.asyncio
async def test_rbac_service_protects_owner_and_rejects_unknown_keys():
    """RbacService.update_role_permissions locks Owner, rejects unknown keys and Owner-only keys."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.models.identity import Role
    from app.services.rbac_service import RbacService

    org_id = uuid.uuid4()
    actor = UserSummary(
        id=uuid.uuid4(), organization_id=org_id, email="owner@salon360.com",
        full_name="Owner", is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )
    mock_db = AsyncMock()

    owner_role = Role(id=uuid.uuid4(), organization_id=None, name="owner", is_system=True, permissions=[])
    res_owner = MagicMock()
    res_owner.scalar_one_or_none.return_value = owner_role
    mock_db.execute.return_value = res_owner
    with pytest.raises(AppException) as exc1:
        await RbacService.update_role_permissions(mock_db, owner_role.id, org_id, ["appointments.read"], actor)
    assert exc1.value.code == "PROTECTED_ROLE"

    custom_role = Role(id=uuid.uuid4(), organization_id=org_id, name="senior_desk", is_system=False, permissions=[])
    res_custom = MagicMock()
    res_custom.scalar_one_or_none.return_value = custom_role
    mock_db.execute.return_value = res_custom
    with pytest.raises(AppException) as exc2:
        await RbacService.update_role_permissions(mock_db, custom_role.id, org_id, ["unknown.key"], actor)
    assert exc2.value.code == "UNKNOWN_PERMISSION"

    with pytest.raises(AppException) as exc3:
        await RbacService.update_role_permissions(mock_db, custom_role.id, org_id, ["roles.manage"], actor)
    assert exc3.value.code == "OWNER_ONLY_PERMISSION_RESTRICTED"


@pytest.mark.asyncio
async def test_role_permission_grant_revoke_bumps_version_and_audits():
    """Granting/revoking permissions on a non-system role bumps org permission_version and writes AuditLog."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.permissions import get_permission_version
    from app.models.audit import AuditLog
    from app.models.identity import Permission, Role
    from app.services.rbac_service import RbacService

    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    actor = UserSummary(
        id=uuid.uuid4(), organization_id=org_id, email="owner@salon360.com",
        full_name="Owner", is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )
    perm_read = Permission(id=uuid.uuid4(), code="appointments.read", module="appointments")
    perm_write = Permission(id=uuid.uuid4(), code="appointments.write", module="appointments")
    role = Role(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="receptionist",
        is_system=True,
        permissions=[perm_read],
    )

    updated_role = Role(
        id=role.id,
        organization_id=org_id,
        name="receptionist",
        is_system=True,
        permissions=[perm_read, perm_write],
    )
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    res_role = MagicMock()
    res_role.scalar_one_or_none.return_value = role
    res_perms = MagicMock()
    res_perms.scalars.return_value.all.return_value = [perm_read, perm_write]
    res_delete = MagicMock()
    res_reloaded = MagicMock()
    res_reloaded.scalar_one_or_none.return_value = updated_role
    mock_db.execute.side_effect = [res_role, res_perms, res_delete, res_reloaded]

    v_before = get_permission_version(org_id, user_id)
    updated = await RbacService.update_role_permissions(
        mock_db, role.id, org_id, ["appointments.read", "appointments.write"], actor
    )
    v_after_grant = get_permission_version(org_id, user_id)

    assert len(updated.permissions) == 2
    assert v_after_grant != v_before
    audit_entries = [c.args[0] for c in mock_db.add.call_args_list if isinstance(c.args[0], AuditLog)]
    assert len(audit_entries) == 1
    assert audit_entries[0].action == "role.permissions_updated"
    assert audit_entries[0].before_state == {"permissions": ["appointments.read"]}
    assert set(audit_entries[0].after_state["permissions"]) == {"appointments.read", "appointments.write"}


@pytest.mark.asyncio
async def test_user_status_toggle_and_self_modification_block():
    """Owner can suspend/activate staff (revoking tokens + bumping version), but cannot suspend self."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.core.permissions import get_permission_version
    from app.models.audit import AuditLog
    from app.models.identity import User
    from app.services.rbac_service import RbacService

    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    actor = UserSummary(
        id=owner_id, organization_id=org_id, email="owner@salon360.com",
        full_name="Owner", is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    # Self-deactivation must be rejected
    with pytest.raises(AppException) as self_exc:
        await RbacService.update_user_status(mock_db, org_id, owner_id, False, "self lock", actor)
    assert self_exc.value.code == "SELF_MODIFICATION_FORBIDDEN"

    # Suspending a staff member succeeds, bumps version, and writes audit log
    staff_user = User(
        id=staff_id, organization_id=org_id, email="rec@salon360.com",
        password_hash="hash", full_name="Receptionist", is_active=True,
        branch_roles=[], permission_overrides=[],
    )
    res_user = MagicMock()
    res_user.scalar_one_or_none.return_value = staff_user
    res_revoke = MagicMock()
    res_list = MagicMock()
    res_list.scalars.return_value.all.return_value = [staff_user]
    res_list.scalars.return_value.unique.return_value.all.return_value = [staff_user]
    res_branches = MagicMock()
    res_branches.all.return_value = []
    mock_db.execute.side_effect = [res_user, res_revoke, res_list, res_branches]

    v_before = get_permission_version(org_id, staff_id)
    updated_user = await RbacService.update_user_status(
        mock_db, org_id, staff_id, False, "Suspended for audit", actor
    )
    v_after = get_permission_version(org_id, staff_id)

    is_active_val = updated_user["is_active"] if isinstance(updated_user, dict) else updated_user.is_active
    assert is_active_val is False
    assert v_after != v_before
    audit_entries = [c.args[0] for c in mock_db.add.call_args_list if isinstance(c.args[0], AuditLog)]
    assert len(audit_entries) == 1
    assert audit_entries[0].action == "user.status_updated"
    assert audit_entries[0].before_state == {"is_active": True}
    assert audit_entries[0].after_state["is_active"] is False


@pytest.mark.asyncio
async def test_user_permission_overrides_audit_and_guards():
    """Owner can grant/deny per-user overrides and delete them; blocks self-override and owner-only keys."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.core.permissions import get_permission_version
    from app.models.audit import AuditLog
    from app.models.identity import Permission, User, UserPermissionOverride
    from app.services.rbac_service import RbacService

    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    actor = UserSummary(
        id=owner_id, organization_id=org_id, email="owner@salon360.com",
        full_name="Owner", is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    with pytest.raises(AppException) as self_exc:
        await RbacService.upsert_user_override(
            mock_db, org_id, owner_id, "appointments.read", None, "deny", "test", actor
        )
    assert self_exc.value.code == "SELF_MODIFICATION_FORBIDDEN"

    staff_user = User(
        id=staff_id, organization_id=org_id, email="sty@salon360.com",
        password_hash="hash", full_name="Stylist", is_active=True,
        branch_roles=[], permission_overrides=[],
    )
    perm_refund = Permission(id=uuid.uuid4(), code="payments.refund", module="payments")

    ov_row = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=staff_id,
        permission_id=perm_refund.id, branch_id=None, effect="allow", permission=perm_refund,
    )

    res_user = MagicMock()
    res_user.scalar_one_or_none.return_value = staff_user
    res_perm = MagicMock()
    res_perm.scalar_one_or_none.return_value = perm_refund
    res_existing = MagicMock()
    res_existing.scalar_one_or_none.return_value = None
    res_reloaded_ov = MagicMock()
    res_reloaded_ov.scalar_one.return_value = ov_row
    mock_db.execute.side_effect = [res_user, res_perm, res_existing, res_reloaded_ov]

    v_before = get_permission_version(org_id, staff_id)
    ov = await RbacService.upsert_user_override(
        mock_db, org_id, staff_id, "payments.refund", None, "allow", "Temporary desk coverage", actor
    )
    v_after = get_permission_version(org_id, staff_id)

    assert ov.effect == "allow"
    assert ov.permission.code == "payments.refund"
    assert v_after != v_before

    # Deleting the override writes audit log and bumps version again
    res_ov = MagicMock()
    res_ov.scalar_one_or_none.return_value = ov_row
    mock_db.execute.side_effect = [res_ov]
    mock_db.delete = AsyncMock()

    await RbacService.delete_user_override(mock_db, org_id, staff_id, ov.id, actor)
    v_after_delete = get_permission_version(org_id, staff_id)
    assert v_after_delete != v_after

    audit_actions = [c.args[0].action for c in mock_db.add.call_args_list if isinstance(c.args[0], AuditLog)]
    assert "user.override_updated" in audit_actions
    assert "user.override_removed" in audit_actions


def test_permission_version_endpoint_and_header(receptionist_user):
    """GET /api/v1/auth/permission-version and X-Permission-Version header reflect active version."""
    receptionist_user.permission_version = "3.7"

    def _override_user(request: Request):
        request.state.permission_version = receptionist_user.permission_version
        return receptionist_user

    app.dependency_overrides[get_current_user] = _override_user
    client = TestClient(app)
    try:
        res = client.get("/api/v1/auth/permission-version")
        assert res.status_code == 200
        assert res.json() == {"permission_version": "3.7", "is_active": True}
        assert res.headers.get("X-Permission-Version") == "3.7"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_staff_creation_hierarchy_owner_vs_branch_manager(owner_user, manager_user, branch_1, branch_2):
    """Owner creates only branch_manager; Branch Manager creates only receptionist/stylist in own branch."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.models.identity import Role
    from app.schemas.rbac import UserCreateRequest
    from app.services.rbac_service import RbacService

    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    # Owner cannot create receptionist directly
    with pytest.raises(AppException) as owner_exc:
        await RbacService.create_staff_user(
            mock_db,
            owner_user.organization_id,
            UserCreateRequest(
                email="rec@salon360.com",
                full_name="Receptionist",
                password="Password123!",
                role_name="receptionist",
                branch_id=branch_1,
            ),
            owner_user,
        )
    assert owner_exc.value.code == "ROLE_CREATION_RESTRICTED"

    # Branch Manager cannot create branch_manager
    with pytest.raises(AppException) as mgr_role_exc:
        await RbacService.create_staff_user(
            mock_db,
            manager_user.organization_id,
            UserCreateRequest(
                email="mgr2@salon360.com",
                full_name="Another Manager",
                password="Password123!",
                role_name="branch_manager",
                branch_id=branch_1,
            ),
            manager_user,
        )
    assert mgr_role_exc.value.code == "ROLE_CREATION_RESTRICTED"

    # Branch Manager cannot create receptionist in unassigned branch_2
    with pytest.raises(AppException) as mgr_branch_exc:
        await RbacService.create_staff_user(
            mock_db,
            manager_user.organization_id,
            UserCreateRequest(
                email="rec2@salon360.com",
                full_name="Other Branch Rec",
                password="Password123!",
                role_name="receptionist",
                branch_id=branch_2,
            ),
            manager_user,
        )
    assert mgr_branch_exc.value.code == "BRANCH_ACCESS_DENIED"

    # Branch Manager CAN create stylist in assigned branch_1
    res_dup = MagicMock()
    res_dup.scalar_one_or_none.return_value = None
    res_role = MagicMock()
    res_role.scalar_one_or_none.return_value = Role(id=uuid.uuid4(), name="stylist", is_system=True)
    res_branch = MagicMock()
    res_branch.scalar_one_or_none.return_value = MagicMock(id=branch_1)
    mock_db.execute.side_effect = [res_dup, res_role, res_branch]

    created = await RbacService.create_staff_user(
        mock_db,
        manager_user.organization_id,
        UserCreateRequest(
            email="stylist1@salon360.com",
            full_name="Stylist One",
            password="Password123!",
            role_name="stylist",
            branch_id=branch_1,
        ),
        manager_user,
    )
    assert created.email == "stylist1@salon360.com"


@pytest.mark.asyncio
async def test_reset_user_password_hierarchy_and_guards(owner_user, manager_user, branch_1):
    """Owner resets non-owner passwords; Branch Manager resets only branch receptionist/stylist."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.models.audit import AuditLog
    from app.models.identity import Role, User, UserBranchRole
    from app.services.rbac_service import RbacService

    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    bm_role = Role(id=uuid.uuid4(), name="branch_manager", is_system=True)
    bm_user = User(
        id=uuid.uuid4(),
        organization_id=owner_user.organization_id,
        email="bm@salon360.com",
        password_hash="oldhash",
        full_name="Branch Manager",
        is_active=True,
        branch_roles=[UserBranchRole(user_id=uuid.uuid4(), role_id=bm_role.id, branch_id=branch_1, role=bm_role)],
    )
    res_bm = MagicMock()
    res_bm.scalar_one_or_none.return_value = bm_user
    mock_db.execute.return_value = res_bm

    # Branch Manager cannot reset another Branch Manager's password
    with pytest.raises(AppException) as exc:
        await RbacService.reset_user_password(
            mock_db, manager_user.organization_id, bm_user.id, "NewPass@123", manager_user
        )
    assert exc.value.code == "ROLE_MANAGEMENT_RESTRICTED"

    # Owner CAN reset Branch Manager's password
    res_tokens = MagicMock()
    res_tokens.scalars.return_value.all.return_value = []
    mock_db.execute.side_effect = [res_bm, res_tokens]
    await RbacService.reset_user_password(
        mock_db, owner_user.organization_id, bm_user.id, "NewPass@123", owner_user
    )
    assert bm_user.password_hash != "oldhash"
    assert any(
        isinstance(c.args[0], AuditLog) and c.args[0].action == "user.password_reset_by_admin"
        for c in mock_db.add.call_args_list
    )


def test_branch_manager_single_multi_branch_and_revoked_permissions(branch_1, branch_2):
    """Tests single-branch manager, multi-branch manager, and revoked permission enforcement."""
    from unittest.mock import AsyncMock, MagicMock
    from app.db.session import get_db

    org_id = uuid.uuid4()
    branch_3 = uuid.uuid4()

    single_mgr = UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="single.mgr@salon360.com",
        full_name="Single Branch Manager",
        is_active=True,
        roles=[RoleBranchAssignment(role="branch_manager", branch_id=branch_1, permissions=["reports.view"])],
        permissions=["reports.view"],
    )
    assert single_mgr.can_access_branch(branch_1) is True
    assert single_mgr.can_access_branch(branch_2) is False
    assert single_mgr.has_permission("reports.finance", branch_1) is False  # revoked

    multi_mgr = UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="multi.mgr@salon360.com",
        full_name="Multi Branch Manager",
        is_active=True,
        roles=[
            RoleBranchAssignment(role="branch_manager", branch_id=branch_1, permissions=["reports.view", "reports.finance"]),
            RoleBranchAssignment(role="branch_manager", branch_id=branch_2, permissions=["reports.view"]),
        ],
        permissions=["reports.view", "reports.finance"],
    )
    assert multi_mgr.can_access_branch(branch_1) is True
    assert multi_mgr.can_access_branch(branch_2) is True
    assert multi_mgr.can_access_branch(branch_3) is False
    assert multi_mgr.has_permission("reports.finance", branch_1) is True
    assert multi_mgr.has_permission("reports.finance", branch_2) is False

    # Verify /api/v1/dashboard/summary rejects unassigned branch_2 for single_mgr
    app.dependency_overrides[get_current_user] = lambda: single_mgr
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    client = TestClient(app)
    try:
        res = client.get(f"/api/v1/dashboard/summary?branch_id={branch_2}")
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "BRANCH_ACCESS_DENIED"
    finally:
        app.dependency_overrides.clear()


def test_receptionist_baseline_revoke_and_grant(branch_1, branch_2):
    """Verifies Receptionist 10-permission baseline, explicit revoke, and Owner grant override."""
    from app.core.permissions import BASELINE_ROLE_PERMISSIONS
    from app.models.identity import Permission, Role, User, UserBranchRole, UserPermissionOverride
    from app.services.auth_service import AuthService

    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    baseline = sorted(BASELINE_ROLE_PERMISSIONS["receptionist"])
    assert len(baseline) == 10

    perm_objs = {code: Permission(id=uuid.uuid4(), code=code, module=code.split(".")[0]) for code in baseline}
    perm_objs["reports.view"] = Permission(id=uuid.uuid4(), code="reports.view", module="reports")
    rec_role = Role(id=uuid.uuid4(), name="receptionist", permissions=[perm_objs[c] for c in baseline])
    ubr = UserBranchRole(id=uuid.uuid4(), user_id=user_id, role_id=rec_role.id, branch_id=branch_1, role=rec_role)

    # 1. Default 10-permission baseline
    user_default = User(
        id=user_id, organization_id=org_id, email="rec@salon360.com",
        password_hash="h", full_name="Receptionist", is_active=True,
        branch_roles=[ubr], permission_overrides=[],
    )
    s_default = AuthService._build_user_summary(user_default)
    for code in baseline:
        assert s_default.has_permission(code, branch_1) is True
        assert s_default.has_permission(code, branch_2) is False
    assert s_default.has_permission("settings.manage", branch_1) is False
    assert s_default.has_permission("roles.manage", branch_1) is False

    # 2. Revoke wallet.read (deny override) and grant reports.view (allow override)
    ov_deny = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=user_id,
        permission_id=perm_objs["wallet.read"].id, branch_id=branch_1, effect="deny",
        permission=perm_objs["wallet.read"],
    )
    ov_allow = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=user_id,
        permission_id=perm_objs["reports.view"].id, branch_id=branch_1, effect="allow",
        permission=perm_objs["reports.view"],
    )
    user_mod = User(
        id=user_id, organization_id=org_id, email="rec@salon360.com",
        password_hash="h", full_name="Receptionist", is_active=True,
        branch_roles=[ubr], permission_overrides=[ov_deny, ov_allow],
    )
    s_mod = AuthService._build_user_summary(user_mod)
    assert s_mod.has_permission("wallet.read", branch_1) is False
    assert s_mod.has_permission("reports.view", branch_1) is True
    assert s_mod.has_permission("appointments.read", branch_1) is True


@pytest.mark.asyncio
async def test_stylist_three_permissions_own_record_and_overrides(branch_1, branch_2):
    """Verifies Stylist 3-permission baseline, own-record appointment restriction, and overrides."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.core.permissions import BASELINE_ROLE_PERMISSIONS
    from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
    from app.models.identity import Permission, Role, User, UserBranchRole, UserPermissionOverride
    from app.services.auth_service import AuthService
    from app.services.booking_service import BookingService

    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    own_staff_id = uuid.uuid4()
    other_staff_id = uuid.uuid4()

    baseline = sorted(BASELINE_ROLE_PERMISSIONS["stylist"])
    assert baseline == ["appointments.read", "appointments.status", "commissions.view"]

    perm_objs = {c: Permission(id=uuid.uuid4(), code=c, module=c.split(".")[0]) for c in baseline}
    perm_objs["customers.read"] = Permission(id=uuid.uuid4(), code="customers.read", module="customers")
    sty_role = Role(id=uuid.uuid4(), name="stylist", permissions=[perm_objs[c] for c in baseline])
    ubr = UserBranchRole(id=uuid.uuid4(), user_id=user_id, role_id=sty_role.id, branch_id=branch_1, role=sty_role)

    sty_user = User(
        id=user_id, organization_id=org_id, email="sty@salon360.com",
        password_hash="h", full_name="Stylist", is_active=True,
        branch_roles=[ubr], permission_overrides=[],
    )
    summary = AuthService._build_user_summary(sty_user)
    assert summary.has_permission("appointments.read", branch_1) is True
    assert summary.has_permission("appointments.status", branch_1) is True
    assert summary.has_permission("commissions.view", branch_1) is True
    assert summary.has_permission("customers.read", branch_1) is False
    assert summary.has_permission("appointments.read", branch_2) is False

    # Own-record restriction: Stylist cannot view or update another stylist's appointment
    mock_db = AsyncMock()
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = own_staff_id
    mock_db.execute.return_value = res_staff

    other_appt = Appointment(id=uuid.uuid4(), organization_id=org_id, branch_id=branch_1)
    other_appt.services = [DBAppointmentService(staff_id=other_staff_id)]
    with pytest.raises(AppException) as own_exc:
        await BookingService._enforce_stylist_own_appointment(mock_db, org_id, summary, other_appt)
    assert own_exc.value.code == "PERMISSION_DENIED"

    own_appt = Appointment(id=uuid.uuid4(), organization_id=org_id, branch_id=branch_1)
    own_appt.services = [DBAppointmentService(staff_id=own_staff_id)]
    await BookingService._enforce_stylist_own_appointment(mock_db, org_id, summary, own_appt)

    # Owner revoking commissions.view and granting customers.read
    ov_deny = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=user_id,
        permission_id=perm_objs["commissions.view"].id, branch_id=branch_1, effect="deny",
        permission=perm_objs["commissions.view"],
    )
    ov_allow = UserPermissionOverride(
        id=uuid.uuid4(), organization_id=org_id, user_id=user_id,
        permission_id=perm_objs["customers.read"].id, branch_id=branch_1, effect="allow",
        permission=perm_objs["customers.read"],
    )
    sty_user.permission_overrides = [ov_deny, ov_allow]
    mod_summary = AuthService._build_user_summary(sty_user)
    assert mod_summary.has_permission("commissions.view", branch_1) is False
    assert mod_summary.has_permission("customers.read", branch_1) is True


@pytest.mark.asyncio
async def test_stylist_cannot_cancel_and_customer_phone_masked(stylist_user, branch_1):
    """Stylist with only appointments.status cannot cancel; customer_phone is omitted without customers.read."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.errors import AppException
    from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
    from app.models.customer import Customer
    from app.schemas.appointment import AppointmentStatusUpdate
    from app.services.booking_service import BookingService

    org_id = stylist_user.organization_id
    appt_id = uuid.uuid4()
    own_staff_id = uuid.uuid4()

    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_1,
        customer_id=uuid.uuid4(),
        status="confirmed",
        source="web",
        start_at=now,
        end_at=now,
        subtotal=500,
        discount_total=0,
        surge_total=0,
        tax_total=0,
        wallet_applied=0,
        grand_total=500,
        advance_required=0,
        advance_paid=0,
        balance_due=500,
        version=1,
        created_at=now,
        updated_at=now,
    )
    appt.customer = Customer(id=appt.customer_id, organization_id=org_id, full_name="Priya", phone_e164="+919800000001")
    appt.services = [DBAppointmentService(id=uuid.uuid4(), service_id=uuid.uuid4(), staff_id=own_staff_id, starts_at=appt.start_at, ends_at=appt.end_at, duration_min=30, buffer_before_min=0, buffer_after_min=0, price=500, status="confirmed")]
    appt.status_history = []

    mock_db = AsyncMock()
    res_appt = MagicMock()
    res_appt.scalar_one_or_none.return_value = appt
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = own_staff_id
    mock_db.execute.side_effect = [res_appt, res_staff]

    with pytest.raises(AppException) as cancel_exc:
        await BookingService.update_status(
            mock_db, org_id, appt_id, AppointmentStatusUpdate(status="cancelled"), user=stylist_user
        )
    assert cancel_exc.value.code == "PERMISSION_DENIED"

    mock_db.execute.side_effect = [res_appt, res_staff]
    detail = await BookingService.get_appointment(mock_db, org_id, appt_id, user=stylist_user)
    assert detail.customer_name == "Priya"
    assert detail.customer_phone is None
