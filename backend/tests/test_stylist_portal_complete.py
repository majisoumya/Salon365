"""Unit & Integration Tests for Stylist Portal: Isolation, Lifecycle, Payments & Notifications."""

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
from app.services.booking_service import BookingService
from app.services.payment.payment_service import PaymentService


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _stylist_user(
    org_id: uuid.UUID,
    branch_id: uuid.UUID,
    extra_permissions: list[str] | None = None,
) -> UserSummary:
    perms = ["appointments.read", "appointments.status", "commissions.view"] + (extra_permissions or [])
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="pooja@salon360.com",
        full_name="Pooja Banerjee",
        is_owner=False,
        is_active=True,
        permissions=perms,
        roles=[
            RoleBranchAssignment(
                role="stylist",
                branch_id=branch_id,
                permissions=perms,
            )
        ],
    )


def test_stylist_isolation_blocks_other_stylist_appointment():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    stylist_a_user = _stylist_user(org_id, branch_id)
    stylist_a_staff_id = uuid.uuid4()
    stylist_b_staff_id = uuid.uuid4()
    appt_id = uuid.uuid4()

    appt_b = SimpleNamespace(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        status="confirmed",
        services=[SimpleNamespace(staff_id=stylist_b_staff_id)],
    )

    db = _make_mock_db()
    res_appt = MagicMock()
    res_appt.scalar_one_or_none.return_value = appt_b
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = stylist_a_staff_id
    db.execute = AsyncMock(side_effect=[res_appt, res_staff])

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: stylist_a_user
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    # Attempt to read Stylist B's appointment -> 403
    r_get = client.get(f"/api/v1/appointments/{appt_id}")
    assert r_get.status_code == 403

    # Attempt to update Stylist B's appointment status -> 403
    db.execute = AsyncMock(side_effect=[res_appt, res_staff])
    r_patch = client.patch(
        f"/api/v1/appointments/{appt_id}/status",
        json={"status": "checked_in"},
    )
    assert r_patch.status_code == 403


def test_stylist_cannot_cancel_or_record_payment_without_permission():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    stylist = _stylist_user(org_id, branch_id)
    stylist_staff_id = uuid.uuid4()
    appt_id = uuid.uuid4()

    appt = SimpleNamespace(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        status="confirmed",
        services=[SimpleNamespace(staff_id=stylist_staff_id)],
    )

    db = _make_mock_db()
    res_appt = MagicMock()
    res_appt.scalar_one_or_none.return_value = appt
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = stylist_staff_id
    db.execute = AsyncMock(side_effect=[res_appt, res_staff])

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: stylist
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    # 1. Cancel requires appointments.write -> 403
    r_cancel = client.patch(
        f"/api/v1/appointments/{appt_id}/status",
        json={"status": "cancelled"},
    )
    assert r_cancel.status_code == 403

    # 2. Record offline payment requires payments.record -> 403
    r_pay = client.post(
        "/api/v1/payments/record-offline",
        json={
            "appointment_id": str(appt_id),
            "amount": 500,
            "method": "cash",
        },
    )
    assert r_pay.status_code == 403


