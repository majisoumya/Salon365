"""Unit & RBAC Integration Tests for Receptionist Read-Only Customer Wallets."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.db.session import get_db
from app.main import create_app
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.wallet_service import WalletService


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _make_user(
    role_name: str,
    permissions: list[str],
    branch_id: uuid.UUID | None,
    org_id: uuid.UUID,
    is_owner: bool = False,
) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email=f"{role_name}@salon360.com",
        full_name=f"Test {role_name.title()}",
        is_owner=is_owner,
        is_active=True,
        permissions=permissions,
        roles=[
            RoleBranchAssignment(
                role=role_name,
                branch_id=branch_id,
                permissions=permissions,
            )
        ],
    )


def _receptionist_user(org_id: uuid.UUID, branch_id: uuid.UUID) -> UserSummary:
    return _make_user(
        role_name="receptionist",
        permissions=["wallet.read", "customers.read", "appointments.read"],
        branch_id=branch_id,
        org_id=org_id,
        is_owner=False,
    )


def _branch_manager_user(org_id: uuid.UUID, branch_id: uuid.UUID) -> UserSummary:
    return _make_user(
        role_name="branch_manager",
        permissions=["wallet.read", "wallet.adjust", "wallet.extend"],
        branch_id=branch_id,
        org_id=org_id,
        is_owner=False,
    )


def _owner_user(org_id: uuid.UUID) -> UserSummary:
    return _make_user(
        role_name="owner",
        permissions=["*"],
        branch_id=None,
        org_id=org_id,
        is_owner=True,
    )


# ---------------------------------------------------------------------------
# Test 1, 2, 3: Branch Wallet Listing, Balance Accuracy (Expired Excluded),
# Search, Filtering, Sorting, and Pagination
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_branch_wallets_excludes_expired_and_supports_filters():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

    cust_1 = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Aarav Mehta",
        phone_e164="+919800000001",
        preferred_branch_id=branch_a,
    )
    cust_2 = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Zoya Khan",
        phone_e164="+919800000002",
        preferred_branch_id=branch_a,
    )
    cust_3 = SimpleNamespace(
        id=uuid.uuid4(),
        full_name="Rohan Das",
        phone_e164="+919800000003",
        preferred_branch_id=branch_a,
    )

    w1 = SimpleNamespace(id=uuid.uuid4(), customer_id=cust_1.id, currency="INR")
    w2 = SimpleNamespace(id=uuid.uuid4(), customer_id=cust_2.id, currency="INR")
    w3 = SimpleNamespace(id=uuid.uuid4(), customer_id=cust_3.id, currency="INR")

    # w1: 500 carry-forward expiring in 5 days + 300 expired (must NOT count in available!)
    tx_w1_active = SimpleNamespace(
        id=uuid.uuid4(),
        wallet_id=w1.id,
        tx_type="credit_advance_carry",
        amount=Decimal("500.00"),
        remaining_amount=Decimal("500.00"),
        expires_at=now + timedelta(days=5),
        created_at=now - timedelta(days=1),
    )
    tx_w1_expired = SimpleNamespace(
        id=uuid.uuid4(),
        wallet_id=w1.id,
        tx_type="credit_goodwill",
        amount=Decimal("300.00"),
        remaining_amount=Decimal("300.00"),
        expires_at=now - timedelta(days=2),
        created_at=now - timedelta(days=30),
    )
    # w2: 1200 goodwill expiring in 45 days (active)
    tx_w2_active = SimpleNamespace(
        id=uuid.uuid4(),
        wallet_id=w2.id,
        tx_type="credit_goodwill",
        amount=Decimal("1200.00"),
        remaining_amount=Decimal("1200.00"),
        expires_at=now + timedelta(days=45),
        created_at=now - timedelta(hours=4),
    )
    # w3: only 200 expired -> available_balance == 0, status == "expired"
    tx_w3_expired = SimpleNamespace(
        id=uuid.uuid4(),
        wallet_id=w3.id,
        tx_type="credit_refund",
        amount=Decimal("200.00"),
        remaining_amount=Decimal("200.00"),
        expires_at=now - timedelta(days=1),
        created_at=now - timedelta(days=10),
    )

    db = _make_mock_db()
    res_wallets = MagicMock()
    res_wallets.all.return_value = [
        (w1, cust_1, "Kolkata Flagship"),
        (w2, cust_2, "Kolkata Flagship"),
        (w3, cust_3, "Kolkata Flagship"),
    ]
    res_txs = MagicMock()
    tx_scalars = MagicMock()
    tx_scalars.all.return_value = [tx_w1_active, tx_w1_expired, tx_w2_active, tx_w3_expired]
    res_txs.scalars.return_value = tx_scalars
    db.execute = AsyncMock(side_effect=[res_wallets, res_txs])

    result = await WalletService.list_branch_wallets(
        db=db,
        organization_id=org_id,
        allowed_branch_ids=[branch_a],
        sort_by="balance_desc",
        limit=20,
        offset=0,
        as_of=now,
    )

    # Expired 300 & 200 are NOT included in available/total balance (500 + 1200 = 1700)
    assert result.summary.total_wallet_customers == 3
    assert result.summary.wallets_with_balance == 2
    assert result.summary.total_wallet_balance == Decimal("1700.00")
    assert result.summary.total_available_credits == Decimal("1700.00")
    assert result.summary.total_carry_forward_credits == Decimal("500.00")
    assert result.summary.total_expiring_credits == Decimal("500.00")
    assert result.summary.wallets_with_expiring_or_expired == 2

    # Sorted balance_desc: Zoya (1200, active), Aarav (500, expiring_soon), Rohan (0, expired)
    assert [i.customer_name for i in result.items] == ["Zoya Khan", "Aarav Mehta", "Rohan Das"]
    assert result.items[1].expired_credits == Decimal("300.00")
    assert result.items[1].wallet_status == "expiring_soon"
    assert result.items[2].available_balance == Decimal("0.00")
    assert result.items[2].wallet_status == "expired"

    # Re-run with search by phone & status filter
    db.execute = AsyncMock(side_effect=[res_wallets, res_txs])
    filtered = await WalletService.list_branch_wallets(
        db=db,
        organization_id=org_id,
        allowed_branch_ids=[branch_a],
        search="000001",
        wallet_status="expiring_soon",
        as_of=now,
    )
    assert filtered.total == 1
    assert filtered.items[0].customer_name == "Aarav Mehta"


# ---------------------------------------------------------------------------
# Test 4 & 5: Direct Wallet Mutation APIs Rejected with 403 for Receptionist
# ---------------------------------------------------------------------------


def test_receptionist_cannot_call_any_wallet_mutation_endpoints():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    receptionist = _receptionist_user(org_id, branch_a)
    db = _make_mock_db()

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: receptionist
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    cust_id = uuid.uuid4()
    lot_id = uuid.uuid4()

    # 1. Credit / Debit Adjustment -> 403
    r_adjust = client.post(
        f"/api/v1/wallets/customer/{cust_id}/adjust",
        json={
            "adjustment_type": "credit_goodwill",
            "amount": 250,
            "reason": "Unauthorized receptionist credit attempt",
            "branch_id": str(branch_a),
        },
    )
    assert r_adjust.status_code == 403

    # 2. Extend Credit Lot -> 403
    r_extend = client.post(
        f"/api/v1/wallets/lots/{lot_id}/extend",
        json={
            "new_expires_at": "2027-01-30T00:00:00Z",
            "reason": "Unauthorized extension attempt",
        },
    )
    assert r_extend.status_code == 403

    # 3. Expire Due Sweep -> 403
    r_expire = client.post("/api/v1/wallets/expire-due")
    assert r_expire.status_code == 403

    # Confirm no DB writes occurred
    db.add.assert_not_called()
    db.commit.assert_not_called()


# ---------------------------------------------------------------------------
# Test 6: Cross-Branch Isolation Enforced on Backend
# ---------------------------------------------------------------------------


def test_receptionist_cross_branch_wallet_access_rejected_with_403():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    branch_b = uuid.uuid4()
    receptionist = _receptionist_user(org_id, branch_a)
    db = _make_mock_db()

    # Customer explicitly belongs to Branch B
    branch_b_cust_id = uuid.uuid4()
    branch_b_customer = SimpleNamespace(
        id=branch_b_cust_id,
        organization_id=org_id,
        preferred_branch_id=branch_b,
        deleted_at=None,
    )
    cust_res = MagicMock()
    cust_res.scalar_one_or_none.return_value = branch_b_customer
    db.execute = AsyncMock(return_value=cust_res)

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: receptionist
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    # 1. Requesting Branch B in GET /wallets -> 403
    r_list = client.get(f"/api/v1/wallets?branch_id={branch_b}")
    assert r_list.status_code == 403

    # 2. Requesting Branch B customer's wallet directly -> 403
    r_detail = client.get(f"/api/v1/wallets/customer/{branch_b_cust_id}")
    assert r_detail.status_code == 403


# ---------------------------------------------------------------------------
# Test 7 & 8: Owner and Branch Manager Retain Write Access & Same Authoritative Balance
# ---------------------------------------------------------------------------


def test_owner_and_branch_manager_retain_wallet_permissions_and_consistent_balance():
    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    cust_id = uuid.uuid4()

    shared_summary = {
        "id": str(uuid.uuid4()),
        "organization_id": str(org_id),
        "customer_id": str(cust_id),
        "customer_name": "Priya Verma",
        "customer_phone": "+919800000010",
        "cached_balance": "750.00",
        "carry_forward_balance": "500.00",
        "expiring_balance": "0.00",
        "expired_balance": "100.00",
        "currency": "INR",
        "version": 1,
        "active_lots": [],
        "expired_lots": [],
        "transactions": [],
    }

    db = _make_mock_db()
    cust_res = MagicMock()
    cust_res.scalar_one_or_none.return_value = SimpleNamespace(
        id=cust_id, organization_id=org_id, preferred_branch_id=branch_a, deleted_at=None
    )
    db.execute = AsyncMock(return_value=cust_res)

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    with patch.object(WalletService, "get_wallet_summary", AsyncMock(return_value=shared_summary)):
        for role_user in [
            _owner_user(org_id),
            _branch_manager_user(org_id, branch_a),
            _receptionist_user(org_id, branch_a),
        ]:
            app.dependency_overrides[get_current_user] = lambda u=role_user: u
            res = client.get(f"/api/v1/wallets/customer/{cust_id}")
            assert res.status_code == 200
            assert res.json()["cached_balance"] == "750.00"

    # Verify Branch Manager & Owner can still call wallet adjustment
    fake_tx = {
        "id": str(uuid.uuid4()),
        "wallet_id": shared_summary["id"],
        "customer_id": str(cust_id),
        "branch_id": str(branch_a),
        "tx_type": "credit_goodwill",
        "amount": "200.00",
        "remaining_amount": "200.00",
        "expires_at": None,
        "source_appointment_id": None,
        "source_tx_id": None,
        "lot_allocations": [],
        "actor_type": "user",
        "actor_id": None,
        "reason": "Manager goodwill",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with patch.object(WalletService, "credit_wallet", AsyncMock(return_value=fake_tx)):
        for writer_user in [_owner_user(org_id), _branch_manager_user(org_id, branch_a)]:
            app.dependency_overrides[get_current_user] = lambda u=writer_user: u
            r_adj = client.post(
                f"/api/v1/wallets/customer/{cust_id}/adjust",
                json={
                    "adjustment_type": "credit_goodwill",
                    "amount": 200,
                    "reason": "Manager goodwill",
                    "branch_id": str(branch_a),
                },
            )
            assert r_adj.status_code == 201


@pytest.mark.asyncio
async def test_get_available_balance_regression():
    """Regression test: get_available_balance(as_of=None) must not raise NameError."""
    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    wallet = SimpleNamespace(id=uuid.uuid4(), organization_id=org_id, customer_id=cust_id)
    lots = [
        SimpleNamespace(remaining_amount=Decimal("250.00")),
        SimpleNamespace(remaining_amount=Decimal("100.50")),
    ]

    db = _make_mock_db()
    wallet_res = MagicMock()
    wallet_res.scalar_one_or_none.return_value = wallet
    lots_res = MagicMock()
    lots_res.scalars.return_value.all.return_value = lots
    db.execute = AsyncMock(side_effect=[wallet_res, lots_res])

    balance = await WalletService.get_available_balance(
        db=db,
        organization_id=org_id,
        customer_id=cust_id,
    )
    assert balance == Decimal("350.50")

