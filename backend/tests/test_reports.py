"""Unit & Integration Tests for Step 27: Dashboard Metrics, Revenue Definitions & Reports."""

from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.audit import AuditLog
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.reporting_service import (
    ReportingService,
    _csv_safe,
    _delta_pct,
    _local_dates_to_utc_bounds,
    _pct,
)


def _user(perms=None, org_id=None, branch_id=None, role="owner", user_id=None) -> UserSummary:
    perm_list = list(perms) if perms is not None else ["*"]
    return UserSummary(
        id=user_id or uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email=f"{role}@salon360.test",
        full_name=f"{role.title()} User",
        roles=[RoleBranchAssignment(role=role, branch_id=branch_id, permissions=perm_list)],
        permissions=perm_list,
        is_active=True,
    )


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _scalar_res(val):
    res = MagicMock()
    res.scalar.return_value = val
    res.scalar_one_or_none.return_value = val
    res.scalar_one.return_value = val
    scalars = MagicMock()
    scalars.all.return_value = [val] if val is not None else []
    res.scalars.return_value = scalars
    return res


def _one_res(row):
    res = MagicMock()
    res.one.return_value = row
    return res


def _rows_res(rows):
    res = MagicMock()
    res.all.return_value = list(rows)
    scalars = MagicMock()
    scalars.all.return_value = list(rows)
    res.scalars.return_value = scalars
    return res


# ============================================================================
# 1. FORMULA ACCURACY, TIMEZONE BOUNDARIES & SECURITY HELPERS
# ============================================================================


def test_local_date_to_utc_timezone_boundary():
    tz_name, start_utc, end_utc = _local_dates_to_utc_bounds(
        date(2026, 11, 1), date(2026, 11, 1), "Asia/Kolkata"
    )
    assert tz_name == "Asia/Kolkata"
    # 2026-11-01 00:00:00 IST == 2026-10-31 18:30:00 UTC
    assert start_utc == datetime(2026, 10, 31, 18, 30, 0, tzinfo=timezone.utc)
    # 2026-11-02 00:00:00 IST == 2026-11-01 18:30:00 UTC (half-open end)
    assert end_utc == datetime(2026, 11, 1, 18, 30, 0, tzinfo=timezone.utc)


def test_revenue_definitions_separation_and_rounding():
    summary = ReportingService.build_revenue_summary(
        active_booked_revenue=Decimal("12500.00"),
        cancelled_noshow_booked_value=Decimal("1500.00"),
        expired_hold_value=Decimal("900.00"),
        recognized_revenue=Decimal("8400.00"),
        recognized_subtotal=Decimal("8000.00"),
        recognized_discount_total=Decimal("800.00"),
        recognized_surge_total=Decimal("200.00"),
        recognized_tax_total=Decimal("1000.00"),
        completed_count=3,
        gross_collected_payments=Decimal("7600.00"),
        refunds_processed=Decimal("600.00"),
        wallet_applied_completed=Decimal("500.00"),
        completed_unpaid_balance_due=Decimal("900.00"),
        upcoming_balance_due=Decimal("3200.00"),
        advance_collected=Decimal("2100.00"),
        pending_deposit_amount=Decimal("400.00"),
    )
    assert summary.active_booked_revenue == Decimal("12500.00")
    assert summary.expired_hold_value == Decimal("900.00")
    assert summary.recognized_revenue == Decimal("8400.00")
    assert summary.recognized_net_of_tax == Decimal("7400.00")
    assert summary.average_completed_ticket == Decimal("2800.00")
    assert summary.net_cash_collections == Decimal("7000.00")
    assert summary.wallet_applied_completed == Decimal("500.00")
    assert summary.completed_unpaid_balance_due == Decimal("900.00")
    assert summary.upcoming_balance_due == Decimal("3200.00")


def test_zero_denominator_and_csv_injection_guards():
    empty_summary = ReportingService.build_revenue_summary(
        active_booked_revenue=0,
        cancelled_noshow_booked_value=0,
        expired_hold_value=0,
        recognized_revenue=0,
        recognized_subtotal=0,
        recognized_discount_total=0,
        recognized_surge_total=0,
        recognized_tax_total=0,
        completed_count=0,
        gross_collected_payments=0,
        refunds_processed=0,
        wallet_applied_completed=0,
        completed_unpaid_balance_due=0,
        upcoming_balance_due=0,
        advance_collected=0,
        pending_deposit_amount=0,
    )
    assert empty_summary.average_completed_ticket == Decimal("0.00")
    assert _pct(5, 0) == 0.0
    assert _delta_pct(Decimal("0.00"), Decimal("0.00")) is None
    assert _delta_pct(Decimal("100.00"), Decimal("0.00")) == 100.0
    assert _delta_pct(Decimal("150.00"), Decimal("100.00")) == 50.0
    assert _csv_safe("=HYPERLINK(\"http://evil\")").startswith("'=")
    assert _csv_safe("+1+1").startswith("'+")
    assert _csv_safe("Normal Haircut") == "Normal Haircut"


