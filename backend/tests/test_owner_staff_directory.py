"""Unit & RBAC Integration Tests for Owner Role-Based Staff Directory & Schedules."""

from datetime import datetime, time, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.db.session import get_db
from app.main import create_app
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.staff_service import StaffManagementService


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _owner_user(org_id: uuid.UUID) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="owner@salon360.com",
        full_name="Salon Owner",
        is_owner=True,
        is_active=True,
        permissions=["*"],
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
    )


def _branch_manager_user(org_id: uuid.UUID, branch_id: uuid.UUID, perms: list[str] | None = None) -> UserSummary:
    p = perms if perms is not None else ["staff.manage"]
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="bm@salon360.com",
        full_name="Branch Manager",
        is_owner=False,
        is_active=True,
        permissions=p,
        roles=[RoleBranchAssignment(role="branch_manager", branch_id=branch_id, permissions=p)],
    )


@pytest.mark.asyncio
async def test_directory_returns_all_roles_and_supports_branch_and_role_filters():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    branch_b = uuid.uuid4()
    now = datetime.now(timezone.utc)
    owner = _owner_user(org_id)

    b_a = SimpleNamespace(id=branch_a, name="Kolkata Flagship")
    b_b = SimpleNamespace(id=branch_b, name="Salt Lake Studio")

    # Users: 1 Branch Manager (Branch A), 1 Receptionist (Branch A), 1 Stylist (Branch B)
    u_bm = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Aarav Manager",
        email="aarav.bm@salon360.com",
        phone="+919800000101",
        is_active=True,
        created_at=now,
        branch_roles=[
            SimpleNamespace(
                branch_id=branch_a,
                branch=b_a,
                role=SimpleNamespace(name="branch_manager"),
            )
        ],
    )
    u_rec = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Ananya Reception",
        email="ananya.rec@salon360.com",
        phone="+919800000102",
        is_active=True,
        created_at=now,
        branch_roles=[
            SimpleNamespace(
                branch_id=branch_a,
                branch=b_a,
                role=SimpleNamespace(name="receptionist"),
            )
        ],
    )
    u_sty = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Pooja Stylist",
        email="pooja@salon360.com",
        phone="+919800000103",
        is_active=True,
        created_at=now,
        branch_roles=[
            SimpleNamespace(
                branch_id=branch_b,
                branch=b_b,
                role=SimpleNamespace(name="stylist"),
            )
        ],
    )

    # Linked Staff row only for Pooja (Stylist) + 1 unlinked legacy Stylist at Branch A
    st_pooja = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=u_sty.id,
        branch_id=branch_b,
        branch=b_b,
        display_name="Pooja Stylist",
        phone="+919800000103",
        photo_url=None,
        bio=None,
        designation="Senior Master Stylist",
        is_bookable=True,
        is_active=True,
        staff_services=[SimpleNamespace(id=uuid.uuid4())],
        schedules=[
            SimpleNamespace(
                id=uuid.uuid4(),
                staff_id=uuid.uuid4(),
                weekday=0,
                start_time=time(10, 0),
                end_time=time(19, 0),
                kind="work",
                valid_from=now.date(),
                valid_to=None,
            )
        ],
        leave_records=[],
        created_at=now,
    )
    st_legacy = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=None,
        branch_id=branch_a,
        branch=b_a,
        display_name="Amit Stylist",
        phone="+919800000104",
        photo_url=None,
        bio=None,
        designation="Creative Color Director",
        is_bookable=True,
        is_active=True,
        staff_services=[],
        schedules=[],
        leave_records=[],
        created_at=now,
    )

    def _mock_exec():
        r0 = MagicMock()
        r0.scalars.return_value.all.return_value = [b_a, b_b]
        r1 = MagicMock()
        r1.scalars.return_value.all.return_value = [st_pooja, st_legacy]
        r2 = MagicMock()
        r2.scalars.return_value.all.return_value = [u_bm, u_rec, u_sty]
        return [r0, r1, r2]

    db = _make_mock_db()

    # 1. All Authorized Branches + All Staff -> 4 members (1 BM, 1 Rec, 2 Stylists)
    db.execute = AsyncMock(side_effect=_mock_exec())
    all_res = await StaffManagementService.list_staff_directory(
        db=db, organization_id=org_id, user=owner
    )
    assert all_res.counts_by_role == {"all": 4, "stylist": 2, "receptionist": 1, "branch_manager": 1}
    assert {i.role for i in all_res.items} == {"branch_manager", "receptionist", "stylist"}

    # 2. Branch A + All Staff -> 3 members (Aarav BM, Ananya Rec, Amit Stylist)
    db.execute = AsyncMock(side_effect=_mock_exec())
    branch_a_res = await StaffManagementService.list_staff_directory(
        db=db, organization_id=org_id, user=owner, branch_id=branch_a
    )
    assert branch_a_res.counts_by_role == {"all": 3, "stylist": 1, "receptionist": 1, "branch_manager": 1}

    # 3. Branch A + Receptionist filter -> only Ananya
    db.execute = AsyncMock(side_effect=_mock_exec())
    rec_res = await StaffManagementService.list_staff_directory(
        db=db, organization_id=org_id, user=owner, branch_id=branch_a, role="receptionist"
    )
    assert rec_res.total == 1
    assert rec_res.items[0].display_name == "Ananya Reception"
    assert rec_res.items[0].is_bookable is False

    # 4. Branch A + Branch Manager filter -> only Aarav
    db.execute = AsyncMock(side_effect=_mock_exec())
    bm_res = await StaffManagementService.list_staff_directory(
        db=db, organization_id=org_id, user=owner, branch_id=branch_a, role="branch_manager"
    )
    assert bm_res.total == 1
    assert bm_res.items[0].display_name == "Aarav Manager"


