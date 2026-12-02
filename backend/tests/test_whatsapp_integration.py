"""Unit & Integration Tests for Step 18: WhatsApp Integration Boundary & Webhooks."""

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi import status
from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.customer import Customer
from app.models.tenancy import Branch
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.whatsapp.fake_provider import FakeWhatsAppProvider
from app.services.whatsapp.meta_cloud_provider import MetaCloudWhatsAppProvider
from app.services.whatsapp.provider import (
    InteractiveButton,
    mask_phone_for_log,
    redact_webhook_payload_for_storage,
)
from app.services.whatsapp.template_registry import validate_and_build_components
from app.services.whatsapp.whatsapp_service import WhatsAppService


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


def _user(perms=None, org_id=None, role="owner"):
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email="staff@salon360.test",
        full_name="Staff User",
        roles=[RoleBranchAssignment(role=role, branch_id=None, permissions=list(perms or ["*"]))],
        permissions=list(perms or ["*"]),
        is_active=True,
    )


def _sample_meta_inbound(
    *,
    wa_msg_id="wamid.HBgM123",
    phone="919876543210",
    phone_number_id="pnid_kol_1",
    text_body="Hello Salon360",
    msg_type="text",
    name="Ananya",
):
    msg_entry = {
        "from": phone,
        "id": wa_msg_id,
        "timestamp": "1733140000",
        "type": msg_type,
    }
    if msg_type == "text":
        msg_entry["text"] = {"body": text_body}
    elif msg_type == "interactive":
        msg_entry["interactive"] = {
            "type": "button_reply",
            "button_reply": {"id": "btn_confirm", "title": "Confirm"},
        }
    elif msg_type == "image":
        msg_entry["image"] = {
            "id": "media_img_1",
            "mime_type": "image/jpeg",
            "sha256": "abc",
            "caption": text_body,
        }

    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba_1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "919000000000",
                                "phone_number_id": phone_number_id,
                            },
                            "contacts": [{"profile": {"name": name}, "wa_id": phone}],
                            "messages": [msg_entry],
                        },
                    }
                ],
            }
        ],
    }


def _sample_meta_status(*, wa_msg_id="wamid.out.1", st_status="delivered", error_code=None):
    st_obj = {
        "id": wa_msg_id,
        "status": st_status,
        "timestamp": "1733140100",
        "recipient_id": "919876543210",
    }
    if error_code:
        st_obj["errors"] = [{"code": error_code, "title": "Undeliverable number"}]
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba_1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "pnid_kol_1"},
                            "statuses": [st_obj],
                        },
                    }
                ],
            }
        ],
    }


# ============================================================================
# 1. PROVIDER ADAPTER, SIGNATURE, PARSING & PII REDACTION TESTS
# ============================================================================


def test_webhook_handshake_and_signature_validation():
    meta = MetaCloudWhatsAppProvider(
        app_secret="secret_123",
        verify_token="verify_tok_999",
    )
    assert meta.verify_webhook_handshake("subscribe", "verify_tok_999", "123456") == "123456"
    assert meta.verify_webhook_handshake("subscribe", "wrong", "123456") is None
    assert meta.verify_webhook_handshake("unsubscribe", "verify_tok_999", "123456") is None

    fake = FakeWhatsAppProvider(app_secret="secret_123", verify_token="verify_tok_999")
    raw = b'{"hello":"world"}'
    sig = fake.sign_payload(raw)
    assert meta.verify_webhook_signature(raw, sig) is True
    assert meta.verify_webhook_signature(b'{"hello":"tampered"}', sig) is False
    assert meta.verify_webhook_signature(raw, "sha256=deadbeef") is False
    assert meta.verify_webhook_signature(raw, None) is False