# ============================================================================
# 2. BRANCH ISOLATION & PERMISSION ENFORCEMENT
# ============================================================================


def test_branch_scope_rbac_restrictions():
    org_id = uuid.uuid4()
    b1, b2 = uuid.uuid4(), uuid.uuid4()

    owner = _user(perms=["*"], org_id=org_id, role="owner")
    is_org_wide, branches = ReportingService.resolve_user_branch_access(owner, "reports.view", b2)
    assert is_org_wide is True and branches == []

    branch_mgr = _user(
        perms=["reports.view", "reports.finance"],
        org_id=org_id,
        branch_id=b1,
        role="branch_manager",
    )
    is_org_wide, branches = ReportingService.resolve_user_branch_access(
        branch_mgr, "reports.view", b1
    )
    assert is_org_wide is False and branches == [b1]

    with pytest.raises(AppException) as exc:
        ReportingService.resolve_user_branch_access(branch_mgr, "reports.view", b2)
    assert exc.value.status_code == 403

    receptionist = _user(perms=["appointments.read"], org_id=org_id, branch_id=b1, role="receptionist")
    with pytest.raises(AppException) as exc2:
        ReportingService.resolve_user_branch_access(receptionist, "reports.view")
    assert exc2.value.status_code == 403


# ============================================================================
# 3. API ENDPOINTS INTEGRATION TESTS
# ============================================================================


def test_reports_require_auth_and_permissions():
    test_app = create_app()
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_db] = lambda: mock_db
    client = TestClient(test_app)
    res_unauth = client.get("/api/v1/reports/overview")
    assert res_unauth.status_code == 401

    view_only_user = _user(perms=["reports.view"], role="analyst")
    test_app.dependency_overrides[get_current_user] = lambda: view_only_user
    try:
        # Finance endpoint requires reports.finance
        res_fin = client.get("/api/v1/reports/finance")
        assert res_fin.status_code == 403
        res_wal = client.get("/api/v1/reports/wallet-liability")
        assert res_wal.status_code == 403
        res_exp = client.get("/api/v1/reports/export")
        assert res_exp.status_code == 403
    finally:
        test_app.dependency_overrides.clear()


