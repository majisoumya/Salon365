"""Unit & Integration Tests for Step 21: Notifications, Timezone Reminders, Retries & Escalations."""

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
from app.models.appointment import Appointment
from app.models.customer import Customer
from app.models.notification import Notification
from app.models.payment import Payment
from app.models.tenancy import Branch
from app.models.whatsapp import WhatsAppMessage
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.services.notifications.notification_service import NotificationService
from app.services.whatsapp.provider import OutboundSendResult
from app.services.whatsapp.template_registry import TEMPLATE_REGISTRY, validate_and_build_components
from app.workers.celery_app import BEAT_SCHEDULE, celery_app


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
    return res


def _user(perms=None, org_id=None, role="owner"):
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email="owner@salon360.test",
        full_name="Owner User",
        roles=[RoleBranchAssignment(role=role, branch_id=None, permissions=list(perms or ["*"]))],
        permissions=list(perms or ["*"]),
        is_active=True,
    )


def _sample_appt(org_id, branch_id, cust_id, status="confirmed", version=1, start_at=None):
    cust = Customer(
        id=cust_id,
        organization_id=org_id,
        full_name="Meera Sen",
        phone_e164="+919876543210",
        whatsapp_opt_in=True,
        marketing_opt_in=True,
    )
    br = Branch(
        id=branch_id,
        organization_id=org_id,
        name="Park Street",
        timezone="Asia/Kolkata",
    )
    svc_line = SimpleNamespace(service=SimpleNamespace(name="Signature Haircut"), staff=None, duration_min=45)
    start_dt = start_at or datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)  # 14:30 IST
    return SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        status=status,
        version=version,
        start_at=start_dt,
        end_at=start_dt + timedelta(minutes=45),
        subtotal=Decimal("500.00"),
        discount_total=Decimal("0.00"),
        wallet_applied=Decimal("0.00"),
        grand_total=Decimal("500.00"),
        balance_due=Decimal("500.00"),
        customer=cust,
        branch=br,
        services=[svc_line],
    )


# ============================================================================
# 1. TEMPLATES & CELERY WORKER REGISTRATION
# ============================================================================


def test_step21_templates_and_celery_schedule_registered():
    for key in (
        "booking_confirmation",
        "payment_link",
        "payment_verified",
        "payment_failed",
        "appointment_reminder_24h",
        "appointment_reminder_2h",
        "booking_rescheduled",
        "booking_cancelled",
        "staff_escalation_alert",
    ):
        assert key in TEMPLATE_REGISTRY

    tpl, comps = validate_and_build_components(
        "payment_verified",
        {
            "customer_name": "Meera Sen",
            "amount": "₹500.00",
            "service_name": "Haircut",
            "appointment_time": "10 Dec 2026, 02:30 PM",
        },
    )
    assert tpl.provider_name == "salon360_payment_verified"
    assert len(comps[0]["parameters"]) == 4

    assert "app.workers.reminders.run_due_reminders_task" in BEAT_SCHEDULE.get(
        "scan-due-appointment-reminders-every-5-min", {}
    ).get("task", "")
    if celery_app is not None:
        assert "scan-due-appointment-reminders-every-5-min" in celery_app.conf.beat_schedule


# ============================================================================
# 2. BOOKING CONFIRMATIONS & PAYMENT-VERIFIED STATUS GATING
# ============================================================================


