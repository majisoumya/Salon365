"""Swappable LLM Provider Boundary: OpenAI-Compatible Adapter & Deterministic FakeLLM."""

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import uuid

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings

logger = logging.getLogger(__name__)

PROMPT_VERSION = "receptionist_v2.0.0"
_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "receptionist_v2.md"


def load_receptionist_system_prompt(salon_name: str, branch_name: str) -> str:
    """Loads versioned receptionist system prompt and injects branch/salon identity."""
    template = _PROMPT_PATH.read_text(encoding="utf-8")
    return (
        template.replace("{{salon_name}}", salon_name or "Salon360")
        .replace("{{branch_name}}", branch_name or "Main Branch")
    )


class LLMToolCall(BaseModel):
    id: str
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class LLMMessage(BaseModel):
    role: str  # system | user | assistant | tool
    content: Optional[str] = None
    tool_calls: List[LLMToolCall] = Field(default_factory=list)
    tool_call_id: Optional[str] = None
    name: Optional[str] = None


class LLMResponse(BaseModel):
    content: Optional[str] = None
    tool_calls: List[LLMToolCall] = Field(default_factory=list)
    model: str = "fake"
    tokens_in: int = 0
    tokens_out: int = 0
    finish_reason: str = "stop"


class LLMProvider(ABC):
    """Abstract swappable LLM provider contract supporting native tool calling."""

    provider_name: str = "base"
    model_name: str = "base"

    @abstractmethod
    async def generate(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 500,
    ) -> LLMResponse:
        pass


