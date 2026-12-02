"""Unit & Integration Tests for Step 22: Customer Segments, Retention Rules & Campaigns."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment
from app.models.audit import AuditLog
from app.models.customer import Customer, CustomerPreference
from app.models.marketing import Campaign, CampaignRecipient, CustomerSegment, RetentionRule
from app.models.notification import Notification
from app.models.tenancy import Branch
from app.models.wallet import Wallet
from app.models.whatsapp import WhatsAppMessage
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.marketing import RetentionRuleUpdate, SegmentCriteria, SegmentRuleCondition
from app.services.marketing.retention_service import RetentionService
from app.services.marketing.segment_service import SegmentService
from app.services.notifications.notification_service import NotificationService
from app.workers.celery_app import BEAT_SCHEDULE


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


# ============================================================================
# 1. SEGMENT CRITERIA EVALUATION, CONSENT FILTERING & PRIVACY MASKING
# ============================================================================


@pytest.mark.asyncio
async def test_segment_criteria_and_privacy_masking():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    now_utc = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    srv_hair_id = uuid.uuid4()

    c_vip = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="Riya Sen",
        phone_e164="+919876543210",
        marketing_opt_in=True,
        whatsapp_opt_in=True,
        date_of_birth=date(1995, 12, 10),
        last_visit_at=now_utc - timedelta(days=75),
        created_at=now_utc - timedelta(days=120),
    )
    c_opted_out = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="Kavya OptOut",
        phone_e164="+919876500001",
        marketing_opt_in=False,
        marketing_opt_out_at=now_utc - timedelta(days=2),
        whatsapp_opt_in=True,
        last_visit_at=now_utc - timedelta(days=90),
        created_at=now_utc - timedelta(days=150),
    )
    c_recent = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="Dia Recent",
        phone_e164="+919876500002",
        marketing_opt_in=True,
        whatsapp_opt_in=True,
        last_visit_at=now_utc - timedelta(days=5),
        created_at=now_utc - timedelta(days=10),
    )

    appts = [
        Appointment(
            id=uuid.uuid4(),
            organization_id=org_id,
            branch_id=branch_id,
            customer_id=c_vip.id,
            status="completed",
            start_at=now_utc - timedelta(days=75),
            end_at=now_utc - timedelta(days=75),
            grand_total=Decimal("6500.00"),
        ),
        Appointment(
            id=uuid.uuid4(),
            organization_id=org_id,
            branch_id=branch_id,
            customer_id=c_opted_out.id,
            status="completed",
            start_at=now_utc - timedelta(days=90),
            end_at=now_utc - timedelta(days=90),
            grand_total=Decimal("7000.00"),
        ),
    ]
    wallet = Wallet(id=uuid.uuid4(), organization_id=org_id, customer_id=c_vip.id, cached_balance=Decimal("500.00"))
    svc_rows = [(c_vip.id, srv_hair_id, "Hair")]

    db = _make_mock_db()
    # load_customer_snapshots queries: customers, completed appts, wallets, visited service categories
    db.execute.side_effect = [
        _list_res([c_vip, c_opted_out, c_recent]),
        _list_res(appts),
        _list_res([wallet]),
        _list_res(svc_rows),
    ]

    criteria = SegmentCriteria(
        match_mode="all",
        rules=[
            SegmentRuleCondition(field="last_visit_days_ago", op=">=", value=60),
            SegmentRuleCondition(field="total_spend", op=">=", value=5000),
            SegmentRuleCondition(field="has_wallet_balance", op="=", value=True),
            SegmentRuleCondition(field="visited_service_category", op="in", value=["hair"]),
        ],
    )
    preview = await SegmentService.preview_segment(db, org_id, criteria, as_of=now_utc)

    assert preview.total_matched == 1  # only Riya Sen has wallet + hair category + >=60d + >=5000
    assert preview.eligible_opted_in_count == 1
    assert preview.sample[0].full_name == "Riya Sen"
    assert "+919876543210" not in preview.sample[0].masked_phone
    assert "3210" in preview.sample[0].masked_phone

    # Lapsed 60+ days without wallet/category matches BOTH Riya (opted-in) and Kavya (opted-out)
    db2 = _make_mock_db()
    db2.execute.side_effect = [
        _list_res([c_vip, c_opted_out, c_recent]),
        _list_res(appts),
        _list_res([wallet]),
        _list_res(svc_rows),
    ]
    lapsed_preview = await SegmentService.preview_segment(
        db2,
        org_id,
        SegmentCriteria(
            match_mode="all",
            rules=[SegmentRuleCondition(field="last_visit_days_ago", op=">=", value=60)],
        ),
        as_of=now_utc,
    )
    assert lapsed_preview.total_matched == 2
    assert lapsed_preview.eligible_opted_in_count == 1
    assert lapsed_preview.excluded_opt_out_count == 1


# ============================================================================
# 2. RETENTION RULE DEFAULTS, CONFIGURATION & CONSENT/QUIET HOURS/DEDUPE
# ============================================================================


@pytest.mark.asyncio
async def test_retention_rule_defaults_and_owner_configuration():
    org_id = uuid.uuid4()
    db = _make_mock_db()
    db.execute.return_value = _list_res([])
    rules = await RetentionService.list_or_init_rules(db, org_id)

    by_type = {r.rule_type: r for r in rules}
    assert by_type["post_treatment_followup"].is_enabled is True
    assert by_type["repeat_service"].is_enabled is False
    assert by_type["inactive_winback"].is_enabled is False
    assert by_type["birthday_campaign"].is_enabled is False

    # Enable & configure inactive_winback
    db2 = _make_mock_db()
    db2.execute.return_value = _list_res(rules)
    updated = await RetentionService.update_rule(
        db2,
        org_id,
        "inactive_winback",
        RetentionRuleUpdate(is_enabled=True, cooldown_days=45, config={"inactive_days": 90, "offer_text": "25% off"}),
        actor_user=_user(org_id=org_id),
    )
    assert updated.is_enabled is True
    assert updated.cooldown_days == 45
    assert updated.config["inactive_days"] == 90
    assert any(isinstance(c.args[0], AuditLog) for c in db2.add.call_args_list)


@pytest.mark.asyncio
async def test_retention_rules_respect_quiet_hours_consent_and_future_bookings():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    br = Branch(id=branch_id, organization_id=org_id, name="Park Street", timezone="Asia/Kolkata")

    # 1. During quiet hours (22:30 IST = 17:00 UTC), marketing rules defer cleanly
    quiet_utc = datetime(2026, 12, 10, 17, 0, tzinfo=timezone.utc)
    winback_rule = RetentionRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        rule_type="inactive_winback",
        name="Win-Back",
        is_enabled=True,
        template_key="inactive_winback",
        cooldown_days=30,
        config={"inactive_days": 60, "offer_text": "15% off"},
    )
    db_quiet = _make_mock_db()
    db_quiet.execute.side_effect = [
        _list_res([winback_rule]),  # list_or_init_rules
        _list_res([br]),            # branches
        _list_res([]),              # future booked
    ]
    with patch(
        "app.services.marketing.retention_service.SettingsService.get_effective_settings",
        AsyncMock(return_value={"notifications.max_marketing_per_week": 2, "notifications.quiet_hours_start": "21:00", "notifications.quiet_hours_end": "09:00"}),
    ):
        res_quiet = await RetentionService.run_retention_rules(
            db_quiet, org_id, rule_types=["inactive_winback"], as_of=quiet_utc
        )
    assert res_quiet.skipped_quiet_hours == 1
    assert res_quiet.notifications_sent == 0

    # 2. During daytime (11:00 IST = 05:30 UTC): birthday rule sends to opted-in client matching today's DOB, skips future-booked for winback
    day_utc = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)
    bday_rule = RetentionRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        rule_type="birthday_campaign",
        name="Birthday",
        is_enabled=True,
        template_key="birthday_offer",
        cooldown_days=330,
        config={"days_before": 0, "offer_text": "20% birthday privilege"},
    )
    c_bday = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="Asha Birthday",
        phone_e164="+919811112222",
        marketing_opt_in=True,
        whatsapp_opt_in=True,
        date_of_birth=date(1994, 12, 10),
        preferred_branch_id=branch_id,
    )
    c_optout_bday = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="NoConsent Bday",
        phone_e164="+919811113333",
        marketing_opt_in=False,
        whatsapp_opt_in=True,
        date_of_birth=date(1992, 12, 10),
        preferred_branch_id=branch_id,
    )
    sent_wa = WhatsAppMessage(
        id=uuid.uuid4(), organization_id=org_id, branch_id=branch_id, conversation_id=uuid.uuid4(), direction="outbound", wa_message_id="wamid.bday.1", status="sent"
    )
    db_bday = _make_mock_db()
    db_bday.execute.side_effect = [
        _list_res([bday_rule]),
        _list_res([br]),
        _list_res([]),                          # future booked
        _list_res([c_bday, c_optout_bday]),     # DOB candidates
        _scalar_res(0),                         # weekly freq cap count -> 0
        _scalar_res(None),                      # _get_or_create_notification -> None (new)
    ]
    with (
        patch(
            "app.services.marketing.retention_service.SettingsService.get_effective_settings",
            AsyncMock(return_value={"notifications.max_marketing_per_week": 2, "notifications.quiet_hours_start": "21:00", "notifications.quiet_hours_end": "09:00"}),
        ),
        patch.object(NotificationService, "dispatch_notification", AsyncMock(return_value=Notification(status="sent"))) as mock_disp,
    ):
        res_bday = await RetentionService.run_retention_rules(
            db_bday, org_id, rule_types=["birthday_campaign"], as_of=day_utc
        )

    assert res_bday.notifications_sent == 1
    assert res_bday.skipped_opt_out == 1
    assert mock_disp.call_count == 1
    assert mock_disp.call_args.args[1].dedupe_key == f"ret:birthday:{c_bday.id}:2026"


# ============================================================================
# 3. FREQUENCY CAP, OPT-OUT CANCELLATION, REPEAT SERVICE & FOLLOWUP RULES
# ============================================================================


@pytest.mark.asyncio
async def test_repeat_service_freq_cap_and_opt_out_cancellation():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    day_utc = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)
    br = Branch(id=branch_id, organization_id=org_id, name="Park St", timezone="Asia/Kolkata")
    repeat_rule = RetentionRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        rule_type="repeat_service",
        name="Repeat Hair",
        is_enabled=True,
        template_key="repeat_service_reminder",
        cooldown_days=14,
        config={"lead_days_before_due": 3, "default_interval_days": 30},
    )
    cust_capped = Customer(
        id=uuid.uuid4(),
        organization_id=org_id,
        full_name="Capped Guest",
        phone_e164="+919822223333",
        marketing_opt_in=True,
        whatsapp_opt_in=True,
    )
    srv_id = uuid.uuid4()
    completed_30d_ago = day_utc - timedelta(days=28)  # 30 - 3 = 27d elapsed <= 28d -> DUE!

    db = _make_mock_db()
    db.execute.side_effect = [
        _list_res([repeat_rule]),
        _list_res([br]),
        _list_res([]),  # future booked
        _list_res([(cust_capped.id, branch_id, completed_30d_ago, completed_30d_ago, srv_id, "Root Touch-Up", 30)]),
        _scalar_res(cust_capped),
        _scalar_res(None),  # _has_recent_notification_by_type -> None
        _scalar_res(2),     # _marketing_sends_last_7_days -> 2 (>= max 2/week -> capped!)
    ]
    with patch(
        "app.services.marketing.retention_service.SettingsService.get_effective_settings",
        AsyncMock(return_value={"notifications.max_marketing_per_week": 2, "notifications.quiet_hours_start": "21:00", "notifications.quiet_hours_end": "09:00"}),
    ):
        res = await RetentionService.run_retention_rules(
            db, org_id, rule_types=["repeat_service"], as_of=day_utc
        )

    assert res.skipped_freq_cap == 1
    assert res.notifications_sent == 0

    # Opt-out keyword immediately cancels scheduled marketing notifications
    sched_mkt = Notification(
        id=uuid.uuid4(),
        organization_id=org_id,
        customer_id=cust_capped.id,
        category="marketing",
        notification_type="repeat_service_reminder",
        dedupe_key="opt_out_cancel_1",
        status="scheduled",
        scheduled_for=day_utc,
    )
    db_opt = _make_mock_db()
    db_opt.execute.return_value = _list_res([sched_mkt])
    cancelled_cnt = await RetentionService.cancel_marketing_on_opt_out(db_opt, org_id, cust_capped.id, as_of=day_utc)
    assert cancelled_cnt == 1 and sched_mkt.status == "cancelled"


# ============================================================================
# 4. CAMPAIGN MATERIALIZATION, DEDUP, API & BEAT WORKER SCHEDULE
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_processing_consent_and_deduplication():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    day_utc = datetime(2026, 12, 10, 5, 30, tzinfo=timezone.utc)
    br = Branch(id=branch_id, organization_id=org_id, name="Park St", timezone="Asia/Kolkata")
    camp = Campaign(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        segment_id=None,
        name="Winter Spa Week",
        campaign_type="festive_offer",
        template_key="festive_offer",
        template_vars={"offer_text": "20% off Spa"},
        schedule_at=day_utc - timedelta(minutes=5),
        status="scheduled",
        approval_status="approved",
    )
    c_ok = Customer(id=uuid.uuid4(), organization_id=org_id, full_name="OptIn", phone_e164="+919800000001", marketing_opt_in=True, whatsapp_opt_in=True, preferred_branch_id=branch_id)
    c_no = Customer(id=uuid.uuid4(), organization_id=org_id, full_name="OptOut", phone_e164="+919800000002", marketing_opt_in=False, whatsapp_opt_in=True, preferred_branch_id=branch_id)

    db = _make_mock_db()
    db.execute.side_effect = [
        _list_res([camp]),          # due campaigns
        _list_res([br]),            # branches
        _list_res([c_ok, c_no]),    # load_customer_snapshots -> customers
        _list_res([]),              # appts
        _list_res([]),              # wallets
        _list_res([]),              # services
        _scalar_res(None),          # CampaignRecipient check c_ok -> None
        _scalar_res(0),             # freq cap c_ok -> 0
        _scalar_res(None),          # _get_or_create_notification -> None
        _scalar_res(None),          # CampaignRecipient check c_no -> None
    ]
    with (
        patch(
            "app.services.marketing.retention_service.SettingsService.get_effective_settings",
            AsyncMock(return_value={"notifications.max_marketing_per_week": 2, "notifications.quiet_hours_start": "21:00", "notifications.quiet_hours_end": "09:00"}),
        ),
        patch.object(NotificationService, "dispatch_notification", AsyncMock(return_value=Notification(status="sent"))),
    ):
        run_sum = await RetentionService.process_due_campaigns(db, organization_id=org_id, as_of=day_utc)

    assert run_sum.campaigns_processed == 1
    assert run_sum.sent == 1
    assert run_sum.skipped_opt_out == 1
    assert camp.status == "completed"
    assert "scan-retention-and-campaigns-hourly" in BEAT_SCHEDULE


def test_marketing_api_and_rbac():
    app = create_app()
    org_id = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)
    mock_db = _make_mock_db()

    app.dependency_overrides[get_db] = lambda: mock_db
    # Stylist without marketing.manage gets 403
    app.dependency_overrides[get_current_user] = lambda: _user(perms=["appointments.read"], org_id=org_id, role="stylist")

    client = TestClient(app)
    assert client.get("/api/v1/marketing/retention-rules").status_code == 403
    assert client.post("/api/v1/marketing/retention-rules/run").status_code == 403

    # Owner with marketing.manage succeeds
    app.dependency_overrides[get_current_user] = lambda: _user(perms=["*"], org_id=org_id, role="owner")
    rule_row = RetentionRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        rule_type="inactive_winback",
        name="Inactive Win-Back",
        is_enabled=False,
        template_key="inactive_winback",
        config={"inactive_days": 60},
        cooldown_days=30,
        created_at=now_utc,
        updated_at=now_utc,
    )
    mock_db.execute.return_value = _list_res([rule_row])
    r_list = client.get("/api/v1/marketing/retention-rules")
    assert r_list.status_code == 200
    assert "inactive_winback" in {r["rule_type"] for r in r_list.json()}