@pytest.mark.asyncio
async def test_booking_confirmation_only_when_confirmed_and_deduplicated():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    # Cancelled/draft booking MUST NOT trigger confirmation or reminders
    cancelled_appt = _sample_appt(org_id, branch_id, cust_id, status="cancelled")
    db_pending = _make_mock_db()
    db_pending.execute.return_value = _scalar_res(None)
    with patch.object(NotificationService, "_load_appt_context", AsyncMock(return_value=cancelled_appt)):
        res_cancelled = await NotificationService.on_booking_confirmed(db_pending, org_id, cancelled_appt.id)
    assert res_cancelled is None

    # Confirmed booking dispatches booking_confirmation template & schedules [24h, 2h] reminders
    confirmed_appt = _sample_appt(org_id, branch_id, cust_id, status="confirmed")
    now_ref = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
    db_conf = _make_mock_db()
    # Calls: 1) check existing booking_confirmation -> None, 2-3) reminder 24h & 2h existing -> None
    db_conf.execute.side_effect = [_scalar_res(None), _scalar_res(None), _scalar_res(None)]

    sent_wa = WhatsAppMessage(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        conversation_id=uuid.uuid4(),
        direction="outbound",
        wa_message_id="wamid.conf.1",
        status="sent",
        sent_at=now_ref,
    )

    with (
        patch.object(NotificationService, "_load_appt_context", AsyncMock(return_value=confirmed_appt)),
        patch(
            "app.services.notifications.notification_service.SettingsService.get_effective_settings",
            AsyncMock(return_value={"notifications.enable_booking_notifications": True, "notifications.reminder_offsets_hours": [24, 2]}),
        ),
        patch.object(NotificationService, "_evaluate_consent_and_rules", AsyncMock(return_value=None)),
        patch(
            "app.services.notifications.notification_service.WhatsAppService.send_message",
            AsyncMock(return_value=sent_wa),
        ) as mock_send,
    ):
        notif = await NotificationService.on_booking_confirmed(db_conf, org_id, confirmed_appt.id, as_of=now_ref)

    assert notif is not None and notif.status == "sent" and notif.wa_message_id == "wamid.conf.1"
    assert mock_send.call_args.kwargs["template_key"] == "booking_confirmation"

    added_notifs = [c.args[0] for c in db_conf.add.call_args_list if isinstance(c.args[0], Notification)]
    reminders = [n for n in added_notifs if n.notification_type.startswith("reminder_")]
    assert len(reminders) == 2
    # 14:30 IST (09:00 UTC) minus 24h = 2026-12-09 09:00 UTC; minus 2h = 2026-12-10 07:00 UTC
    assert {r.scheduled_for for r in reminders} == {
        datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 10, 7, 0, tzinfo=timezone.utc),
    }


@pytest.mark.asyncio
async def test_payment_notices_follow_verified_status_only():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    appt = _sample_appt(org_id, branch_id, cust_id, status="confirmed")

    # 1. Unverified 'created' status emits nothing
    pay_created = Payment(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, appointment_id=appt.id, amount=Decimal("500.00"), status="created"
    )
    db0 = _make_mock_db()
    with patch.object(NotificationService, "_load_appt_context", AsyncMock(return_value=appt)):
        assert await NotificationService.on_payment_status_notice(db0, pay_created) is None

    # 2. Verified 'paid' status emits 'payment_verified' AND calls on_booking_confirmed
    pay_paid = Payment(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, appointment_id=appt.id, amount=Decimal("500.00"), status="paid"
    )
    db1 = _make_mock_db()
    db1.execute.return_value = _scalar_res(None)
    sent_wa = WhatsAppMessage(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, conversation_id=uuid.uuid4(), direction="outbound", wa_message_id="wamid.pay.1", status="sent"
    )
    with (
        patch.object(NotificationService, "_load_appt_context", AsyncMock(return_value=appt)),
        patch.object(NotificationService, "_evaluate_consent_and_rules", AsyncMock(return_value=None)),
        patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock(return_value=sent_wa)),
        patch.object(NotificationService, "on_booking_confirmed", AsyncMock()) as mock_book_conf,
    ):
        n_paid = await NotificationService.on_payment_status_notice(db1, pay_paid)

    assert n_paid is not None and n_paid.notification_type == "payment_verified" and n_paid.status == "sent"
    assert mock_book_conf.call_count == 1


# ============================================================================
# 3. RESCHEDULE, CANCELLATION & DUPLICATE / STALE REMINDER PROTECTION
# ============================================================================