def test_parse_meta_webhook_interactive_media_and_status():
    meta = MetaCloudWhatsAppProvider()
    ev_inter = meta.parse_webhook_payload(
        _sample_meta_inbound(wa_msg_id="m_inter", msg_type="interactive")
    )
    assert len(ev_inter.messages) == 1
    assert ev_inter.messages[0].msg_type == "interactive"
    assert ev_inter.messages[0].interactive_reply_id == "btn_confirm"
    assert ev_inter.messages[0].from_phone_e164 == "+919876543210"

    ev_media = meta.parse_webhook_payload(
        _sample_meta_inbound(wa_msg_id="m_img", msg_type="image", text_body="Hair photo")
    )
    assert ev_media.messages[0].msg_type == "image"
    assert ev_media.messages[0].media["media_id"] == "media_img_1"

    ev_st = meta.parse_webhook_payload(
        _sample_meta_status(wa_msg_id="w_1", st_status="failed", error_code="131026")
    )
    assert len(ev_st.statuses) == 1
    assert ev_st.statuses[0].status == "failed"
    assert ev_st.statuses[0].error_code == "131026"


def test_pii_redaction_and_unconfigured_meta_provider():
    assert mask_phone_for_log("+919876543210") == "***3210"
    raw = _sample_meta_inbound(text_body="My secret skin note +919876543210", name="Priya Sen")
    redacted = redact_webhook_payload_for_storage(raw)
    dumped = json.dumps(redacted)
    assert "My secret skin note" not in dumped
    assert "Priya Sen" not in dumped
    assert "9876543210" not in dumped
    assert "***3210" in dumped
    assert "wamid.HBgM123" in dumped


@pytest.mark.asyncio
async def test_meta_cloud_provider_safe_when_unconfigured():
    meta = MetaCloudWhatsAppProvider(access_token="", default_phone_number_id="")
    assert meta.is_configured() is False
    res = await meta.send_text("+919876543210", "Test")
    assert res.success is False
    assert res.error_code == "PROVIDER_NOT_CONFIGURED"
    assert res.is_retryable is False


# ============================================================================
# 2. INBOUND WEBHOOK DEDUP, OPT-OUT, STATUS UPDATES & SAFE LOGGING
# ============================================================================


@pytest.mark.asyncio
async def test_process_webhook_inbound_dedupe_optout_and_safe_logs(caplog):
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    branch = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        whatsapp_phone_number_id="pnid_kol_1",
        is_active=True,
    )
    customer = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="Ananya Roy",
        phone_e164="+919876543210",
        marketing_opt_in=True,
        whatsapp_opt_in=True,
    )

    fake = FakeWhatsAppProvider(app_secret="sec_abc")
    payload = _sample_meta_inbound(
        wa_msg_id="wamid.stop.1",
        phone="919876543210",
        text_body="STOP",
    )
    raw = json.dumps(payload).encode("utf-8")
    sig = fake.sign_payload(raw)

    db = _make_mock_db()
    db.execute = AsyncMock(
        side_effect=[
            _scalar_res(None),    # WebhookEvent dup check
            _scalar_res(None),    # WhatsAppMessage dup check
            _scalar_res(branch),  # Branch lookup
            _scalar_res(customer),  # Customer lookup
            _scalar_res(None),    # WhatsAppConversation lookup -> create new
        ]
    )

    with caplog.at_level("INFO"):
        with patch("app.services.settings_service.SettingsService.get_effective_settings", AsyncMock(return_value={})):
            res1 = await WhatsAppService.process_webhook(
                db=db, raw_body=raw, signature_header=sig, payload=payload, provider=fake
            )

    assert res1["messages_processed"] == 1
    assert res1["opt_outs_processed"] == 1
    assert customer.marketing_opt_in is False
    assert customer.marketing_opt_out_at is not None
    # Logs must NOT contain full phone number or raw message body
    assert "919876543210" not in caplog.text
    assert "***3210" in caplog.text

    # Duplicate delivery is ignored safely without writing a second message
    db_dup = _make_mock_db()
    db_dup.execute = AsyncMock(
        side_effect=[
            _scalar_res(uuid.uuid4()),  # WebhookEvent already exists!
            _scalar_res(None),
        ]
    )
    res2 = await WhatsAppService.process_webhook(
        db=db_dup, raw_body=raw, signature_header=sig, payload=payload, provider=fake
    )
    assert res2["messages_processed"] == 0
    assert res2["duplicates_ignored"] == 1