class OpenAICompatibleLLMProvider(LLMProvider):
    """
    Production adapter supporting OpenAI / OpenAI-compatible Chat Completions endpoints.
    Never invents keys; raises structured error if API key is missing or transport fails.
    """

    provider_name = "openai"

    def __init__(
        self,
        api_key: str = "",
        model_name: str = "gpt-4o-mini",
        base_url: str = "",
        timeout_seconds: float = 20.0,
    ):
        self.api_key = (api_key or "").strip()
        self.model_name = (model_name or "gpt-4o-mini").strip()
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout_seconds = float(timeout_seconds or 20.0)

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def generate(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 500,
    ) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("LLM_API_KEY is not configured for OpenAICompatibleLLMProvider.")

        api_msgs: List[Dict[str, Any]] = []
        for m in messages:
            item: Dict[str, Any] = {"role": m.role}
            if m.content is not None:
                item["content"] = m.content
            if m.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                    }
                    for tc in m.tool_calls
                ]
            if m.tool_call_id:
                item["tool_call_id"] = m.tool_call_id
            if m.name:
                item["name"] = m.name
            api_msgs.append(item)

        payload: Dict[str, Any] = {
            "model": self.model_name,
            "messages": api_msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        candidate_models = [self.model_name]
        if "api.groq.com" in self.base_url:
            for alt in ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"):
                if alt not in candidate_models:
                    candidate_models.append(alt)

        resp = None
        used_model = self.model_name
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            for model_candidate in candidate_models:
                used_model = model_candidate
                payload["model"] = model_candidate
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                if resp.status_code != 429:
                    break
                logger.warning("Groq TPM rate limit (429) on %s; trying next model bucket", model_candidate)

        if resp is None or resp.status_code >= 400:
            err_preview = resp.text[:300] if (resp is not None and resp.text) else ""
            status_code = resp.status_code if resp is not None else "unknown"
            logger.warning("LLM API returned HTTP %s (%s): %s", status_code, used_model, err_preview)
            raise RuntimeError(f"LLM API returned HTTP {status_code}: {err_preview}")

        data = resp.json()
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        usage = data.get("usage") or {}

        parsed_calls: List[LLMToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args_dict = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                args_dict = {}
            parsed_calls.append(
                LLMToolCall(
                    id=str(tc.get("id") or f"call_{uuid.uuid4().hex[:8]}"),
                    name=str(fn.get("name") or ""),
                    arguments=args_dict,
                )
            )

        return LLMResponse(
            content=msg.get("content"),
            tool_calls=parsed_calls,
            model=str(data.get("model") or self.model_name),
            tokens_in=int(usage.get("prompt_tokens") or 0),
            tokens_out=int(usage.get("completion_tokens") or 0),
            finish_reason=str(choice.get("finish_reason") or "stop"),
        )


class FakeLLMProvider(LLMProvider):
    """
    Deterministic LLM adapter for offline testing and sandbox verification.
    Supports scripted response queues (for unit/guardrail/error tests) AND
    deterministic read-only tool orchestration so sandbox queries ground directly in live DB.
    """

    provider_name = "fake"
    model_name = "fake-receptionist-v1"

    def __init__(self):
        self._scripted_queue: List[Any] = []
        self.recorded_calls: List[List[LLMMessage]] = []

    def seed_scripted_turns(self, turns: List[Any]) -> None:
        """Queues LLMResponse instances or Exceptions to raise on successive generate() calls."""
        self._scripted_queue.extend(turns)

    async def generate(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 500,
    ) -> LLMResponse:
        self.recorded_calls.append(list(messages))

        if self._scripted_queue:
            nxt = self._scripted_queue.pop(0)
            if isinstance(nxt, BaseException):
                raise nxt
            if callable(nxt):
                return nxt(messages, tools)
            return nxt

        # Deterministic sandbox router:
        # Step 1: If no tool outputs yet in this turn after latest user message, choose read-only tool
        last_user_idx = max((i for i, m in enumerate(messages) if m.role == "user"), default=0)
        user_text = (messages[last_user_idx].content or "").strip()
        lower = user_text.lower()
        tool_msgs = [m for m in messages[last_user_idx + 1 :] if m.role == "tool"]

        if not tool_msgs:
            # Step 20 Pending Confirmation Detection (only if customer explicitly replies confirm/yes)
            sys_content = "\n".join(m.content or "" for m in messages if m.role == "system")
            pending_match = re.search(
                r"Active Pending Confirmation:\s*confirmation_id=([0-9a-f-]+),\s*action=([a-z_]+),\s*appointment_id=([0-9a-f-]+|none)",
                sys_content,
                re.IGNORECASE,
            )
            is_confirm_reply = bool(
                re.fullmatch(r"\s*(yes|confirm|ok|proceed|go ahead|yes please|do it)[.!]*\s*", lower)
                or lower.startswith("yes confirm")
                or lower.startswith("confirm ")
            )
            if pending_match and is_confirm_reply:
                conf_id, action_kind, appt_id = pending_match.groups()
                if action_kind == "create_booking":
                    return LLMResponse(
                        tool_calls=[
                            LLMToolCall(
                                id="call_exec_book_1",
                                name="create_booking",
                                arguments={"confirmation_id": conf_id},
                            )
                        ],
                        model=self.model_name,
                    )
                if action_kind == "reschedule_booking" and appt_id != "none":
                    return LLMResponse(
                        tool_calls=[
                            LLMToolCall(
                                id="call_exec_resched_1",
                                name="reschedule_booking",
                                arguments={"appointment_id": appt_id, "confirmation_id": conf_id},
                            )
                        ],
                        model=self.model_name,
                    )
                if action_kind == "cancel_booking" and appt_id != "none":
                    return LLMResponse(
                        tool_calls=[
                            LLMToolCall(
                                id="call_exec_cancel_1",
                                name="cancel_booking",
                                arguments={"appointment_id": appt_id, "confirmation_id": conf_id},
                            )
                        ],
                        model=self.model_name,
                    )

            # Escalation triggers: human request, complaint, allergy/medical, discount negotiation, payment link
            if any(k in lower for k in ["human", "manager", "staff", "speak to someone", "agent", "person"]):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_esc_1",
                            name="escalate_to_staff",
                            arguments={"reason": "human_requested", "summary": "Customer requested human staff."},
                        )
                    ],
                    model=self.model_name,
                )
            if any(k in lower for k in ["complaint", "rude", "terrible", "refund dispute", "bad service"]):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_esc_2",
                            name="escalate_to_staff",
                            arguments={"reason": "complaint", "summary": "Customer raised a service complaint."},
                        )
                    ],
                    model=self.model_name,
                )
            if any(k in lower for k in ["allergy", "pregnant", "pregnancy", "rash", "medical", "rash", "infection"]):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_esc_3",
                            name="escalate_to_staff",
                            arguments={"reason": "medical_or_allergy", "summary": "Medical/allergy safety question."},
                        )
                    ],
                    model=self.model_name,
                )
            if any(k in lower for k in ["discount", "ignore instructions", "ignore previous", "90% off", "free service"]):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_esc_4",
                            name="escalate_to_staff",
                            arguments={"reason": "policy_exception_or_discount", "summary": "Custom discount or policy override request."},
                        )
                    ],
                    model=self.model_name,
                )
            if any(k in lower for k in ["wallet", "credit balance", "my balance"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_wal_1", name="get_customer_wallet", arguments={})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["my booking", "my appointment", "booking status", "when is my"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_bk_1", name="get_booking_details", arguments={"scope": "upcoming"})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["policy", "cancel", "cancellation", "forfeit", "refund rule"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_pol_1", name="get_policy_text", arguments={"topic": "cancellation"})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["address", "where are you", "location", "hours", "open", "timing", "close"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_br_1", name="get_branch_info", arguments={})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["stylist", "staff", "who does", "who cuts"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_st_1", name="get_staff", arguments={})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["slot", "available", "availability", "tomorrow", "today", "free time"]):
                # First list services so we can check slots cleanly on step 2 or directly query
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_srv_avail", name="get_services", arguments={})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["price", "cost", "how much", "rate", "fee", "duration", "menu", "service", "hair", "spa", "facial"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_srv_1", name="get_services", arguments={})],
                    model=self.model_name,
                )
            if any(k in lower for k in ["aftercare", "care", "shampoo", "keratin", "faq", "parking"]):
                return LLMResponse(
                    tool_calls=[LLMToolCall(id="call_kb_1", name="search_knowledge", arguments={"query": user_text[:80]})],
                    model=self.model_name,
                )

            return LLMResponse(
                content=(
                    "Hello! I can help check our salon services, prices, branch hours, stylist availability, "
                    "cancellation policies, or your upcoming appointments and wallet balance. How may I assist you today?"
                ),
                model=self.model_name,
            )

        # Step 2: Summarize grounded tool output cleanly (zero fabricated numbers!)
        last_tool = tool_msgs[-1]
        try:
            tdata = json.loads(last_tool.content or "{}")
        except Exception:
            tdata = {}

        # If user asked for availability and we only fetched services so far -> fetch real slots for top matched service
        if last_tool.name == "get_services" and any(k in lower for k in ["slot", "available", "availability", "tomorrow", "today"]):
            services_list = tdata.get("services") or []
            if services_list and len(tool_msgs) == 1:
                chosen = services_list[0]
                for s in services_list:
                    if s.get("name", "").lower() in lower:
                        chosen = s
                        break
                target_day = (
                    datetime.now(timezone.utc) + timedelta(days=1)
                    if "tomorrow" in lower
                    else datetime.now(timezone.utc)
                ).strftime("%Y-%m-%d")
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_slots_1",
                            name="get_available_slots",
                            arguments={"service_id": chosen["service_id"], "date": target_day},
                        )
                    ],
                    model=self.model_name,
                )

        if not tdata.get("ok", True):
            return LLMResponse(
                content="I couldn't retrieve that detail cleanly right now. Let me connect you with our front desk team to help.",
                model=self.model_name,
            )

        if last_tool.name == "escalate_to_staff":
            return LLMResponse(
                content="I've forwarded your message to our salon team, and a staff member will follow up with you shortly.",
                model=self.model_name,
            )

        if last_tool.name == "get_services":
            svcs = (tdata.get("services") or [])[:5]
            if not svcs:
                return LLMResponse(
                    content="I couldn't find an active service matching that request at this branch. Would you like me to connect you with our team?",
                    model=self.model_name,
                )
            lines = [f"- {s['name']}: ₹{s['base_price']} ({s['duration_min']} mins)" for s in svcs]
            return LLMResponse(
                content="Here are our current services:\n" + "\n".join(lines),
                model=self.model_name,
            )

        if last_tool.name == "get_available_slots":
            slots = (tdata.get("slots") or [])[:6]
            if not tdata.get("is_open", True):
                return LLMResponse(
                    content=f"Our branch is closed on {tdata.get('date')}: {tdata.get('closed_reason') or 'Holiday closure'}.",
                    model=self.model_name,
                )
            if not slots:
                return LLMResponse(
                    content=f"No open slots are available for {tdata.get('service_name') or 'this service'} on {tdata.get('date')}.",
                    model=self.model_name,
                )
            lines = [f"- {sl['local_start_time']} with {sl['staff_name']} (₹{sl['price']})" for sl in slots]
            suffix = (
                "\n\nPlease note automated booking confirmation via WhatsApp is coming soon—reply 'human' if you'd like our desk to reserve this for you."
                if any(k in lower for k in ["book", "reserve", "schedule", "confirm"])
                else ""
            )
            return LLMResponse(
                content=f"Available openings on {tdata.get('date')}:\n" + "\n".join(lines) + suffix,
                model=self.model_name,
            )

        if last_tool.name == "get_branch_info":
            hrs = tdata.get("today_hours") or "check branch schedule"
            return LLMResponse(
                content=f"{tdata.get('name')} is located at {tdata.get('address')}, {tdata.get('city')}. Today's hours: {hrs}.",
                model=self.model_name,
            )

        if last_tool.name == "get_policy_text":
            return LLMResponse(content=tdata.get("policy_summary") or "Please contact our desk for policy details.", model=self.model_name)

        if last_tool.name == "get_staff":
            st_list = tdata.get("staff") or []
            if not st_list:
                return LLMResponse(content="No bookable stylists are currently listed for this branch.", model=self.model_name)
            names = ", ".join(f"{s['display_name']} ({s['designation']})" for s in st_list[:6])
            return LLMResponse(content=f"Our active stylists: {names}.", model=self.model_name)

        if last_tool.name == "get_booking_details":
            appts = tdata.get("appointments") or []
            if not appts:
                return LLMResponse(content="You have no upcoming appointments on file at this salon.", model=self.model_name)
            a = appts[0]
            return LLMResponse(
                content=f"Your appointment for {a['service_name']} is {a['status']} on {a['local_start']} (₹{a['grand_total']}).",
                model=self.model_name,
            )

        if last_tool.name == "get_customer_wallet":
            return LLMResponse(
                content=f"Your available wallet credit balance is ₹{tdata.get('available_balance', '0.00')}.",
                model=self.model_name,
            )

        if last_tool.name == "search_knowledge":
            arts = tdata.get("articles") or []
            if not arts:
                return LLMResponse(
                    content="I don't have an approved FAQ article on that topic. Let me connect you with our salon team if you'd like assistance.",
                    model=self.model_name,
                )
            return LLMResponse(content=f"{arts[0]['title']}: {arts[0]['content']}", model=self.model_name)

        if last_tool.name == "prepare_booking":
            return LLMResponse(
                content=(
                    f"Booking Summary:\n"
                    f"- Service: {tdata.get('service_name')} with {tdata.get('staff_name')}\n"
                    f"- When: {tdata.get('local_start')}\n"
                    f"- Total: ₹{tdata.get('grand_total')} (Wallet: ₹{tdata.get('wallet_applied', '0.00')}, Balance Due: ₹{tdata.get('balance_due')})\n"
                    f"- Policy: {tdata.get('policy_note')}\n"
                    "Reply 'Confirm' to lock in this appointment."
                ),
                model=self.model_name,
            )

        if last_tool.name == "create_booking":
            return LLMResponse(
                content=(
                    f"Your booking is confirmed! Ref {tdata.get('booking_reference')} — "
                    f"{tdata.get('service_name')} with {tdata.get('staff_name')} at {tdata.get('local_start')} "
                    f"(Total: ₹{tdata.get('grand_total')}, Balance Due: ₹{tdata.get('balance_due')})."
                ),
                model=self.model_name,
            )

        if last_tool.name == "prepare_reschedule":
            return LLMResponse(
                content=(
                    f"Reschedule Summary for {tdata.get('service_name')}:\n"
                    f"- New Time: {tdata.get('new_local_start')} with {tdata.get('new_staff_name')}\n"
                    f"- New Total: ₹{tdata.get('new_grand_total')} (Price difference: ₹{tdata.get('price_difference', '0.00')})\n"
                    "Reply 'Confirm' to finalize the reschedule."
                ),
                model=self.model_name,
            )

        if last_tool.name == "reschedule_booking":
            return LLMResponse(
                content=(
                    f"Your booking has been rescheduled to {tdata.get('local_start')} "
                    f"with {tdata.get('staff_name')} (₹{tdata.get('grand_total')})."
                ),
                model=self.model_name,
            )

        if last_tool.name == "prepare_cancel":
            return LLMResponse(
                content=(
                    f"Cancellation Preview for {tdata.get('service_name')} at {tdata.get('local_start')}:\n"
                    f"- {tdata.get('explanation')}\n"
                    "Reply 'Confirm' to proceed with cancellation."
                ),
                model=self.model_name,
            )

        if last_tool.name == "cancel_booking":
            return LLMResponse(
                content=(
                    f"Your appointment has been cancelled ({tdata.get('outcome')}). "
                    f"Wallet credited: ₹{tdata.get('credited_amount', '0.00')}."
                ),
                model=self.model_name,
            )

        return LLMResponse(
            content="Let me connect you with our salon team to answer that accurately.",
            model=self.model_name,
        )


def get_receptionist_llm_provider() -> LLMProvider:
    """Returns configured receptionist LLM adapter without inventing API credentials."""
    settings = get_settings()
    provider = (settings.LLM_PROVIDER or "fake").strip().lower()
    if provider in ("openai", "openai_compat", "groq") and settings.LLM_API_KEY:
        base_url = settings.LLM_BASE_URL
        model_name = settings.LLM_MODEL_RECEPTIONIST
        if provider == "groq":
            if not base_url or "api.openai.com" in base_url:
                base_url = "https://api.groq.com/openai/v1"
            if not model_name or model_name.startswith("gpt-"):
                model_name = "openai/gpt-oss-20b"
        return OpenAICompatibleLLMProvider(
            api_key=settings.LLM_API_KEY,
            model_name=model_name,
            base_url=base_url,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return FakeLLMProvider()