def test_reports_overview_and_invalid_date_range():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    owner = _user(perms=["*"], org_id=org_id, role="owner")
    branch_obj = SimpleNamespace(
        id=branch_id,
        organization_id=org_id,
        name="Andheri Flagship",
        code="AND01",
        timezone="Asia/Kolkata",
    )
    org_obj = SimpleNamespace(id=org_id, timezone="Asia/Kolkata")

    curr_appt_row = SimpleNamespace(
        total_valid=10,
        pending_payment=1,
        confirmed=2,
        checked_in=1,
        in_service=0,
        completed=5,
        cancelled=1,
        no_show=0,
        expired=2,
        active_booked_rev=Decimal("11000.00"),
        lost_booked_rev=Decimal("1200.00"),
        expired_hold_val=Decimal("1800.00"),
        recognized_rev=Decimal("7500.00"),
        recognized_sub=Decimal("7200.00"),
        recognized_disc=Decimal("500.00"),
        recognized_surge=Decimal("100.00"),
        recognized_tax=Decimal("700.00"),
        wallet_applied=Decimal("500.00"),
        completed_ar=Decimal("400.00"),
        upcoming_due=Decimal("2500.00"),
    )
    curr_pay_row = SimpleNamespace(
        gross_collected=Decimal("7100.00"),
        advance_collected=Decimal("2000.00"),
    )
    prev_appt_row = SimpleNamespace(
        total_valid=8,
        pending_payment=0,
        confirmed=2,
        checked_in=0,
        in_service=0,
        completed=4,
        cancelled=1,
        no_show=1,
        expired=0,
        active_booked_rev=Decimal("8000.00"),
        lost_booked_rev=Decimal("1000.00"),
        expired_hold_val=Decimal("0.00"),
        recognized_rev=Decimal("5000.00"),
        recognized_sub=Decimal("4800.00"),
        recognized_disc=Decimal("200.00"),
        recognized_surge=Decimal("0.00"),
        recognized_tax=Decimal("400.00"),
        wallet_applied=Decimal("0.00"),
        completed_ar=Decimal("0.00"),
        upcoming_due=Decimal("1000.00"),
    )
    prev_pay_row = SimpleNamespace(
        gross_collected=Decimal("5000.00"),
        advance_collected=Decimal("1000.00"),
    )

    mock_db = _make_mock_db()
    mock_db.execute.side_effect = [
        _scalar_res(org_obj),
        _scalar_res(branch_obj),
        # Current window
        _one_res(curr_appt_row),
        _one_res(curr_pay_row),
        _scalar_res(Decimal("600.00")),  # pending deposit
        _scalar_res(Decimal("300.00")),  # refunds
        # Prev window
        _one_res(prev_appt_row),
        _one_res(prev_pay_row),
        _scalar_res(Decimal("0.00")),
        _scalar_res(Decimal("0.00")),
        # Sources
        _rows_res(
            [
                SimpleNamespace(
                    source="online",
                    cnt=6,
                    completed=3,
                    lost=1,
                    recognized=Decimal("4500.00"),
                ),
                SimpleNamespace(
                    source="dashboard",
                    cnt=4,
                    completed=2,
                    lost=0,
                    recognized=Decimal("3000.00"),
                ),
            ]
        ),
        # Daily trend (appt, pay, ref)
        _rows_res(
            [
                SimpleNamespace(
                    d=date(2026, 11, 10),
                    total=5,
                    completed=3,
                    lost=1,
                    active_booked=Decimal("6000.00"),
                    recognized=Decimal("4500.00"),
                )
            ]
        ),
        _rows_res([SimpleNamespace(d=date(2026, 11, 10), collected=Decimal("4000.00"))]),
        _rows_res([SimpleNamespace(d=date(2026, 11, 10), refunded=Decimal("300.00"))]),
    ]

    test_app = create_app()
    test_app.dependency_overrides[get_current_user] = lambda: owner
    test_app.dependency_overrides[get_db] = lambda: mock_db
    client = TestClient(test_app)
    try:
        res = client.get(
            f"/api/v1/reports/overview?from_date=2026-11-10&to_date=2026-11-11&branch_id={branch_id}"
        )
        assert res.status_code == 200
        body = res.json()
        assert body["boundary"]["timezone"] == "Asia/Kolkata"
        assert Decimal(body["revenue"]["active_booked_revenue"]) == Decimal("11000.00")
        assert Decimal(body["revenue"]["expired_hold_value"]) == Decimal("1800.00")
        assert Decimal(body["revenue"]["recognized_revenue"]) == Decimal("7500.00")
        assert Decimal(body["revenue"]["net_cash_collections"]) == Decimal("6800.00")
        assert Decimal(body["revenue"]["wallet_applied_completed"]) == Decimal("500.00")
        assert Decimal(body["revenue"]["completed_unpaid_balance_due"]) == Decimal("400.00")
        assert Decimal(body["revenue"]["upcoming_balance_due"]) == Decimal("2500.00")
        assert body["appointments"]["completion_rate_pct"] == 50.0
        assert body["comparison"]["recognized_revenue_delta_pct"] == 50.0
        assert len(body["daily_trend"]) == 2
        assert Decimal(body["daily_trend"][0]["refunded_cash"]) == Decimal("300.00")

        # Invalid range check
        mock_db.execute.side_effect = [_scalar_res(org_obj), _scalar_res(branch_obj)]
        bad = client.get(
            f"/api/v1/reports/overview?from_date=2026-11-15&to_date=2026-11-10&branch_id={branch_id}"
        )
        assert bad.status_code == 400
    finally:
        test_app.dependency_overrides.clear()


