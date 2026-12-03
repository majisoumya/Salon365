"""Unit & Integration Tests for Step 26: Staff Commission Rules, Accruals, Reversals, Adjustments & Performance."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.commission import CommissionRule, StaffCommission
from app.models.staff import Staff, StaffSchedule
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.commission import (
    CommissionAdjustmentRequest,
    CommissionRuleCreate,
    CommissionStatusUpdateRequest,
)
from app.services.commission_service import CommissionService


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
    res.scalars.return_value = scalars
    return res


def _list_res(items):
    res = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = list(items)
    res.scalars.return_value = scalars
    res.all.return_value = list(items)
    return res


def _user(perms=None, org_id=None, branch_id=None, role="owner", user_id=None) -> UserSummary:
    return UserSummary(
        id=user_id or uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email=f"{role}@salon360.test",
        full_name=f"{role.title()} User",
        roles=[RoleBranchAssignment(role=role, branch_id=branch_id, permissions=list(perms or ["*"]))],
        permissions=list(perms or ["*"]),
        is_active=True,
    )


# ============================================================================
# 1. RULE PRECEDENCE, DISCOUNT & WALLET MATH & SETTLEMENT ELIGIBILITY
# ============================================================================


@pytest.mark.asyncio
async def test_commission_precedence_discount_wallet_and_settlement_accrual():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    staff_a, srv_1 = uuid.uuid4(), uuid.uuid4()
    now_utc = datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc)

    # Generic branch rule (10%) vs specific staff+service rule (25% after discount, keep wallet)
    rule_branch = CommissionRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Branch Default 10%",
        rule_type="percent_of_service",
        rate_or_amount=Decimal("10.00"),
        applies_after_discount=True,
        exclude_wallet_portion=False,
        is_active=True,
        created_at=now_utc - timedelta(days=5),
    )
    rule_specific = CommissionRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        staff_id=staff_a,
        service_id=srv_1,
        name="Senior Keratin 25%",
        rule_type="percent_of_service",
        rate_or_amount=Decimal("25.00"),
        applies_after_discount=True,
        exclude_wallet_portion=False,
        is_active=True,
        created_at=now_utc - timedelta(days=2),
    )

    line_1 = DBAppointmentService(
        id=uuid.uuid4(),
        branch_service_id=uuid.uuid4(),
        service_id=srv_1,
        staff_id=staff_a,
        starts_at=now_utc,
        ends_at=now_utc + timedelta(minutes=60),
        occupied=None,
        price=Decimal("2000.00"),
        duration_min=60,
        status="completed",
    )
    appt_unsettled = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="completed",
        subtotal=Decimal("2000.00"),
        discount_total=Decimal("200.00"),  # Net 1800
        wallet_applied=Decimal("300.00"),  # Wallet credit counts toward stylist commission (exclude_wallet=False)
        grand_total=Decimal("1800.00"),
        balance_due=Decimal("500.00"),     # Still unsettled -> blocked!
        completed_at=now_utc,
        services=[line_1],
    )
    staff_row = Staff(id=staff_a, organization_id=org_id, branch_id=branch_id, display_name="Asha")

    # Unsettled visit defers accrual
    db_wait = _make_mock_db()
    db_wait.execute = AsyncMock(side_effect=[_scalar_res(appt_unsettled)])
    with patch(
        "app.services.commission_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"commissions.enabled": True, "commissions.require_payment_settled": True}),
    ):
        none_yet = await CommissionService.accrue_for_appointment(db=db_wait, organization_id=org_id, appointment_id=appt_unsettled.id)
    assert none_yet == []

    # Settle balance -> chooses staff+service 25% rule on (2000 - 200) = 1800 -> Rs.450.00
    appt_unsettled.balance_due = Decimal("0.00")
    db_acc = _make_mock_db()
    db_acc.execute = AsyncMock(
        side_effect=[_scalar_res(appt_unsettled), _list_res([rule_branch, rule_specific]), _scalar_res(None), _scalar_res(staff_row)]
    )
    with patch(
        "app.services.commission_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"commissions.enabled": True, "commissions.require_payment_settled": True}),
    ):
        accrued = await CommissionService.accrue_for_appointment(db=db_acc, organization_id=org_id, appointment_id=appt_unsettled.id)

    assert len(accrued) == 1
    c = accrued[0]
    assert c.rule_id == rule_specific.id
    assert c.gross_service_amount == Decimal("2000.00")
    assert c.discount_share == Decimal("200.00")
    assert c.wallet_share == Decimal("300.00")
    assert c.eligible_base_amount == Decimal("1800.00")
    assert c.commission_amount == Decimal("450.00")

    # If rule had exclude_wallet_portion=True, eligible base reduces further to 1800 - 300 = 1500
    rule_specific.exclude_wallet_portion = True
    base2, comm2 = CommissionService.calculate_line_commission(
        rule=rule_specific,
        gross_price=Decimal("2000.00"),
        discount_share=Decimal("200.00"),
        wallet_share=Decimal("300.00"),
    )
    assert base2 == Decimal("1500.00")
    assert comm2 == Decimal("375.00")


# ============================================================================
# 2. REVERSALS (PARTIAL/FULL REFUNDS), MANUAL ADJUSTMENTS & PAYOUT WORKFLOW
# ============================================================================


@pytest.mark.asyncio
async def test_commission_reversals_adjustments_and_status_workflow():
    org_id, branch_id, staff_id, appt_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    manager = _user(perms=["commissions.manage", "commissions.view"], org_id=org_id, branch_id=branch_id, role="branch_manager")
    staff_row = Staff(id=staff_id, organization_id=org_id, branch_id=branch_id, display_name="Rohan")

    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="completed",
        grand_total=Decimal("1000.00"),
    )
    orig_accrual = StaffCommission(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        staff_id=staff_id,
        appointment_id=appt_id,
        appointment_service_id=uuid.uuid4(),
        entry_type="accrual",
        status="approved",  # Already approved -> reversal stays negative without silently altering 200.00!
        rule_name_snapshot="20% Standard",
        rule_type_snapshot="percent_of_service",
        rate_snapshot=Decimal("20.00"),
        gross_service_amount=Decimal("1000.00"),
        discount_share=Decimal("0.00"),
        wallet_share=Decimal("0.00"),
        eligible_base_amount=Decimal("1000.00"),
        commission_amount=Decimal("200.00"),
        period_month="2026-12",
        staff=staff_row,
        created_at=datetime.now(timezone.utc),
    )

    # 2a. Partial refund (Rs.500 of 1000 = 50%) -> creates reversal entry of -Rs.100.00; original stays Rs.200.00
    db_part_rev = _make_mock_db()
    db_part_rev.execute = AsyncMock(
        side_effect=[_scalar_res(appt), _list_res([orig_accrual]), _scalar_res(None), _list_res([])]
    )
    revs = await CommissionService.reverse_for_appointment_refund(
        db=db_part_rev,
        organization_id=org_id,
        appointment_id=appt_id,
        reference_id="rfnd_part_1",
        refund_amount=Decimal("500.00"),
        reason="50% service refund",
        actor_user=manager,
    )
    assert len(revs) == 1
    assert revs[0].entry_type == "reversal"
    assert revs[0].commission_amount == Decimal("-100.00")
    assert revs[0].parent_commission_id == orig_accrual.id
    assert orig_accrual.commission_amount == Decimal("200.00")  # Historic value preserved!

    # 2b. Full remaining refund (Rs.1000) clamps to remaining reversible Rs.100.00 (never over-reverses!)
    existing_rev_model = StaffCommission(
        id=revs[0].id,
        organization_id=org_id,
        branch_id=branch_id,
        staff_id=staff_id,
        parent_commission_id=orig_accrual.id,
        entry_type="reversal",
        commission_amount=Decimal("-100.00"),
    )
    db_full_rev = _make_mock_db()
    db_full_rev.execute = AsyncMock(
        side_effect=[_scalar_res(appt), _list_res([orig_accrual]), _scalar_res(None), _list_res([existing_rev_model])]
    )
    revs2 = await CommissionService.reverse_for_appointment_refund(
        db=db_full_rev,
        organization_id=org_id,
        appointment_id=appt_id,
        reference_id="rfnd_rem_2",
        refund_amount=Decimal("1000.00"),
        reason="Remaining refund",
        actor_user=manager,
    )
    assert len(revs2) == 1
    assert revs2[0].commission_amount == Decimal("-100.00")

    # 2c. Manual adjustment appends audited adjustment entry without editing orig_accrual
    db_adj = _make_mock_db()
    db_adj.execute = AsyncMock(side_effect=[_scalar_res(staff_row), _scalar_res(orig_accrual)])
    adj = await CommissionService.create_adjustment(
        db=db_adj,
        organization_id=org_id,
        req=CommissionAdjustmentRequest(
            branch_id=branch_id,
            staff_id=staff_id,
            parent_commission_id=orig_accrual.id,
            amount=Decimal("50.00"),
            reason="Extra styling product complexity bonus",
        ),
        actor_user=manager,
    )
    assert adj.entry_type == "adjustment"
    assert adj.commission_amount == Decimal("50.00")
    assert adj.status == "accrued"

    # 2d. Status transitions: cannot pay unapproved row, approve -> pay records payout_reference
    unapp_row = StaffCommission(
        id=adj.id,
        organization_id=org_id,
        branch_id=branch_id,
        staff_id=staff_id,
        entry_type="adjustment",
        status="accrued",
        rule_name_snapshot="Manual Adjustment",
        rule_type_snapshot="manual_adjustment",
        rate_snapshot=Decimal("0.00"),
        gross_service_amount=Decimal("0.00"),
        discount_share=Decimal("0.00"),
        wallet_share=Decimal("0.00"),
        eligible_base_amount=Decimal("0.00"),
        commission_amount=Decimal("50.00"),
        period_month="2026-12",
        staff=staff_row,
        created_at=datetime.now(timezone.utc),
    )
    db_bad_pay = _make_mock_db()
    db_bad_pay.execute = AsyncMock(side_effect=[_scalar_res(unapp_row)])
    with pytest.raises(AppException) as exc_app:
        await CommissionService.update_commission_status(
            db=db_bad_pay,
            organization_id=org_id,
            commission_id=unapp_row.id,
            req=CommissionStatusUpdateRequest(status="paid"),
            actor_user=manager,
        )
    assert exc_app.value.code == "APPROVAL_REQUIRED"

    db_approve = _make_mock_db()
    db_approve.execute = AsyncMock(side_effect=[_scalar_res(unapp_row)])
    approved = await CommissionService.update_commission_status(
        db=db_approve,
        organization_id=org_id,
        commission_id=unapp_row.id,
        req=CommissionStatusUpdateRequest(status="approved"),
        actor_user=manager,
    )
    assert approved.status == "approved"

    db_pay = _make_mock_db()
    db_pay.execute = AsyncMock(side_effect=[_scalar_res(unapp_row)])
    paid = await CommissionService.update_commission_status(
        db=db_pay,
        organization_id=org_id,
        commission_id=unapp_row.id,
        req=CommissionStatusUpdateRequest(status="paid", payout_date=date(2026, 12, 31), payout_reference="NEFT-9981"),
        actor_user=manager,
    )
    assert paid.status == "paid"
    assert paid.payout_reference == "NEFT-9981"


# ============================================================================
# 3. STAFF PERFORMANCE REPORT METRICS
# ============================================================================


@pytest.mark.asyncio
async def test_staff_performance_utilisation_and_repeat_metrics():
    org_id, branch_id, staff_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    owner = _user(org_id=org_id, role="owner")
    test_day = date(2026, 12, 7)  # Monday (weekday=0)
    cust_1 = uuid.uuid4()

    staff_row = Staff(id=staff_id, organization_id=org_id, branch_id=branch_id, display_name="Neha", designation="Senior")
    appt_obj = Appointment(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_1,
        discount_total=Decimal("100.00"),
        status="completed",
        services=[],
    )
    line_comp = DBAppointmentService(
        id=uuid.uuid4(),
        appointment_id=appt_obj.id,
        branch_service_id=uuid.uuid4(),
        service_id=uuid.uuid4(),
        staff_id=staff_id,
        starts_at=datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc),
        ends_at=datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc),
        occupied=None,
        price=Decimal("1000.00"),
        duration_min=120,
        status="completed",
        appointment=appt_obj,
    )
    appt_obj.services = [line_comp]

    # Scheduled 10:00-14:00 (240m) minus 30m break = 210m? Make 4h work = 240m -> 120/240 = 50% utilisation
    sched = StaffSchedule(
        id=uuid.uuid4(),
        staff_id=staff_id,
        weekday=0,
        start_time=time(10, 0),
        end_time=time(14, 0),
        kind="work",
        valid_from=date(2026, 1, 1),
    )
    comm = StaffCommission(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        staff_id=staff_id,
        entry_type="accrual",
        status="approved",
        commission_amount=Decimal("180.00"),
    )

    db = _make_mock_db()
    db.execute = AsyncMock(
        side_effect=[
            _list_res([staff_row]),
            _list_res([line_comp]),
            _list_res([comm]),
            _list_res([sched]),
            _list_res([]),        # no approved leave
            _list_res([cust_1]),  # cust_1 visited in prior 60 days -> 100% repeat rate
        ]
    )
    metrics = await CommissionService.get_staff_performance(
        db=db, user=owner, from_date=test_day, to_date=test_day, branch_id=branch_id
    )
    assert len(metrics) == 1
    m = metrics[0]
    assert m.completed_appointments == 1
    assert m.revenue_attributed == Decimal("900.00")
    assert m.booked_minutes == 120
    assert m.scheduled_minutes == 240
    assert m.utilisation_pct == 50.0
    assert m.repeat_rate_pct == 100.0
    assert m.net_commission == Decimal("180.00")


# ============================================================================
# 4. STYLIST SELF-SCOPING & BRANCH MANAGER RBAC ENFORCEMENT
# ============================================================================


def test_commission_and_performance_rbac_permissions():
    org_id, branch_a, branch_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    stylist_user_id, stylist_staff_id, other_staff_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    stylist_user = _user(perms=["commissions.view"], org_id=org_id, branch_id=branch_a, role="stylist", user_id=stylist_user_id)
    receptionist = _user(perms=["appointments.read"], org_id=org_id, branch_id=branch_a, role="receptionist")
    mgr_a = _user(perms=["commissions.view", "commissions.manage"], org_id=org_id, branch_id=branch_a, role="branch_manager")

    own_staff = Staff(id=stylist_staff_id, organization_id=org_id, branch_id=branch_a, user_id=stylist_user_id, display_name="Stylist A")

    app = create_app()
    client = TestClient(app)

    # Receptionist lacks commissions.view -> 403
    app.dependency_overrides[get_db] = lambda: _make_mock_db()
    app.dependency_overrides[get_current_user] = lambda: receptionist
    assert client.get("/api/v1/commissions").status_code == 403
    assert client.get("/api/v1/reports/staff-performance").status_code == 403

    # Stylist trying to view another stylist's commissions -> 403; cannot create rules or approve -> 403
    db_stylist = _make_mock_db()
    db_stylist.execute = AsyncMock(side_effect=[_scalar_res(own_staff)])
    app.dependency_overrides[get_db] = lambda: db_stylist
    app.dependency_overrides[get_current_user] = lambda: stylist_user
    assert client.get(f"/api/v1/commissions?staff_id={other_staff_id}").status_code == 403
    assert client.post(
        "/api/v1/commission-rules",
        json={"name": "Self Raise", "rule_type": "percent_of_service", "rate_or_amount": 80},
    ).status_code == 403
    assert client.post(
        f"/api/v1/commissions/{uuid.uuid4()}/status",
        json={"status": "approved"},
    ).status_code == 403

    # Branch A manager cannot create an org-wide rule without branch_id -> 403
    app.dependency_overrides[get_db] = lambda: _make_mock_db()
    app.dependency_overrides[get_current_user] = lambda: mgr_a
    assert client.post(
        "/api/v1/commission-rules",
        json={"name": "Org Wide Sneak", "rule_type": "percent_of_service", "rate_or_amount": 15},
    ).status_code == 403
    assert client.post(
        "/api/v1/commission-rules",
        json={"branch_id": str(branch_b), "name": "Other Branch", "rule_type": "percent_of_service", "rate_or_amount": 15},
    ).status_code == 403
