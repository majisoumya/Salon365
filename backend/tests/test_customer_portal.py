"""Tests for Customer Portal Authentication, Profile, Wallet, Coupons & Live Booking Tracking."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import httpx
import pytest

from app.core.deps import get_current_customer
from app.core.security import create_access_token, create_customer_access_token, hash_password, verify_password
from app.services.password_reset_service import PasswordResetService
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.catalog import Service
from app.models.customer import Customer
from app.models.staff import Staff
from app.models.tenancy import Branch, Organization


def _scalar_res(val):
    m = MagicMock()
    m.scalar_one_or_none.return_value = val
    m.scalar_one.return_value = val
    s = MagicMock()
    s.first.return_value = val
    s.all.return_value = [val] if val is not None else []
    m.scalars.return_value = s
    return m


def _scalars_res(items):
    m = MagicMock()
    s = MagicMock()
    s.all.return_value = items
    m.scalars.return_value = s
    return m


@pytest.fixture(autouse=True)
def _disable_real_smtp_in_customer_tests():
    with patch("app.services.password_reset_service.PasswordResetService._send_smtp_email_sync", return_value=False):
        yield


@pytest.mark.asyncio
async def test_customer_and_staff_token_domain_isolation():
    app = create_app()
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    staff_id = uuid.uuid4()

    cust_token = create_customer_access_token(str(cust_id), str(org_id), "+919876543210")
    staff_token = create_access_token(str(staff_id), str(org_id), roles=[])

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Customer JWT must NOT authenticate against staff endpoints
        res_staff_route = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {cust_token}"},
        )
        assert res_staff_route.status_code == 401

        # Staff JWT must NOT authenticate against customer portal endpoints
        res_cust_route = await client.get(
            "/api/v1/public/customer/me",
            headers={"Authorization": f"Bearer {staff_token}"},
        )
        assert res_cust_route.status_code == 401

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_customer_claim_existing_guest_profile_and_login():
    app = create_app()
    mock_db = AsyncMock()
    mock_db.add = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)

    org = Organization(id=org_id, name="Salon360", slug="salon360")
    guest_customer = Customer(
        id=cust_id,
        organization_id=org_id,
        full_name="Guest Prior Visit",
        phone_e164="+919876500001",
        email=None,
        source="whatsapp",
        password_hash=None,
        created_at=now_utc,
        updated_at=now_utc,
    )

    mock_db.execute.side_effect = [
        _scalar_res(org),             # _resolve_organization_id
        _scalar_res(guest_customer),  # existing customer by phone
        _scalar_res(None),            # email duplicate check
        _scalar_res(None),            # _build_customer_profile -> wallet lookup
        _scalar_res(None),            # preferences
        _scalar_res(None),            # loyalty
        _scalar_res(2),               # total_bookings
        _scalar_res(1),               # upcoming_bookings_count
    ]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res_reg = await client.post(
            "/api/v1/public/customer/register",
            json={
                "full_name": "Aarohi Sen",
                "phone": "+919876500001",
                "email": "aarohi@example.com",
                "password": "mysecurepassword",
            },
        )
        assert res_reg.status_code == 201
        body = res_reg.json()
        assert body["customer"]["id"] == str(cust_id)
        assert body["customer"]["full_name"] == "Aarohi Sen"
        assert body["customer"]["total_bookings"] == 2
        assert body["access_token"]
        assert guest_customer.password_hash is not None

        # Second registration attempt for an already-claimed phone must return 409
        mock_db.execute.side_effect = [
            _scalar_res(org),
            _scalar_res(guest_customer),
        ]
        res_dup = await client.post(
            "/api/v1/public/customer/register",
            json={
                "full_name": "Imposter",
                "phone": "+919876500001",
                "password": "otherpassword",
            },
        )
        assert res_dup.status_code == 409

        # Valid login via email succeeds
        mock_db.execute.side_effect = [
            _scalar_res(org),
            _scalar_res(guest_customer),
            _scalar_res(None),  # wallet
            _scalar_res(None),  # pref
            _scalar_res(None),  # loyalty
            _scalar_res(2),     # total bookings
            _scalar_res(1),     # upcoming bookings
        ]
        res_login = await client.post(
            "/api/v1/public/customer/login",
            json={"identifier": "aarohi@example.com", "password": "mysecurepassword"},
        )
        assert res_login.status_code == 200
        assert res_login.json()["customer"]["phone_e164"] == "+919876500001"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_customer_profile_avatar_validation_and_booking_tracking_scope():
    app = create_app()
    mock_db = AsyncMock()
    mock_db.add = MagicMock()

    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    appt_id = uuid.uuid4()
    svc_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)

    customer = Customer(
        id=cust_id,
        organization_id=org_id,
        full_name="Meera Nair",
        phone_e164="+919811122233",
        email="meera@example.com",
        password_hash=hash_password("secret123"),
        created_at=now_utc,
        updated_at=now_utc,
    )

    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Flagship Studio",
        code="FLG",
        address="Park Street",
        city="Kolkata",
        phone="+919000000000",
        timezone="Asia/Kolkata",
        is_active=True,
    )
    svc = Service(
        id=svc_id,
        organization_id=org_id,
        name="Signature Haircut",
        default_duration_min=45,
        default_price=Decimal("800.00"),
    )
    staff = Staff(
        id=staff_id,
        organization_id=org_id,
        branch_id=branch_id,
        display_name="Riya Sen",
        designation="Senior Stylist",
    )
    appt_svc = DBAppointmentService(
        id=uuid.uuid4(),
        appointment_id=appt_id,
        service_id=svc_id,
        staff_id=staff_id,
        branch_service_id=uuid.uuid4(),
        starts_at=now_utc + timedelta(days=1),
        ends_at=now_utc + timedelta(days=1, minutes=45),
        price=Decimal("800.00"),
        duration_min=45,
        status="booked",
    )
    appt_svc.service = svc
    appt_svc.staff = staff

    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        status="checked_in",
        source="web",
        start_at=now_utc + timedelta(days=1),
        end_at=now_utc + timedelta(days=1, minutes=45),
        subtotal=Decimal("800.00"),
        discount_total=Decimal("100.00"),
        surge_total=Decimal("0.00"),
        tax_total=Decimal("0.00"),
        grand_total=Decimal("700.00"),
        advance_required=Decimal("200.00"),
        advance_paid=Decimal("0.00"),
        wallet_applied=Decimal("150.00"),
        balance_due=Decimal("550.00"),
        created_at=now_utc,
        updated_at=now_utc,
    )
    appt.branch = branch
    appt.services = [appt_svc]
    appt.status_history = [
        AppointmentStatusHistory(
            id=uuid.uuid4(),
            appointment_id=appt_id,
            from_status=None,
            to_status="confirmed",
            changed_by_type="customer",
            reason="Online booking",
            created_at=now_utc - timedelta(hours=2),
        ),
        AppointmentStatusHistory(
            id=uuid.uuid4(),
            appointment_id=appt_id,
            from_status="confirmed",
            to_status="checked_in",
            changed_by_type="user",
            reason="Arrived at front desk",
            created_at=now_utc - timedelta(minutes=10),
        ),
    ]

    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_customer] = lambda: customer

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Reject unsafe XSS javascript: avatar URI
        res_bad_avatar = await client.patch(
            "/api/v1/public/customer/me",
            json={"profile_image_url": "javascript:alert(1)"},
        )
        assert res_bad_avatar.status_code == 422

        # Accept clean image upload data URI
        mock_db.execute.side_effect = [
            _scalar_res(None),  # wallet
            _scalar_res(None),  # pref
            _scalar_res(None),  # loyalty
            _scalar_res(1),     # total bookings
            _scalar_res(1),     # upcoming bookings
        ]
        res_ok_avatar = await client.patch(
            "/api/v1/public/customer/me",
            json={"profile_image_url": "data:image/png;base64,iVBORw0KGgo="},
        )
        assert res_ok_avatar.status_code == 200
        assert res_ok_avatar.json()["profile_image_url"].startswith("data:image/png;base64,")

        # Bookings list includes tracking steps & wallet_applied breakdown
        mock_db.execute.side_effect = [
            _scalars_res([appt]),
            _scalars_res([]),  # batch latest payments
        ]
        res_bookings = await client.get("/api/v1/public/customer/bookings")
        assert res_bookings.status_code == 200
        rows = res_bookings.json()
        assert len(rows) == 1
        assert rows[0]["wallet_applied"] == "150.00"
        steps = rows[0]["tracking_steps"]
        assert [s["key"] for s in steps] == ["booked", "confirmed", "checked_in", "in_service", "completed"]
        assert steps[2]["current"] is True

        # Cross-customer appointment lookup returns 404
        mock_db.execute.side_effect = [_scalar_res(None)]
        res_other = await client.get(f"/api/v1/public/customer/bookings/{uuid.uuid4()}")
        assert res_other.status_code == 404

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_customer_forgot_and_reset_password_lifecycle():
    PasswordResetService.reset_in_memory_state()
    app = create_app()
    mock_db = AsyncMock()
    app.dependency_overrides[get_db] = lambda: mock_db

    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)
    org = Organization(id=org_id, name="Salon360", slug="salon360")
    customer = Customer(
        id=cust_id,
        organization_id=org_id,
        full_name="Soumyadip Maji",
        phone_e164="+918670430881",
        email="lucifer404mental@gmail.com",
        source="web",
        password_hash=hash_password("OldPassword123"),
        created_at=now_utc,
        updated_at=now_utc,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Unknown email does not reveal existence or emit dev_otp
        mock_db.execute.side_effect = [_scalar_res(org), _scalar_res(None)]
        res_unknown = await client.post(
            "/api/v1/public/customer/forgot-password",
            json={"identifier": "nobody@example.com"},
        )
        assert res_unknown.status_code == 200
        assert res_unknown.json()["dev_otp"] is None

        # 2. Known customer receives challenge_token and dev_otp in dev mode
        mock_db.execute.side_effect = [_scalar_res(org), _scalar_res(customer)]
        res_req = await client.post(
            "/api/v1/public/customer/forgot-password",
            json={"identifier": "lucifer404mental@gmail.com"},
        )
        assert res_req.status_code == 200
        challenge = res_req.json()
        otp = challenge["dev_otp"]
        assert otp and len(otp) == 6

        # 3. Wrong OTP attempts trigger 400 and then 429 lockout
        for attempt in range(5):
            res_bad = await client.post(
                "/api/v1/public/customer/reset-password",
                json={
                    "challenge_token": challenge["challenge_token"],
                    "otp": "000000" if otp != "000000" else "999999",
                    "new_password": "NewPassword456!",
                },
            )
            assert res_bad.status_code == (429 if attempt == 4 else 400)

        # 4. Fresh challenge succeeds, updates password hash, and signs customer in
        mock_db.execute.side_effect = [_scalar_res(org), _scalar_res(customer)]
        res_req2 = await client.post(
            "/api/v1/public/customer/forgot-password",
            json={"identifier": "lucifer404mental@gmail.com"},
        )
        assert res_req2.status_code == 200
        ch2 = res_req2.json()

        mock_db.execute.side_effect = [
            _scalar_res(customer),  # lookup in reset-password
            _scalar_res(None),      # _build_customer_profile -> wallet
            _scalar_res(None),      # pref
            _scalar_res(None),      # loyalty
            _scalar_res(0),         # total_bookings
            _scalar_res(0),         # upcoming
        ]
        res_ok = await client.post(
            "/api/v1/public/customer/reset-password",
            json={
                "challenge_token": ch2["challenge_token"],
                "otp": ch2["dev_otp"],
                "new_password": "NewPassword456!",
            },
        )
        assert res_ok.status_code == 200
        assert res_ok.json()["access_token"]
        assert verify_password("NewPassword456!", customer.password_hash) is True
        assert verify_password("OldPassword123", customer.password_hash) is False

        # 5. Replaying same challenge token fails
        res_replay = await client.post(
            "/api/v1/public/customer/reset-password",
            json={
                "challenge_token": ch2["challenge_token"],
                "otp": ch2["dev_otp"],
                "new_password": "AnotherPassword789!",
            },
        )
        assert res_replay.status_code == 400

        # 6. Staff reset token must NOT be accepted on customer endpoint
        staff_ch = await PasswordResetService.issue_challenge(
            subject_id=str(cust_id),
            org_id=str(org_id),
            token_type="staff_pw_reset",
            current_password_hash=customer.password_hash,
        )
        res_cross = await client.post(
            "/api/v1/public/customer/reset-password",
            json={
                "challenge_token": staff_ch["challenge_token"],
                "otp": staff_ch["dev_otp"],
                "new_password": "CrossDomainAttempt",
            },
        )
        assert res_cross.status_code == 400

    app.dependency_overrides.clear()
