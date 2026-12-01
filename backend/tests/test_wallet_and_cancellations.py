"""Unit, Integration & RBAC Tests for Step 17: Cancellation Policies, Forfeiture & FEFO Wallet Ledger."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi import status
from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment, AppointmentStatusHistory
from app.models.customer import Customer
from app.models.tenancy import Branch
from app.models.wallet import CancellationRecord, Wallet, WalletTransaction
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.cancellation import CancellationPolicyConfig, CancellationWindowRule
from app.schemas.wallet import WalletLiabilityReport, WalletSummaryResponse
from app.services.cancellation_service import CancellationService
from app.services.wallet_service import WalletService


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _scalar_res(obj):
    res = MagicMock()
    res.scalar_one_or_none.return_value = obj
    res.scalar_one.return_value = obj
    scalars = MagicMock()
    scalars.all.return_value = [obj] if obj is not None else []
    scalars.first.return_value = obj
    res.scalars.return_value = scalars
    return res


def _list_res(items):
    res = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = list(items)
    scalars.first.return_value = items[0] if items else None
    res.scalars.return_value = scalars
    res.all.return_value = list(items)
    return res


def _user(perms=None, org_id=None):
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email="manager@salon360.test",
        full_name="Priya Manager",
        roles=[
            RoleBranchAssignment(
                role="branch_manager",
                branch_id=None,
                permissions=list(perms or []),
            )
        ],
        permissions=list(perms or []),
        is_active=True,
    )


def _policy_default() -> CancellationPolicyConfig:
    return CancellationPolicyConfig(
        windows=[
            CancellationWindowRule(hours_before_min=24, credit_percent=100, outcome="wallet_credit"),
            CancellationWindowRule(hours_before_min=4, credit_percent=50, outcome="partial"),
            CancellationWindowRule(hours_before_min=0, credit_percent=0, outcome="forfeit"),
        ],
        no_show_outcome="forfeit",
        salon_cancellation_outcome="wallet_credit",
        credit_validity_days=90,
        max_extension_days=180,
        wallet_auto_apply=True,
        wallet_max_apply_percent=100,
        refund_to_source_allowed=True,
    )


def _appointment(org_id, branch_id, cust_id, start_at, advance_paid="1000.00", wallet_applied="0.00", snapshot=None, status_str="confirmed"):
    appt = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        source="online",
        status=status_str,
        start_at=start_at,
        end_at=start_at + timedelta(hours=1),
        grand_total=Decimal("2000.00"),
        advance_paid=Decimal(advance_paid),
        wallet_applied=Decimal(wallet_applied),
        cancellation_policy_snapshot=snapshot or {},
        version=1,
    )
    appt.customer = Customer(
        id=cust_id,
        organization_id=org_id,
        full_name="Ananya Roy",
        phone_e164="+919876543210",
    )
    return appt


# ============================================================================
# 1. CANCELLATION ELIGIBILITY & SNAPSHOT IMMUTABILITY TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_evaluate_cancellation_window_boundaries():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    policy = _policy_default()

    # Case A: Exactly 24.00 hours before -> 100% carry-forward wallet credit
    appt_24h = _appointment(org_id, branch_id, cust_id, now + timedelta(hours=24), advance_paid="800.00", wallet_applied="200.00", snapshot=policy.model_dump(mode="json"))
    db = _make_mock_db()
    db.execute = AsyncMock(return_value=_scalar_res(appt_24h))

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=policy)):
        res_24 = await CancellationService.evaluate_cancellation(db, org_id, appt_24h.id, as_of=now)

    assert res_24.outcome == "wallet_credit"
    assert res_24.matched_window_hours == 24
    assert res_24.credited_amount == Decimal("1000.00")
    assert res_24.forfeited_amount == Decimal("0.00")
    assert res_24.credit_expires_at == now + timedelta(days=90)

    # Case B: 10 hours before (and exact 4h boundary) -> 50% partial credit, 50% forfeit
    appt_4h = _appointment(org_id, branch_id, cust_id, now + timedelta(hours=4), advance_paid="1000.00", snapshot=policy.model_dump(mode="json"))
    db.execute = AsyncMock(return_value=_scalar_res(appt_4h))

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=policy)):
        res_4 = await CancellationService.evaluate_cancellation(db, org_id, appt_4h.id, as_of=now)

    assert res_4.outcome == "partial"
    assert res_4.matched_window_hours == 4
    assert res_4.credited_amount == Decimal("500.00")
    assert res_4.forfeited_amount == Decimal("500.00")

    # Case C: 3.5 hours before (<4h) -> 100% forfeit
    appt_late = _appointment(org_id, branch_id, cust_id, now + timedelta(hours=3, minutes=30), advance_paid="1000.00", snapshot=policy.model_dump(mode="json"))
    db.execute = AsyncMock(return_value=_scalar_res(appt_late))

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=policy)):
        res_late = await CancellationService.evaluate_cancellation(db, org_id, appt_late.id, as_of=now)

    assert res_late.outcome == "forfeit"
    assert res_late.matched_window_hours == 0
    assert res_late.credited_amount == Decimal("0.00")
    assert res_late.forfeited_amount == Decimal("1000.00")
    assert res_late.credit_expires_at is None


@pytest.mark.asyncio
async def test_evaluate_cancellation_salon_force_majeure_noshow_and_snapshot_immutability():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

    # Appointment snapshot has 24h->100%, while newer live branch policy requires 72h!
    old_snapshot = _policy_default().model_dump(mode="json")
    strict_live_policy = CancellationPolicyConfig(
        windows=[
            CancellationWindowRule(hours_before_min=72, credit_percent=100, outcome="wallet_credit"),
            CancellationWindowRule(hours_before_min=0, credit_percent=0, outcome="forfeit"),
        ],
        no_show_outcome="forfeit",
        credit_validity_days=30,
        refund_to_source_allowed=True,
    )

    # 30 hours notice would forfeit under strict 72h live policy, MUST honor snapshotted 24h -> 100%
    appt_snap = _appointment(org_id, branch_id, cust_id, now + timedelta(hours=30), advance_paid="600.00", snapshot=old_snapshot)
    db = _make_mock_db()
    db.execute = AsyncMock(return_value=_scalar_res(appt_snap))

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=strict_live_policy)):
        res_snap = await CancellationService.evaluate_cancellation(db, org_id, appt_snap.id, as_of=now)

    assert res_snap.outcome == "wallet_credit"
    assert res_snap.credited_amount == Decimal("600.00")
    assert res_snap.forfeited_amount == Decimal("0.00")

    # Late 1h notice BUT salon-initiated with refund_to_source preference -> full refund + wallet restore
    appt_salon = _appointment(org_id, branch_id, cust_id, now + timedelta(hours=1), advance_paid="700.00", wallet_applied="300.00", snapshot=old_snapshot)
    db.execute = AsyncMock(return_value=_scalar_res(appt_salon))

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=strict_live_policy)):
        res_salon = await CancellationService.evaluate_cancellation(
            db,
            org_id,
            appt_salon.id,
            initiated_by="salon",
            preferred_resolution="refund_to_source",
            as_of=now,
        )

    assert res_salon.outcome == "refund_to_source"
    assert res_salon.refunded_amount == Decimal("700.00")
    assert res_salon.credited_amount == Decimal("300.00")
    assert res_salon.forfeited_amount == Decimal("0.00")

    # Force majeure override on 30 min notice -> 100% wallet carry-forward
    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=strict_live_policy)):
        res_fm = await CancellationService.evaluate_cancellation(
            db,
            org_id,
            appt_salon.id,
            initiated_by="customer",
            force_majeure_override=True,
            as_of=now,
        )
    assert res_fm.outcome == "wallet_credit"
    assert res_fm.credited_amount == Decimal("1000.00")

    # No-show forfeit
    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=strict_live_policy)):
        res_noshow = await CancellationService.evaluate_cancellation(
            db,
            org_id,
            appt_salon.id,
            mark_no_show=True,
            as_of=now,
        )
    assert res_noshow.outcome == "forfeit"
    assert res_noshow.forfeited_amount == Decimal("1000.00")


# ============================================================================
# 2. CANCELLATION PROCESSING & IDEMPOTENCY TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_process_cancellation_credits_wallet_and_is_idempotent():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    policy = _policy_default()
    appt = _appointment(org_id, branch_id, cust_id, now + timedelta(hours=36), advance_paid="1200.00", snapshot=policy.model_dump(mode="json"))

    db = _make_mock_db()
    # Execute order:
    # 1. Check existing CancellationRecord -> None
    # 2. evaluate_cancellation -> Appointment
    # 3. load appointment FOR UPDATE -> Appointment
    # 4. update(AppointmentService) -> dummy
    db.execute = AsyncMock(
        side_effect=[
            _scalar_res(None),
            _scalar_res(appt),
            _scalar_res(appt),
            MagicMock(),
        ]
    )

    mock_credit_tx = MagicMock(id=uuid.uuid4())
    user = _user(["appointments.write"], org_id=org_id)

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=policy)):
        with patch.object(WalletService, "credit_wallet", AsyncMock(return_value=mock_credit_tx)) as mock_credit:
            rec = await CancellationService.process_cancellation(
                db=db,
                organization_id=org_id,
                appointment_id=appt.id,
                initiated_by="customer",
                reason="Rescheduling travel",
                user=user,
                as_of=now,
            )

    assert rec.outcome == "wallet_credit"
    assert rec.credited_amount == Decimal("1200.00")
    assert rec.forfeited_amount == Decimal("0.00")
    assert rec.wallet_tx_id == mock_credit_tx.id
    assert appt.status == "cancelled"
    assert mock_credit.await_args.kwargs["tx_type"] == "credit_advance_carry"
    assert mock_credit.await_args.kwargs["auto_commit"] is False
    assert mock_credit.await_args.kwargs["idempotency_key"] == f"cancel_credit:{appt.id}"
    db.commit.assert_awaited_once()

    # Second call finds existing CancellationRecord -> returns immediately without touching wallet
    existing = CancellationRecord(
        id=rec.id,
        organization_id=org_id,
        branch_id=branch_id,
        appointment_id=appt.id,
        customer_id=cust_id,
        initiated_by="customer",
        hours_before_start=Decimal("36.00"),
        outcome="wallet_credit",
        advance_paid_amount=Decimal("1200.00"),
        credited_amount=Decimal("1200.00"),
        refunded_amount=Decimal("0.00"),
        forfeited_amount=Decimal("0.00"),
        wallet_tx_id=mock_credit_tx.id,
        force_majeure_override=False,
        reason="Rescheduling travel",
        created_at=now,
    )
    existing.customer = appt.customer
    db2 = _make_mock_db()
    db2.execute = AsyncMock(return_value=_scalar_res(existing))

    with patch.object(WalletService, "credit_wallet", AsyncMock()) as mock_credit_again:
        rec2 = await CancellationService.process_cancellation(
            db=db2,
            organization_id=org_id,
            appointment_id=appt.id,
            initiated_by="customer",
            reason="Duplicate click",
            user=user,
            as_of=now,
        )

    assert rec2.id == existing.id
    mock_credit_again.assert_not_awaited()


# ============================================================================
# 3. WALLET SERVICE: FEFO DEBIT, EXPIRY, EXTENSIONS & LIABILITY TESTS
# ============================================================================


@pytest.mark.asyncio
async def test_debit_wallet_fefo_consumes_earliest_expiry_first_and_prevents_overspend():
    org_id, cust_id = uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    wallet = Wallet(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        cached_balance=Decimal("800.00"),
        currency="INR",
        version=2,
    )

    lot_early = WalletTransaction(
        id=uuid.uuid4(),
        wallet_id=wallet.id,
        organization_id=org_id,
        customer_id=cust_id,
        tx_type="credit_advance_carry",
        amount=Decimal("300.00"),
        remaining_amount=Decimal("300.00"),
        expires_at=now + timedelta(days=5),
        created_at=now - timedelta(days=10),
    )
    lot_later = WalletTransaction(
        id=uuid.uuid4(),
        wallet_id=wallet.id,
        organization_id=org_id,
        customer_id=cust_id,
        tx_type="credit_goodwill",
        amount=Decimal("500.00"),
        remaining_amount=Decimal("500.00"),
        expires_at=now + timedelta(days=60),
        created_at=now - timedelta(days=20),
    )

    db = _make_mock_db()
    # get_or_create_wallet -> wallet; open lots FEFO -> [lot_early, lot_later]
    db.execute = AsyncMock(
        side_effect=[
            _scalar_res(wallet),
            _list_res([lot_early, lot_later]),
        ]
    )

    debit_tx = await WalletService.debit_wallet_fefo(
        db=db,
        organization_id=org_id,
        customer_id=cust_id,
        amount=Decimal("450.00"),
        reason="Applied to booking #123",
        as_of=now,
        auto_commit=False,
    )

    # First lot exhausted completely (300), second lot partially debited (150 left -> 350 remaining)
    assert lot_early.remaining_amount == Decimal("0.00")
    assert lot_later.remaining_amount == Decimal("350.00")
    assert debit_tx.amount == Decimal("-450.00")
    assert wallet.cached_balance == Decimal("350.00")
    assert len(debit_tx.lot_allocations) == 2
    assert debit_tx.lot_allocations[0]["lot_id"] == str(lot_early.id)
    assert debit_tx.lot_allocations[0]["amount_consumed"] == "300.00"
    assert debit_tx.lot_allocations[1]["lot_id"] == str(lot_later.id)
    assert debit_tx.lot_allocations[1]["amount_consumed"] == "150.00"
    db.flush.assert_awaited()
    db.commit.assert_not_awaited()

    # Attempting to overspend remaining 350 with 400 raises INSUFFICIENT_WALLET_BALANCE
    db_over = _make_mock_db()
    db_over.execute = AsyncMock(
        side_effect=[
            _scalar_res(wallet),
            _list_res([lot_later]),
        ]
    )
    with pytest.raises(AppException) as exc:
        await WalletService.debit_wallet_fefo(
            db=db_over,
            organization_id=org_id,
            customer_id=cust_id,
            amount=Decimal("400.00"),
            reason="Overspend attempt",
            allow_partial=False,
            as_of=now,
        )
    assert exc.value.code == "INSUFFICIENT_WALLET_BALANCE"


@pytest.mark.asyncio
async def test_extend_credit_lot_reversal_and_reissue_and_validation():
    org_id, cust_id = uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    user = _user(["wallet.extend"], org_id=org_id)
    wallet = Wallet(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        cached_balance=Decimal("400.00"),
        currency="INR",
        version=3,
    )
    lot = WalletTransaction(
        id=uuid.uuid4(),
        wallet_id=wallet.id,
        organization_id=org_id,
        customer_id=cust_id,
        tx_type="credit_advance_carry",
        amount=Decimal("600.00"),
        remaining_amount=Decimal("400.00"),
        expires_at=now + timedelta(days=3),
    )

    # Reject past date
    db_bad = _make_mock_db()
    with pytest.raises(AppException) as exc_past:
        await WalletService.extend_credit_lot(
            db=db_bad,
            organization_id=org_id,
            lot_id=lot.id,
            new_expires_at=now - timedelta(days=1),
            reason="Past",
            user=user,
            as_of=now,
        )
    assert exc_past.value.code == "INVALID_EXPIRY_DATE"

    # Reject exceeding max_extension_days
    with pytest.raises(AppException) as exc_max:
        await WalletService.extend_credit_lot(
            db=db_bad,
            organization_id=org_id,
            lot_id=lot.id,
            new_expires_at=now + timedelta(days=200),
            reason="Too long",
            user=user,
            max_extension_days=180,
            as_of=now,
        )
    assert exc_max.value.code == "EXTENSION_LIMIT_EXCEEDED"

    # Valid extension creates paired reversal (-400) + extension (+400), keeping cached_balance == 400.00
    db = _make_mock_db()
    db.execute = AsyncMock(
        side_effect=[
            _scalar_res(lot),
            _scalar_res(wallet),
        ]
    )

    new_exp = now + timedelta(days=45)
    ext_tx = await WalletService.extend_credit_lot(
        db=db,
        organization_id=org_id,
        lot_id=lot.id,
        new_expires_at=new_exp,
        reason="VIP customer retention",
        user=user,
        max_extension_days=180,
        as_of=now,
    )

    assert lot.remaining_amount == Decimal("0.00")
    assert wallet.cached_balance == Decimal("400.00")  # Net zero change!
    assert db.add.call_count == 2
    added_txs = [call.args[0] for call in db.add.call_args_list]
    reversal_tx, issued_tx = added_txs[0], added_txs[1]

    assert reversal_tx.tx_type == "reversal"
    assert reversal_tx.amount == Decimal("-400.00")
    assert reversal_tx.source_tx_id == lot.id
    assert issued_tx.tx_type == "extension"
    assert issued_tx.amount == Decimal("400.00")
    assert issued_tx.remaining_amount == Decimal("400.00")
    assert issued_tx.expires_at == new_exp
    assert reversal_tx.amount + issued_tx.amount == Decimal("0.00")
    assert ext_tx is issued_tx


@pytest.mark.asyncio
async def test_expire_due_lots_idempotent_and_liability_buckets():
    org_id, cust_id = uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    wallet = Wallet(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_id,
        cached_balance=Decimal("750.00"),
        currency="INR",
        version=1,
    )
    due_lot = WalletTransaction(
        id=uuid.uuid4(),
        wallet_id=wallet.id,
        organization_id=org_id,
        customer_id=cust_id,
        tx_type="credit_advance_carry",
        amount=Decimal("500.00"),
        remaining_amount=Decimal("250.00"),  # Only 250 unspent!
        expires_at=now - timedelta(hours=2),
    )

    # First run expires 250.00
    db = _make_mock_db()
    db.execute = AsyncMock(
        side_effect=[
            _list_res([due_lot]),
            _scalar_res(wallet),
        ]
    )
    res1 = await WalletService.expire_due_lots(db=db, organization_id=org_id, as_of=now)
    assert res1["expired_lots_count"] == 1
    assert res1["expired_total_amount"] == Decimal("250.00")
    assert due_lot.remaining_amount == Decimal("0.00")
    assert wallet.cached_balance == Decimal("500.00")

    # Second run finds nothing to expire -> idempotent
    db2 = _make_mock_db()
    db2.execute = AsyncMock(return_value=_list_res([]))
    res2 = await WalletService.expire_due_lots(db=db2, organization_id=org_id, as_of=now)
    assert res2["expired_lots_count"] == 0
    assert res2["expired_total_amount"] == Decimal("0.00")

    # Liability report verifies buckets and ledger parity
    active_lot_5d = WalletTransaction(
        id=uuid.uuid4(),
        wallet_id=wallet.id,
        organization_id=org_id,
        customer_id=cust_id,
        tx_type="credit_advance_carry",
        amount=Decimal("500.00"),
        remaining_amount=Decimal("500.00"),
        expires_at=now + timedelta(days=5),
    )
    cust = Customer(id=cust_id, organization_id=org_id, full_name="Ananya Roy", phone_e164="+919876543210")
    db_rep = _make_mock_db()
    db_rep.execute = AsyncMock(
        side_effect=[
            _list_res([wallet]),
            _scalar_res(Decimal("500.00")),
            _list_res([(active_lot_5d, cust)]),
        ]
    )
    rep = await WalletService.get_liability_report(db=db_rep, organization_id=org_id, expiring_within_days=14, as_of=now)
    assert rep.total_outstanding_liability == Decimal("500.00")
    assert rep.expiring_within_14_days == Decimal("500.00")
    assert rep.cache_matches_ledger is True
    assert len(rep.expiring_lots) == 1
    assert rep.buckets[0].bucket == "0-7 days"
    assert rep.buckets[0].total_amount == Decimal("500.00")


# ============================================================================
# 4. API & RBAC ENFORCEMENT TESTS
# ============================================================================


def test_wallet_and_cancellation_endpoints_rbac_and_public_eligibility():
    app = create_app()
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()

    # 1. Missing permissions -> 403 Forbidden
    unauth_user = _user(perms=["appointments.read"], org_id=org_id)
    app.dependency_overrides[get_current_user] = lambda: unauth_user
    app.dependency_overrides[get_db] = lambda: _make_mock_db()

    client = TestClient(app)
    assert client.get("/api/v1/wallets/liability").status_code == status.HTTP_403_FORBIDDEN
    assert client.post(f"/api/v1/wallets/customer/{cust_id}/adjust", json={"amount": "100", "direction": "credit", "reason": "test"}).status_code == status.HTTP_403_FORBIDDEN
    assert client.post(f"/api/v1/wallets/lots/{uuid.uuid4()}/extend", json={"new_expires_at": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat(), "reason": "extend"}).status_code == status.HTTP_403_FORBIDDEN
    assert client.put("/api/v1/cancellations/policy", json=_policy_default().model_dump(mode="json")).status_code == status.HTTP_403_FORBIDDEN

    # 2. Authorized access -> 200 OK
    admin_user = _user(perms=["wallet.read", "wallet.adjust", "wallet.extend", "settings.manage", "appointments.read"], org_id=org_id)
    app.dependency_overrides[get_current_user] = lambda: admin_user

    mock_report = WalletLiabilityReport(
        total_wallets_with_balance=1,
        total_outstanding_liability=Decimal("500.00"),
        expiring_within_14_days=Decimal("200.00"),
        ledger_sum=Decimal("500.00"),
        cache_matches_ledger=True,
        buckets=[],
        expiring_lots=[],
    )
    with patch.object(WalletService, "get_liability_report", AsyncMock(return_value=mock_report)):
        res = client.get("/api/v1/wallets/liability")
    assert res.status_code == status.HTTP_200_OK
    assert res.json()["total_outstanding_liability"] == "500.00"

    # 3. Public wallet eligibility lookup for checkout flow
    branch = Branch(id=branch_id, organization_id=org_id, name="Park Street", is_active=True)
    cust = Customer(id=cust_id, organization_id=org_id, full_name="Meera", phone_e164="+919876543210")
    pub_db = _make_mock_db()
    pub_db.execute = AsyncMock(side_effect=[_scalar_res(branch), _scalar_res(cust)])
    app.dependency_overrides[get_db] = lambda: pub_db

    with patch.object(CancellationService, "get_policy", AsyncMock(return_value=_policy_default())):
        with patch.object(WalletService, "get_available_balance", AsyncMock(return_value=Decimal("450.00"))):
            pub_res = client.get(f"/api/v1/wallets/public/eligibility?branch_id={branch_id}&phone=9876543210")

    assert pub_res.status_code == status.HTTP_200_OK
    data = pub_res.json()
    assert data["customer_found"] is True
    assert data["available_balance"] == "450.00"
    assert data["wallet_auto_apply"] is True

    app.dependency_overrides.clear()
