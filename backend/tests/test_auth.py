"""Comprehensive Unit and Integration Tests for Staff Authentication."""

from unittest.mock import AsyncMock, MagicMock
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.services.password_reset_service import PasswordResetService
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.identity import Permission, RefreshToken, Role, RolePermission, User, UserBranchRole
from app.models.tenancy import Organization
from app.services.auth_service import AuthService


# ---------------------------------------------------------------------------
# 1. Security Primitives Unit Tests
# ---------------------------------------------------------------------------

def test_argon2id_password_hashing():
    raw_password = "SuperSecurePassword123!"
    hashed = hash_password(raw_password)

    assert hashed.startswith("$argon2id$")
    assert verify_password(raw_password, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False


def test_jwt_token_claims_and_validation():
    user_id = str(uuid.uuid4())
    org_id = str(uuid.uuid4())
    roles = [{"role": "owner", "branch_id": None}]

    token = create_access_token(
        subject=user_id,
        org_id=org_id,
        roles=roles,
        expires_delta=timedelta(minutes=15),
    )
    assert isinstance(token, str)

    payload = decode_access_token(token)
    assert payload["sub"] == user_id
    assert payload["org"] == org_id
    assert payload["typ"] == "staff"
    assert payload["roles"] == roles


def test_jwt_token_tampering_rejection():
    token = create_access_token("u-123", "org-1", [])
    tampered = token[:-4] + "fake"

    with pytest.raises(AppException) as exc:
        decode_access_token(tampered)
    assert exc.value.code == "INVALID_TOKEN"


def test_refresh_token_generation_and_hashing():
    raw_1 = generate_refresh_token()
    raw_2 = generate_refresh_token()
    assert raw_1 != raw_2
    assert len(raw_1) >= 48

    hash_1 = hash_token(raw_1)
    hash_2 = hash_token(raw_2)
    assert hash_1 != hash_2
    assert hash_1 == hash_token(raw_1)  # deterministic SHA-256


# ---------------------------------------------------------------------------
# 2. AuthService Logic Tests (using Mock / In-Memory Unit Verification)
# ---------------------------------------------------------------------------

def test_user_summary_builder():
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    branch_id = uuid.uuid4()

    perm1 = Permission(id=uuid.uuid4(), code="appointments.read", module="appointments")
    perm2 = Permission(id=uuid.uuid4(), code="payments.record", module="payments")

    manager_role = Role(id=uuid.uuid4(), name="branch_manager", permissions=[perm1, perm2])
    ubr = UserBranchRole(id=uuid.uuid4(), user_id=user_id, role_id=manager_role.id, branch_id=branch_id, role=manager_role)

    user = User(
        id=user_id,
        organization_id=org_id,
        email="manager@salon.com",
        password_hash=hash_password("password"),
        full_name="Manager Alice",
        is_active=True,
        branch_roles=[ubr],
    )

    summary = AuthService._build_user_summary(user)
    assert summary.email == "manager@salon.com"
    assert len(summary.roles) == 1
    assert summary.roles[0].role == "branch_manager"
    assert summary.roles[0].branch_id == branch_id
    assert "appointments.read" in summary.permissions
    assert "payments.record" in summary.permissions


def test_owner_role_wildcard_permission():
    user = User(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        email="owner@salon.com",
        password_hash=hash_password("password"),
        full_name="Salon Owner",
        is_active=True,
        branch_roles=[
            UserBranchRole(
                id=uuid.uuid4(),
                role=Role(id=uuid.uuid4(), name="owner", permissions=[]),
                branch_id=None,
            )
        ],
    )

    summary = AuthService._build_user_summary(user)
    assert "*" in summary.permissions


# ---------------------------------------------------------------------------
# 3. HTTP Endpoints Tests (Validation & Security Guards)
# ---------------------------------------------------------------------------

def test_login_validation_errors(client: TestClient):
    """Test 422 validation on invalid email or short password."""
    res = client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "123"})
    assert res.status_code == 422


def test_protected_route_without_token(client: TestClient):
    """Test /api/v1/auth/me returns 401 when no token is supplied."""
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401
    data = res.json()
    assert data["error"]["code"] == "UNAUTHORIZED"


def test_protected_route_with_invalid_token(client: TestClient):
    """Test /api/v1/auth/me returns 401 when a forged Bearer token is passed."""
    res = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer forged.token.here"})
    assert res.status_code == 401
    data = res.json()
    assert data["error"]["code"] == "INVALID_TOKEN"


def test_logout_endpoint_clears_cookie(client: TestClient):
    """Test /api/v1/auth/logout succeeds and responds with logged_out status."""
    res = client.post("/api/v1/auth/logout", json={})
    assert res.status_code == 200
    assert res.json()["status"] == "logged_out"


