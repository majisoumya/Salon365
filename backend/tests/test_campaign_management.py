"""Unit & Integration Tests for Step 23: Marketing Campaign Management, Pricing Validation, Approval & Analytics."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.catalog import BranchService, Service
from app.models.marketing import Campaign, CampaignRecipient, CustomerSegment
from app.models.notification import Notification
from app.models.pricing import PricingRule
from app.models.tenancy import Branch
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.marketing import (
    CampaignCreate,
    CampaignOfferSpec,
    CampaignUpdate,
    SegmentCriteria,
    SegmentCustomerSample,
    SegmentPreviewResponse,
)
from app.schemas.pricing import QuoteRequest, QuoteRequestItem
from app.services.marketing.campaign_service import CampaignService
from app.services.marketing.retention_service import RetentionService
from app.services.notifications.notification_service import NotificationService
from app.services.pricing_service import PricingService


def _make_mock_db(spec_async: bool = False) -> AsyncMock:
    db = AsyncMock(spec=AsyncSession) if spec_async else AsyncMock()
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


def _user(perms=None, org_id=None, role="owner") -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email=f"{role}@salon360.test",
        full_name=f"{role.title()} User",
        roles=[RoleBranchAssignment(role=role, branch_id=None, permissions=list(perms or ["*"]))],
        permissions=list(perms or ["*"]),
        is_active=True,
    )


# ============================================================================
# 1. CAMPAIGN CREATION, EDITING & APPROVAL RESET
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_create_edit_and_approval_reset():
    org_id, branch_id, seg_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    manager = _user(perms=["marketing.manage"], org_id=org_id, role="manager")

    db = _make_mock_db()
    db.execute = AsyncMock(side_effect=[_scalar_res(seg_id)])

    with patch(
        "app.services.marketing.campaign_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
    ):
        created = await CampaignService.create_campaign(
            db=db,
            organization_id=org_id,
            data=CampaignCreate(
                branch_id=branch_id,
                segment_id=seg_id,
                name="Diwali Glow Privilege",
                description="Festive luxury hair care campaign",
                campaign_type="festive_offer",
                template_key="festive_offer",
                offer_text="15% off Festive Hair Spa",
                offer=CampaignOfferSpec(
                    promo_code="GLOW15",
                    discount_type="percent",
                    discount_value=Decimal("15"),
                    max_discount=Decimal("600"),
                ),
                submit_for_approval=False,
            ),
            actor_user=manager,
        )

    assert created.status == "draft"
    assert created.approval_status == "pending_approval"
    assert created.offer_details["promo_code"] == "GLOW15"
    assert "(Code: GLOW15)" in created.template_vars["offer_text"]

    # Simulate campaign was previously approved & scheduled, then edited -> must reset approval
    created.status = "scheduled"
    created.approval_status = "approved"
    created.approved_by = uuid.uuid4()
    created.approved_at = datetime.now(timezone.utc)

    db_edit = _make_mock_db()
    db_edit.execute = AsyncMock(side_effect=[_scalar_res(created)])
    updated = await CampaignService.update_campaign(
        db=db_edit,
        organization_id=org_id,
        campaign_id=created.id,
        data=CampaignUpdate(name="Diwali Glow Extended", offer_text="15% off Hair & Skin Rituals"),
        actor_user=manager,
    )
    assert updated.name == "Diwali Glow Extended"
    assert updated.approval_status == "pending_approval"
    assert updated.status == "pending_approval"
    assert updated.approved_by is None
    assert updated.approved_at is None

    # Completed campaign cannot be edited
    created.status = "completed"
    db_locked = _make_mock_db()
    db_locked.execute = AsyncMock(side_effect=[_scalar_res(created)])
    with pytest.raises(AppException) as exc:
        await CampaignService.update_campaign(
            db=db_locked,
            organization_id=org_id,
            campaign_id=created.id,
            data=CampaignUpdate(name="Should Fail"),
            actor_user=manager,
        )
    assert exc.value.code == "CAMPAIGN_NOT_EDITABLE"


# ============================================================================
# 2. PRICING OFFER INTEGRATION & SERVER-SIDE ANTI-BYPASS VALIDATION
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_offer_validation_and_pricing_anti_bypass():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    other_branch_id = uuid.uuid4()
    owner = _user(org_id=org_id, role="owner")

    # 2a. Excessive percentage discount (> 40% ceiling) is blocked
    db_cap = _make_mock_db()
    with patch(
        "app.services.marketing.campaign_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
    ):
        with pytest.raises(AppException) as exc_pct:
            await CampaignService.create_campaign(
                db=db_cap,
                organization_id=org_id,
                data=CampaignCreate(
                    branch_id=branch_id,
                    name="Excessive Percent",
                    offer_text="75% off everything",
                    offer=CampaignOfferSpec(promo_code="BAD75", discount_type="percent", discount_value=Decimal("75")),
                ),
                actor_user=owner,
            )
    assert exc_pct.value.code == "DISCOUNT_EXCEEDS_MAX_CAP"

    # 2b. Excessive fixed discount (> Rs.2500 ceiling) is blocked
    with patch(
        "app.services.marketing.campaign_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
    ):
        with pytest.raises(AppException) as exc_fix:
            await CampaignService.create_campaign(
                db=db_cap,
                organization_id=org_id,
                data=CampaignCreate(
                    branch_id=branch_id,
                    name="Excessive Fixed",
                    offer_text="5000 off",
                    offer=CampaignOfferSpec(promo_code="BAD5K", discount_type="fixed", discount_value=Decimal("5000")),
                ),
                actor_user=owner,
            )
    assert exc_fix.value.code == "DISCOUNT_EXCEEDS_MAX_CAP"

    # 2c. Cross-branch PricingRule cannot be linked
    foreign_rule = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=other_branch_id,
        name="Other Branch Promo",
        rule_type="promotional",
        adjustment_type="percent",
        adjustment_value=Decimal("10"),
        is_active=True,
    )
    db_branch = _make_mock_db()
    db_branch.execute = AsyncMock(side_effect=[_scalar_res(foreign_rule)])
    with patch(
        "app.services.marketing.campaign_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
    ):
        with pytest.raises(AppException) as exc_br:
            await CampaignService.create_campaign(
                db=db_branch,
                organization_id=org_id,
                data=CampaignCreate(
                    branch_id=branch_id,
                    name="Foreign Rule Attempt",
                    offer_text="10% off",
                    pricing_rule_id=foreign_rule.id,
                ),
                actor_user=owner,
            )
    assert exc_br.value.code == "BRANCH_SCOPE_MISMATCH"

    # 2d. Campaign-created promo stays is_active=False until approved; PricingService blocks unapproved code & applies approved code safely
    added_objects = []
    db_create = _make_mock_db()
    db_create.add = MagicMock(side_effect=lambda o: added_objects.append(o))
    with patch(
        "app.services.marketing.campaign_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
    ):
        camp = await CampaignService.create_campaign(
            db=db_create,
            organization_id=org_id,
            data=CampaignCreate(
                branch_id=branch_id,
                name="Verified Winter Promo",
                offer_text="20% off signature rituals",
                offer=CampaignOfferSpec(
                    promo_code="WINTER20",
                    discount_type="percent",
                    discount_value=Decimal("20"),
                    max_discount=Decimal("300"),
                    min_subtotal=Decimal("1000"),
                    valid_from=date(2026, 12, 1),
                    valid_to=date(2026, 12, 31),
                ),
                submit_for_approval=True,
            ),
            actor_user=owner,
        )

    created_rule = next(o for o in added_objects if isinstance(o, PricingRule))
    assert created_rule.is_active is False

    # Build quote fixtures
    srv_id = uuid.uuid4()
    branch = Branch(id=branch_id, organization_id=org_id, name="Main", timezone="Asia/Kolkata", is_active=True)
    srv = Service(
        id=srv_id,
        organization_id=org_id,
        name="Keratin Spa",
        default_price=Decimal("2000.00"),
        default_duration_min=60,
        is_active=True,
    )
    bs = BranchService(
        branch_id=branch_id,
        service_id=srv_id,
        base_price=Decimal("2000.00"),
        duration_min=60,
        advance_type="none",
        advance_value=Decimal("0"),
        is_active=True,
        service=srv,
    )
    quote_req = QuoteRequest(
        branch_id=branch_id,
        promo_code="WINTER20",
        as_of=datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc),
        services=[QuoteRequestItem(service_id=srv_id, starts_at=datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc))],
    )

    # Before approval: DB returns no active rules -> INVALID_PROMO_CODE
    db_quote_unapproved = _make_mock_db()
    db_quote_unapproved.execute = AsyncMock(side_effect=[_scalar_res(branch), _scalar_res(bs), _list_res([])])
    with pytest.raises(AppException) as exc_unapproved:
        await PricingService.calculate_quote(db=db_quote_unapproved, organization_id=org_id, request=quote_req)
    assert exc_unapproved.value.code == "INVALID_PROMO_CODE"

    # Owner approves campaign -> activates created_rule
    db_approve = _make_mock_db()
    db_approve.execute = AsyncMock(side_effect=[_scalar_res(camp), _scalar_res(created_rule)])
    approved_camp = await CampaignService.approve_campaign(
        db=db_approve, organization_id=org_id, campaign_id=camp.id, actor_user=owner, note="Verified OK"
    )
    assert approved_camp.approval_status == "approved"
    assert approved_camp.status == "scheduled"
    assert created_rule.is_active is True

    # After approval: 20% of 2000 = 400, clamped by max_adjustment=300 -> grand_total=1700
    db_quote_approved = _make_mock_db()
    db_quote_approved.execute = AsyncMock(side_effect=[_scalar_res(branch), _scalar_res(bs), _list_res([created_rule])])
    quote = await PricingService.calculate_quote(db=db_quote_approved, organization_id=org_id, request=quote_req)
    assert quote.subtotal == Decimal("2000.00")
    assert quote.discount_total == Decimal("300.00")
    assert quote.grand_total == Decimal("1700.00")
    assert any(r.rule_type == "promotional" for r in quote.applied_rules)


# ============================================================================
# 3. AUTHORIZED APPROVAL WORKFLOW, RBAC & EXECUTION GATING
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_rbac_approval_and_execution_gating():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    manager = _user(perms=["marketing.manage"], org_id=org_id, role="manager")
    owner = _user(perms=["*"], org_id=org_id, role="owner")

    rule = PricingRule(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Promo Rule",
        rule_type="promotional",
        conditions={"promo_code": "VIP10", "campaign_managed": True},
        adjustment_type="percent",
        adjustment_value=Decimal("10"),
        is_active=False,
    )
    now_ts = datetime.now(timezone.utc)
    camp = Campaign(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Pending Approval Blast",
        campaign_type="festive_offer",
        template_key="festive_offer",
        template_vars={"offer_text": "10% off"},
        pricing_rule_id=rule.id,
        offer_details={"promo_code": "VIP10"},
        schedule_at=now_ts - timedelta(minutes=5),
        status="pending_approval",
        approval_status="pending_approval",
        stats={},
        created_at=now_ts,
        updated_at=now_ts,
    )

    # Non-approver manager cannot approve or reject at service layer
    db = _make_mock_db()
    with pytest.raises(AppException) as exc_rbac:
        await CampaignService.approve_campaign(db=db, organization_id=org_id, campaign_id=camp.id, actor_user=manager)
    assert exc_rbac.value.status_code == 403

    # Cannot manually force status to 'scheduled' before approval
    db_sched = _make_mock_db()
    db_sched.execute = AsyncMock(side_effect=[_scalar_res(camp)])
    with pytest.raises(AppException) as exc_sched:
        await CampaignService.update_campaign_status(
            db=db_sched, organization_id=org_id, campaign_id=camp.id, new_status="scheduled"
        )
    assert exc_sched.value.code == "APPROVAL_REQUIRED"

    # Due campaign processor skips unapproved scheduled-flagged row
    camp_rogue = Campaign(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        name="Unapproved Scheduled Guard",
        campaign_type="festive_offer",
        template_key="festive_offer",
        template_vars={"offer_text": "10% off"},
        schedule_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        status="scheduled",
        approval_status="pending_approval",
        stats={},
    )
    db_proc = _make_mock_db()
    db_proc.execute = AsyncMock(side_effect=[_list_res([camp_rogue])])
    proc_summary = await RetentionService.process_due_campaigns(db=db_proc, organization_id=org_id)
    assert proc_summary.skipped_unapproved == 1
    assert proc_summary.sent == 0

    # FastAPI HTTP endpoint blocks manager with 403 and lets owner reject (deactivating campaign rule)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: manager
    client = TestClient(app)

    res_mgr = client.post(f"/api/v1/marketing/campaigns/{camp.id}/approve", json={"note": "self-approve"})
    assert res_mgr.status_code == 403

    rule.is_active = True
    db_reject = _make_mock_db()
    db_reject.execute = AsyncMock(side_effect=[_scalar_res(camp), _scalar_res(rule)])
    app.dependency_overrides[get_db] = lambda: db_reject
    app.dependency_overrides[get_current_user] = lambda: owner

    res_rej = client.post(f"/api/v1/marketing/campaigns/{camp.id}/reject", json={"note": "Budget cap reached"})
    assert res_rej.status_code == 200
    assert res_rej.json()["approval_status"] == "rejected"
    assert res_rej.json()["status"] == "cancelled"
    assert rule.is_active is False


# ============================================================================
# 4. AUDIENCE SELECTION & TEMPLATE PREVIEW
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_audience_selection_and_template_preview():
    org_id, branch_id, seg_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    seg = CustomerSegment(
        id=seg_id,
        organization_id=org_id,
        name="VIP Spend",
        criteria={"match_mode": "all", "rules": [{"field": "total_spend", "op": ">=", "value": 5000}]},
    )
    camp = Campaign(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        segment_id=seg_id,
        name="VIP Spa Preview",
        campaign_type="festive_offer",
        template_key="festive_offer",
        template_vars={"offer_text": "20% off (Code: VIP20)"},
        offer_details={"promo_code": "VIP20", "discount_type": "percent", "discount_value": "20"},
        schedule_at=datetime.now(timezone.utc),
        status="draft",
        approval_status="pending_approval",
        stats={},
    )

    mock_seg_preview = SegmentPreviewResponse(
        total_matched=5,
        eligible_opted_in_count=3,
        excluded_opt_out_count=2,
        sample=[
            SegmentCustomerSample(
                customer_id=uuid.uuid4(),
                full_name="Ananya Sharma",
                masked_phone="+91••••••4321",
                marketing_opt_in=True,
                whatsapp_opt_in=True,
                total_spend=Decimal("8200.00"),
                last_visit_at=datetime.now(timezone.utc),
            )
        ],
    )

    db = _make_mock_db()
    db.execute = AsyncMock(side_effect=[_scalar_res(camp), _scalar_res(seg)])
    with patch(
        "app.services.marketing.campaign_service.SegmentService.preview_segment",
        new=AsyncMock(return_value=mock_seg_preview),
    ):
        preview = await CampaignService.preview_campaign(db=db, organization_id=org_id, campaign_id=camp.id)

    assert preview.audience_matched == 5
    assert preview.eligible_opted_in == 3
    assert preview.excluded_opt_out == 2
    assert "Ananya Sharma" in preview.rendered_message_preview
    assert "VIP20" in preview.rendered_message_preview
    assert preview.validated_offer["promo_code"] == "VIP20"


# ============================================================================
# 5. DELIVERY WEBHOOK SYNC & CAMPAIGN ANALYTICS
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_delivery_webhook_sync_and_analytics():
    org_id, camp_id, notif_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    c1, c2, c3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    t_now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    notif = Notification(
        id=notif_id,
        organization_id=org_id,
        customer_id=c1,
        wa_message_id="wamid.CAMP_001",
        status="sent",
        channel="whatsapp",
        notification_type="campaign",
        template_key="festive_offer",
        dedupe_key="camp_dedupe_1",
        scheduled_for=t_now,
    )
    rec_1 = CampaignRecipient(
        id=uuid.uuid4(),
        organization_id=org_id,
        campaign_id=camp_id,
        customer_id=c1,
        notification_id=notif_id,
        status="sent",
    )
    rec_2 = CampaignRecipient(
        id=uuid.uuid4(),
        organization_id=org_id,
        campaign_id=camp_id,
        customer_id=c2,
        status="delivered",
    )
    rec_3 = CampaignRecipient(
        id=uuid.uuid4(),
        organization_id=org_id,
        campaign_id=camp_id,
        customer_id=c3,
        status="skipped_opt_out",
    )

    # Sync webhook 'read' event onto Notification & CampaignRecipient
    db_sync = _make_mock_db(spec_async=True)
    db_sync.execute = AsyncMock(side_effect=[_scalar_res(notif), _scalar_res(rec_1)])
    updated_notif = await NotificationService.sync_delivery_status(
        db=db_sync, wa_message_id="wamid.CAMP_001", new_status="read", timestamp=t_now
    )
    assert updated_notif.status == "read"
    assert rec_1.status == "read"
    assert rec_1.read_at == t_now
    assert rec_1.delivered_at == t_now

    # Compute analytics including 7-day booking attribution (c1 booked after campaign)
    camp = Campaign(
        id=camp_id,
        organization_id=org_id,
        name="Analytics Check",
        campaign_type="festive_offer",
        template_key="festive_offer",
        schedule_at=t_now - timedelta(hours=2),
        approved_at=t_now - timedelta(hours=2),
        status="completed",
        approval_status="approved",
        stats={},
    )
    db_analytics = _make_mock_db()
    db_analytics.execute = AsyncMock(
        side_effect=[_scalar_res(camp), _list_res([rec_1, rec_2, rec_3]), _list_res([c1])]
    )
    analytics = await CampaignService.get_campaign_analytics(
        db=db_analytics, organization_id=org_id, campaign_id=camp_id
    )
    assert analytics.total_recipients == 3
    assert analytics.sent == 2
    assert analytics.delivered == 2
    assert analytics.read == 1
    assert analytics.skipped_opt_out == 1
    assert analytics.booked_after_count == 1
    assert analytics.delivery_rate_pct == 100.0
    assert analytics.read_rate_pct == 50.0
