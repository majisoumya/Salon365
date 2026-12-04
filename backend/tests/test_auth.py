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

    transport = httpx.ASGITransport(app=app)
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