@pytest.mark.asyncio
async def test_reschedule_cancels_old_reminders_and_schedules_new_version():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    appt_v2 = _sample_appt(org_id, branch_id, cust_id, status="confirmed", version=2)
    old_rem = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        appointment_id=appt_v2.id,
        notification_type="reminder_24h",
        dedupe_key=f"reminder:{appt_v2.id}:v1:24h",
        status="scheduled",
        appointment_version=1,
        scheduled_for=datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc),
    )

    now_ref = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)
    db = _make_mock_db()
    # Calls: 1) cancel old reminders -> [old_rem], 2) get_or_create booking_rescheduled -> None, 3-4) v2 reminders -> None
    db.execute.side_effect = [_list_res([old_rem]), _scalar_res(None), _scalar_res(None), _scalar_res(None)]

    sent_wa = WhatsAppMessage(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, conversation_id=uuid.uuid4(), direction="outbound", wa_message_id="wamid.resched.1", status="sent"
    )
    with (
        patch.object(NotificationService, "_load_appt_context", AsyncMock(return_value=appt_v2)),
        patch(
            "app.services.notifications.notification_service.SettingsService.get_effective_settings",
            AsyncMock(return_value={"notifications.reminder_offsets_hours": [24, 2]}),
        ),
        patch.object(NotificationService, "_evaluate_consent_and_rules", AsyncMock(return_value=None)),
        patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock(return_value=sent_wa)) as mock_send,
    ):
        notif = await NotificationService.on_booking_rescheduled(db, org_id, appt_v2.id, as_of=now_ref)

    assert old_rem.status == "cancelled"
    assert notif is not None and notif.template_key == "booking_rescheduled" and notif.status == "sent"
    assert mock_send.call_args.kwargs["template_key"] == "booking_rescheduled"

    added_notifs = [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], Notification)]
    v2_reminders = [n for n in added_notifs if n.notification_type.startswith("reminder_")]
    assert len(v2_reminders) == 2
    assert all(r.appointment_version == 2 and ":v2:" in r.dedupe_key for r in v2_reminders)


@pytest.mark.asyncio
async def test_process_due_reminders_skips_stale_cancelled_appointments():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    appt_id = uuid.uuid4()
    stale_rem = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        appointment_id=appt_id,
        notification_type="reminder_2h",
        dedupe_key=f"reminder:{appt_id}:v1:2h",
        status="scheduled",
        appointment_version=1,
        scheduled_for=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    cancelled_appt = SimpleNamespace(id=appt_id, status="cancelled", version=1)

    db = _make_mock_db()
    db.execute.side_effect = [_list_res([stale_rem]), _scalar_res(cancelled_appt)]

    with patch.object(NotificationService, "dispatch_notification", AsyncMock()) as mock_disp:
        stats = await NotificationService.process_due_reminders(db, organization_id=org_id)

    assert stats.checked == 1
    assert stats.cancelled_stale == 1
    assert stats.sent == 0
    assert stale_rem.status == "cancelled"
    assert mock_disp.call_count == 0


# ============================================================================
# 4. CONSENT, RETRIES, PERMANENT ERRORS & DELIVERY STATUS SYNC
# ============================================================================


