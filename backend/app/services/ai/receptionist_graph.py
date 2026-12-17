"""LangGraph AI Receptionist State Machine, Guardrails & Grounded Orchestrator (Step 19 Read-Only)."""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple, TypedDict
import uuid
from zoneinfo import ZoneInfo

from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.ai import AIActionLog
from app.models.audit import AuditLog
from app.models.customer import Customer
from app.models.tenancy import Branch, Organization
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.schemas.ai import AIReceptionistTurnResponse
from app.schemas.customer import normalize_phone_e164
from app.services.ai.llm_provider import (
    LLMMessage,
    LLMProvider,
    LLMResponse,
    PROMPT_VERSION,
    get_receptionist_llm_provider,
    load_receptionist_system_prompt,
)
from app.services.ai.tools import (
    ToolExecutionScope,
    execute_receptionist_tool,
    get_receptionist_tool_schemas,
)
from app.services.whatsapp.provider import WhatsAppProvider
from app.services.whatsapp.whatsapp_service import WhatsAppService

logger = logging.getLogger(__name__)

# Matches ₹500, Rs. 500, Rs 1,250.50, INR 500
CURRENCY_REGEX = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

# Matches 09:30, 9:30 AM, 14:30, 2:30pm
CLOCK_TIME_REGEX = re.compile(
    r"\b(\d{1,2}):(\d{2})(?:\s*(am|pm))?\b",
    re.IGNORECASE,
)

# Matches forbidden booking/cancellation/payment confirmations in read-only Step 19
FORBIDDEN_CONFIRMATION_PATTERNS = [
    re.compile(
        r"\b(?:your|the)\s+(?:booking|appointment|slot|reservation)\s+(?:is|has\s+been)\s+(?:confirmed|booked|scheduled|cancelled|canceled|rescheduled)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bbooking\s+(?:is\s+)?confirmed\b", re.IGNORECASE),
    re.compile(r"\b(?:i\s+have|we\s+have)\s+(?:booked|confirmed|cancelled|canceled|rescheduled)\s+your\b", re.IGNORECASE),
    re.compile(r"\bpayment\s+link\s+(?:created|generated|sent)\b", re.IGNORECASE),
]

RATE_LIMIT_MAX_PER_MIN = 20
MONEY_FIELD_KEYS = {
    "base_price",
    "price",
    "final_price",
    "effective_price",
    "balance",
    "wallet_balance",
    "available_balance",
    "wallet_applied",
    "grand_total",
    "old_grand_total",
    "new_grand_total",
    "price_difference",
    "balance_due",
    "subtotal",
    "discount_total",
    "surge_total",
    "tax_total",
    "advance_required",
    "advance_value",
    "credited_amount",
    "refunded_amount",
    "forfeited_amount",
    "advance_paid_amount",
    "total_committed_amount",
    "amount",
    "deposit",
    "fee",
    "discount_amount",
}
TIME_FIELD_KEYS = {
    "local_start_time",
    "local_end_time",
    "local_start",
    "local_end",
    "old_local_start",
    "new_local_start",
    "start_at",
    "end_at",
    "today_hours",
}


def normalize_numeric_str(raw: str) -> Optional[str]:
    """Normalizes '1,250.00' / '500.0' -> '1250' / '500', preserving non-zero decimals."""
    cleaned = str(raw).replace(",", "").strip()
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if val.is_integer():
        return str(int(val))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def normalize_time_to_24h(hour_str: str, minute_str: str, ampm: Optional[str]) -> Optional[str]:
    """Normalizes '2:30 PM' or '14:30' to canonical '14:30' 24h representation."""
    try:
        hour = int(hour_str)
        minute = int(minute_str)
    except ValueError:
        return None
    if minute < 0 or minute > 59:
        return None
    if ampm:
        suffix = ampm.lower()
        if hour < 1 or hour > 12:
            return None
        if suffix == "am":
            hour = 0 if hour == 12 else hour
        elif suffix == "pm":
            hour = 12 if hour == 12 else hour + 12
    else:
        if hour < 0 or hour > 23:
            return None
    return f"{hour:02d}:{minute:02d}"


