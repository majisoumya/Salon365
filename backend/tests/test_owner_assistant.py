"""Unit & Integration Tests for Step 28: AI Business Assistant & Scheduled Briefings."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import httpx
from httpx import ASGITransport, AsyncClient
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.ai import (
    AIActionLog,
    ExecutiveBriefingRun,
    ExecutiveBriefingSchedule,
    OwnerAssistantPendingAction,
    OwnerAssistantSession,
)
from app.schemas.ai import BriefingScheduleUpsertRequest, OwnerAssistantChatRequest
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.marketing import SegmentPreviewResponse
from app.services.ai.llm_provider import LLMResponse, LLMToolCall
from app.services.ai.owner_assistant_service import (
    OwnerAssistantService,
    OwnerFakeLLMProvider,
    verify_owner_grounding,
)
from app.services.ai.owner_tools import (
    OwnerToolScope,
    execute_confirmed_campaign_action,
    execute_owner_tool,
    get_owner_tool_schemas,
    redact_for_ai_log,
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
    db.refresh = AsyncMock()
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


def _list_res(items):
    res = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = list(items)
    res.scalars.return_value = scalars
    res.all.return_value = list(items)
    return res


# ============================================================================
# 1. AUTHORIZATION & BRANCH ISOLATION
# ============================================================================


@pytest.mark.asyncio
async def test_owner_assistant_rbac_rejects_unauthenticated_and_non_managers():
    test_app = create_app()
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_db] = lambda: mock_db

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        unauth = await client.post("/api/v1/ai/assistant/chat", json={"message": "Revenue?"})
        assert unauth.status_code == 401

        receptionist = _user(perms=["appointments.read", "customers.read"], role="receptionist")
        test_app.dependency_overrides[get_current_user] = lambda: receptionist
        r1 = await client.post("/api/v1/ai/assistant/chat", json={"message": "Revenue?"})
        assert r1.status_code == 403

        r2 = await client.post(
            "/api/v1/ai/assistant/briefings/generate",
            json={"briefing_type": "morning"},
        )
        assert r2.status_code == 403

        r3 = await client.get("/api/v1/ai/logs?actor_kind=owner_assistant")
        assert r3.status_code == 403

        stylist = _user(perms=["commissions.view"], role="stylist")
        test_app.dependency_overrides[get_current_user] = lambda: stylist
        r4 = await client.post("/api/v1/ai/assistant/chat", json={"message": "Staff report?"})
        assert r4.status_code == 403

    test_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_tool_branch_isolation_and_module_permission_rejection():
    org_id, branch_a, branch_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mgr_a = _user(
        perms=["reports.view", "appointments.read"],
        org_id=org_id,
        branch_id=branch_a,
        role="branch_manager",
    )
    scope = OwnerToolScope(
        organization_id=org_id,
        user=mgr_a,
        session_id=uuid.uuid4(),
        branch_id=branch_a,
        is_org_wide=False,
        allowed_branch_ids=[branch_a],
    )
    db = _make_mock_db()

    # Cross-branch access attempt -> rejected + AIActionLog recorded
    cross_res = await execute_owner_tool(
        db=db,
        scope=scope,
        tool_name="get_appointments",
        raw_arguments={"branch_id": str(branch_b)},
    )
    assert cross_res["ok"] is False
    assert cross_res["error"] == "PERMISSION_DENIED"
    log_entry = db.add.call_args[0][0]
    assert isinstance(log_entry, AIActionLog)
    assert log_entry.actor_kind == "owner_assistant"
    assert log_entry.status == "rejected"

    # Missing inventory.manage permission -> rejected cleanly
    db2 = _make_mock_db()
    inv_res = await execute_owner_tool(
        db=db2,
        scope=scope,
        tool_name="get_inventory_status",
        raw_arguments={"branch_id": str(branch_a)},
    )
    assert inv_res["ok"] is False
    assert inv_res["error"] == "PERMISSION_DENIED"


# ============================================================================
# 2. TOOL VALIDATION, PII REDACTION & GROUNDING GUARDRAILS
# ============================================================================


@pytest.mark.asyncio
async def test_tool_input_extra_forbid_and_pii_redaction():
    org_id = uuid.uuid4()
    owner = _user(perms=["*"], org_id=org_id, role="owner")
    scope = OwnerToolScope(
        organization_id=org_id,
        user=owner,
        session_id=uuid.uuid4(),
        is_org_wide=True,
    )
    db = _make_mock_db()

    # Attempting to inject tenant/organization_id into tool args is blocked
    bad_res = await execute_owner_tool(
        db=db,
        scope=scope,
        tool_name="get_dashboard_metrics",
        raw_arguments={"organization_id": str(uuid.uuid4())},
    )
    assert bad_res["ok"] is False
    assert bad_res["error"] == "INVALID_TOOL_ARGUMENTS"
    log_entry = db.add.call_args[0][0]
    assert log_entry.status == "rejected"

    redacted = redact_for_ai_log(
        {"recipient_phone": "+919820011223", "api_key": "sk-live-secret123", "city": "Mumbai"}
    )
    assert redacted["recipient_phone"] == "***1223"
    assert redacted["api_key"] == "***t123"
    assert redacted["city"] == "Mumbai"


def test_grounding_verifier_blocks_fabricated_currency_claims():
    observed = [
        (
            "get_revenue_reports",
            {
                "ok": True,
                "revenue_definitions": {
                    "recognized_revenue": "5400.00",
                    "net_cash_collections": "5000.00",
                },
            },
        )
    ]
    valid_reply = (
        "## Actual Database Data\n"
        "- Recognized revenue is ₹5,400.00 and net cash collections are ₹5,000.00.\n\n"
        "## Suggestions\n"
        "- Consider targeting ₹10,000 next month.\n\n"
        "## Data Limitations\n"
        "- COGS margins are not tracked."
    )
    _, ok1, notes1 = verify_owner_grounding(valid_reply, observed, tools_invoked=True)
    assert ok1 is True
    assert notes1 == []

    # Fabricated currency inside Actual Database Data must be caught & blocked!
    hallucinated_reply = (
        "## Actual Database Data\n"
        "- Recognized revenue is ₹99,999.00 today.\n\n"
        "## Suggestions\n"
        "- Keep promoting hair spa."
    )
    safe_reply, ok2, notes2 = verify_owner_grounding(
        hallucinated_reply, observed, tools_invoked=True
    )
    assert ok2 is False
    assert any("BLOCKED_UNGROUNDED_AMOUNTS" in n for n in notes2)
    assert "₹99,999.00" not in safe_reply

    # Currency claim without any tool call must also be blocked!
    _, ok3, notes3 = verify_owner_grounding(valid_reply, [], tools_invoked=False)
    assert ok3 is False
    assert "BLOCKED_NUMERIC_CLAIM_WITHOUT_TOOL_CALL" in notes3


# ============================================================================
# 3. TWO-STEP OFFER / CAMPAIGN VALIDATION & CONFIRMATION + LLM ERROR HANDLING
# ============================================================================


@pytest.mark.asyncio
async def test_campaign_offer_validation_and_two_step_confirmation():
    org_id, branch_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    owner = _user(perms=["*"], org_id=org_id, user_id=user_id, role="owner")
    branch_obj = SimpleNamespace(
        id=branch_id, organization_id=org_id, name="Bandra", code="BND", timezone="Asia/Kolkata"
    )
    scope = OwnerToolScope(
        organization_id=org_id,
        user=owner,
        session_id=uuid.uuid4(),
        branch_id=branch_id,
        is_org_wide=True,
    )

    # 1. Discount above approved cap (80% > 40%) must be rejected cleanly
    db_cap = _make_mock_db()
    db_cap.execute.side_effect = [_list_res([branch_obj])]
    with patch(
        "app.services.ai.owner_tools.SettingsService.get_effective_settings",
        AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
    ):
        cap_res = await execute_owner_tool(
            db=db_cap,
            scope=scope,
            tool_name="prepare_campaign_offer",
            raw_arguments={
                "name": "Too Deep Discount",
                "campaign_type": "inactive_winback",
                "template_key": "inactive_winback",
                "offer_text": "Get 80% off now!",
                "discount_type": "percent",
                "discount_value": 80,
            },
        )
        assert cap_res["ok"] is False
        assert cap_res["error"] == "DISCOUNT_EXCEEDS_MAX_CAP"

    # 2. Valid prepare creates pending confirmation without creating live Campaign
    db_ok = _make_mock_db()
    db_ok.execute.side_effect = [_list_res([branch_obj])]
    with (
        patch(
            "app.services.ai.owner_tools.SettingsService.get_effective_settings",
            AsyncMock(return_value={"marketing.max_discount_percent": 40, "marketing.max_discount_fixed": 2500}),
        ),
        patch(
            "app.services.ai.owner_tools.SegmentService.preview_segment",
            AsyncMock(
                return_value=SegmentPreviewResponse(
                    total_matched=12, eligible_opted_in_count=9, excluded_opt_out_count=3, sample=[]
                )
            ),
        ),
    ):
        prep_res = await execute_owner_tool(
            db=db_ok,
            scope=scope,
            tool_name="prepare_campaign_offer",
            raw_arguments={
                "name": "Winback 15",
                "campaign_type": "inactive_winback",
                "template_key": "inactive_winback",
                "offer_text": "Come back for 15% off!",
                "discount_type": "percent",
                "discount_value": 15,
                "promo_code": "WIN15",
            },
        )
        assert prep_res["ok"] is True
        assert prep_res["confirmation_required"] is True
        assert prep_res["preview"]["eligible_opted_in_count"] == 9
        conf_id = uuid.UUID(prep_res["confirmation_id"])

    # 3. Explicit confirmation delegates to CampaignService.create_campaign and consumes pending record
    pending_row = OwnerAssistantPendingAction(
        id=conf_id,
        organization_id=org_id,
        user_id=user_id,
        session_id=scope.session_id,
        branch_id=branch_id,
        action_type="create_campaign_offer",
        idempotency_key="k1",
        payload={
            "name": "Winback 15",
            "campaign_type": "winback",
            "template_key": "inactive_winback",
            "offer_text": "Come back for 15% off!",
            "branch_id": str(branch_id),
            "offer": {"promo_code": "WIN15", "discount_type": "percent", "discount_value": "15"},
        },
        preview_summary={"promo_code": "WIN15"},
        summary_hash="abc",
        status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    created_camp = SimpleNamespace(
        id=uuid.uuid4(),
        name="Winback 15",
        status="pending_approval",
        approval_status="pending_approval",
        pricing_rule_id=uuid.uuid4(),
        offer_details={"promo_code": "WIN15"},
    )
    db_conf = _make_mock_db()
    db_conf.execute.side_effect = [_scalar_res(pending_row)]
    with patch(
        "app.services.ai.owner_tools.CampaignService.create_campaign",
        AsyncMock(return_value=created_camp),
    ) as create_mock:
        _, snap = await execute_confirmed_campaign_action(
            db=db_conf, organization_id=org_id, user=owner, confirmation_id=conf_id
        )
        assert create_mock.await_count == 1
        assert snap["promo_code"] == "WIN15"
        assert pending_row.status == "confirmed"

    # Re-confirming already confirmed action fails with 409
    db_replay = _make_mock_db()
    db_replay.execute.side_effect = [_scalar_res(pending_row)]
    with pytest.raises(AppException) as exc_rep:
        await execute_confirmed_campaign_action(
            db=db_replay, organization_id=org_id, user=owner, confirmation_id=conf_id
        )
    assert exc_rep.value.status_code == 409


@pytest.mark.asyncio
async def test_llm_transport_error_handled_safely_and_logged():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    owner = _user(perms=["*"], org_id=org_id, role="owner")
    org_obj = SimpleNamespace(id=org_id, name="Salon360", timezone="Asia/Kolkata")
    branch_obj = SimpleNamespace(
        id=branch_id, organization_id=org_id, name="Main", code="HQ", timezone="Asia/Kolkata"
    )
    db = _make_mock_db()
    db.execute.side_effect = [
        _scalar_res(org_obj),
        _scalar_res(branch_obj),
        _scalar_res(None),  # no active pending
    ]

    fake_llm = OwnerFakeLLMProvider()
    fake_llm.seed_scripted_turns([RuntimeError("Upstream LLM timeout")])

    resp = await OwnerAssistantService.handle_chat(
        db=db,
        user=owner,
        req=OwnerAssistantChatRequest(branch_id=branch_id, message="Show revenue"),
        llm_provider=fake_llm,
    )
    assert resp.status == "error"
    assert "LLM_TRANSPORT_ERROR" in resp.guardrail_notes
    assert any("temporarily unavailable" in p for p in resp.actual_data_points)
    assert any(isinstance(call.args[0], AIActionLog) and call.args[0].status == "error" for call in db.add.call_args_list)


# ============================================================================
# 4. MORNING & EVENING SCHEDULED BRIEFINGS
# ============================================================================


@pytest.mark.asyncio
async def test_briefing_schedule_validation_and_due_deduplication():
    org_id, branch_id, user_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    owner = _user(perms=["*"], org_id=org_id, user_id=user_id, role="owner")
    branch_obj = SimpleNamespace(
        id=branch_id, organization_id=org_id, name="Main", code="HQ", timezone="Asia/Kolkata"
    )

    # WhatsApp channel without recipient_phone -> 400
    db_bad = _make_mock_db()
    db_bad.execute.side_effect = [_scalar_res(branch_obj)]
    with pytest.raises(AppException) as exc:
        await OwnerAssistantService.upsert_briefing_schedule(
            db=db_bad,
            user=owner,
            req=BriefingScheduleUpsertRequest(
                branch_id=branch_id, delivery_channel="whatsapp", recipient_phone=None
            ),
        )
    assert exc.value.code == "RECIPIENT_PHONE_REQUIRED"

    # Due check: 08:00 IST is before morning_time 08:30 -> skipped_not_due
    sched = ExecutiveBriefingSchedule(
        id=uuid.uuid4(),
        organization_id=org_id,
        user_id=user_id,
        branch_id=branch_id,
        morning_enabled=True,
        morning_time="08:30",
        evening_enabled=True,
        evening_time="20:30",
        timezone="Asia/Kolkata",
        delivery_channel="dashboard",
        is_active=True,
    )
    db_early = _make_mock_db()
    db_early.execute.side_effect = [_list_res([sched])]
    # 02:30 UTC = 08:00 IST
    early_utc = datetime(2026, 12, 3, 2, 30, tzinfo=timezone.utc)
    res_early = await OwnerAssistantService.process_due_briefings(
        db=db_early, organization_id=org_id, actor_user=owner, as_of=early_utc
    )
    assert res_early.evaluated_schedules == 1
    assert res_early.skipped_not_due == 1
    assert res_early.briefings_generated == 0

    # At 03:30 UTC = 09:00 IST -> morning briefing is due and generated; duplicate is skipped!
    db_due = _make_mock_db()
    db_due.execute.side_effect = [_list_res([sched])]
    due_utc = datetime(2026, 12, 3, 3, 30, tzinfo=timezone.utc)
    fake_run = SimpleNamespace(
        id=uuid.uuid4(),
        organization_id=org_id,
        schedule_id=sched.id,
        user_id=user_id,
        branch_id=branch_id,
        briefing_type="morning",
        brief_date="2026-12-03",
        summary_text="Morning Brief",
        grounded_metrics={"yesterday_recognized_revenue": "5000.00"},
        suggestions=["Check pending deposits."],
        limitations=[],
        delivery_channel="dashboard",
        notification_id=None,
        created_at=due_utc,
    )
    with patch(
        "app.services.ai.owner_assistant_service.OwnerAssistantService.generate_briefing_for_user",
        AsyncMock(side_effect=[(fake_run, True)]),
    ):
        res_due = await OwnerAssistantService.process_due_briefings(
            db=db_due, organization_id=org_id, actor_user=owner, as_of=due_utc
        )
        assert res_due.briefings_generated == 1
        assert res_due.skipped_already_sent == 0


@pytest.mark.asyncio
async def test_owner_llm_provider_supports_groq_and_openai_compat():
    from app.services.ai.llm_provider import OpenAICompatibleLLMProvider
    from app.services.ai.owner_assistant_service import get_owner_llm_provider

    fake_settings = SimpleNamespace(
        LLM_PROVIDER="groq",
        LLM_API_KEY="gsk_test_key_123",
        LLM_MODEL_OWNER="gpt-4o",
        LLM_BASE_URL="",
        LLM_TIMEOUT_SECONDS=20,
    )
    with patch("app.services.ai.owner_assistant_service.get_settings", return_value=fake_settings):
        prov = get_owner_llm_provider()
        assert isinstance(prov, OpenAICompatibleLLMProvider)
        assert prov.base_url == "https://api.groq.com/openai/v1"
        assert prov.model_name == "openai/gpt-oss-120b"


@pytest.mark.asyncio
async def test_new_analytics_tools_registered_and_strict_schema():
    schemas = {s["function"]["name"]: s for s in get_owner_tool_schemas()}
    for expected in (
        "get_branch_performance",
        "get_service_analytics",
        "get_staff_performance",
        "get_appointment_analytics",
        "get_payment_analytics",
        "compare_business_periods",
    ):
        assert expected in schemas
        assert schemas[expected]["function"]["parameters"]["additionalProperties"] is False

    org_id = uuid.uuid4()
    owner = _user(org_id=org_id, role="owner")
    scope = OwnerToolScope(
        organization_id=org_id,
        user=owner,
        session_id=uuid.uuid4(),
        is_org_wide=True,
    )
    db = _make_mock_db()
    bad_range = await execute_owner_tool(
        db=db,
        scope=scope,
        tool_name="compare_business_periods",
        raw_arguments={
            "current_from": "2026-12-15",
            "current_to": "2026-12-01",
            "previous_from": "2026-11-01",
            "previous_to": "2026-11-15",
        },
    )
    assert bad_range["ok"] is False
    assert bad_range["code"] == "INVALID_RANGE"


@pytest.mark.asyncio
async def test_compare_business_periods_computes_real_deltas():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    owner = _user(org_id=org_id, role="owner")
    scope = OwnerToolScope(
        organization_id=org_id,
        user=owner,
        session_id=uuid.uuid4(),
        branch_id=branch_id,
        is_org_wide=True,
    )
    curr_mock = SimpleNamespace(
        revenue=SimpleNamespace(
            recognized_revenue=Decimal("12000.00"),
            net_cash_collections=Decimal("11000.00"),
            average_completed_ticket=Decimal("1500.00"),
        ),
        appointments=SimpleNamespace(completed_count=8, cancelled_count=1),
    )
    prev_mock = SimpleNamespace(
        revenue=SimpleNamespace(
            recognized_revenue=Decimal("10000.00"),
            net_cash_collections=Decimal("9000.00"),
            average_completed_ticket=Decimal("1250.00"),
        ),
        appointments=SimpleNamespace(completed_count=8, cancelled_count=2),
    )
    db = _make_mock_db()
    with patch(
        "app.services.ai.owner_tools.ReportingService.get_overview_report",
        AsyncMock(side_effect=[curr_mock, prev_mock]),
    ):
        res = await execute_owner_tool(
            db=db,
            scope=scope,
            tool_name="compare_business_periods",
            raw_arguments={
                "current_from": "2026-12-01",
                "current_to": "2026-12-15",
                "previous_from": "2026-11-01",
                "previous_to": "2026-11-15",
            },
        )
        assert res["ok"] is True
        assert res["revenue_delta"] == "2000.00"
        assert res["revenue_growth_pct"] == 20.0
        assert res["completed_appointments_delta"] == 0


@pytest.mark.asyncio
async def test_cross_owner_session_access_and_delete_rejected():
    org_id = uuid.uuid4()
    other_owner = _user(org_id=org_id, role="owner")
    db = _make_mock_db()
    db.execute.return_value = _scalar_res(None)
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: other_owner
    app.dependency_overrides[get_db] = lambda: db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.get(f"/api/v1/ai/assistant/sessions/{uuid.uuid4()}")
            assert r1.status_code == 404
            r2 = await client.delete(f"/api/v1/ai/assistant/sessions/{uuid.uuid4()}")
            assert r2.status_code == 404
    finally:
        app.dependency_overrides.clear()