@pytest.mark.asyncio
async def test_consent_opt_out_and_quiet_hours_skip_provider():
    org_id, branch_id, cust_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    opted_out_cust = Customer(
        id=cust_id, organization_id=org_id, full_name="Opt Out", phone_e164="+919876543210", whatsapp_opt_in=False, marketing_opt_in=False
    )
    notif = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        recipient_phone="+919876543210",
        channel="whatsapp",
        category="transactional",
        notification_type="booking_confirmation",
        template_key="booking_confirmation",
        template_vars={"customer_name": "A", "service_name": "B", "appointment_time": "C", "branch_name": "D"},
        dedupe_key="consent_test_1",
        status="scheduled",
        scheduled_for=datetime.now(timezone.utc),
    )
    db = _make_mock_db()
    db.execute.return_value = _scalar_res(opted_out_cust)

    with patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock()) as mock_send:
        res = await NotificationService.dispatch_notification(db, notif)

    assert res.status == "skipped"
    assert res.skip_or_error_reason == "CUSTOMER_WHATSAPP_OPTED_OUT"
    assert mock_send.call_count == 0

    # Marketing during quiet hours (22:30 IST = 17:00 UTC) must skip cleanly
    mkt_cust = Customer(
        id=cust_id, organization_id=org_id, full_name="Mkt", phone_e164="+919876543210", whatsapp_opt_in=True, marketing_opt_in=True
    )
    br = Branch(id=branch_id, organization_id=org_id, name="Park St", timezone="Asia/Kolkata")
    mkt_notif = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        recipient_phone="+919876543210",
        channel="whatsapp",
        category="marketing",
        notification_type="repeat_service_reminder",
        template_key="repeat_service_reminder",
        template_vars={"customer_name": "Mkt", "service_name": "Haircut"},
        dedupe_key="quiet_test_1",
        status="scheduled",
        scheduled_for=datetime(2026, 12, 10, 17, 0, tzinfo=timezone.utc),
    )
    db2 = _make_mock_db()
    db2.execute.side_effect = [_scalar_res(mkt_cust), _scalar_res(br)]
    with (
        patch("app.services.notifications.notification_service.SettingsService.get_effective_settings", AsyncMock(return_value={"notifications.quiet_hours_start": "21:00", "notifications.quiet_hours_end": "09:00"})),
        patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock()) as mock_send_2,
    ):
        res_mkt = await NotificationService.dispatch_notification(db2, mkt_notif, as_of=datetime(2026, 12, 10, 17, 0, tzinfo=timezone.utc))
    assert res_mkt.status == "skipped" and res_mkt.skip_or_error_reason == "QUIET_HOURS_ACTIVE"
    assert mock_send_2.call_count == 0


@pytest.mark.asyncio
async def test_retry_backoff_permanent_failure_and_delivery_sync():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    now_ref = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

    # 1. Transient failure -> status='queued', retry_count=1, next_retry_at=+1m
    notif_transient = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        recipient_phone="+919876543210",
        channel="whatsapp",
        category="transactional",
        notification_type="booking_confirmation",
        template_key="booking_confirmation",
        template_vars={"customer_name": "A", "service_name": "B", "appointment_time": "C", "branch_name": "D"},
        dedupe_key="retry_test_1",
        status="scheduled",
        retry_count=0,
        max_retries=3,
        scheduled_for=now_ref,
    )
    failed_transient_msg = WhatsAppMessage(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        conversation_id=uuid.uuid4(),
        direction="outbound",
        status="failed",
        error_code="HTTP_503",
        error_message="Upstream rate limit",
    )
    db1 = _make_mock_db()
    with (
        patch.object(NotificationService, "_evaluate_consent_and_rules", AsyncMock(return_value=None)),
        patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock(return_value=failed_transient_msg)),
    ):
        r1 = await NotificationService.dispatch_notification(db1, notif_transient, as_of=now_ref)
    assert r1.status == "queued"
    assert r1.retry_count == 1
    assert r1.next_retry_at == now_ref + timedelta(minutes=1)

    # 2. Permanent Meta failure (131026) -> immediate status='failed', no retry
    notif_perm = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        recipient_phone="+919876543210",
        channel="whatsapp",
        category="transactional",
        notification_type="booking_confirmation",
        template_key="booking_confirmation",
        template_vars={"customer_name": "A", "service_name": "B", "appointment_time": "C", "branch_name": "D"},
        dedupe_key="perm_test_1",
        status="scheduled",
        retry_count=0,
        max_retries=3,
        scheduled_for=now_ref,
    )
    failed_perm_msg = WhatsAppMessage(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        conversation_id=uuid.uuid4(),
        direction="outbound",
        status="failed",
        error_code="131026",
        error_message="Message undeliverable",
    )
    with (
        patch.object(NotificationService, "_evaluate_consent_and_rules", AsyncMock(return_value=None)),
        patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock(return_value=failed_perm_msg)),
    ):
        r2 = await NotificationService.dispatch_notification(db1, notif_perm, as_of=now_ref)
    assert r2.status == "failed" and r2.next_retry_at is None and r2.error_code == "131026"

    # 3. Delivery status webhook sync monotonic progression (sent -> delivered -> read, ignores stale sent)
    notif_sync = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        channel="whatsapp",
        category="transactional",
        notification_type="booking_confirmation",
        dedupe_key="sync_1",
        status="sent",
        wa_message_id="wamid.sync.1",
        scheduled_for=now_ref,
    )
    db_sync = _make_mock_db()
    db_sync.execute.return_value = _scalar_res(notif_sync)
    await NotificationService.sync_delivery_status(db_sync, "wamid.sync.1", "read", now_ref + timedelta(minutes=2))
    assert notif_sync.status == "read" and notif_sync.delivered_at is not None and notif_sync.read_at is not None
    # Out-of-order stale 'sent' does not downgrade 'read'
    await NotificationService.sync_delivery_status(db_sync, "wamid.sync.1", "sent", now_ref)
    assert notif_sync.status == "read"


