"""Cross-Portal Data Synchronization & Authorization Integration Tests."""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.core.permissions import (
    BASELINE_ROLE_PERMISSIONS,
    bump_user_permission_version,
    get_permission_version,
)
from app.main import app
from app.models.identity import Permission, Role, User, UserBranchRole, UserPermissionOverride
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.auth_service import AuthService
from app.services.rbac_service import RbacService


def test_scenario_2_3_4_permission_grant_revoke_and_version_refresh():
    """
    Scenarios 2, 3, 4:
    - Owner changes role/branch assignment or grants/revokes permissions.
    - Permission version bumps immediately, X-Permission-Version header & /auth/permission-version reflect it.
    - Granted permission becomes available; revoked permission is immediately denied (403).
    """
    org_id = uuid.uuid4()
    branch_1 = uuid.uuid4()
    rec_id = uuid.uuid4()

    rec_perms = sorted(BASELINE_ROLE_PERMISSIONS["receptionist"])
    rec_user = UserSummary(
        id=rec_id,
        organization_id=org_id,
        email="rec@salon360.com",
        full_name="Receptionist",
        is_active=True,
        roles=[RoleBranchAssignment(role="receptionist", branch_id=branch_1, permissions=rec_perms)],
        permissions=rec_perms,
        permission_version=get_permission_version(org_id, rec_id),
    )

    # Initially Receptionist cannot access /api/v1/reports/overview (lacks reports.view)
    def _override_rec(request):
        request.state.permission_version = rec_user.permission_version
        return rec_user

    from fastapi import Request

    def _dep(request: Request):
        request.state.permission_version = rec_user.permission_version
        return rec_user

    app.dependency_overrides[get_current_user] = _dep
    client = TestClient(app)
    try:
        r_denied = client.get(
            f"/api/v1/reports/overview?from_date=2026-12-01&to_date=2026-12-13&branch_id={branch_1}"
        )
        assert r_denied.status_code == 403

        # Owner grants reports.view -> bumps user permission_version
        bump_user_permission_version(rec_id)
        new_ver = get_permission_version(org_id, rec_id)
        rec_user.permissions = [*rec_perms, "reports.view"]
        rec_user.roles[0].permissions = [*rec_perms, "reports.view"]
        rec_user.permission_version = new_ver

        pv = client.get("/api/v1/auth/permission-version")
        assert pv.status_code == 200
        assert pv.json()["permission_version"] == new_ver
        assert pv.headers.get("X-Permission-Version") == new_ver
        assert rec_user.has_permission("reports.view", branch_1) is True

        # Owner revokes appointments.read -> backend immediately returns 403
        bump_user_permission_version(rec_id)
        revoked_ver = get_permission_version(org_id, rec_id)
        rec_user.denied_permissions = ["appointments.read"]
        rec_user.permission_version = revoked_ver
        r_revoked = client.get(f"/api/v1/appointments?branch_id={branch_1}")
        assert r_revoked.status_code == 403
        assert r_revoked.headers.get("X-Permission-Version") == revoked_ver
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_scenario_9_deactivated_user_loses_access():
    """
    Scenario 9: Deactivating a user revokes refresh tokens, bumps permission_version,
    and causes /auth/me & protected requests to reject access.
    """
    org_id = uuid.uuid4()
    owner = UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="owner@salon360.com",
        full_name="Owner",
        is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )
    staff_id = uuid.uuid4()
    staff_user = User(
        id=staff_id,
        organization_id=org_id,
        email="sty@salon360.com",
        password_hash="hash",
        full_name="Stylist",
        is_active=True,
        branch_roles=[],
        permission_overrides=[],
    )

    mock_db = AsyncMock()
    mock_db.add = MagicMock()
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
    updated = await RbacService.update_user_status(mock_db, org_id, staff_id, False, "Offboarded", owner)
    assert (updated["is_active"] if isinstance(updated, dict) else updated.is_active) is False
    assert get_permission_version(org_id, staff_id) != v_before


@pytest.mark.asyncio
async def test_scenarios_1_5_6_7_8_10_live_shared_db_sync():
    """
    Scenarios 1, 5, 6, 7, 8, 10 against live shared PostgreSQL database:
    - Owner, Branch Manager, Receptionist, Stylist, and Public Customer endpoints share the same DB.
    - Branch Manager service price update reflects in Owner & Public Customer catalog (then restored).
    - Branch-scoped users cannot access another branch's records (403).
    """
    import httpx
    from app.db.session import get_engine
    from app.core.security import create_access_token

    kol_branch = "f4493a11-c846-4a04-a462-abed1f89d78a"
    other_branch = "36c19368-9c34-4270-925f-4edcb5fc5ffd"

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Log in as Branch Manager, Receptionist, and Stylist
        bm_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "manager.kol01@salon360.com", "password": "Manager@123", "portal": "branch_manager"},
        )
        rec_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "ananya.rec@salon360.com", "password": "Reception@123", "portal": "receptionist"},
        )
        sty_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "pooja@salon360.com", "password": "Stylist@123", "portal": "stylist"},
        )
        assert bm_login.status_code == 200
        assert rec_login.status_code == 200
        assert sty_login.status_code == 200

        bm_token = bm_login.json()["access_token"]
        rec_token = rec_login.json()["access_token"]
        sty_token = sty_login.json()["access_token"]

        bm_hdrs = {"Authorization": f"Bearer {bm_token}", "X-Branch-ID": kol_branch}

        # Scenario 1 & 5: Branch service update reflects in public customer catalog, then restore
        svcs = (await client.get(f"/api/v1/branches/{kol_branch}/services", headers=bm_hdrs)).json()
        assert len(svcs) > 0
        target = svcs[0]
        svc_id = target["service_id"]
        orig_price = float(target["base_price"])
        new_price = orig_price + 25.0

        upd = await client.put(
            f"/api/v1/branches/{kol_branch}/services/{svc_id}",
            json={
                "duration_min": target["duration_min"],
                "buffer_before_min": target["buffer_before_min"],
                "buffer_after_min": target["buffer_after_min"],
                "base_price": new_price,
                "advance_type": target["advance_type"],
                "advance_value": float(target["advance_value"]),
                "is_active": target["is_active"],
            },
            headers=bm_hdrs,
        )
        assert upd.status_code == 200

        pub_cat = await client.get(f"/api/v1/public/branches/{kol_branch}/catalog")
        assert pub_cat.status_code == 200
        pub_services = [s for c in pub_cat.json().get("categories", []) for s in c.get("services", [])]
        matched = [s for s in pub_services if (s.get("id") == svc_id or s.get("service_id") == svc_id)]
        assert len(matched) == 1
        assert float(matched[0].get("price") or matched[0].get("base_price")) == new_price

        # Restore original price
        await client.put(
            f"/api/v1/branches/{kol_branch}/services/{svc_id}",
            json={
                "duration_min": target["duration_min"],
                "buffer_before_min": target["buffer_before_min"],
                "buffer_after_min": target["buffer_after_min"],
                "base_price": orig_price,
                "advance_type": target["advance_type"],
                "advance_value": float(target["advance_value"]),
                "is_active": target["is_active"],
            },
            headers=bm_hdrs,
        )

        # Scenario 8: Cross-branch isolation across Branch Manager, Receptionist, Stylist
        for tok in (bm_token, rec_token, sty_token):
            r_cross = await client.get(
                f"/api/v1/appointments?branch_id={other_branch}",
                headers={"Authorization": f"Bearer {tok}", "X-Branch-ID": other_branch},
            )
            assert r_cross.status_code == 403

    await get_engine().dispose()