@pytest.mark.asyncio
async def test_process_webhook_status_updates_and_out_of_order_guard():
    org_id, branch_id, conv_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    msg_row = WhatsAppMessage(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        conversation_id=conv_id,
        direction="outbound",
        wa_message_id="wamid.out.99",
        msg_type="template",
        status="sent",
    )

    fake = FakeWhatsAppProvider(app_secret="sec_abc")

    # 1. Valid progression sent -> read
    p_read = _sample_meta_status(wa_msg_id="wamid.out.99", st_status="read")
    raw_read = json.dumps(p_read).encode("utf-8")
    db1 = _make_mock_db()
    db1.execute = AsyncMock(side_effect=[_scalar_res(None), _scalar_res(msg_row)])
    r1 = await WhatsAppService.process_webhook(
        db=db1,
        raw_body=raw_read,
        signature_header=fake.sign_payload(raw_read),
        payload=p_read,
        provider=fake,
    )
    assert r1["statuses_processed"] == 1
    assert msg_row.status == "read"
    assert msg_row.read_at is not None

    # 2. Out-of-order delayed 'delivered' callback must NOT downgrade 'read' -> 'delivered'
    p_del = _sample_meta_status(wa_msg_id="wamid.out.99", st_status="delivered")
    raw_del = json.dumps(p_del).encode("utf-8")
    db2 = _make_mock_db()
    db2.execute = AsyncMock(side_effect=[_scalar_res(None), _scalar_res(msg_row)])
    r2 = await WhatsAppService.process_webhook(
        db=db2,
        raw_body=raw_del,
        signature_header=fake.sign_payload(raw_del),
        payload=p_del,
        provider=fake,
    )
    assert r2["statuses_processed"] == 0
    assert r2["duplicates_ignored"] == 1
    assert msg_row.status == "read"


# ============================================================================
# 3. OUTBOUND 24H WINDOW, TEMPLATES, IDEMPOTENCY & RETRIES
# ============================================================================


@pytest.mark.asyncio
async def test_outbound_24h_window_template_and_retries():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    branch = Branch(id=branch_id, organization_id=org_id, name="Park Street", whatsapp_phone_number_id="pnid_1", is_active=True)
    cust = Customer(id=cust_id, organization_id=org_id, full_name="Meera", phone_e164="+919876543210")

    # Closed window (>24h since last_inbound_at) -> rejects free-form text
    conv_closed = WhatsAppConversation(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        wa_phone="+919876543210",
        last_inbound_at=now - timedelta(hours=25),
    )
    fake = FakeWhatsAppProvider()
    db_closed = _make_mock_db()
    db_closed.execute = AsyncMock(
        side_effect=[
            _scalar_res(branch),
            _scalar_res(cust),
            _scalar_res(conv_closed),
        ]
    )
    with pytest.raises(AppException) as exc:
        await WhatsAppService.send_message(
            db=db_closed,
            organization_id=org_id,
            branch_id=branch_id,
            to_phone="+919876543210",
            msg_type="text",
            body="Session expired check",
            provider=fake,
            as_of=now,
        )
    assert exc.value.code == "OUTSIDE_24H_WINDOW"

    # Template outside 24h window succeeds even after 2 transient failures (retries=2)
    fake.seed_transient_failures(2)
    db_tpl = _make_mock_db()
    db_tpl.execute = AsyncMock(
        side_effect=[
            _scalar_res(None),  # idempotency check
            _scalar_res(branch),
            _scalar_res(cust),
            _scalar_res(conv_closed),
        ]
    )
    sent_msg = await WhatsAppService.send_message(
        db=db_tpl,
        organization_id=org_id,
        branch_id=branch_id,
        to_phone="+919876543210",
        msg_type="template",
        template_key="booking_confirmation",
        template_vars={
            "customer_name": "Meera",
            "service_name": "Hair Spa",
            "appointment_time": "Tomorrow 11:00 AM",
            "branch_name": "Park Street",
        },
        idempotency_key="confirm:123",
        provider=fake,
        max_retries=3,
        retry_backoff_seconds=0.0,
        as_of=now,
    )
    assert sent_msg.status == "sent"
    assert sent_msg.retry_count == 2
    assert sent_msg.wa_message_id.startswith("wamid.fake.")
    assert sent_msg.template_name == "salon360_booking_confirmation"

    # Interactive buttons within active 24h window succeed
    conv_open = WhatsAppConversation(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        wa_phone="+919876543210",
        last_inbound_at=now - timedelta(hours=2),
    )
    db_open = _make_mock_db()
    db_open.execute = AsyncMock(
        side_effect=[
            _scalar_res(branch),
            _scalar_res(cust),
            _scalar_res(conv_open),
        ]
    )
    inter_msg = await WhatsAppService.send_message(
        db=db_open,
        organization_id=org_id,
        branch_id=branch_id,
        to_phone="+919876543210",
        msg_type="interactive",
        body="Would you like to confirm 11:00 AM?",
        buttons=[InteractiveButton(id="yes", title="Confirm"), InteractiveButton(id="no", title="Cancel")],
        provider=fake,
        as_of=now,
    )
    assert inter_msg.status == "sent"
    assert inter_msg.msg_type == "interactive"

    # Missing template variable fails validation cleanly
    with pytest.raises(AppException) as exc_tpl:
        validate_and_build_components("booking_confirmation", {"customer_name": "Meera"})
    assert exc_tpl.value.code == "MISSING_TEMPLATE_PARAMS"