def test_finance_wallet_cancellations_services_customers_and_export():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    owner = _user(perms=["*"], org_id=org_id, role="owner")
    org_obj = SimpleNamespace(id=org_id, timezone="Asia/Kolkata")
    branch_obj = SimpleNamespace(
        id=branch_id, organization_id=org_id, name="Bandra Studio", code="BND", timezone="Asia/Kolkata"
    )

    mock_db = _make_mock_db()
    test_app = create_app()
    test_app.dependency_overrides[get_current_user] = lambda: owner
    test_app.dependency_overrides[get_db] = lambda: mock_db
    client = TestClient(test_app)

    try:
        # 1. Wallet Liability endpoint
        wallet_id, cust_id = uuid.uuid4(), uuid.uuid4()
        w_obj = SimpleNamespace(
            id=wallet_id,
            customer_id=cust_id,
            cached_balance=Decimal("1250.00"),
            currency="INR",
            updated_at=datetime.now(timezone.utc),
        )
        mock_db.execute.side_effect = [
            _scalar_res(org_obj),
            _scalar_res(branch_obj),
            _one_res(
                SimpleNamespace(total_liability=Decimal("1250.00"), total_wallets=4, funded_wallets=2)
            ),
            _one_res(
                SimpleNamespace(
                    open_lots=Decimal("1250.00"),
                    exp_14d=Decimal("300.00"),
                    exp_30d=Decimal("700.00"),
                )
            ),
            _one_res(
                SimpleNamespace(
                    credits_issued=Decimal("1500.00"),
                    redeemed=Decimal("250.00"),
                    expired=Decimal("0.00"),
                    manual_net=Decimal("0.00"),
                )
            ),
            _rows_res([(w_obj, "Aarav Mehta", "+919820000001")]),
        ]
        res_wal = client.get(
            f"/api/v1/reports/wallet-liability?from_date=2026-11-01&to_date=2026-11-30&branch_id={branch_id}"
        )
        assert res_wal.status_code == 200
        wal_data = res_wal.json()
        assert Decimal(wal_data["total_outstanding_liability"]) == Decimal("1250.00")
        assert Decimal(wal_data["audit_discrepancy"]) == Decimal("0.00")
        assert Decimal(wal_data["period_flows"]["net_period_change"]) == Decimal("1250.00")

        # 2. Cancellations endpoint
        rec_obj = SimpleNamespace(
            id=uuid.uuid4(),
            appointment_id=uuid.uuid4(),
            branch_id=branch_id,
            initiated_by="customer",
            outcome="wallet_credit",
            hours_before_start=Decimal("18.50"),
            advance_paid_amount=Decimal("500.00"),
            forfeited_amount=Decimal("0.00"),
            credited_amount=Decimal("500.00"),
            refunded_amount=Decimal("0.00"),
            force_majeure_override=False,
            reason="Rescheduling trip",
            created_at=datetime.now(timezone.utc),
        )
        mock_db.execute.side_effect = [
            _scalar_res(org_obj),
            _scalar_res(branch_obj),
            _one_res(
                SimpleNamespace(
                    valid=20,
                    cancelled=2,
                    no_show=1,
                    lost_value=Decimal("3500.00"),
                )
            ),
            _rows_res(
                [
                    SimpleNamespace(
                        outcome="wallet_credit",
                        cnt=2,
                        adv=Decimal("1000.00"),
                        forfeited=Decimal("0.00"),
                        credited=Decimal("1000.00"),
                        refunded=Decimal("0.00"),
                    )
                ]
            ),
            _rows_res(
                [
                    SimpleNamespace(
                        initiated_by="customer",
                        cnt=2,
                        forfeited=Decimal("0.00"),
                        credited=Decimal("1000.00"),
                        refunded=Decimal("0.00"),
                    )
                ]
            ),
            _scalar_res(0),
            _rows_res([(rec_obj, "Neha Kapoor")]),
        ]
        res_canc = client.get(
            f"/api/v1/reports/cancellations?from_date=2026-11-01&to_date=2026-11-30&branch_id={branch_id}"
        )
        assert res_canc.status_code == 200
        canc_data = res_canc.json()
        assert canc_data["cancellation_rate_pct"] == 10.0
        assert canc_data["noshow_rate_pct"] == 5.0
        assert Decimal(canc_data["total_credited_to_wallet"]) == Decimal("1000.00")

        # 3. Services CSV Export with CSV-injection escaping + AuditLog
        srv_id = uuid.uuid4()
        mock_db.execute.side_effect = [
            _scalar_res(org_obj),
            _scalar_res(branch_obj),
            _rows_res(
                [
                    SimpleNamespace(
                        service_id=srv_id,
                        service_name="=CMD|Hair Spa",
                        category_name="Hair",
                        booked_lines=5,
                        completed_lines=4,
                        lost_lines=1,
                        recognized_revenue=Decimal("4000.00"),
                        avg_duration=45.0,
                    )
                ]
            ),
        ]
        res_exp = client.get(
            f"/api/v1/reports/export?report_type=services&from_date=2026-11-01&to_date=2026-11-30&branch_id={branch_id}"
        )
        assert res_exp.status_code == 200
        assert "'=CMD|Hair Spa" in res_exp.text
        assert mock_db.add.called
        audit_added = mock_db.add.call_args[0][0]
        assert isinstance(audit_added, AuditLog)
        assert audit_added.action == "report.exported"
    finally:
        test_app.dependency_overrides.clear()