def extract_currency_and_time_tokens(text: str) -> Tuple[Set[str], Set[str]]:
    """Extracts normalized currency amounts and HH:MM 24h clock times from arbitrary prose."""
    prices: Set[str] = set()
    times: Set[str] = set()
    if not text:
        return prices, times

    for m in CURRENCY_REGEX.finditer(text):
        norm = normalize_numeric_str(m.group(1))
        if norm is not None:
            prices.add(norm)

    for m in CLOCK_TIME_REGEX.finditer(text):
        norm_t = normalize_time_to_24h(m.group(1), m.group(2), m.group(3))
        if norm_t is not None:
            times.add(norm_t)

    return prices, times


def _walk_tool_payload(
    obj: Any,
    grounded_prices: Set[str],
    grounded_times: Set[str],
    parent_key: str = "",
) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk_tool_payload(v, grounded_prices, grounded_times, str(k))
    elif isinstance(obj, list):
        for item in obj:
            _walk_tool_payload(item, grounded_prices, grounded_times, parent_key)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if parent_key in MONEY_FIELD_KEYS:
            norm = normalize_numeric_str(str(obj))
            if norm is not None:
                grounded_prices.add(norm)
    elif isinstance(obj, str):
        if parent_key in MONEY_FIELD_KEYS:
            norm = normalize_numeric_str(obj)
            if norm is not None:
                grounded_prices.add(norm)
        if parent_key in TIME_FIELD_KEYS or parent_key in {"weekly_hours", "content", "policy_summary"}:
            p, t = extract_currency_and_time_tokens(obj)
            grounded_prices.update(p)
            grounded_times.update(t)
        # Also extract ISO datetime HH:MM components (e.g. '2026-12-03T14:30:00+05:30')
        iso_t = re.search(r"T(\d{2}):(\d{2}):\d{2}", obj)
        if iso_t:
            norm_t = normalize_time_to_24h(iso_t.group(1), iso_t.group(2), None)
            if norm_t:
                grounded_times.add(norm_t)


def collect_grounded_tokens(
    tool_outputs: List[Dict[str, Any]],
    prior_facts: Optional[Dict[str, Any]] = None,
) -> Tuple[Set[str], Set[str]]:
    """Collects verified money figures and clock times from tool outputs and persisted turn facts."""
    grounded_prices: Set[str] = set()
    grounded_times: Set[str] = set()
    for out in tool_outputs:
        _walk_tool_payload(out, grounded_prices, grounded_times)
    if prior_facts:
        _walk_tool_payload(prior_facts, grounded_prices, grounded_times)
    return grounded_prices, grounded_times


def verify_response_grounding(
    reply_text: str,
    tool_outputs: List[Dict[str, Any]],
    prior_facts: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, List[str]]:
    """
    Post-generation anti-hallucination guardrail:
    1. Every currency value mentioned in reply must appear in grounded tool outputs.
    2. Every clock time mentioned in reply must appear in grounded tool outputs.
    3. Confirmation phrases are permitted ONLY if an authorized mutating tool (`create_booking`,
       `reschedule_booking`, `cancel_booking`) actually succeeded (`ok=True`, `confirmed_action` set).
    """
    notes: List[str] = []
    if not reply_text or not reply_text.strip():
        return False, ["Empty assistant reply generated."]

    has_confirmed_mutation = any(
        isinstance(o, dict)
        and o.get("ok") is True
        and o.get("confirmed_action") in ("create_booking", "reschedule_booking", "cancel_booking")
        for o in tool_outputs
    )
    if not has_confirmed_mutation:
        for pat in FORBIDDEN_CONFIRMATION_PATTERNS:
            if pat.search(reply_text):
                notes.append("Blocked ungrounded booking/cancellation/payment confirmation claim.")
                break

    grounded_prices, grounded_times = collect_grounded_tokens(tool_outputs, prior_facts)
    mentioned_prices, mentioned_times = extract_currency_and_time_tokens(reply_text)

    ungrounded_prices = sorted(mentioned_prices - grounded_prices)
    if ungrounded_prices:
        notes.append(f"Ungrounded currency value(s) detected: {', '.join(ungrounded_prices)}")

    ungrounded_times = sorted(mentioned_times - grounded_times)
    if ungrounded_times:
        notes.append(f"Ungrounded time slot(s)/hour(s) detected: {', '.join(ungrounded_times)}")

    return len(notes) == 0, notes