# ============================================================================
# 5. STAFF ESCALATION & API ENDPOINTS / RBAC
# ============================================================================


@pytest.mark.asyncio
async def test_staff_escalation_dashboard_and_whatsapp_channel():
    org_id, branch_id, conv_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    br = Branch(id=branch_id, organization_id=org_id, name="Park Street", timezone="Asia/Kolkata")
    db = _make_mock_db()
    db.execute.side_effect = [_scalar_res(br), _scalar_res(None), _scalar_res(None)]

    sent_wa = WhatsAppMessage(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, conversation_id=uuid.uuid4(), direction="outbound", wa_message_id="wamid.esc.1", status="sent"
    )
    with (
        patch(
            "app.services.notifications.notification_service.SettingsService.get_effective_settings",
            AsyncMock(return_value={"notifications.staff_escalation_phones": ["+919988776655"]}),
        ),
        patch("app.services.notifications.notification_service.WhatsAppService.send_message", AsyncMock(return_value=sent_wa)) as mock_send,
    ):
        notifs = await NotificationService.on_staff_escalation(
            db=db,
            organization_id=org_id,
            branch_id=branch_id,
            conversation_id=conv_id,
            customer_phone="+919876543210",
            reason="complaint",
            summary="Customer asked for manager",
            dedupe_token="esc_unit_1",
        )

    assert len(notifs) == 2
    assert notifs[0].channel == "staff_dashboard" and notifs[0].status == "sent"
    assert notifs[1].channel == "whatsapp" and notifs[1].status == "sent"
    assert notifs[1].template_key == "staff_escalation_alert"
    # Customer phone masked in alert payload
    assert "3210" in notifs[1].template_vars["customer_phone"] and "+919876543210" not in notifs[1].template_vars["customer_phone"]
    assert mock_send.call_args.kwargs["to_phone"] == "+919988776655"


def test_notifications_api_and_rbac():
    app = create_app()
    org_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)
    mock_db = _make_mock_db()

    app.dependency_overrides[get_db] = lambda: mock_db
    # Receptionist with read-only perms cannot trigger manual reminder processing
    app.dependency_overrides[get_current_user] = lambda: _user(perms=["conversations.read"], org_id=org_id, role="receptionist")

    client = TestClient(app)
    r_forbidden = client.post("/api/v1/notifications/reminders/process")
    assert r_forbidden.status_code == 403

    # Owner can list notifications, escalations, and process due reminders
    app.dependency_overrides[get_current_user] = lambda: _user(perms=["*"], org_id=org_id, role="owner")
    sample_notif = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=uuid.uuid4(),
        channel="staff_dashboard",
        category="escalation",
        notification_type="staff_escalation",
        dedupe_key="esc_api_1",
        status="sent",
        retry_count=0,
        max_retries=3,
        scheduled_for=now_utc,
        created_at=now_utc,
        updated_at=now_utc,
    )
    mock_db.execute.return_value = _list_res([sample_notif])
    r_list = client.get("/api/v1/notifications")
    assert r_list.status_code == 200 and r_list.json()[0]["notification_type"] == "staff_escalation"

    r_esc = client.get("/api/v1/notifications/escalations")
    assert r_esc.status_code == 200 and len(r_esc.json()) == 1

    mock_db.execute.return_value = _list_res([])
    r_proc = client.post("/api/v1/notifications/reminders/process")
    assert r_proc.status_code == 200 and r_proc.json()["checked"] == 0


