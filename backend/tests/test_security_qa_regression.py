"""Step 29 Security QA Regression Tests for Remediated Critical/High Findings."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import httpx
import pytest

from app.core.config import Settings
from app.core.deps import enforce_branch_access, get_current_user, resolve_allowed_branch_ids
from app.core.errors import AppException
from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment
from app.models.payment import Payment
from app.models.wallet import CancellationRecord
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.auth_service import AuthService
from app.services.booking_service import BookingService
from app.services.cancellation_service import CancellationService
from app.services.payment.payment_service import PaymentService


def _user(perms, org_id=None, branch_id=None, role="receptionist") -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email=f"{role}@salon360.test",
        full_name=f"{role.title()} User",
        roles=[RoleBranchAssignment(role=role, branch_id=branch_id, permissions=list(perms))],
        permissions=list(perms),
        is_active=True,
    )


def _mock_db():
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _scalar_res(val):
    res = MagicMock()
    res.scalar_one_or_none.return_value = val
    res.scalar_one.return_value = val
    return res


@pytest.mark.asyncio
async def test_f01_failed_login_lockout_sets_locked_until_without_attribute_error():
    org_id = uuid.uuid4()
    pw_hash = hash_password("CorrectPass123!")
    user_row = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        email="staff@salon360.test",
        full_name="Staff",
        password_hash=pw_hash,
        is_active=True,
        deleted_at=None,
        failed_login_count=4,  # 5th failure must trigger lockout using Settings.LOGIN_LOCKOUT_MINUTES
        locked_until=None,
        last_login_at=None,
        branch_roles=[],
    )
    db = _mock_db()
    db.execute.return_value = _scalar_res(user_row)

    with pytest.raises(AppException) as exc:
        await AuthService.authenticate_staff(db=db, email="staff@salon360.test", password="WrongPassword!")

    assert exc.value.code == "INVALID_CREDENTIALS"
    assert user_row.failed_login_count == 5
    assert user_row.locked_until is not None
    assert user_row.locked_until > datetime.now(timezone.utc)


@pytest.mark.asyncio
async def test_f02_receptionist_cannot_initiate_refund_requires_payments_refund():
    org_id, branch_a = uuid.uuid4(), uuid.uuid4()
    receptionist = _user(
        perms=["appointments.read", "appointments.write", "payments.read", "payments.record"],
        org_id=org_id,
        branch_id=branch_a,
        role="receptionist",
    )
    test_app = create_app()
    test_app.dependency_overrides[get_db] = lambda: _mock_db()
    test_app.dependency_overrides[get_current_user] = lambda: receptionist

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            f"/api/v1/payments/{uuid.uuid4()}/refund",
            json={"amount": 100, "reason": "Unauthorized attempt"},
        )
        assert res.status_code == 403
        assert "payments.refund" in res.json()["error"]["message"]

    test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_f03_query_param_and_entity_cross_branch_isolation():
    org_id, branch_a, branch_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mgr_a = _user(
        perms=[
            "appointments.read",
            "appointments.write",
            "appointments.status",
            "payments.read",
            "payments.record",
            "payments.refund",
        ],
        org_id=org_id,
        branch_id=branch_a,
        role="branch_manager",
    )

    assert resolve_allowed_branch_ids(mgr_a, "appointments.read") == [branch_a]

    # Query param branch_id targeting Branch B WITHOUT X-Branch-ID header must be rejected 403
    test_app = create_app()
    test_app.dependency_overrides[get_db] = lambda: _mock_db()
    test_app.dependency_overrides[get_current_user] = lambda: mgr_a
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_appt = await client.get(f"/api/v1/appointments?branch_id={branch_b}")
        assert r_appt.status_code == 403
        r_pay = await client.get(f"/api/v1/payments?branch_id={branch_b}")
        assert r_pay.status_code == 403
    test_app.dependency_overrides.clear()

    # Single-entity lookup/mutation in Branch B must also be blocked 403
    appt_b = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_b,
        status="confirmed",
        services=[],
        status_history=[],
    )
    db_appt = _mock_db()
    db_appt.execute.return_value = _scalar_res(appt_b)
    with pytest.raises(AppException) as exc_a:
        await BookingService.get_appointment(db=db_appt, organization_id=org_id, appointment_id=appt_b.id, user=mgr_a)
    assert exc_a.value.status_code == 403

    pay_b = SimpleNamespace(id=uuid.uuid4(), organization_id=org_id, branch_id=branch_b, status="paid", amount=Decimal("500.00"), refunded_amount=Decimal("0.00"))
    db_pay = _mock_db()
    db_pay.execute.return_value = _scalar_res(pay_b)
    with pytest.raises(AppException) as exc_p:
        await PaymentService.initiate_refund(
            db=db_pay,
            organization_id=org_id,
            payment_id=pay_b.id,
            amount=Decimal("100.00"),
            reason="Cross branch refund",
            user=mgr_a,
        )
    assert exc_p.value.status_code == 403

    rec_b = SimpleNamespace(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_b, appointment_id=appt_b.id,
        customer_id=uuid.uuid4(), customer=None, initiated_by="staff",
        hours_before_start=Decimal("10.00"), outcome="wallet_credit",
        advance_paid_amount=Decimal("100.00"), credited_amount=Decimal("100.00"),
        refunded_amount=Decimal("0.00"), forfeited_amount=Decimal("0.00"),
        wallet_tx_id=None, refund_id=None, force_majeure_override=False, reason="test",
        created_at=datetime.now(timezone.utc),
    )
    db_canc = _mock_db()
    db_canc.execute.return_value = _scalar_res(rec_b)
    with pytest.raises(AppException) as exc_c:
        await CancellationService.process_cancellation(
            db=db_canc,
            organization_id=org_id,
            appointment_id=appt_b.id,
            initiated_by="staff",
            reason="Cross branch cancel",
            user=mgr_a,
        )
    assert exc_c.value.status_code == 403


@pytest.mark.asyncio
async def test_f04_webhook_fails_closed_without_secret_and_disables_test_mode_in_production():
    prod_settings = Settings(APP_ENV="production", PAYMENT_PROVIDER="razorpay", RAZORPAY_WEBHOOK_SECRET="")
    db = _mock_db()

    with patch("app.services.payment.payment_service.get_settings", return_value=prod_settings):
        # 1. test_mode webhook blocked in production
        with pytest.raises(AppException) as exc_test:
            await PaymentService.process_webhook(
                db=db,
                provider_name="test_mode",
                payload_bytes=b"{}",
                signature="bad",
            )
        assert exc_test.value.code == "SANDBOX_DISABLED"
        assert exc_test.value.status_code == 403

        # 2. razorpay webhook with empty secret refuses verification rather than using hardcoded fallback
        with pytest.raises(AppException) as exc_sec:
            await PaymentService.process_webhook(
                db=db,
                provider_name="razorpay",
                payload_bytes=b"{}",
                signature="sig",
            )
        assert exc_sec.value.code == "WEBHOOK_SECRET_NOT_CONFIGURED"
        assert exc_sec.value.status_code == 503


def test_production_security_validation_rejects_dev_defaults():
    insecure = Settings(APP_ENV="production")
    with pytest.raises(ValueError, match="SECRET_KEY"):
        insecure.validate_production_security()

    insecure_cookie = Settings(
        APP_ENV="production",
        SECRET_KEY="a" * 32,
        JWT_SECRET="b" * 32,
        COOKIE_SECURE=False,
    )
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        insecure_cookie.validate_production_security()

    secure = Settings(
        APP_ENV="production",
        SECRET_KEY="a" * 32,
        JWT_SECRET="b" * 32,
        COOKIE_SECURE=True,
    )
    secure.validate_production_security()
