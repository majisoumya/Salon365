"""Tests for Salon360 Embedded Stateless Streamable HTTP Custom MCP Server."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.db.session import get_db
from app.main import create_app
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.cancellation_service import CancellationService
from app.services.catalog_service import CatalogService
from app.services.payment.payment_service import PaymentService
from app.services.public_booking_service import PublicBookingService
from app.services.staff_service import StaffManagementService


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
    return res


def _scalars_res(items):
    res = MagicMock()
    res.scalars.return_value.all.return_value = items
    return res


def _mcp_headers(conv_id: uuid.UUID, key: str) -> dict:
    return {
        "Authorization": f"Bearer {key}",
        "X-MCP-Conversation-ID": str(conv_id),
        "Content-Type": "application/json",
    }


def _rpc(method: str, params: dict | None = None, req_id: int = 1) -> dict:
    body = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    return body


# ---------------------------------------------------------------------------
# 1. Protocol, Auth, and Security Boundary Tests
# ---------------------------------------------------------------------------


def test_mcp_auth_rejects_unauthenticated_and_lists_all_12_tools():
    app = create_app()
    db = _make_mock_db()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    # Unauthenticated -> 401
    r_unauth = client.post("/mcp/", json=_rpc("tools/list"))
    assert r_unauth.status_code == 401

    # Invalid token -> 401
    r_bad = client.post(
        "/mcp/",
        headers={"Authorization": "Bearer wrong-token"},
        json=_rpc("tools/list"),
    )
    assert r_bad.status_code == 401

    # GET /mcp/ -> 405 Method Not Allowed (stateless serverless)
    r_get = client.get("/mcp/")
    assert r_get.status_code == 405

    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    conv = SimpleNamespace(
        id=conv_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        wa_phone="+919800000001",
    )
    branch = SimpleNamespace(id=branch_id, organization_id=org_id, is_active=True, deleted_at=None)
    db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)] * 2)

    key = get_settings().SECRET_KEY
    r_init = client.post("/mcp/", headers=_mcp_headers(conv_id, key), json=_rpc("initialize"))
    assert r_init.status_code == 200
    assert r_init.json()["result"]["serverInfo"]["name"] == "salon360-mcp"

    r_list = client.post("/mcp/", headers=_mcp_headers(conv_id, key), json=_rpc("tools/list", req_id=2))
    assert r_list.status_code == 200
    names = {t["name"] for t in r_list.json()["result"]["tools"]}
    assert names == {
        "get_branches",
        "get_services",
        "get_stylists",
        "check_availability",
        "get_customer_bookings",
        "hold_slot",
        "release_slot",
        "create_payment_link",
        "verify_payment",
        "confirm_booking",
        "reschedule_booking",
        "cancel_booking",
    }


def test_mcp_security_blocks_extra_fields_cross_branch_and_other_customer():
    app = create_app()
    db = _make_mock_db()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    org_id = uuid.uuid4()
    branch_a = uuid.uuid4()
    branch_b = uuid.uuid4()
    cust_a = uuid.uuid4()
    cust_b = uuid.uuid4()
    conv_id = uuid.uuid4()
    appt_b = uuid.uuid4()

    conv = SimpleNamespace(
        id=conv_id,
        organization_id=org_id,
        branch_id=branch_a,
        customer_id=cust_a,
        wa_phone="+919800000001",
    )
    branch = SimpleNamespace(id=branch_a, organization_id=org_id, is_active=True, deleted_at=None)
    customer_a = SimpleNamespace(id=cust_a, organization_id=org_id, phone_e164="+919800000001")
    appt_other = SimpleNamespace(id=appt_b, organization_id=org_id, branch_id=branch_a, customer_id=cust_b, services=[])
    key = get_settings().SECRET_KEY

    # 1. Extra field injection (customer_id) rejected by Pydantic extra="forbid"
    db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
    r_inj = client.post(
        "/mcp/",
        headers=_mcp_headers(conv_id, key),
        json=_rpc("tools/call", {"name": "get_customer_bookings", "arguments": {"customer_id": str(cust_b)}}),
    )
    assert r_inj.status_code == 200
    assert r_inj.json()["result"]["isError"] is True
    assert "VALIDATION_ERROR" in r_inj.json()["result"]["content"][0]["text"]

    # 2. Cross-branch request rejected
    db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
    r_branch = client.post(
        "/mcp/",
        headers=_mcp_headers(conv_id, key),
        json=_rpc("tools/call", {"name": "get_services", "arguments": {"branch_id": str(branch_b)}}),
    )
    assert r_branch.json()["result"]["isError"] is True
    assert "MCP_BRANCH_FORBIDDEN" in r_branch.json()["result"]["content"][0]["text"]

    # 3. Other customer's appointment cancel rejected
    db.execute = AsyncMock(
        side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(customer_a), _scalar_res(appt_other)]
    )
    r_own = client.post(
        "/mcp/",
        headers=_mcp_headers(conv_id, key),
        json=_rpc("tools/call", {"name": "cancel_booking", "arguments": {"appointment_id": str(appt_b)}}),
    )
    assert r_own.json()["result"]["isError"] is True
    assert "MCP_APPOINTMENT_FORBIDDEN" in r_own.json()["result"]["content"][0]["text"]


# ---------------------------------------------------------------------------
# 2. Independent Tool Execution Tests (Read-Only + Mutation)
# ---------------------------------------------------------------------------


def test_mcp_read_only_tools_delegate_to_existing_services():
    app = create_app()
    db = _make_mock_db()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    svc_id = uuid.uuid4()
    bs_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    appt_id = uuid.uuid4()

    conv = SimpleNamespace(
        id=conv_id, organization_id=org_id, branch_id=branch_id, customer_id=cust_id, wa_phone="+919800000001"
    )
    branch = SimpleNamespace(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        code="KOL01",
        city="Kolkata",
        address="101 Park St",
        phone="+919876500001",
        timezone="Asia/Kolkata",
        is_active=True,
        deleted_at=None,
    )
    customer = SimpleNamespace(id=cust_id, organization_id=org_id, phone_e164="+919800000001")
    appt = SimpleNamespace(
        id=appt_id,
        branch_id=branch_id,
        status="confirmed",
        payment_status="paid",
        start_at=datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc),
        end_at=datetime(2026, 12, 20, 10, 45, tzinfo=timezone.utc),
        grand_total=Decimal("1200.00"),
        balance_due=Decimal("0.00"),
        services=[],
    )
    key = get_settings().SECRET_KEY

    # get_branches
    db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch), _scalars_res([branch])])
    r1 = client.post("/mcp/", headers=_mcp_headers(conv_id, key), json=_rpc("tools/call", {"name": "get_branches", "arguments": {}}))
    assert r1.json()["result"]["isError"] is False
    assert r1.json()["result"]["structuredContent"]["branches"][0]["code"] == "KOL01"

    # get_services & get_stylists (using exact PublicCategoryCatalog / PublicStaffItem fields)
    fake_catalog = SimpleNamespace(
        categories=[
            SimpleNamespace(
                category_id=uuid.uuid4(),
                name="Hair",
                services=[
                    SimpleNamespace(
                        service_id=svc_id,
                        branch_service_id=bs_id,
                        name="Precision Cut",
                        duration_min=45,
                        base_price=Decimal("1200.00"),
                        advance_type="fixed",
                        advance_value=Decimal("200.00"),
                    )
                ],
            )
        ]
    )
    fake_staff = [SimpleNamespace(staff_id=staff_id, display_name="Amit Sharma", designation="Creative Director", bio="10 yrs")]
    with patch.object(CatalogService, "get_public_catalog", AsyncMock(return_value=fake_catalog)), patch.object(
        StaffManagementService, "get_public_staff", AsyncMock(return_value=fake_staff)
    ):
        db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
        r2 = client.post("/mcp/", headers=_mcp_headers(conv_id, key), json=_rpc("tools/call", {"name": "get_services", "arguments": {}}))
        assert r2.json()["result"]["structuredContent"]["categories"][0]["services"][0]["name"] == "Precision Cut"

        db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
        r3 = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc("tools/call", {"name": "get_stylists", "arguments": {"service_id": str(svc_id)}}),
        )
        assert r3.json()["result"]["structuredContent"]["stylists"][0]["display_name"] == "Amit Sharma"

    # check_availability (using exact AvailabilityDayResponse / AvailabilitySlot fields)
    fake_avail = SimpleNamespace(
        date="2026-12-20",
        timezone="Asia/Kolkata",
        is_open=True,
        closed_reason=None,
        slots=[
            SimpleNamespace(
                start_at=datetime(2026, 12, 20, 4, 30, tzinfo=timezone.utc),
                end_at=datetime(2026, 12, 20, 5, 15, tzinfo=timezone.utc),
                local_start_time="10:00 AM",
                staff_id=staff_id,
                staff_name="Amit Sharma",
                duration_min=45,
                price=Decimal("1200.00"),
            )
        ],
    )
    with patch.object(AvailabilityService, "get_day_availability", AsyncMock(return_value=fake_avail)):
        db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
        r4 = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc(
                "tools/call",
                {"name": "check_availability", "arguments": {"date": "2026-12-20", "service_ids": [str(svc_id)]}},
            ),
        )
        assert r4.json()["result"]["structuredContent"]["slots"][0]["local_time"] == "10:00 AM"

    # get_customer_bookings
    db.execute = AsyncMock(
        side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(customer), _scalars_res([appt])]
    )
    r5 = client.post(
        "/mcp/",
        headers=_mcp_headers(conv_id, key),
        json=_rpc("tools/call", {"name": "get_customer_bookings", "arguments": {}}),
    )
    assert r5.json()["result"]["structuredContent"]["bookings"][0]["appointment_id"] == str(appt_id)


def test_mcp_mutation_tools_hold_payment_confirm_reschedule_cancel():
    app = create_app()
    db = _make_mock_db()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    svc_id = uuid.uuid4()
    staff_id = uuid.uuid4()
    hold_id = uuid.uuid4()
    appt_id = uuid.uuid4()
    pay_id = uuid.uuid4()
    now = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)

    conv = SimpleNamespace(
        id=conv_id, organization_id=org_id, branch_id=branch_id, customer_id=cust_id, wa_phone="+919800000001"
    )
    branch = SimpleNamespace(id=branch_id, organization_id=org_id, is_active=True, deleted_at=None)
    customer = SimpleNamespace(id=cust_id, organization_id=org_id, phone_e164="+919800000001")
    owned_appt = SimpleNamespace(id=appt_id, organization_id=org_id, branch_id=branch_id, customer_id=cust_id, services=[])
    owned_pay = SimpleNamespace(id=pay_id, organization_id=org_id, branch_id=branch_id, customer_id=cust_id)
    key = get_settings().SECRET_KEY

    # 1. hold_slot & release_slot
    fake_hold = SimpleNamespace(
        hold_id=hold_id,
        staff_id=staff_id,
        starts_at=now,
        ends_at=now + timedelta(minutes=45),
        expires_at=now + timedelta(minutes=10),
        status="held",
    )
    with patch.object(BookingService, "create_slot_hold", AsyncMock(return_value=fake_hold)), patch.object(
        BookingService, "release_slot_hold", AsyncMock(return_value=True)
    ):
        db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
        r_hold = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc(
                "tools/call",
                {
                    "name": "hold_slot",
                    "arguments": {"service_id": str(svc_id), "staff_id": str(staff_id), "starts_at": now.isoformat()},
                },
            ),
        )
        assert r_hold.json()["result"]["structuredContent"]["hold_id"] == str(hold_id)

        db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(None)])
        r_rel = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc("tools/call", {"name": "release_slot", "arguments": {"hold_id": str(hold_id)}}),
        )
        assert r_rel.json()["result"]["structuredContent"]["released"] is True

    # 2. create_payment_link & verify_payment
    fake_pay = SimpleNamespace(
        id=pay_id,
        appointment_id=appt_id,
        status="paid",
        amount=Decimal("200.00"),
        gateway="razorpay",
        gateway_payment_url="https://rzp.io/test",
        expires_at=now + timedelta(minutes=15),
    )
    with patch.object(PaymentService, "create_advance_payment_link", AsyncMock(return_value=fake_pay)), patch.object(
        PaymentService,
        "verify_payment_with_gateway",
        AsyncMock(return_value={"payment": fake_pay, "sync_status": "already_settled"}),
    ):
        db.execute = AsyncMock(
            side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(customer), _scalar_res(owned_appt)]
        )
        r_link = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc("tools/call", {"name": "create_payment_link", "arguments": {"appointment_id": str(appt_id)}}),
        )
        assert r_link.json()["result"]["structuredContent"]["payment_id"] == str(pay_id)

        db.execute = AsyncMock(
            side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(customer), _scalar_res(owned_pay)]
        )
        r_ver = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc("tools/call", {"name": "verify_payment", "arguments": {"payment_id": str(pay_id)}}),
        )
        assert r_ver.json()["result"]["structuredContent"]["sync_status"] == "already_settled"

    # 3. confirm_booking, reschedule_booking, cancel_booking
    fake_booking = MagicMock()
    fake_booking.model_dump.return_value = {"appointment_id": str(appt_id), "status": "confirmed"}
    fake_resched = MagicMock()
    fake_resched.model_dump.return_value = {"id": str(appt_id), "status": "confirmed"}
    fake_cancel = MagicMock()
    fake_cancel.model_dump.return_value = {"appointment_id": str(appt_id), "status": "cancelled"}

    with patch.object(PublicBookingService, "create_booking", AsyncMock(return_value=fake_booking)), patch.object(
        BookingService, "reschedule_appointment", AsyncMock(return_value=fake_resched)
    ), patch.object(CancellationService, "process_cancellation", AsyncMock(return_value=fake_cancel)):
        db.execute = AsyncMock(side_effect=[_scalar_res(conv), _scalar_res(branch)])
        r_conf = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc(
                "tools/call",
                {
                    "name": "confirm_booking",
                    "arguments": {
                        "full_name": "Panchu Varma",
                        "service_id": str(svc_id),
                        "staff_id": str(staff_id),
                        "starts_at": now.isoformat(),
                        "hold_id": str(hold_id),
                        "idempotency_key": "wa-mcp-idem-001",
                    },
                },
            ),
        )
        assert r_conf.json()["result"]["structuredContent"]["status"] == "confirmed"

        db.execute = AsyncMock(
            side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(customer), _scalar_res(owned_appt)]
        )
        r_res = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc(
                "tools/call",
                {
                    "name": "reschedule_booking",
                    "arguments": {"appointment_id": str(appt_id), "new_starts_at": (now + timedelta(hours=2)).isoformat()},
                },
            ),
        )
        assert r_res.json()["result"]["structuredContent"]["status"] == "confirmed"

        db.execute = AsyncMock(
            side_effect=[_scalar_res(conv), _scalar_res(branch), _scalar_res(customer), _scalar_res(owned_appt)]
        )
        r_can = client.post(
            "/mcp/",
            headers=_mcp_headers(conv_id, key),
            json=_rpc("tools/call", {"name": "cancel_booking", "arguments": {"appointment_id": str(appt_id)}}),
        )
        assert r_can.json()["result"]["structuredContent"]["status"] == "cancelled"
