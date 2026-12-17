"""Bridge between WhatsApp AI Receptionist, Salon360 Custom MCP Tools, and Durable State."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.mcp.auth import MCPContext
from app.mcp.tools import MCP_TOOL_REGISTRY
from app.models.whatsapp import WhatsAppConversation
from app.services.whatsapp.provider import InteractiveButton


async def execute_mcp_tool_for_conversation(
    db: AsyncSession,
    conv: WhatsAppConversation,
    tool_name: str,
    raw_args: Dict[str, Any],
) -> Dict[str, Any]:
    """Executes a Salon360 Custom MCP tool strictly scoped to the verified WhatsAppConversation."""
    spec = MCP_TOOL_REGISTRY.get(tool_name)
    if not spec:
        return {"ok": False, "error": "UNKNOWN_MCP_TOOL", "message": f"Unknown MCP tool '{tool_name}'."}

    ctx = MCPContext(
        organization_id=conv.organization_id,
        branch_id=conv.branch_id,
        conversation_id=conv.id,
        customer_id=conv.customer_id,
        customer_phone=conv.wa_phone,
        actor_type="whatsapp_ai_receptionist",
    )

    try:
        validated = spec.input_model.model_validate(raw_args or {})
        result = await spec.handler(db, ctx, validated)
        return {"ok": True, "tool": tool_name, "data": result}
    except ValidationError as exc:
        return {"ok": False, "error": "VALIDATION_ERROR", "details": exc.errors()}
    except AppException as exc:
        return {"ok": False, "error": exc.code, "message": exc.message, "status_code": exc.status_code}
    except Exception as exc:
        return {"ok": False, "error": "MCP_EXECUTION_FAILED", "message": str(exc)}


def sync_durable_conversation_state(
    state: Dict[str, Any],
    conv: WhatsAppConversation,
    last_message_id: Optional[str] = None,
    escalated: bool = False,
    escalation_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Normalizes and persists durable WhatsApp AI booking state in WhatsAppConversation.state."""
    updated = dict(state or {})
    wm = dict(updated.get("working_memory") or {})
    pending = wm.get("pending_action") or {}

    if pending:
        conv_stage = "awaiting_confirmation"
    elif escalated or conv.status == "human":
        conv_stage = "escalated"
    elif wm.get("last_appointment_id") or updated.get("appointment_id"):
        conv_stage = "confirmed"
    else:
        conv_stage = "active"

    updated["whatsapp_number"] = conv.wa_phone
    updated["customer_id"] = str(conv.customer_id) if conv.customer_id else updated.get("customer_id")
    updated["conversation_state"] = conv_stage
    updated["branch_id"] = str(conv.branch_id)
    updated["service_id"] = pending.get("service_id") or wm.get("service_id") or updated.get("service_id")
    updated["stylist_id"] = pending.get("staff_id") or wm.get("stylist_id") or updated.get("stylist_id")
    updated["date"] = pending.get("date") or wm.get("date") or updated.get("date")
    updated["time"] = pending.get("local_time") or wm.get("time") or updated.get("time")
    updated["hold_id"] = pending.get("hold_id") or wm.get("hold_id") or updated.get("hold_id")
    updated["hold_expires_at"] = (
        pending.get("hold_expires_at") or wm.get("hold_expires_at") or updated.get("hold_expires_at")
    )
    updated["payment_reference"] = wm.get("payment_reference") or updated.get("payment_reference")
    updated["appointment_id"] = wm.get("last_appointment_id") or updated.get("appointment_id")
    if last_message_id:
        updated["last_processed_message_id"] = last_message_id
    updated["escalation_status"] = "escalated" if (escalated or conv.status == "human") else "none"
    if escalation_reason:
        updated["escalation_reason"] = escalation_reason
    updated["last_synced_at"] = datetime.now(timezone.utc).isoformat()
    return updated


def build_interactive_buttons(
    state: Dict[str, Any],
    escalated: bool,
    current_tool_outputs: Optional[List[Dict[str, Any]]] = None,
) -> Optional[List[InteractiveButton]]:
    """Builds WhatsApp interactive reply buttons (max 3, <=20 chars) for confirmations or slot picks."""
    if escalated:
        return None
    wm = state.get("working_memory") or {}
    pending = wm.get("pending_action")
    if isinstance(pending, dict) and pending:
        action_type = str(pending.get("action") or "confirm")
        if action_type in ("create_booking", "reschedule_booking", "cancel_booking"):
            return [
                InteractiveButton(id="confirm_yes", title="Confirm"),
                InteractiveButton(id="change_option", title="Change"),
                InteractiveButton(id="talk_staff", title="Talk to Staff"),
            ]

    # Only offer slot quick-reply buttons when get_available_slots ran on this turn.
    outputs = current_tool_outputs
    if outputs is None:
        facts = state.get("last_tool_facts") or {}
        outputs = facts.get("outputs") if isinstance(facts, dict) else None
    if isinstance(outputs, list):
        for out in reversed(outputs):
            if isinstance(out, dict) and out.get("tool") == "get_available_slots" and out.get("ok"):
                slots = out.get("slots") or []
                buttons: List[InteractiveButton] = []
                seen_titles = set()
                for idx, slot in enumerate(slots):
                    if not isinstance(slot, dict):
                        continue
                    t_str = str(slot.get("local_start_time") or "").strip()
                    staff_first = str(slot.get("staff_name") or "").strip().split(" ")[0]
                    if not t_str:
                        continue
                    title = f"{t_str} ({staff_first})" if staff_first and len(f"{t_str} ({staff_first})") <= 20 else t_str[:20]
                    if title in seen_titles:
                        continue
                    seen_titles.add(title)
                    buttons.append(InteractiveButton(id=f"slot_{idx}_{t_str[:10]}", title=title))
                    if len(buttons) == 3:
                        break
                if buttons:
                    return buttons
    return None