def test_directory_api_security_rejects_unauthorized_branch_and_missing_permission():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    branch_b = uuid.uuid4()
    db = _make_mock_db()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    # 1. Branch Manager for Branch A cannot query Branch B -> 403
    bm_a = _branch_manager_user(org_id, branch_a, perms=["staff.manage"])
    app.dependency_overrides[get_current_user] = lambda: bm_a
    r_cross = client.get(f"/api/v1/staff/directory?branch_id={branch_b}")
    assert r_cross.status_code == 403

    # 2. User without staff.manage cannot query directory or ensure-profile -> 403
    no_perm = _branch_manager_user(org_id, branch_a, perms=["appointments.read"])
    app.dependency_overrides[get_current_user] = lambda: no_perm
    r_dir = client.get("/api/v1/staff/directory")
    assert r_dir.status_code == 403
    r_ens = client.post(
        "/api/v1/staff/ensure-profile",
        json={"user_id": str(uuid.uuid4()), "branch_id": str(branch_a)},
    )
    assert r_ens.status_code == 403


@pytest.mark.asyncio
async def test_branch_manager_directory_excludes_managers_and_owners():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    now = datetime.now(timezone.utc)
    bm_user = _branch_manager_user(org_id, branch_a, perms=["staff.manage"])

    b_a = SimpleNamespace(id=branch_a, name="Kolkata Flagship")
    u_bm = SimpleNamespace(
        id=bm_user.id,
        full_name="Aarav Manager",
        email="aarav.bm@salon360.com",
        phone="+919800000101",
        is_active=True,
        created_at=now,
        branch_roles=[SimpleNamespace(branch_id=branch_a, branch=b_a, role=SimpleNamespace(name="branch_manager"))],
    )
    u_rec = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Ananya Reception",
        email="ananya.rec@salon360.com",
        phone="+919800000102",
        is_active=True,
        created_at=now,
        branch_roles=[SimpleNamespace(branch_id=branch_a, branch=b_a, role=SimpleNamespace(name="receptionist"))],
    )
    u_sty = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Pooja Stylist",
        email="pooja@salon360.com",
        phone="+919800000103",
        is_active=True,
        created_at=now,
        branch_roles=[SimpleNamespace(branch_id=branch_a, branch=b_a, role=SimpleNamespace(name="stylist"))],
    )

    r0 = MagicMock()
    r0.scalars.return_value.all.return_value = [b_a]
    r1 = MagicMock()
    r1.scalars.return_value.all.return_value = []
    r2 = MagicMock()
    r2.scalars.return_value.all.return_value = [u_bm, u_rec, u_sty]

    db = _make_mock_db()
    db.execute = AsyncMock(side_effect=[r0, r1, r2])

    res = await StaffManagementService.list_staff_directory(
        db=db, organization_id=org_id, user=bm_user, branch_id=branch_a
    )
    assert res.counts_by_role == {"all": 2, "stylist": 1, "receptionist": 1, "branch_manager": 0}
    assert {i.role for i in res.items} == {"receptionist", "stylist"}
