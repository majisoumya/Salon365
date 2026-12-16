"""Conversation & Integration Tests for Salon360 AI WhatsApp Receptionist."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from app.schemas.ai import AIReceptionistTurnResponse
from app.services.ai.llm_provider import FakeLLMProvider, LLMMessage, LLMResponse, LLMToolCall
from app.services.ai.mcp_bridge import (
    build_interactive_buttons,
    execute_mcp_tool_for_conversation,
    sync_durable_conversation_state,
)
from app.services.ai.receptionist_graph import ReceptionistService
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
    return res


def _scalars_res(items):
    res = MagicMock()
    res.scalars.return_value.all.return_value = items
    return res


@pytest.mark.asyncio
async def test_mcp_bridge_executes_scoped_tools_and_syncs_durable_state():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    conv_id = uuid.uuid4()

    branch = SimpleNamespace(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        code="KOL01",
        city="Kolkata",
        address="101 Park Street",
        phone="+919876500001",
        timezone="Asia/Kolkata",
        is_active=True,
        deleted_at=None,
    )
    conv = SimpleNamespace(
        id=conv_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        wa_phone="+919800000001",
        status="bot",
        state={},
    )

    db = _make_mock_db()
    db.execute = AsyncMock(side_effect=[_scalars_res([branch])])
    res = await execute_mcp_tool_for_conversation(db, conv, "get_branches", {})
    assert res["ok"] is True
    assert res["data"]["branches"][0]["code"] == "KOL01"

    # Cross-branch attempt through MCP bridge is rejected
    other_branch = uuid.uuid4()
    res_cross = await execute_mcp_tool_for_conversation(
        db, conv, "get_services", {"branch_id": str(other_branch)}
    )
    assert res_cross["ok"] is False
    assert res_cross["error"] == "MCP_BRANCH_FORBIDDEN"

    # Durable state sync captures all required fields
    synced = sync_durable_conversation_state(
        {
            "working_memory": {
                "pending_action": {
                    "action": "create_booking",
                    "service_id": str(uuid.uuid4()),
                    "staff_id": str(uuid.uuid4()),
                    "date": "2026-12-20",
                    "local_time": "10:00 AM",
                    "hold_id": str(uuid.uuid4()),
                    "hold_expires_at": "2026-12-20T04:40:00+00:00",
                },
                "payment_reference": "pay_ref_123",
                "last_appointment_id": str(uuid.uuid4()),
            }
        },
        conv=conv,
        last_message_id="wamid.inbound.001",
        escalated=False,
    )
    assert synced["whatsapp_number"] == "+919800000001"
    assert synced["customer_id"] == str(cust_id)
    assert synced["conversation_state"] == "awaiting_confirmation"
    assert synced["branch_id"] == str(branch_id)
    assert synced["last_processed_message_id"] == "wamid.inbound.001"
    assert synced["escalation_status"] == "none"

    # Interactive buttons generated when awaiting confirmation
    buttons = build_interactive_buttons(synced, escalated=False)
    assert buttons is not None
    assert [b.title for b in buttons] == ["Confirm", "Change", "Talk to Staff"]
    assert build_interactive_buttons(synced, escalated=True) is None


@pytest.mark.asyncio
async def test_whatsapp_ai_greeting_service_enquiry_duplicate_and_escalation():
    org_id = uuid.uuid4()
    branch_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    conv_id = uuid.uuid4()

    branch = SimpleNamespace(
        id=branch_id,
        organization_id=org_id,
        name="Kolkata Flagship",
        timezone="Asia/Kolkata",
        is_active=True,
        deleted_at=None,
    )
    org = SimpleNamespace(id=org_id, name="Salon360")
    customer = SimpleNamespace(
        id=cust_id, organization_id=org_id, full_name="Panchu Varma", phone_e164="+919800000001"
    )
    conv = SimpleNamespace(
        id=conv_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=cust_id,
        wa_phone="+919800000001",
        kind="customer",
        status="bot",
        state={},
        last_inbound_at=None,
        last_message_preview=None,
        updated_at=datetime.now(timezone.utc),
    )

    db = _make_mock_db()

    # 1. Greeting turn
    db.execute = AsyncMock(
        side_effect=[
            _scalar_res(branch),
            _scalar_res(org),
            _scalar_res(customer),
            _scalar_res(conv),
            _scalar_res(0),
            _scalars_res([]),
        ]
    )
    fake_llm = FakeLLMProvider()
    r_greet = await ReceptionistService.handle_turn(
        db=db,
        organization_id=org_id,
        branch_id=branch_id,
        from_phone="+919800000001",
        message_text="Hi hello!",
        idempotency_key="wamid.greet.1",
        send_whatsapp_reply=False,
        llm_provider=fake_llm,
    )
    assert r_greet.status == "ok"
    assert r_greet.escalated is False
    assert r_greet.conversation_state["last_processed_message_id"] == "wamid.greet.1"

    # 2. Duplicate message with same idempotency_key returns cached result without re-running LLM
    db.execute = AsyncMock(
        side_effect=[_scalar_res(branch), _scalar_res(org), _scalar_res(customer), _scalar_res(conv), _scalar_res(0)]
    )
    r_dup = await ReceptionistService.handle_turn(
        db=db,
        organization_id=org_id,
        branch_id=branch_id,
        from_phone="+919800000001",
        message_text="Hi hello!",
        idempotency_key="wamid.greet.1",
        send_whatsapp_reply=False,
        llm_provider=fake_llm,
    )
    assert r_dup.reply_text == r_greet.reply_text

    # 3. Interactive reply button dispatched when pending_action exists
    conv.state = {
        "working_memory": {
            "pending_action": {
                "action": "create_booking",
                "service_id": str(uuid.uuid4()),
                "staff_id": str(uuid.uuid4()),
                "date": "2026-12-20",
                "local_time": "10:00 AM",
            }
        }
    }
    sent_msg = SimpleNamespace(wa_message_id="wamid.out.interactive.1")
    with patch.object(WhatsAppService, "send_message", AsyncMock(return_value=sent_msg)) as mock_send:
        db.execute = AsyncMock(
            side_effect=[
                _scalar_res(branch),
                _scalar_res(org),
                _scalar_res(customer),
                _scalar_res(conv),
                _scalar_res(0),
                _scalars_res([]),
            ]
        )
        r_int = await ReceptionistService.handle_turn(
            db=db,
            organization_id=org_id,
            branch_id=branch_id,
            from_phone="+919800000001",
            message_text="Hello again",
            idempotency_key="wamid.greet.2",
            send_whatsapp_reply=True,
            llm_provider=fake_llm,
        )
        assert r_int.outbound_wa_message_id == "wamid.out.interactive.1"
        assert mock_send.call_args.kwargs["msg_type"] == "interactive"
        assert len(mock_send.call_args.kwargs["buttons"]) == 3

    # 4. Unknown / human escalation turn switches conversation to human status
    conv.state = {}
    db.execute = AsyncMock(
        side_effect=[
            _scalar_res(branch),
            _scalar_res(org),
            _scalar_res(customer),
            _scalar_res(conv),
            _scalar_res(0),
            _scalars_res([]),
        ]
    )
    r_esc = await ReceptionistService.handle_turn(
        db=db,
        organization_id=org_id,
        branch_id=branch_id,
        from_phone="+919800000001",
        message_text="I want to speak to a human manager about a refund dispute",
        idempotency_key="wamid.esc.1",
        send_whatsapp_reply=False,
        llm_provider=fake_llm,
    )
    assert r_esc.escalated is True
    assert r_esc.conversation_state["escalation_status"] == "escalated"