def test_stylist_lifecycle_transitions_and_optional_payment_collection():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    stylist_with_pay = _stylist_user(org_id, branch_id, extra_permissions=["payments.record"])
    stylist_staff_id = uuid.uuid4()
    appt_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    appt = SimpleNamespace(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="confirmed",
        version=1,
        completed_at=None,
        services=[SimpleNamespace(staff_id=stylist_staff_id)],
    )

    def _detail_payload(status_str: str):
        return {
            "id": str(appt_id),
            "organization_id": str(org_id),
            "branch_id": str(branch_id),
            "branch_name": "Kolkata Flagship",
            "customer_id": str(appt.customer_id),
            "customer_name": "Sovan Patra",
            "customer_phone": None,
            "status": status_str,
            "source": "walk_in",
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(minutes=45)).isoformat(),
            "subtotal": "1300.00",
            "discount_total": "0.00",
            "surge_total": "0.00",
            "tax_total": "0.00",
            "grand_total": "1300.00",
            "advance_required": "0.00",
            "advance_paid": "0.00",
            "wallet_applied": "0.00",
            "balance_due": "1300.00",
            "pricing_snapshot": {},
            "cancellation_policy_snapshot": {},
            "notes": None,
            "version": appt.version,
            "services_count": 1,
            "primary_service_name": "Signature Precision Cut & Blowout",
            "primary_staff_name": "Pooja Banerjee",
            "primary_staff_id": str(stylist_staff_id),
            "cancelled_at": None,
            "cancel_reason": None,
            "completed_at": now.isoformat() if status_str == "completed" else None,
            "services": [],
            "status_history": [],
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }

    db = _make_mock_db()
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: stylist_with_pay
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    res_appt = MagicMock()
    res_appt.scalar_one_or_none.return_value = appt
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = stylist_staff_id
    res_upd = MagicMock()

    # Invalid direct jump confirmed -> completed must fail with 400
    db.execute = AsyncMock(side_effect=[res_appt, res_staff])
    r_bad = client.patch(f"/api/v1/appointments/{appt_id}/status", json={"status": "completed"})
    assert r_bad.status_code == 400

    # Valid transitions: confirmed -> checked_in -> in_service -> completed
    for next_st in ("checked_in", "in_service", "completed"):
        db.execute = AsyncMock(side_effect=[res_appt, res_staff, res_upd])
        with (
            patch("app.services.booking_service.commit_and_invalidate", AsyncMock()),
            patch.object(BookingService, "get_appointment", AsyncMock(return_value=_detail_payload(next_st))),
        ):
            r_ok = client.patch(f"/api/v1/appointments/{appt_id}/status", json={"status": next_st})
            assert r_ok.status_code == 200
            assert r_ok.json()["status"] == next_st

    # Authorized payment collection succeeds
    fake_payment = {
        "id": str(uuid.uuid4()),
        "organization_id": str(org_id),
        "branch_id": str(branch_id),
        "appointment_id": str(appt_id),
        "customer_id": str(appt.customer_id),
        "amount": "1300.00",
        "currency": "INR",
        "method": "upi",
        "purpose": "balance_settlement",
        "gateway": "manual",
        "provider": "manual",
        "status": "paid",
        "payment_type": "final",
        "provider_payment_id": None,
        "provider_order_id": None,
        "payment_url": None,
        "notes": "Collected via UPI",
        "paid_at": now.isoformat(),
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    with patch.object(PaymentService, "record_offline_payment", AsyncMock(return_value=fake_payment)):
        r_pay = client.post(
            "/api/v1/payments/record-offline",
            json={"appointment_id": str(appt_id), "amount": 1300, "method": "upi"},
        )
        assert r_pay.status_code == 200
        assert r_pay.json()["status"] == "paid"


def test_staff_me_returns_own_profile_without_staff_manage():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    stylist = _stylist_user(org_id, branch_id)
    staff_id = uuid.uuid4()

    db = _make_mock_db()
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = staff_id
    db.execute = AsyncMock(return_value=res_staff)

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: stylist
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    now_iso = datetime.now(timezone.utc).isoformat()
    fake_profile = {
        "id": str(staff_id),
        "organization_id": str(org_id),
        "branch_id": str(branch_id),
        "user_id": str(stylist.id),
        "display_name": "Pooja Banerjee",
        "designation": "Senior Master Stylist",
        "bio": None,
        "is_active": True,
        "is_bookable": True,
        "schedules": [],
        "leave_records": [],
        "assigned_services": [],
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    with patch("app.api.v1.staff.StaffManagementService.get_staff", AsyncMock(return_value=fake_profile)):
        res = client.get("/api/v1/staff/me")
        assert res.status_code == 200
        assert res.json()["display_name"] == "Pooja Banerjee"


@pytest.mark.asyncio
async def test_stylist_list_appointments_includes_pending_payment_web_bookings():
    """Public web bookings in pending_payment must still be returned for the assigned stylist."""
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    amit_user = _stylist_user(org_id, branch_id)
    amit_staff_id = uuid.uuid4()

    db = _make_mock_db()
    res_staff = MagicMock()
    res_staff.scalar_one_or_none.return_value = amit_staff_id
    db.execute = AsyncMock(return_value=res_staff)

    async def _passthrough(_db, _k, _t, fn):
        return await fn()

    with (
        patch("app.services.booking_service.cached_fetch", _passthrough),
        patch.object(BookingService, "_query_appointments", AsyncMock(return_value=[])) as mock_query,
    ):
        await BookingService.list_appointments(
            db=db,
            organization_id=org_id,
            branch_id=branch_id,
            user=amit_user,
        )
        mock_query.assert_awaited_once()
        kwargs = mock_query.call_args.kwargs
        assert kwargs["staff_id"] == amit_staff_id
        assert kwargs.get("exclude_unconfirmed", False) is False