@pytest.mark.asyncio
async def test_staff_forgot_and_reset_password_flow():
    """Verify staff OTP password reset clears lockouts, revokes sessions, and rejects cross-domain tokens."""
    PasswordResetService.reset_in_memory_state()
    app = create_app()
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    user = User(
        id=user_id,
        organization_id=org_id,
        email="owner@salon360.com",
        password_hash=hash_password("OldOwnerPass!1"),
        full_name="Rajesh Verma",
        is_active=True,
        failed_login_count=5,
        locked_until=datetime.now(timezone.utc) + timedelta(minutes=10),
    )

    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = user
    revoke_res = MagicMock()
    mock_db.execute.side_effect = [user_res, user_res, revoke_res]

    from unittest.mock import patch
    transport = httpx.ASGITransport(app=app)
    with patch("app.services.password_reset_service.PasswordResetService._send_smtp_email_sync", return_value=False):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            res_req = await client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "owner@salon360.com"},
            )
            assert res_req.status_code == 200
            challenge = res_req.json()
            assert challenge["dev_otp"]

            res_reset = await client.post(
                "/api/v1/auth/reset-password",
                json={
                    "challenge_token": challenge["challenge_token"],
                    "otp": challenge["dev_otp"],
                    "new_password": "NewOwnerPass!2026",
                },
            )
            assert res_reset.status_code == 200
            assert res_reset.json()["status"] == "password_reset"
            assert verify_password("NewOwnerPass!2026", user.password_hash) is True
            assert user.failed_login_count == 0
            assert user.locked_until is None
            assert mock_db.add.called

            # Reject customer reset token on staff endpoint
            cust_ch = await PasswordResetService.issue_challenge(
                subject_id=str(user_id),
                org_id=str(org_id),
                token_type="customer_pw_reset",
                current_password_hash=user.password_hash,
            )
            res_cross = await client.post(
                "/api/v1/auth/reset-password",
                json={
                    "challenge_token": cust_ch["challenge_token"],
                    "otp": cust_ch["dev_otp"],
                    "new_password": "CrossDomainAttempt!",
                },
            )
            assert res_cross.status_code == 400

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_portal_isolated_refresh_cookies_and_persistent_ttl():
    """Verify each role portal uses an isolated HttpOnly cookie name and 30-day persistent TTL."""
    from app.api.v1.auth import get_refresh_cookie_name
    from app.core.config import get_settings

    assert get_refresh_cookie_name(None) == "salon360_refresh"
    assert get_refresh_cookie_name("owner") == "salon360_refresh"
    assert get_refresh_cookie_name("branch_manager") == "salon360_refresh_branch_manager"
    assert get_refresh_cookie_name("receptionist") == "salon360_refresh_receptionist"
    assert get_refresh_cookie_name("stylist") == "salon360_refresh_stylist"

    get_settings.cache_clear()
    settings = get_settings()
    assert settings.REFRESH_TOKEN_TTL_DAYS == 30


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role_name,perm_codes",
    [
        ("owner", ["branches.manage", "roles.manage"]),
        ("branch_manager", ["appointments.read", "staff.manage"]),
        ("receptionist", ["appointments.read", "payments.record"]),
        ("stylist", ["appointments.read", "appointments.status", "commissions.view"]),
    ],
)
async def test_role_portal_login_and_wrong_portal_denial(role_name: str, perm_codes: list[str]):
    """Verifies each role can sign into its own portal, /auth/me returns server identity, and wrong portals are denied."""
    app = create_app()
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    org_id = uuid.uuid4()
    branch_id = None if role_name == "owner" else uuid.uuid4()
    user_id = uuid.uuid4()
    perms = [Permission(id=uuid.uuid4(), code=c, module="core") for c in perm_codes]
    role_obj = Role(id=uuid.uuid4(), name=role_name, permissions=perms)
    ubr = UserBranchRole(
        id=uuid.uuid4(),
        user_id=user_id,
        role_id=role_obj.id,
        branch_id=branch_id,
        role=role_obj,
    )
    user = User(
        id=user_id,
        organization_id=org_id,
        email=f"{role_name}@salon360.com",
        password_hash=hash_password(f"Pass-{role_name}-123!"),
        full_name=f"Test {role_name}",
        is_active=True,
        failed_login_count=0,
        branch_roles=[ubr],
    )

    user_res = MagicMock()
    user_res.scalar_one_or_none.return_value = user

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Authorized portal succeeds and never exposes password_hash
        mock_db.execute.side_effect = [user_res, user_res]
        ok_res = await client.post(
            "/api/v1/auth/login",
            json={
                "email": user.email,
                "password": f"Pass-{role_name}-123!",
                "portal": role_name,
            },
        )
        assert ok_res.status_code == 200
        body = ok_res.json()
        assert body["access_token"]
        assert "password_hash" not in body["user"]
        assert body["user"]["roles"][0]["role"] == role_name

        # 2. Direct /auth/me returns server-verified role & permissions
        me_res = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["roles"][0]["role"] == role_name

        # 3. Wrong portal is strictly denied (including owner -> non-owner portals)
        other_portals = [p for p in ("owner", "branch_manager", "receptionist", "stylist") if p != role_name]
        for wrong_portal in other_portals:
            mock_db.execute.side_effect = [user_res]
            deny_res = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": user.email,
                    "password": f"Pass-{role_name}-123!",
                    "portal": wrong_portal,
                },
            )
            assert deny_res.status_code == 403
            err = deny_res.json()["error"]
            assert err["code"] == "PORTAL_ACCESS_DENIED"
            assert role_name in err["details"]["authorized_portals"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_portal_isolated_refresh_cookies_and_persistent_ttl():
    """Verify each role portal uses an isolated HttpOnly cookie name and 30-day persistent TTL."""
    from app.api.v1.auth import get_refresh_cookie_name
    from app.core.config import get_settings

    assert get_refresh_cookie_name(None) == "salon360_refresh"
    assert get_refresh_cookie_name("owner") == "salon360_refresh"
    assert get_refresh_cookie_name("branch_manager") == "salon360_refresh_branch_manager"
    assert get_refresh_cookie_name("receptionist") == "salon360_refresh_receptionist"
    assert get_refresh_cookie_name("stylist") == "salon360_refresh_stylist"

    get_settings.cache_clear()
    settings = get_settings()
    assert settings.REFRESH_TOKEN_TTL_DAYS == 30


@pytest.mark.asyncio
async def test_inactive_unassigned_expired_logout_and_direct_unauth():
    """Covers inactive users, unassigned users, expired/revoked refresh, logout, and unauthenticated /auth/me."""
    app = create_app()
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    org_id = uuid.uuid4()
    inactive_user = User(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="disabled@salon360.com",
        password_hash=hash_password("DisabledPass123!"),
        full_name="Disabled Staff",
        is_active=False,
        failed_login_count=0,
        branch_roles=[],
    )
    unassigned_user = User(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="unassigned@salon360.com",
        password_hash=hash_password("UnassignedPass123!"),
        full_name="Unassigned Staff",
        is_active=True,
        failed_login_count=0,
        branch_roles=[],
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Direct /auth/me without token -> 401
        unauth_me = await client.get("/api/v1/auth/me")
        assert unauth_me.status_code == 401

        # 2. Inactive account -> 403 INACTIVE_ACCOUNT
        res_inact = MagicMock()
        res_inact.scalar_one_or_none.return_value = inactive_user
        mock_db.execute.side_effect = [res_inact]
        r1 = await client.post(
            "/api/v1/auth/login",
            json={"email": inactive_user.email, "password": "DisabledPass123!", "portal": "stylist"},
        )
        assert r1.status_code == 403
        assert r1.json()["error"]["code"] == "INACTIVE_ACCOUNT"

        # 3. Unassigned account -> 403 UNASSIGNED_ACCOUNT
        res_unass = MagicMock()
        res_unass.scalar_one_or_none.return_value = unassigned_user
        mock_db.execute.side_effect = [res_unass]
        r2 = await client.post(
            "/api/v1/auth/login",
            json={"email": unassigned_user.email, "password": "UnassignedPass123!", "portal": "stylist"},
        )
        assert r2.status_code == 403
        assert r2.json()["error"]["code"] == "UNASSIGNED_ACCOUNT"

        # 4. Expired refresh token -> 401
        expired_rt = RefreshToken(
            id=uuid.uuid4(),
            user_id=unassigned_user.id,
            token_hash=hash_token("expired-raw-token"),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            revoked_at=None,
            user=unassigned_user,
        )
        res_exp = MagicMock()
        res_exp.scalar_one_or_none.return_value = expired_rt
        mock_db.execute.side_effect = [res_exp]
        r3 = await client.post("/api/v1/auth/refresh", json={"refresh_token": "expired-raw-token"})
        assert r3.status_code == 401

        # 5. Logout revokes refresh token
        active_rt = RefreshToken(
            id=uuid.uuid4(),
            user_id=unassigned_user.id,
            token_hash=hash_token("valid-raw-token"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
            revoked_at=None,
            user=unassigned_user,
        )
        res_logout = MagicMock()
        res_logout.scalar_one_or_none.return_value = active_rt
        mock_db.execute.side_effect = [res_logout]
        r4 = await client.post("/api/v1/auth/logout", json={"refresh_token": "valid-raw-token"})
        assert r4.status_code == 200
        assert active_rt.revoked_at is not None

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_portal_isolated_refresh_cookies_and_persistent_ttl():
    """Verify each role portal uses an isolated HttpOnly cookie name and 30-day persistent TTL."""
    from app.api.v1.auth import get_refresh_cookie_name
    from app.core.config import get_settings

    assert get_refresh_cookie_name(None) == "salon360_refresh"
    assert get_refresh_cookie_name("owner") == "salon360_refresh"
    assert get_refresh_cookie_name("branch_manager") == "salon360_refresh_branch_manager"
    assert get_refresh_cookie_name("receptionist") == "salon360_refresh_receptionist"
    assert get_refresh_cookie_name("stylist") == "salon360_refresh_stylist"

    get_settings.cache_clear()
    settings = get_settings()
    assert settings.REFRESH_TOKEN_TTL_DAYS == 30