@pytest.mark.asyncio
async def test_email_job_service_processes_and_retries_with_backoff():
    from app.models.notification import EmailJob
    from app.services.notifications.email_job_service import EmailJobService

    now_utc = datetime.now(timezone.utc)
    job = EmailJob(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        appointment_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        recipient_email="guest@example.com",
        template_type="booking_confirmation",
        payload={
            "customer_name": "Ananya",
            "service_name": "Signature Cut",
            "stylist_name": "Amit",
            "branch_name": "Kolkata Flagship",
            "branch_address": "Salt Lake",
            "branch_phone": "+919800000000",
            "appointment_time": "18 Dec 2026, 02:00 PM",
            "duration_min": 45,
            "booking_ref": "S360-KOL01-12345678",
            "status_label": "Booking Confirmed",
            "subtotal": "1300.00",
            "discount_total": "0.00",
            "wallet_applied": "0.00",
            "grand_total": "1300.00",
            "balance_due": "1300.00",
            "start_at_iso": now_utc.isoformat(),
            "end_at_iso": (now_utc + timedelta(minutes=45)).isoformat(),
        },
        status="pending",
        attempt_count=0,
        max_attempts=3,
        idempotency_key=f"email:booking_confirmation:{uuid.uuid4()}:v1",
    )

    # 1. Transient SMTP failure requeues with exponential backoff
    db_fail = _make_mock_db()
    db_fail.execute.return_value = _list_res([job])
    with patch(
        "app.services.notifications.notification_service.NotificationService._send_smtp_booking_email_sync",
        side_effect=RuntimeError("SMTP timeout"),
    ):
        res_fail = await EmailJobService.process_due_jobs(db_fail, limit=5, as_of=now_utc)
        assert res_fail["requeued"] == 1
        assert job.status == "pending"
        assert job.attempt_count == 1
        assert job.next_retry_at is not None and job.next_retry_at > now_utc

    # 2. Successful SMTP marks job sent
    db_ok = _make_mock_db()
    db_ok.execute.return_value = _list_res([job])
    with patch(
        "app.services.notifications.notification_service.NotificationService._send_smtp_booking_email_sync",
        return_value=True,
    ):
        res_ok = await EmailJobService.process_due_jobs(db_ok, limit=5, as_of=now_utc + timedelta(minutes=5))
        assert res_ok["sent"] == 1
        assert job.status == "sent"
        assert job.sent_at is not None
        assert job.last_error is None


def test_email_jobs_cron_endpoint_requires_secret(monkeypatch):
    app = create_app()
    mock_db = _make_mock_db()
    mock_db.execute.return_value = _list_res([])
    app.dependency_overrides[get_db] = lambda: mock_db
    monkeypatch.setenv("CRON_SECRET", "super-secret-cron-token")

    client = TestClient(app)
    r_unauth = client.post("/api/v1/notifications/email-jobs/process")
    assert r_unauth.status_code == 401

    r_auth = client.post(
        "/api/v1/notifications/email-jobs/process",
        headers={"Authorization": "Bearer super-secret-cron-token"},
    )
    assert r_auth.status_code == 200
    assert r_auth.json() == {"claimed": 0, "sent": 0, "requeued": 0, "failed": 0}