def _build_safe_grounded_fallback(tool_outputs: List[Dict[str, Any]]) -> str:
    """Deterministic fallback constructed solely from verified tool outputs or polite escalation."""
    for out in reversed(tool_outputs):
        if out.get("ok") and out.get("escalated"):
            return (
                "I've escalated this to our salon team so a staff member can assist you directly shortly."
            )
    return (
        "I want to make sure I only share verified salon details with you. "
        "I've alerted our salon team to check this and follow up with you shortly."
    )


class ReceptionistGraphState(TypedDict, total=False):
    # Input turn context
    user_message: str
    msg_type: str
    salon_name: str
    branch_name: str
    branch_timezone: str
    conv_status: str
    conv_state: Dict[str, Any]
    recent_inbound_count_1m: int
    max_iterations: int
    llm_timeout_seconds: float

    # Working execution state
    short_circuit: bool
    status: str  # ok | escalated | paused_human | rate_limited | media_unsupported | fallback
    escalated: bool
    escalation_reason: Optional[str]
    messages: List[Dict[str, Any]]
    tools_used: List[str]
    tool_outputs: List[Dict[str, Any]]
    draft_reply: str
    llm_failed: bool
    guardrail_passed: bool
    guardrail_notes: List[str]
    regen_attempts: int
    llm_model: str
    updated_conv_state: Dict[str, Any]