# ============================================================================
# 4. WEBHOOK & MANAGEMENT API ROUTER TESTS
# ============================================================================


def test_whatsapp_webhook_and_management_endpoints():
    app = create_app()
    client = TestClient(app)

    # 1. GET handshake verification (Meta Cloud format)
    with patch("app.services.whatsapp.whatsapp_service.get_whatsapp_provider", return_value=FakeWhatsAppProvider(verify_token="tok_xyz")):
        ok_res = client.get("/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=tok_xyz&hub.challenge=98765")
        assert ok_res.status_code == status.HTTP_200_OK
        assert ok_res.text == "98765"

        bad_res = client.get("/api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=98765")
        assert bad_res.status_code == status.HTTP_403_FORBIDDEN

    # 2. Invalid POST webhook signature rejected with 403
    mock_db = _make_mock_db()
    app.dependency_overrides[get_db] = lambda: mock_db
    with patch("app.services.whatsapp.whatsapp_service.get_whatsapp_provider", return_value=FakeWhatsAppProvider(app_secret="sec_abc")):
        bad_post = client.post(
            "/api/v1/webhooks/whatsapp",
            content=b'{"object":"whatsapp_business_account","entry":[]}',
            headers={"X-Hub-Signature-256": "sha256=invalid", "Content-Type": "application/json"},
        )
    assert bad_post.status_code == status.HTTP_403_FORBIDDEN

    # 3. RBAC enforcement on /api/v1/whatsapp/*
    org_id = uuid.uuid4()
    no_perm_user = _user(perms=["appointments.read"], org_id=org_id, role="stylist")
    app.dependency_overrides[get_current_user] = lambda: no_perm_user
    assert client.get("/api/v1/whatsapp/status").status_code == status.HTTP_403_FORBIDDEN
    assert client.post(
        "/api/v1/whatsapp/sandbox/simulate-webhook",
        json={"from_phone": "+919876543210", "body": "Hi"},
    ).status_code == status.HTTP_403_FORBIDDEN

    owner_user = _user(perms=["*"], org_id=org_id, role="owner")
    app.dependency_overrides[get_current_user] = lambda: owner_user
    status_db = _make_mock_db()
    status_db.execute = AsyncMock(side_effect=[_scalar_res(1), _scalar_res(2), _scalar_res(5), _scalar_res(3)])
    app.dependency_overrides[get_db] = lambda: status_db
    st_res = client.get("/api/v1/whatsapp/status")
    assert st_res.status_code == status.HTTP_200_OK
    assert st_res.json()["sandbox_mode"] is True

    tpl_res = client.get("/api/v1/whatsapp/templates")
    assert tpl_res.status_code == status.HTTP_200_OK
    assert any(t["key"] == "booking_confirmation" for t in tpl_res.json())

    app.dependency_overrides.clear()