class ReceptionistService:
    """Stateless-per-turn LangGraph service coordinating DB state, read-only tools, LLM, and guardrails."""

    @staticmethod
    def _build_graph(
        db: AsyncSession,
        scope: ToolExecutionScope,
        llm: LLMProvider,
        tool_schemas: List[Dict[str, Any]],
    ):
        async def pre_guardrail(state: ReceptionistGraphState) -> Dict[str, Any]:
            conv_status = state.get("conv_status", "bot")
            if conv_status == "human":
                return {
                    "short_circuit": True,
                    "status": "paused_human",
                    "draft_reply": "",
                    "escalated": False,
                    "guardrail_passed": True,
                    "guardrail_notes": ["Conversation assigned to human staff; AI paused."],
                }

            if int(state.get("recent_inbound_count_1m", 0)) > RATE_LIMIT_MAX_PER_MIN:
                return {
                    "short_circuit": True,
                    "status": "rate_limited",
                    "draft_reply": (
                        "You are sending messages very quickly. Please wait a minute before "
                        "sending another question, or type 'human' to reach our front desk."
                    ),
                    "escalated": False,
                    "guardrail_passed": True,
                    "guardrail_notes": ["Inbound rate limit exceeded (>20 messages/minute)."],
                }

            msg_type = (state.get("msg_type") or "text").lower()
            if msg_type not in ("text", "interactive", "button"):
                return {
                    "short_circuit": True,
                    "status": "media_unsupported",
                    "draft_reply": (
                        "I can only read text messages at the moment. Please type your question, "
                        "or reply 'human' and our salon staff will assist you."
                    ),
                    "escalated": False,
                    "guardrail_passed": True,
                    "guardrail_notes": [f"Unsupported inbound message type '{msg_type}'."],
                }

            # Prepare initial LLM conversation window
            system_prompt = load_receptionist_system_prompt(
                salon_name=state.get("salon_name") or "Salon360",
                branch_name=state.get("branch_name") or "Main Branch",
            )
            try:
                tz = ZoneInfo(state.get("branch_timezone") or "Asia/Kolkata")
            except Exception:
                tz = ZoneInfo("Asia/Kolkata")
            now_local = datetime.now(tz)
            local_today = now_local.strftime("%Y-%m-%d")
            local_tomorrow = (now_local + timedelta(days=1)).strftime("%Y-%m-%d")
            pending_conf = (state.get("conv_state") or {}).get("pending_confirmation")
            pending_line = ""
            if isinstance(pending_conf, dict) and pending_conf.get("confirmation_id"):
                pending_line = (
                    f"\n- Active Pending Confirmation: "
                    f"confirmation_id={pending_conf.get('confirmation_id')}, "
                    f"action={pending_conf.get('action_type')}, "
                    f"appointment_id={pending_conf.get('appointment_id') or 'none'}"
                )

            system_prompt = (
                f"{system_prompt}\n\n"
                f"## Runtime Turn Context (Server-Provided)\n"
                f"- Local branch date today: {local_today} (tomorrow: {local_tomorrow})\n"
                f"- When a customer wants to book a service or asks for available slots without specifying a date, "
                f"do NOT ask them for a date first: call `get_services` (to get the real service name/price/ID) and "
                f"immediately call `get_available_slots` for {local_today} (and {local_tomorrow} if today is closed or full).\n"
                f"- Always state the exact service name and ₹ price from `get_services` and list the available slot times "
                f"with stylist names from `get_available_slots`, letting them tap a quick-reply button or reply with a time.\n"
                f"- Write actions (`create_booking`, `reschedule_booking`, `cancel_booking`) require a prior "
                f"`prepare_*` call and explicit confirmation from the customer in a subsequent turn.\n"
                f"- Payment link generation is NOT enabled; use `escalate_to_staff` if needed."
                f"{pending_line}"
            )

            llm_messages: List[Dict[str, Any]] = [
                LLMMessage(role="system", content=system_prompt).model_dump()
            ]
            prior_turns = (state.get("conv_state") or {}).get("recent_turns") or []
            for turn in prior_turns[-6:]:
                role = turn.get("role")
                content = turn.get("content")
                if role in ("user", "assistant") and content:
                    llm_messages.append(LLMMessage(role=role, content=str(content)).model_dump())

            llm_messages.append(LLMMessage(role="user", content=state["user_message"]).model_dump())

            return {
                "short_circuit": False,
                "messages": llm_messages,
                "tools_used": [],
                "tool_outputs": [],
                "guardrail_notes": [],
                "regen_attempts": 0,
                "llm_failed": False,
                "llm_model": llm.model_name,
            }

        async def _call_llm_with_retry(
            msg_dicts: List[Dict[str, Any]],
            timeout_seconds: float,
        ) -> Tuple[Optional[LLMResponse], Optional[str]]:
            msgs = [LLMMessage.model_validate(m) for m in msg_dicts]
            last_err: Optional[str] = None
            for attempt in range(2):  # Initial attempt + 1 bounded retry
                try:
                    resp = await asyncio.wait_for(
                        llm.generate(messages=msgs, tools=tool_schemas),
                        timeout=timeout_seconds,
                    )
                    return resp, None
                except asyncio.TimeoutError:
                    last_err = f"LLM request timed out after {timeout_seconds}s"
                    logger.warning("Receptionist LLM timeout (attempt %s/2)", attempt + 1)
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                    logger.warning(
                        "Receptionist LLM error (attempt %s/2): %s", attempt + 1, type(exc).__name__
                    )
            return None, last_err

        async def orchestrate_llm(state: ReceptionistGraphState) -> Dict[str, Any]:
            if state.get("short_circuit"):
                return {}

            messages = list(state.get("messages") or [])
            tools_used = list(state.get("tools_used") or [])
            tool_outputs = list(state.get("tool_outputs") or [])
            escalated = bool(state.get("escalated", False))
            escalation_reason = state.get("escalation_reason")
            max_iters = int(state.get("max_iterations") or 6)
            llm_timeout = float(state.get("llm_timeout_seconds") or 20.0)
            model_used = state.get("llm_model") or llm.model_name

            draft_reply = ""
            llm_failed = False

            for _ in range(max_iters):
                resp, err = await _call_llm_with_retry(messages, llm_timeout)
                if resp is None:
                    llm_failed = True
                    escalated = True
                    escalation_reason = escalation_reason or "llm_unavailable"
                    logger.error("Receptionist LLM failed after retry: %s", err)
                    break

                model_used = resp.model or model_used

                if not resp.tool_calls:
                    draft_reply = (resp.content or "").strip()
                    messages.append(
                        LLMMessage(role="assistant", content=draft_reply).model_dump()
                    )
                    break

                # Append assistant message requesting tool calls
                messages.append(
                    LLMMessage(
                        role="assistant",
                        content=resp.content,
                        tool_calls=resp.tool_calls,
                    ).model_dump()
                )

                for tc in resp.tool_calls:
                    tools_used.append(tc.name)
                    result = await execute_receptionist_tool(
                        db=db,
                        scope=scope,
                        tool_name=tc.name,
                        raw_args=tc.arguments,
                        llm_model=model_used,
                        prompt_version=PROMPT_VERSION,
                        timeout_seconds=20.0,
                    )
                    tool_outputs.append({"tool": tc.name, **result})

                    if tc.name == "escalate_to_staff" and result.get("ok"):
                        escalated = True
                        escalation_reason = str(
                            result.get("reason")
                            or tc.arguments.get("reason")
                            or "staff_escalation"
                        )

                    messages.append(
                        LLMMessage(
                            role="tool",
                            tool_call_id=tc.id,
                            name=tc.name,
                            content=json.dumps(result, ensure_ascii=False),
                        ).model_dump()
                    )
            else:
                # Exceeded max tool iterations without final text response
                llm_failed = True
                escalated = True
                escalation_reason = escalation_reason or "max_tool_iterations"

            if llm_failed and not draft_reply:
                draft_reply = (
                    "I'm having a brief technical issue looking that up automatically. "
                    "I've escalated your message to our salon staff who will assist you shortly."
                )

            return {
                "messages": messages,
                "tools_used": tools_used,
                "tool_outputs": tool_outputs,
                "draft_reply": draft_reply,
                "llm_failed": llm_failed,
                "escalated": escalated,
                "escalation_reason": escalation_reason,
                "llm_model": model_used,
                "status": "fallback" if llm_failed else ("escalated" if escalated else "ok"),
            }

        async def post_guardrail(state: ReceptionistGraphState) -> Dict[str, Any]:
            if state.get("short_circuit") or state.get("llm_failed"):
                return {}

            prior_facts = (state.get("conv_state") or {}).get("last_tool_facts")
            tool_outputs = list(state.get("tool_outputs") or [])
            draft = state.get("draft_reply") or ""
            notes = list(state.get("guardrail_notes") or [])

            ok, issues = verify_response_grounding(draft, tool_outputs, prior_facts)
            if ok:
                return {
                    "guardrail_passed": True,
                    "guardrail_notes": notes,
                }

            notes.extend(issues)
            logger.warning("Post-generation guardrail caught issues: %s", "; ".join(issues))

            # Retry generation ONCE with strict grounding correction instruction
            messages = list(state.get("messages") or [])
            messages.append(
                LLMMessage(
                    role="system",
                    content=(
                        "CORRECTION REQUIRED: Your previous draft failed grounding verification "
                        f"({'; '.join(issues)}). Rewrite your answer using ONLY exact prices, durations, "
                        "times, and facts directly present in the tool outputs above. Do NOT invent "
                        "prices or times, and do NOT claim any booking/cancellation/payment is confirmed."
                    ),
                ).model_dump()
            )
            resp, err = await _call_llm_with_retry(
                messages, float(state.get("llm_timeout_seconds") or 20.0)
            )
            if resp and resp.content and not resp.tool_calls:
                regen_text = resp.content.strip()
                ok2, issues2 = verify_response_grounding(regen_text, tool_outputs, prior_facts)
                if ok2:
                    notes.append("Regenerated grounded reply succeeded.")
                    return {
                        "draft_reply": regen_text,
                        "guardrail_passed": True,
                        "guardrail_notes": notes,
                        "regen_attempts": 1,
                    }
                notes.extend(issues2)
            elif err:
                notes.append(f"Regeneration call failed: {err}")

            # Deterministic safe fallback + staff escalation
            notes.append("Applied deterministic safe fallback and escalated to staff.")
            return {
                "draft_reply": _build_safe_grounded_fallback(tool_outputs),
                "guardrail_passed": False,
                "guardrail_notes": notes,
                "regen_attempts": 1,
                "escalated": True,
                "escalation_reason": state.get("escalation_reason") or "guardrail_fallback",
                "status": "escalated",
            }

        async def finalize_state(state: ReceptionistGraphState) -> Dict[str, Any]:
            conv_state = dict(state.get("conv_state") or {})
            now_iso = datetime.now(timezone.utc).isoformat()

            if state.get("status") == "paused_human":
                return {"updated_conv_state": conv_state}

            prior_turns = list(conv_state.get("recent_turns") or [])
            if state.get("user_message"):
                prior_turns.append({"role": "user", "content": state["user_message"][:500]})
            if state.get("draft_reply"):
                prior_turns.append({"role": "assistant", "content": state["draft_reply"][:500]})
            prior_turns = prior_turns[-6:]

            last_tool_facts = conv_state.get("last_tool_facts") or {}
            if state.get("tool_outputs"):
                last_tool_facts = {
                    "captured_at": now_iso,
                    "outputs": state["tool_outputs"][-5:],
                }

            tools_used = state.get("tools_used") or []
            inferred_intent = tools_used[-1] if tools_used else (conv_state.get("last_intent") or "greeting")

            pending_confirmation = conv_state.get("pending_confirmation")
            prep_action_map = {
                "prepare_booking": "create_booking",
                "prepare_reschedule": "reschedule_booking",
                "prepare_cancel": "cancel_booking",
            }
            for out in state.get("tool_outputs") or []:
                if not isinstance(out, dict) or not out.get("ok"):
                    continue
                tname = out.get("tool")
                if tname in prep_action_map and out.get("confirmation_id"):
                    pending_confirmation = {
                        "confirmation_id": out["confirmation_id"],
                        "action_type": prep_action_map[tname],
                        "appointment_id": out.get("appointment_id"),
                    }
                elif out.get("confirmed_action") in ("create_booking", "reschedule_booking", "cancel_booking"):
                    pending_confirmation = None

            updated = {
                **conv_state,
                "prompt_version": PROMPT_VERSION,
                "last_intent": inferred_intent,
                "turn_count": int(conv_state.get("turn_count") or 0) + 1,
                "recent_turns": prior_turns,
                "last_tool_facts": last_tool_facts,
                "pending_confirmation": pending_confirmation,
                "escalated": bool(state.get("escalated")),
                "escalation_reason": state.get("escalation_reason"),
                "last_turn_at": now_iso,
            }
            return {"updated_conv_state": updated}

        builder = StateGraph(ReceptionistGraphState)
        builder.add_node("pre_guardrail", pre_guardrail)
        builder.add_node("orchestrate_llm", orchestrate_llm)
        builder.add_node("post_guardrail", post_guardrail)
        builder.add_node("finalize_state", finalize_state)

        builder.add_edge(START, "pre_guardrail")
        builder.add_conditional_edges(
            "pre_guardrail",
            lambda s: "finalize_state" if s.get("short_circuit") else "orchestrate_llm",
            {
                "finalize_state": "finalize_state",
                "orchestrate_llm": "orchestrate_llm",
            },
        )
        builder.add_edge("orchestrate_llm", "post_guardrail")
        builder.add_edge("post_guardrail", "finalize_state")
        builder.add_edge("finalize_state", END)

        return builder.compile()

    @staticmethod
    async def handle_turn(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        from_phone: str,
        message_text: str,
        msg_type: str = "text",
        conversation_id: Optional[uuid.UUID] = None,
        idempotency_key: Optional[str] = None,
        send_whatsapp_reply: bool = False,
        llm_provider: Optional[LLMProvider] = None,
        whatsapp_provider: Optional[WhatsAppProvider] = None,
    ) -> AIReceptionistTurnResponse:
        """
        Runs one conversational turn through the LangGraph receptionist workflow,
        persists working memory & escalation flags, and optionally dispatches the reply on WhatsApp.
        """
        settings = get_settings()
        now_utc = datetime.now(timezone.utc)
        normalized_phone = normalize_phone_e164(from_phone)

        # 1. Verify Branch & Organization
        br_res = await db.execute(
            select(Branch).where(
                Branch.id == branch_id,
                Branch.organization_id == organization_id,
                Branch.deleted_at.is_(None),
            )
        )
        branch = br_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Branch '{branch_id}' not found.")

        org_res = await db.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        org = org_res.scalar_one_or_none()
        salon_name = org.name if org else "Salon360"

        # 2. Match verified Customer (or leave None for unknown walk-in/inquiry)
        cust_res = await db.execute(
            select(Customer).where(
                Customer.organization_id == organization_id,
                Customer.phone_e164 == normalized_phone,
                Customer.deleted_at.is_(None),
            )
        )
        customer = cust_res.scalar_one_or_none()

        # 3. Resolve or Create WhatsAppConversation
        conv: Optional[WhatsAppConversation] = None
        if conversation_id:
            c_res = await db.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.id == conversation_id,
                    WhatsAppConversation.organization_id == organization_id,
                )
            )
            conv = c_res.scalar_one_or_none()
            if not conv:
                raise NotFoundError(f"Conversation '{conversation_id}' not found.")
        else:
            c_res = await db.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.branch_id == branch.id,
                    WhatsAppConversation.wa_phone == normalized_phone,
                )
            )
            conv = c_res.scalar_one_or_none()

        if not conv:
            conv = WhatsAppConversation(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=branch.id,
                customer_id=customer.id if customer else None,
                wa_phone=normalized_phone,
                phone_number_id=branch.whatsapp_phone_number_id,
                kind="customer",
                status="bot",
                state={},
                last_inbound_at=now_utc,
                last_message_preview=message_text[:250],
                unread_count=1,
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.add(conv)
            await db.commit()
            await db.refresh(conv)
        else:
            if customer and not conv.customer_id:
                conv.customer_id = customer.id
            if conv.last_inbound_at is None or send_whatsapp_reply:
                conv.last_inbound_at = now_utc

        # 4. Rate limit window (count inbound turns in last 60s from DB + state timestamps)
        one_min_ago = now_utc - timedelta(seconds=60)
        count_res = await db.execute(
            select(func.count(WhatsAppMessage.id)).where(
                WhatsAppMessage.conversation_id == conv.id,
                WhatsAppMessage.direction == "inbound",
                WhatsAppMessage.created_at >= one_min_ago,
            )
        )
        db_recent_count = int(count_res.scalar_one() or 0)

        existing_state = dict(conv.state or {})
        if idempotency_key:
            processed_turns = dict(existing_state.get("processed_turn_results") or {})
            if idempotency_key in processed_turns:
                cached = dict(processed_turns[idempotency_key])
                cached["conversation_id"] = conv.id
                cached["conversation_state"] = existing_state
                return AIReceptionistTurnResponse.model_validate(cached)

        recent_ts = [
            ts for ts in (existing_state.get("recent_turn_timestamps") or [])
            if isinstance(ts, str) and ts >= one_min_ago.isoformat()
        ]
        recent_ts.append(now_utc.isoformat())
        effective_rate_count = max(db_recent_count, len(recent_ts))

        # 5. Execute LangGraph State Machine
        next_turn_number = int(existing_state.get("turn_count") or 0) + 1
        llm = llm_provider or get_receptionist_llm_provider()
        scope = ToolExecutionScope(
            organization_id=organization_id,
            branch_id=branch.id,
            conversation_id=conv.id,
            customer_id=conv.customer_id,
            wa_phone=normalized_phone,
            turn_count=next_turn_number,
        )
        graph = ReceptionistService._build_graph(
            db=db,
            scope=scope,
            llm=llm,
            tool_schemas=get_receptionist_tool_schemas(),
        )

        initial_state: ReceptionistGraphState = {
            "user_message": message_text.strip(),
            "msg_type": msg_type,
            "salon_name": salon_name,
            "branch_name": branch.name,
            "branch_timezone": branch.timezone or "Asia/Kolkata",
            "conv_status": conv.status,
            "conv_state": existing_state,
            "recent_inbound_count_1m": effective_rate_count,
            "max_iterations": int(settings.LLM_MAX_TOOL_ITERATIONS or 6),
            "llm_timeout_seconds": float(settings.LLM_TIMEOUT_SECONDS or 20),
        }

        final_state = await graph.ainvoke(initial_state)

        reply_text = str(final_state.get("draft_reply") or "")
        escalated = bool(final_state.get("escalated"))
        escalation_reason = final_state.get("escalation_reason")
        turn_status = str(final_state.get("status") or "ok")

        updated_state = dict(final_state.get("updated_conv_state") or existing_state)
        updated_state["recent_turn_timestamps"] = recent_ts[-25:]
        from app.services.ai.mcp_bridge import build_interactive_buttons, sync_durable_conversation_state

        updated_state = sync_durable_conversation_state(
            updated_state,
            conv=conv,
            last_message_id=idempotency_key,
            escalated=escalated,
            escalation_reason=escalation_reason,
        )
        conv.state = updated_state
        conv.updated_at = datetime.now(timezone.utc)

        if escalated and conv.status == "bot":
            conv.status = "human"
            db.add(
                AuditLog(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=branch.id,
                    actor_type="ai",
                    actor_id="receptionist",
                    action="ai.escalated_to_staff",
                    entity_type="whatsapp_conversations",
                    entity_id=str(conv.id),
                    after_state={"reason": escalation_reason},
                    created_at=datetime.now(timezone.utc),
                )
            )

        if reply_text:
            conv.last_message_preview = reply_text[:250]

        response_obj = AIReceptionistTurnResponse(
            conversation_id=conv.id,
            status=turn_status,
            reply_text=reply_text,
            escalated=escalated,
            escalation_reason=escalation_reason,
            tools_used=list(final_state.get("tools_used") or []),
            guardrail_passed=bool(final_state.get("guardrail_passed", True)),
            guardrail_notes=list(final_state.get("guardrail_notes") or []),
            prompt_version=PROMPT_VERSION,
            llm_model=str(final_state.get("llm_model") or llm.model_name),
            conversation_state=conv.state or {},
            outbound_wa_message_id=None,
        )

        if idempotency_key:
            processed_map = dict(updated_state.get("processed_turn_results") or {})
            snap = response_obj.model_dump(mode="json")
            snap.pop("conversation_state", None)
            processed_map[idempotency_key] = snap
            # Keep last 15 idempotent turn snapshots bounded in JSONB
            if len(processed_map) > 15:
                keys_to_keep = list(processed_map.keys())[-15:]
                processed_map = {k: processed_map[k] for k in keys_to_keep}
            updated_state["processed_turn_results"] = processed_map
            conv.state = updated_state

        await db.commit()
        await db.refresh(conv)

        if escalated and isinstance(db, AsyncSession):
            try:
                from app.services.notifications.notification_service import NotificationService

                await NotificationService.on_staff_escalation(
                    db=db,
                    organization_id=organization_id,
                    branch_id=branch.id,
                    conversation_id=conv.id,
                    customer_phone=normalized_phone,
                    reason=escalation_reason or "staff_escalation",
                    summary=message_text[:250],
                    dedupe_token=f"ai_esc:{conv.id}:{updated_state.get('turn_count', 0)}",
                    provider=whatsapp_provider,
                )
            except Exception as exc:
                logger.warning("Failed staff escalation notification dispatch: %s", exc)

        # 6. Optional WhatsApp Outbound Dispatch (interactive buttons when awaiting confirmation)
        outbound_wa_id: Optional[str] = None
        if send_whatsapp_reply and reply_text and turn_status != "paused_human":
            interactive_buttons = build_interactive_buttons(
                updated_state,
                escalated=escalated,
                current_tool_outputs=final_state.get("tool_outputs") or [],
            )
            wa_msg = await WhatsAppService.send_message(
                db=db,
                organization_id=organization_id,
                branch_id=branch.id,
                to_phone=normalized_phone,
                msg_type="interactive" if interactive_buttons else "text",
                body=reply_text,
                buttons=interactive_buttons,
                idempotency_key=(
                    f"ai_turn:{conv.id}:{idempotency_key}"
                    if idempotency_key
                    else f"ai_turn:{conv.id}:{updated_state.get('turn_count', 0)}"
                ),
                provider=whatsapp_provider,
            )
            outbound_wa_id = wa_msg.wa_message_id

        response_obj.conversation_state = conv.state or {}
        response_obj.outbound_wa_message_id = outbound_wa_id
        return response_obj

    @staticmethod
    async def set_conversation_status(
        db: AsyncSession,
        organization_id: uuid.UUID,
        conversation_id: uuid.UUID,
        target_status: str,
        actor_user_id: uuid.UUID,
    ) -> WhatsAppConversation:
        """Handles human takeover (`status='human'`) and bot handback (`status='bot'`)."""
        if target_status not in ("human", "bot"):
            raise AppException("INVALID_STATUS", "Target status must be 'human' or 'bot'.", 400)

        res = await db.execute(
            select(WhatsAppConversation).where(
                WhatsAppConversation.id == conversation_id,
                WhatsAppConversation.organization_id == organization_id,
            )
        )
        conv = res.scalar_one_or_none()
        if not conv:
            raise NotFoundError(f"Conversation '{conversation_id}' not found.")

        now_utc = datetime.now(timezone.utc)
        prev_status = conv.status
        conv.status = target_status
        conv.assigned_user_id = actor_user_id if target_status == "human" else None
        conv.unread_count = 0 if target_status == "human" else conv.unread_count
        state_copy = dict(conv.state or {})
        state_copy["last_status_change_at"] = now_utc.isoformat()
        state_copy["last_status_change_by"] = str(actor_user_id)
        if target_status == "bot":
            state_copy["escalated"] = False
            state_copy["escalation_reason"] = None
        conv.state = state_copy
        conv.updated_at = now_utc

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=conv.branch_id,
                actor_type="user",
                actor_id=str(actor_user_id),
                action="ai.conversation_takeover" if target_status == "human" else "ai.conversation_handback",
                entity_type="whatsapp_conversations",
                entity_id=str(conv.id),
                before_state={"status": prev_status},
                after_state={"status": target_status},
                created_at=now_utc,
            )
        )
        await db.commit()
        await db.refresh(conv)
        return conv
