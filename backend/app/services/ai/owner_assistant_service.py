"""Step 28: Grounded AI Business Assistant Orchestrator & Scheduled Executive Briefings."""

from __future__ import annotations

from datetime import date as dt_date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppException
from app.db.base import generate_uuid
from app.models.ai import (
    AIActionLog,
    ExecutiveBriefingRun,
    ExecutiveBriefingSchedule,
    OwnerAssistantPendingAction,
    OwnerAssistantSession,
)
from app.models.customer import Customer
from app.models.identity import User
from app.models.tenancy import Branch, Organization
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.ai import (
    BriefingGenerateRequest,
    BriefingRunResponse,
    BriefingScheduleResponse,
    BriefingScheduleUpsertRequest,
    OwnerAssistantChatRequest,
    OwnerAssistantChatResponse,
    OwnerAssistantPendingSummary,
    ProcessBriefingsResponse,
)
from app.schemas.customer import normalize_phone_e164
from app.services.ai.llm_provider import (
    LLMMessage,
    LLMProvider,
    LLMResponse,
    LLMToolCall,
    OpenAICompatibleLLMProvider,
)
from app.services.ai.owner_tools import (
    OwnerToolScope,
    execute_owner_tool,
    get_owner_tool_schemas,
)
from app.services.inventory_service import InventoryService
from app.services.notifications.notification_service import NotificationService
from app.services.reporting_service import ReportingService, _safe_zoneinfo

logger = logging.getLogger(__name__)

OWNER_PROMPT_VERSION = "owner_assistant_v1.0.0"
_OWNER_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "owner_assistant_v1.md"

CURRENCY_REGEX = re.compile(
    r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

MONEY_KEYS = {
    "active_booked_revenue",
    "recognized_revenue",
    "recognized_revenue_completed",
    "recognized_subtotal",
    "recognized_discount_total",
    "recognized_surge_total",
    "recognized_tax_total",
    "recognized_net_of_tax",
    "average_completed_ticket",
    "gross_collected_payments",
    "refunds_processed",
    "net_cash_collections",
    "wallet_applied_completed",
    "completed_unpaid_balance_due",
    "upcoming_balance_due",
    "advance_collected",
    "pending_deposit_amount",
    "lost_booking_value",
    "total_forfeited",
    "total_credited_to_wallet",
    "total_refunded_to_source",
    "total_outstanding_liability",
    "expiring_30d_amount",
    "estimated_stock_cost_value",
    "revenue_attributed",
    "net_commission",
    "grand_total",
    "balance_due",
    "recognized_spend",
    "recognized_revenue_prev",
    "net_collections_prev",
    "cost_price",
    "discount_value",
    "revenue",
    "total_revenue",
    "gross_revenue",
    "net_revenue",
    "average_ticket",
    "average_transaction_value",
    "revenue_delta",
    "refunded_amount",
    "pending_amount",
    "failed_amount",
    "discount_amount",
    "lifetime_value",
    "average_ltv",
    "commission_earned",
    "service_revenue",
    "branch_revenue",
    "current_revenue",
    "previous_revenue",
}


def load_owner_system_prompt(
    *, salon_name: str, branch_scope: str, tz_name: str, local_date: str, user_role: str
) -> str:
    template = _OWNER_PROMPT_PATH.read_text(encoding="utf-8")
    return (
        template.replace("{{salon_name}}", salon_name or "Salon360")
        .replace("{{branch_scope}}", branch_scope or "All Authorized Branches")
        .replace("{{timezone}}", tz_name or "Asia/Kolkata")
        .replace("{{local_date}}", local_date)
        .replace("{{user_role}}", user_role or "owner")
    )


def _norm_amt(raw: str | Decimal | int | float) -> str:
    try:
        d = Decimal(str(raw).replace(",", "").strip())
        return f"{d:.2f}"
    except Exception:
        return ""


def _collect_allowed_amounts(obj: Any, out: Set[str], parent_key: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in MONEY_KEYS and v is not None:
                n = _norm_amt(v)
                if n:
                    out.add(n)
                    out.add(n.rstrip("0").rstrip(".") if "." in n else n)
            else:
                _collect_allowed_amounts(v, out, kl)
    elif isinstance(obj, list):
        for item in obj:
            _collect_allowed_amounts(item, out, parent_key)


def _extract_sections(reply_text: str) -> Tuple[List[str], List[str], List[str], str]:
    """Splits structured headings into Actual Data, Suggestions, and Limitations lists."""
    actual: List[str] = []
    suggestions: List[str] = []
    limitations: List[str] = []
    actual_block_lines: List[str] = []

    current: Optional[str] = None
    for raw_line in (reply_text or "").splitlines():
        line = raw_line.strip()
        lower = line.lower()
        if lower.startswith("## actual") or lower.startswith("**actual") or lower.startswith("### key"):
            current = "actual"
            continue
        if (
            lower.startswith("## suggestion")
            or lower.startswith("**suggestion")
            or lower.startswith("## recommendation")
            or lower.startswith("### recommendation")
        ):
            current = "suggestions"
            continue
        if (
            lower.startswith("## data limitation")
            or lower.startswith("## limitation")
            or lower.startswith("**data limitation")
            or lower.startswith("## data note")
            or lower.startswith("### data note")
        ):
            current = "limitations"
            continue
        if not line:
            continue
        cleaned = line.lstrip("-*• ").strip()
        if current == "actual":
            actual.append(cleaned)
            actual_block_lines.append(line)
        elif current == "suggestions":
            suggestions.append(cleaned)
        elif current == "limitations":
            limitations.append(cleaned)
        else:
            actual_block_lines.append(line)

    return actual, suggestions, limitations, "\n".join(actual_block_lines)


def verify_owner_grounding(
    reply_text: str,
    observed_tool_results: List[Tuple[str, Dict[str, Any]]],
    *,
    tools_invoked: bool,
) -> Tuple[str, bool, List[str]]:
    """
    Ensures quantitative currency claims in factual sections match observed tool outputs.
    Rejects ungrounded/fabricated figures cleanly.
    """
    notes: List[str] = []
    allowed: Set[str] = {"0", "0.00"}
    for _, res in observed_tool_results:
        _collect_allowed_amounts(res, allowed)

    _, _, _, factual_portion = _extract_sections(reply_text)
    found_currency = CURRENCY_REGEX.findall(factual_portion or "")

    ungrounded = []
    for raw in found_currency:
        norm = _norm_amt(raw)
        short = norm.rstrip("0").rstrip(".") if "." in norm else norm
        if norm and norm not in allowed and short not in allowed:
            ungrounded.append(f"₹{raw}")

    if not tools_invoked and found_currency:
        notes.append("BLOCKED_NUMERIC_CLAIM_WITHOUT_TOOL_CALL")
        safe_reply = (
            "## Actual Database Data\n"
            "- No database tool was executed for this turn, so monetary metrics cannot be reported.\n\n"
            "## Suggestions\n"
            "- Ask for revenue, collections, appointments, inventory, or customer metrics to query live records.\n\n"
            "## Data Limitations\n"
            "- Metrics require live backend tool execution and will never be guessed."
        )
        return safe_reply, False, notes

    if ungrounded:
        notes.append(f"BLOCKED_UNGROUNDED_AMOUNTS: {', '.join(ungrounded)}")
        safe_reply = (
            "## Actual Database Data\n"
            "- Unable to verify one or more monetary figures against live database tool outputs, "
            "so those unverified numbers have been withheld.\n\n"
            "## Suggestions\n"
            "- Re-run the specific report or narrow your date/branch query so metrics load directly from database records.\n\n"
            "## Data Limitations\n"
            "- Grounding verifier withheld unverified monetary figure(s) not present in tool outputs."
        )
        return safe_reply, False, notes

    return reply_text, True, notes


# ============================================================================
# DETERMINISTIC SANDBOX LLM ADAPTER FOR OWNER ASSISTANT
# ============================================================================


class OwnerFakeLLMProvider(LLMProvider):
    """
    Deterministic, strictly tool-grounded LLM adapter for Step 28 sandbox/testing.
    Supports scripted turns/failures via `seed_scripted_turns` as well as full
    natural-language routing over all 8 validated Owner Assistant tools.
    """

    provider_name = "fake"
    model_name = "fake-owner-v1"

    def __init__(self):
        self._scripted_queue: List[Any] = []
        self.recorded_calls: List[List[LLMMessage]] = []

    def seed_scripted_turns(self, turns: List[Any]) -> None:
        self._scripted_queue.extend(turns)

    async def generate(
        self,
        messages: List[LLMMessage],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 700,
    ) -> LLMResponse:
        self.recorded_calls.append(list(messages))
        if self._scripted_queue:
            nxt = self._scripted_queue.pop(0)
            if isinstance(nxt, BaseException):
                raise nxt
            if callable(nxt):
                return nxt(messages, tools)
            return nxt

        last_user_idx = max((i for i, m in enumerate(messages) if m.role == "user"), default=0)
        user_text = (messages[last_user_idx].content or "").strip()
        lower = user_text.lower()
        tool_msgs = [m for m in messages[last_user_idx + 1 :] if m.role == "tool"]
        sys_text = "\n".join(m.content or "" for m in messages if m.role == "system")

        # 1. Decide which validated tool(s) to invoke first
        if not tool_msgs:
            # Explicit confirmation check if active pending campaign confirmation exists
            pending_match = re.search(
                r"Active Pending Confirmation:\s*confirmation_id=([0-9a-f-]+)",
                sys_text,
                re.IGNORECASE,
            )
            is_confirm_reply = bool(
                re.fullmatch(
                    r"\s*(yes|confirm|ok|proceed|go ahead|create it|confirm campaign|confirm offer)[.!]*\s*",
                    lower,
                )
                or lower.startswith("confirm ")
            )
            if pending_match and is_confirm_reply:
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_confirm_camp",
                            name="confirm_campaign_offer",
                            arguments={"confirmation_id": pending_match.group(1), "submit_for_approval": True},
                        )
                    ],
                    model=self.model_name,
                    tokens_in=80,
                    tokens_out=30,
                )

            # Campaign / offer draft detection
            if any(k in lower for k in ("campaign", "offer", "promo", "promotion", "discount")):
                pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", lower)
                rs_match = re.search(r"(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)", lower)
                code_match = re.search(r"code\s+([A-Za-z0-9_-]{3,24})", user_text, re.IGNORECASE)
                is_winback = any(k in lower for k in ("winback", "win-back", "inactive"))
                is_bday = "birthday" in lower

                discount_type = "fixed" if (rs_match and not pct_match) else "percent"
                discount_val = float(rs_match.group(1)) if (rs_match and not pct_match) else float(pct_match.group(1) if pct_match else 15)
                template_key = (
                    "inactive_winback"
                    if is_winback
                    else ("birthday_offer" if is_bday else "festive_offer")
                )
                camp_type = template_key
                args_dict: Dict[str, Any] = {
                    "name": "Inactive Client Win-Back Offer" if is_winback else "Salon Special Offer",
                    "campaign_type": camp_type,
                    "template_key": template_key,
                    "offer_text": (
                        f"Enjoy ₹{int(discount_val)} off on your next visit!"
                        if discount_type == "fixed"
                        else f"Enjoy {int(discount_val)}% off on your next salon ritual!"
                    ),
                    "discount_type": discount_type,
                    "discount_value": discount_val,
                    "submit_for_approval": True,
                }
                if code_match:
                    args_dict["promo_code"] = code_match.group(1).upper()

                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_prep_camp",
                            name="prepare_campaign_offer",
                            arguments=args_dict,
                        )
                    ],
                    model=self.model_name,
                    tokens_in=90,
                    tokens_out=45,
                )

            # Inventory / low stock
            if any(k in lower for k in ("inventory", "stock", "sku", "reorder", "product")):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_inv",
                            name="get_inventory_status",
                            arguments={"low_stock_only": "all" not in lower},
                        )
                    ],
                    model=self.model_name,
                    tokens_in=60,
                    tokens_out=25,
                )

            # Available slots
            if any(k in lower for k in ("slot", "availability", "available", "free time", "openings")):
                svc_match = re.search(r"(?:for|of)\s+([a-zA-Z\s]{3,30})", lower)
                args_slots: Dict[str, Any] = {}
                if svc_match:
                    args_slots["service_query"] = svc_match.group(1).strip()
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_slots",
                            name="get_available_slots",
                            arguments=args_slots,
                        )
                    ],
                    model=self.model_name,
                    tokens_in=60,
                    tokens_out=25,
                )

            # Customer insights / retention
            if any(k in lower for k in ("customer", "client", "retention", "repeat", "opt-in", "inactive")):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(
                            id="call_cust",
                            name="get_customer_insights",
                            arguments={},
                        )
                    ],
                    model=self.model_name,
                    tokens_in=60,
                    tokens_out=25,
                )

            # Appointments list
            if any(k in lower for k in ("appointment", "booking", "schedule", "today")):
                return LLMResponse(
                    tool_calls=[
                        LLMToolCall(id="call_dash", name="get_dashboard_metrics", arguments={}),
                        LLMToolCall(id="call_appts", name="get_appointments", arguments={"limit": 10}),
                    ],
                    model=self.model_name,
                    tokens_in=70,
                    tokens_out=35,
                )

            # Default: Revenue & Performance Reports
            return LLMResponse(
                tool_calls=[
                    LLMToolCall(
                        id="call_rev",
                        name="get_revenue_reports",
                        arguments={"include_wallet_liability": True, "include_staff_performance": True},
                    )
                ],
                model=self.model_name,
                tokens_in=70,
                tokens_out=30,
            )

        # 2. Format strictly separated Actual Data / Suggestions / Data Limitations from real tool results
        parsed_tools: List[Tuple[str, Dict[str, Any]]] = []
        for tm in tool_msgs:
            try:
                parsed_tools.append((tm.name or "tool", json.loads(tm.content or "{}")))
            except Exception:
                parsed_tools.append((tm.name or "tool", {"ok": False, "message": tm.content}))

        # Handle tool error cleanly
        errors = [(name, d) for name, d in parsed_tools if not d.get("ok")]
        if errors and len(errors) == len(parsed_tools):
            tname, err = errors[0]
            return LLMResponse(
                content=(
                    "## Actual Database Data\n"
                    f"- Could not complete `{tname}`: {err.get('message', 'Request rejected')}.\n\n"
                    "## Suggestions\n"
                    "- Adjust your parameters, discount ceiling, or verify you hold the required branch permission.\n\n"
                    "## Data Limitations\n"
                    f"- Tool returned `{err.get('error', 'ERROR')}`."
                ),
                model=self.model_name,
                tokens_in=100,
                tokens_out=70,
            )

        actual_lines: List[str] = []
        suggestion_lines: List[str] = []
        limitation_lines: List[str] = []

        for tname, data in parsed_tools:
            if not data.get("ok"):
                limitation_lines.append(f"{tname}: {data.get('message')}")
                continue

            for lim in data.get("limitations") or []:
                limitation_lines.append(str(lim))

            if tname == "get_revenue_reports":
                b = data["boundary"]
                rev = data["revenue_definitions"]
                appts = data["appointments"]
                canc = data["cancellations"]
                actual_lines.append(
                    f"Period {b['from_date']} to {b['to_date']} ({b['branch_scope']}, {b['timezone']}):"
                )
                actual_lines.append(
                    f"Active Booked Pipeline: ₹{rev['active_booked_revenue']} across {appts['total_valid_bookings']} valid bookings "
                    f"(excluding ₹{rev['expired_hold_value']} expired holds)."
                )
                actual_lines.append(
                    f"Completed / Recognized Revenue: ₹{rev['recognized_revenue']} ({appts['completed_count']} completed, "
                    f"avg ticket ₹{rev['average_completed_ticket']}, net of tax ₹{rev['recognized_net_of_tax']})."
                )
                actual_lines.append(
                    f"Cash Collections: Gross ₹{rev['gross_collected_payments']} - Refunds ₹{rev['refunds_processed']} = "
                    f"Net Cash ₹{rev['net_cash_collections']}; Non-cash wallet applied: ₹{rev['wallet_applied_completed']}."
                )
                actual_lines.append(
                    f"Receivables & Cancellations: Completed Unpaid AR ₹{rev['completed_unpaid_balance_due']}, "
                    f"Upcoming due ₹{rev['upcoming_balance_due']}; Cancel rate {canc['cancellation_rate_pct']}%, "
                    f"No-show rate {canc['noshow_rate_pct']}%."
                )
                if data.get("wallet_liability"):
                    wl = data["wallet_liability"]
                    actual_lines.append(
                        f"Organization Wallet Liability: ₹{wl['total_outstanding_liability']} across {wl['funded_wallets_count']} funded wallets "
                        f"(Expiring in 30d: ₹{wl['expiring_30d_amount']})."
                    )
                if Decimal(str(rev["completed_unpaid_balance_due"])) > Decimal("0"):
                    suggestion_lines.append(
                        "Follow up on unpaid completed appointments from the Payments register to settle overdue receivables."
                    )
                if canc["cancellation_rate_pct"] > 10 or canc["noshow_rate_pct"] > 5:
                    suggestion_lines.append(
                        "Consider enabling or tightening advance deposit requirements for peak slots to reduce cancellations/no-shows."
                    )
                if not suggestion_lines:
                    suggestion_lines.append(
                        "Review top-performing services and re-engage inactive 60+ day clients with an approved win-back campaign."
                    )

            elif tname == "get_dashboard_metrics":
                sc = data["scope"]
                dc = data["directory_counts"]
                tr = data["today_revenue"]
                ta = data["today_appointments"]
                actual_lines.append(
                    f"Today ({sc['local_date']}, {sc['branch_scope']}, {sc['timezone']}): "
                    f"{ta['total_valid_bookings']} valid appointments ({ta['completed_count']} completed, "
                    f"{ta['confirmed_count']} confirmed, {ta['pending_payment_count']} pending deposit)."
                )
                actual_lines.append(
                    f"Today Revenue Bases: Recognized ₹{tr['recognized_revenue_completed']} | "
                    f"Active Booked ₹{tr['active_booked_revenue']} | Net Cash ₹{tr['net_cash_collections']} | "
                    f"Completed Unpaid AR ₹{tr['completed_unpaid_balance_due']}."
                )
                actual_lines.append(
                    f"Directory: {dc['authorized_active_branches']} active branch(es), {dc['active_staff_count']} active staff, "
                    f"{dc['active_services_count']} active services, {dc['organization_customers_count']} org customers."
                )
                if ta["pending_payment_count"] > 0:
                    suggestion_lines.append(
                        "Send deposit reminder follow-ups for pending_payment bookings before their link TTL expires."
                    )

            elif tname == "get_appointments":
                w = data["window"]
                actual_lines.append(
                    f"Appointments ({w['from_date']} to {w['to_date']}, {w['timezone']}): "
                    f"{data['returned_count']} returned; statuses={data['status_counts_in_sample']}."
                )
                for a in data.get("appointments", [])[:5]:
                    actual_lines.append(
                        f"{a['local_start']} — {a['customer_name']} ({a['branch_name']}, status={a['status']}, "
                        f"total ₹{a['grand_total']}, balance due ₹{a['balance_due']})."
                    )

            elif tname == "get_customer_insights":
                s = data["summary"]
                inact = data["inactive_60d_plus"]
                actual_lines.append(
                    f"Visitors ({data['boundary']['from_date']}..{data['boundary']['to_date']}): "
                    f"{s['unique_visiting_customers']} unique ({s['new_visiting_customers']} new, "
                    f"{s['returning_visiting_customers']} returning, {s['repeat_visitor_share_pct']}% repeat)."
                )
                actual_lines.append(
                    f"Org Opt-Ins: WhatsApp {s['whatsapp_opt_in_rate_pct']}% ({s['whatsapp_opt_in_count']}/{s['total_org_customers']}), "
                    f"Marketing {s['marketing_opt_in_rate_pct']}% ({s['marketing_opt_in_count']})."
                )
                actual_lines.append(
                    f"Inactive 60+ Days: {inact['total_matched']} matched ({inact['eligible_opted_in_count']} opted-in eligible, "
                    f"{inact['excluded_opt_out_count']} excluded for opt-out)."
                )
                if inact["eligible_opted_in_count"] > 0:
                    suggestion_lines.append(
                        f"You can prepare a validated win-back offer campaign targeting the {inact['eligible_opted_in_count']} opted-in inactive clients."
                    )

            elif tname == "get_inventory_status":
                actual_lines.append(
                    f"Inventory across {data['branch_count']} branch(es): {data['total_active_skus']} active SKUs, "
                    f"{data['low_stock_count']} low-stock, {data['out_of_stock_count']} out-of-stock, "
                    f"{data['open_alerts_count']} unresolved alerts; Stock cost value: ₹{data['estimated_stock_cost_value']}."
                )
                for it in data.get("items", [])[:6]:
                    actual_lines.append(
                        f"[{it['branch_name']}] {it['name']} ({it['sku']}): {it['current_stock']} {it['unit']} "
                        f"(reorder <= {it['reorder_level']})."
                    )
                if data["low_stock_count"] > 0:
                    suggestion_lines.append(
                        "Raise purchase orders for low-stock SKUs before upcoming peak bookings consume remaining stock."
                    )

            elif tname == "get_available_slots":
                actual_lines.append(
                    f"Availability for {data.get('service_name', 'Service')} at {data.get('branch_name')} on "
                    f"{data.get('target_date')} ({data.get('timezone')}): {data.get('total_slots_available', 0)} slots."
                )
                for sl in data.get("slots", [])[:6]:
                    actual_lines.append(f"Open slot: {sl['local_time']} with {sl['staff_name']}.")

            elif tname == "prepare_campaign_offer":
                pv = data["preview"]
                actual_lines.append(
                    f"Prepared validated campaign preview (confirmation_id={data['confirmation_id']}): "
                    f"'{pv['campaign_name']}', {pv['discount_label']} (Promo Code: {pv['promo_code']}), "
                    f"Template: {pv['template_key']}, Valid {pv['valid_from']} to {pv['valid_to']}."
                )
                actual_lines.append(
                    f"Audience eligibility check: {pv['eligible_opted_in_count']} opted-in reachable customers "
                    f"({pv['excluded_opt_out_count']} opted-out excluded). Status on confirm: {pv['resulting_campaign_status']}."
                )
                suggestion_lines.append(
                    f"Click Confirm or reply 'confirm {data['confirmation_id']}' within 15 minutes to create this campaign in Marketing."
                )
                limitation_lines.append(pv["note"])

            elif tname == "confirm_campaign_offer":
                actual_lines.append(
                    f"Campaign '{data['name']}' created (id={data['campaign_id']}, status={data['status']}, "
                    f"approval_status={data['approval_status']}, promo_code={data.get('promo_code')})."
                )
                suggestion_lines.append(
                    "Review and grant final approval in the Marketing module before scheduling bulk dispatch."
                )

        if not suggestion_lines:
            suggestion_lines.append("Use the Reports dashboard or ask follow-up questions to drill into specific branches or dates.")
        if not limitation_lines:
            limitation_lines.append("Metrics reflect database state at query time within the specified branch/date scope.")

        body = (
            "## Actual Database Data\n"
            + "\n".join(f"- {x}" for x in actual_lines)
            + "\n\n## Suggestions\n"
            + "\n".join(f"- {x}" for x in suggestion_lines)
            + "\n\n## Data Limitations\n"
            + "\n".join(f"- {x}" for x in dict.fromkeys(limitation_lines))
        )
        return LLMResponse(content=body, model=self.model_name, tokens_in=140, tokens_out=120)


def get_owner_llm_provider() -> LLMProvider:
    settings = get_settings()
    provider = (settings.LLM_PROVIDER or "fake").strip().lower()
    if provider in ("openai", "openai_compat", "groq") and settings.LLM_API_KEY:
        base_url = settings.LLM_BASE_URL
        model_name = settings.LLM_MODEL_OWNER
        if provider == "groq":
            if not base_url or "api.openai.com" in base_url:
                base_url = "https://api.groq.com/openai/v1"
            if not model_name or model_name.startswith("gpt-"):
                model_name = "openai/gpt-oss-120b"
        return OpenAICompatibleLLMProvider(
            api_key=settings.LLM_API_KEY,
            model_name=model_name,
            base_url=base_url,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return OwnerFakeLLMProvider()


# ============================================================================
# MAIN ORCHESTRATOR & SCHEDULED EXECUTIVE BRIEFINGS SERVICE
# ============================================================================


class OwnerAssistantService:
    """Orchestrates grounded AI owner/manager sessions and scheduled morning/evening briefings."""

    @staticmethod
    def assert_owner_or_manager(user: UserSummary) -> None:
        if (
            user.is_owner
            or "*" in user.permissions
            or user.has_permission("ai.owner_assistant")
            or (user.has_role("branch_manager") and user.has_permission("reports.view"))
        ):
            return
        raise AppException(
            "PERMISSION_DENIED",
            "AI Business Assistant is restricted to authorized owners and branch managers.",
            status_code=403,
        )

    @staticmethod
    async def handle_chat(
        db: AsyncSession,
        user: UserSummary,
        req: OwnerAssistantChatRequest,
        llm_provider: Optional[LLMProvider] = None,
    ) -> OwnerAssistantChatResponse:
        OwnerAssistantService.assert_owner_or_manager(user)
        now_utc = datetime.now(timezone.utc)

        is_org_wide, allowed_branches = ReportingService.resolve_user_branch_access(
            user=user,
            permission_code="reports.view",
            requested_branch_id=req.branch_id,
        )

        # Resolve organization + branch context
        org = (
            await db.execute(select(Organization).where(Organization.id == user.organization_id))
        ).scalar_one_or_none()
        org_name = org.name if org else "Salon360"
        tz_name = org.timezone if org else "Asia/Kolkata"
        branch_scope_label = "All Branches"

        eff_branch_id = req.branch_id
        if eff_branch_id is None and not is_org_wide and len(allowed_branches) == 1:
            eff_branch_id = allowed_branches[0]

        if eff_branch_id is not None:
            br = (
                await db.execute(
                    select(Branch).where(
                        Branch.id == eff_branch_id,
                        Branch.organization_id == user.organization_id,
                        Branch.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if not br:
                raise AppException("BRANCH_NOT_FOUND", f"Branch '{eff_branch_id}' not found.", 404)
            tz_name = br.timezone or tz_name
            branch_scope_label = f"{br.name} ({br.code})"

        resolved_tz, tz = _safe_zoneinfo(tz_name)
        local_date_str = datetime.now(tz).date().isoformat()

        # Load or create session owned by (organization_id, user.id)
        session_obj: Optional[OwnerAssistantSession] = None
        if req.session_id:
            session_obj = (
                await db.execute(
                    select(OwnerAssistantSession).where(
                        OwnerAssistantSession.id == req.session_id,
                        OwnerAssistantSession.organization_id == user.organization_id,
                        OwnerAssistantSession.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if not session_obj:
                raise AppException("SESSION_NOT_FOUND", "Assistant session not found.", 404)
        else:
            session_obj = OwnerAssistantSession(
                id=generate_uuid(),
                organization_id=user.organization_id,
                user_id=user.id,
                branch_id=eff_branch_id,
                title=req.message.strip()[:80],
                messages=[],
                turn_count=0,
                last_active_at=now_utc,
            )
            db.add(session_obj)
            await db.flush()

        provider = llm_provider or get_owner_llm_provider()
        scope = OwnerToolScope(
            organization_id=user.organization_id,
            user=user,
            session_id=session_obj.id,
            branch_id=eff_branch_id,
            is_org_wide=is_org_wide,
            allowed_branch_ids=allowed_branches,
            timezone=resolved_tz,
            llm_model=getattr(provider, "model_name", "fake-owner-v1"),
            prompt_version=OWNER_PROMPT_VERSION,
        )

        # Check for active pending confirmation in this session
        active_pending = (
            await db.execute(
                select(OwnerAssistantPendingAction)
                .where(
                    OwnerAssistantPendingAction.session_id == session_obj.id,
                    OwnerAssistantPendingAction.user_id == user.id,
                    OwnerAssistantPendingAction.status == "pending",
                    OwnerAssistantPendingAction.expires_at > now_utc,
                )
                .order_by(desc(OwnerAssistantPendingAction.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()

        sys_prompt = load_owner_system_prompt(
            salon_name=org_name,
            branch_scope=branch_scope_label,
            tz_name=resolved_tz,
            local_date=local_date_str,
            user_role=user.roles[0].role if user.roles else "owner",
        )
        if active_pending:
            sys_prompt += (
                f"\nActive Pending Confirmation: confirmation_id={active_pending.id}, "
                f"action={active_pending.action_type}."
            )

        history_msgs: List[LLMMessage] = [LLMMessage(role="system", content=sys_prompt)]
        for prev in (session_obj.messages or [])[-8:]:
            history_msgs.append(LLMMessage(role=prev["role"], content=prev.get("content", "")))
        history_msgs.append(LLMMessage(role="user", content=req.message.strip()))

        tool_schemas = get_owner_tool_schemas()
        tools_used: List[str] = []
        observed_results: List[Tuple[str, Dict[str, Any]]] = []
        max_iters = int(get_settings().LLM_MAX_TOOL_ITERATIONS or 6)

        final_text = ""
        resp_status = "ok"
        model_used = scope.llm_model

        try:
            for _ in range(max_iters):
                llm_resp = await provider.generate(history_msgs, tools=tool_schemas)
                model_used = llm_resp.model or model_used
                if llm_resp.tool_calls:
                    history_msgs.append(
                        LLMMessage(
                            role="assistant",
                            content=llm_resp.content,
                            tool_calls=llm_resp.tool_calls,
                        )
                    )
                    for tc in llm_resp.tool_calls:
                        tools_used.append(tc.name)
                        tool_res = await execute_owner_tool(
                            db=db, scope=scope, tool_name=tc.name, raw_arguments=tc.arguments
                        )
                        observed_results.append((tc.name, tool_res))
                        history_msgs.append(
                            LLMMessage(
                                role="tool",
                                tool_call_id=tc.id,
                                name=tc.name,
                                content=json.dumps(tool_res, default=str),
                            )
                        )
                else:
                    final_text = (llm_resp.content or "").strip()
                    break
            else:
                final_text = (
                    "## Actual Database Data\n"
                    "- Tool loop reached maximum iteration limit.\n\n"
                    "## Suggestions\n"
                    "- Ask a narrower single-topic question.\n\n"
                    "## Data Limitations\n"
                    "- Exceeded LLM_MAX_TOOL_ITERATIONS safety bound."
                )
                resp_status = "fallback"
        except Exception as exc:
            logger.exception("Owner AI assistant LLM generation failed")
            db.add(
                AIActionLog(
                    id=generate_uuid(),
                    organization_id=user.organization_id,
                    branch_id=eff_branch_id,
                    conversation_id=None,
                    actor_kind="owner_assistant",
                    tool_name="llm_generate",
                    arguments={"session_id": str(session_obj.id)},
                    result_summary={"error": str(exc)[:300]},
                    status="error",
                    latency_ms=0,
                    llm_model=model_used,
                    prompt_version=OWNER_PROMPT_VERSION,
                )
            )
            await db.commit()
            return OwnerAssistantChatResponse(
                session_id=session_obj.id,
                status="error",
                reply_text=(
                    "## Actual Database Data\n"
                    "- Live assistant response generation is temporarily unavailable.\n\n"
                    "## Suggestions\n"
                    "- Open the Reports & Analytics dashboard directly for live metrics, or retry shortly.\n\n"
                    "## Data Limitations\n"
                    f"- Upstream AI error: {str(exc)[:180]}"
                ),
                actual_data_points=["Live assistant response generation is temporarily unavailable."],
                suggestions=["Open the Reports & Analytics dashboard directly for live metrics, or retry shortly."],
                data_limitations=[f"Upstream AI error: {str(exc)[:180]}"],
                tools_used=tools_used,
                guardrail_passed=True,
                guardrail_notes=["LLM_TRANSPORT_ERROR"],
                prompt_version=OWNER_PROMPT_VERSION,
                llm_model=model_used,
                turn_count=session_obj.turn_count,
            )

        checked_reply, guardrail_ok, guardrail_notes = verify_owner_grounding(
            final_text,
            observed_results,
            tools_invoked=bool(tools_used),
        )
        actual_pts, suggestions, limitations, _ = _extract_sections(checked_reply)

        # Refresh pending action state (in case prepare or confirm ran in this turn)
        latest_pending = (
            await db.execute(
                select(OwnerAssistantPendingAction)
                .where(
                    OwnerAssistantPendingAction.session_id == session_obj.id,
                    OwnerAssistantPendingAction.user_id == user.id,
                )
                .order_by(desc(OwnerAssistantPendingAction.updated_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        pending_summary = None
        if latest_pending and (
            latest_pending.status == "pending"
            or "confirm_campaign_offer" in tools_used
            or "prepare_campaign_offer" in tools_used
        ):
            pending_summary = OwnerAssistantPendingSummary.model_validate(latest_pending)

        new_msgs = list(session_obj.messages or [])
        new_msgs.append({"role": "user", "content": req.message.strip(), "ts": now_utc.isoformat()})
        new_msgs.append(
            {
                "role": "assistant",
                "content": checked_reply,
                "tools_used": tools_used,
                "ts": datetime.now(timezone.utc).isoformat(),
            }
        )
        session_obj.messages = new_msgs[-30:]
        session_obj.turn_count = int(session_obj.turn_count or 0) + 1
        session_obj.last_active_at = datetime.now(timezone.utc)
        await db.commit()

        return OwnerAssistantChatResponse(
            session_id=session_obj.id,
            status=resp_status,
            reply_text=checked_reply,
            actual_data_points=actual_pts or [checked_reply],
            suggestions=suggestions,
            data_limitations=limitations,
            tools_used=tools_used,
            pending_action=pending_summary,
            guardrail_passed=guardrail_ok,
            guardrail_notes=guardrail_notes,
            prompt_version=OWNER_PROMPT_VERSION,
            llm_model=model_used,
            turn_count=session_obj.turn_count,
        )

    # =========================================================================
    # SCHEDULED MORNING / EVENING EXECUTIVE BRIEFINGS
    # =========================================================================

    @staticmethod
    async def upsert_briefing_schedule(
        db: AsyncSession,
        user: UserSummary,
        req: BriefingScheduleUpsertRequest,
    ) -> BriefingScheduleResponse:
        OwnerAssistantService.assert_owner_or_manager(user)
        ReportingService.resolve_user_branch_access(user, "reports.view", req.branch_id)

        tz_name = "Asia/Kolkata"
        if req.branch_id:
            br = (
                await db.execute(
                    select(Branch).where(
                        Branch.id == req.branch_id,
                        Branch.organization_id == user.organization_id,
                        Branch.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if not br:
                raise AppException("BRANCH_NOT_FOUND", f"Branch '{req.branch_id}' not found.", 404)
            tz_name = br.timezone or tz_name
        else:
            org = (
                await db.execute(select(Organization).where(Organization.id == user.organization_id))
            ).scalar_one_or_none()
            if org:
                tz_name = org.timezone or tz_name

        norm_phone = None
        if req.recipient_phone:
            norm_phone = normalize_phone_e164(req.recipient_phone)
        if req.delivery_channel in ("whatsapp", "both") and not norm_phone:
            raise AppException(
                "RECIPIENT_PHONE_REQUIRED",
                "A valid E.164 recipient_phone is required when WhatsApp delivery is enabled.",
                status_code=400,
            )

        existing_stmt = select(ExecutiveBriefingSchedule).where(
            ExecutiveBriefingSchedule.organization_id == user.organization_id,
            ExecutiveBriefingSchedule.user_id == user.id,
        )
        if req.branch_id:
            existing_stmt = existing_stmt.where(ExecutiveBriefingSchedule.branch_id == req.branch_id)
        else:
            existing_stmt = existing_stmt.where(ExecutiveBriefingSchedule.branch_id.is_(None))

        sched = (await db.execute(existing_stmt)).scalar_one_or_none()
        if not sched:
            sched = ExecutiveBriefingSchedule(
                id=generate_uuid(),
                organization_id=user.organization_id,
                user_id=user.id,
                branch_id=req.branch_id,
            )
            db.add(sched)

        sched.morning_enabled = req.morning_enabled
        sched.morning_time = req.morning_time
        sched.evening_enabled = req.evening_enabled
        sched.evening_time = req.evening_time
        sched.timezone = tz_name
        sched.delivery_channel = req.delivery_channel
        sched.recipient_phone = norm_phone
        sched.is_active = req.is_active
        await db.commit()
        await db.refresh(sched)
        return BriefingScheduleResponse.model_validate(sched)

    @staticmethod
    async def generate_briefing_for_user(
        db: AsyncSession,
        *,
        user: UserSummary,
        briefing_type: str,
        branch_id: Optional[uuid.UUID] = None,
        brief_date: Optional[dt_date] = None,
        schedule: Optional[ExecutiveBriefingSchedule] = None,
        as_of: Optional[datetime] = None,
    ) -> Tuple[BriefingRunResponse, bool]:
        """Generates an idempotent grounded Morning or Evening brief; returns (run, created_new)."""
        OwnerAssistantService.assert_owner_or_manager(user)
        is_org_wide, allowed_branches = ReportingService.resolve_user_branch_access(
            user, "reports.view", branch_id
        )

        # Resolve timezone
        tz_name = schedule.timezone if schedule else "Asia/Kolkata"
        dispatch_branch_id = branch_id
        if branch_id:
            br = (
                await db.execute(
                    select(Branch).where(
                        Branch.id == branch_id,
                        Branch.organization_id == user.organization_id,
                        Branch.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if br:
                tz_name = br.timezone or tz_name
        else:
            first_br = (
                await db.execute(
                    select(Branch).where(
                        Branch.organization_id == user.organization_id,
                        Branch.deleted_at.is_(None),
                        Branch.is_active.is_(True),
                        *([Branch.id.in_(allowed_branches)] if (not is_org_wide and allowed_branches) else []),
                    ).limit(1)
                )
            ).scalar_one_or_none()
            if first_br:
                dispatch_branch_id = first_br.id
                if not schedule:
                    tz_name = first_br.timezone or tz_name

        resolved_tz, tz = _safe_zoneinfo(tz_name)
        now_local = (as_of or datetime.now(timezone.utc)).astimezone(tz)
        target_date = brief_date or now_local.date()
        date_str = target_date.isoformat()
        sched_part = str(schedule.id) if schedule else f"manual:{user.id}:{branch_id or 'all'}"
        dedupe_key = f"{sched_part}:{briefing_type}:{date_str}"

        existing = (
            await db.execute(
                select(ExecutiveBriefingRun).where(
                    ExecutiveBriefingRun.organization_id == user.organization_id,
                    ExecutiveBriefingRun.dedupe_key == dedupe_key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return BriefingRunResponse.model_validate(existing), False

        today_rep = await ReportingService.get_overview_report(
            db=db, user=user, from_date=target_date, to_date=target_date, branch_id=branch_id
        )
        prev_day = target_date - timedelta(days=1)
        next_day = target_date + timedelta(days=1)
        suggestions: List[str] = []
        limitations: List[str] = []

        if briefing_type == "morning":
            yest_rep = await ReportingService.get_overview_report(
                db=db, user=user, from_date=prev_day, to_date=prev_day, branch_id=branch_id
            )
            grounded = {
                "briefing_type": "morning",
                "brief_date": date_str,
                "branch_scope": today_rep.boundary.branch_scope_label,
                "timezone": resolved_tz,
                "yesterday_recognized_revenue": str(yest_rep.revenue.recognized_revenue),
                "yesterday_net_cash": str(yest_rep.revenue.net_cash_collections),
                "yesterday_completed_bookings": yest_rep.appointments.completed_count,
                "today_scheduled_valid_bookings": today_rep.appointments.total_valid_bookings,
                "today_pending_deposit_count": today_rep.appointments.pending_payment_count,
                "today_upcoming_balance_due": str(today_rep.revenue.upcoming_balance_due),
                "yesterday_unpaid_completed_ar": str(yest_rep.revenue.completed_unpaid_balance_due),
            }
            if user.has_permission("inventory.manage", branch_id=branch_id) and dispatch_branch_id:
                alerts = await InventoryService.list_low_stock_alerts(
                    db=db, organization_id=user.organization_id, branch_id=dispatch_branch_id
                )
                grounded["open_low_stock_alerts"] = len(alerts)
            else:
                limitations.append("Inventory alert count omitted if inventory.manage is unavailable.")

            if today_rep.appointments.pending_payment_count > 0:
                suggestions.append(
                    f"Follow up on {today_rep.appointments.pending_payment_count} pending-deposit bookings scheduled today."
                )
            if yest_rep.revenue.completed_unpaid_balance_due > Decimal("0.00"):
                suggestions.append(
                    f"Reconcile ₹{yest_rep.revenue.completed_unpaid_balance_due} unpaid completed AR from yesterday."
                )
            if not suggestions:
                suggestions.append("Review stylist shift schedules and prepare counter check-ins for morning arrivals.")

            summary_text = (
                f"Morning Executive Brief ({date_str}, {today_rep.boundary.branch_scope_label}, {resolved_tz}):\n"
                f"• Yesterday: ₹{yest_rep.revenue.recognized_revenue} recognized revenue across "
                f"{yest_rep.appointments.completed_count} completed bookings; Net Cash ₹{yest_rep.revenue.net_cash_collections}.\n"
                f"• Today Outlook: {today_rep.appointments.total_valid_bookings} valid appointments booked "
                f"({today_rep.appointments.pending_payment_count} pending deposit, expected balance due ₹{today_rep.revenue.upcoming_balance_due}).\n"
                f"• Suggestion: {suggestions[0]}"
            )
        else:
            tmrw_rep = await ReportingService.get_overview_report(
                db=db, user=user, from_date=next_day, to_date=next_day, branch_id=branch_id
            )
            grounded = {
                "briefing_type": "evening",
                "brief_date": date_str,
                "branch_scope": today_rep.boundary.branch_scope_label,
                "timezone": resolved_tz,
                "today_active_booked_revenue": str(today_rep.revenue.active_booked_revenue),
                "today_recognized_revenue": str(today_rep.revenue.recognized_revenue),
                "today_gross_collected": str(today_rep.revenue.gross_collected_payments),
                "today_refunds_processed": str(today_rep.revenue.refunds_processed),
                "today_net_cash": str(today_rep.revenue.net_cash_collections),
                "today_completed_bookings": today_rep.appointments.completed_count,
                "today_cancelled_or_noshow": (
                    today_rep.appointments.cancelled_count + today_rep.appointments.no_show_count
                ),
                "today_completed_unpaid_ar": str(today_rep.revenue.completed_unpaid_balance_due),
                "tomorrow_booked_count": tmrw_rep.appointments.total_valid_bookings,
            }
            if today_rep.revenue.completed_unpaid_balance_due > Decimal("0.00"):
                suggestions.append(
                    f"Close ₹{today_rep.revenue.completed_unpaid_balance_due} unpaid balance on completed visits before register close."
                )
            else:
                suggestions.append("Verify counter cash/UPI reconciliation and confirm tomorrow's 24h reminders.")
            summary_text = (
                f"Evening Close Brief ({date_str}, {today_rep.boundary.branch_scope_label}, {resolved_tz}):\n"
                f"• Today Recognized: ₹{today_rep.revenue.recognized_revenue} ({today_rep.appointments.completed_count} completed) | "
                f"Net Cash Collected: ₹{today_rep.revenue.net_cash_collections} (Refunds: ₹{today_rep.revenue.refunds_processed}).\n"
                f"• Unpaid Completed AR: ₹{today_rep.revenue.completed_unpaid_balance_due} | Tomorrow Scheduled: {tmrw_rep.appointments.total_valid_bookings}.\n"
                f"• Suggestion: {suggestions[0]}"
            )

        delivery_channel = schedule.delivery_channel if schedule else "dashboard"
        notif_id: Optional[uuid.UUID] = None
        if (
            schedule
            and delivery_channel in ("whatsapp", "both")
            and schedule.recipient_phone
            and dispatch_branch_id
        ):
            try:
                notif, _ = await NotificationService._get_or_create_notification(
                    db=db,
                    organization_id=user.organization_id,
                    branch_id=dispatch_branch_id,
                    customer_id=None,
                    recipient_phone=schedule.recipient_phone,
                    channel="whatsapp",
                    category="transactional",
                    notification_type="executive_briefing",
                    template_key=None,
                    template_vars={},
                    body_preview=summary_text[:1000],
                    dedupe_key=f"wa_brief:{dedupe_key}",
                )
                dispatched = await NotificationService.dispatch_notification(db=db, notif=notif)
                notif_id = dispatched.id
                if dispatched.status in ("failed", "skipped"):
                    limitations.append(
                        f"WhatsApp briefing delivery {dispatched.status}: {dispatched.skip_or_error_reason}"
                    )
            except Exception as exc:
                limitations.append(f"WhatsApp briefing dispatch deferred: {str(exc)[:140]}")

        run = ExecutiveBriefingRun(
            id=generate_uuid(),
            organization_id=user.organization_id,
            schedule_id=schedule.id if schedule else None,
            user_id=user.id,
            branch_id=branch_id,
            briefing_type=briefing_type,
            brief_date=date_str,
            summary_text=summary_text,
            grounded_metrics=grounded,
            suggestions=suggestions,
            limitations=limitations,
            delivery_channel=delivery_channel,
            notification_id=notif_id,
            dedupe_key=dedupe_key,
        )
        db.add(run)
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=user.organization_id,
                branch_id=branch_id,
                conversation_id=None,
                actor_kind="owner_assistant",
                tool_name=f"generate_{briefing_type}_briefing",
                arguments={"brief_date": date_str, "delivery_channel": delivery_channel},
                result_summary={"briefing_run_id": str(run.id), "dedupe_key": dedupe_key},
                status="ok",
                latency_ms=0,
                llm_model="deterministic-briefing-v1",
                prompt_version=OWNER_PROMPT_VERSION,
            )
        )
        await db.commit()
        await db.refresh(run)
        return BriefingRunResponse.model_validate(run), True

    @staticmethod
    async def process_due_briefings(
        db: AsyncSession,
        organization_id: uuid.UUID,
        actor_user: UserSummary,
        as_of: Optional[datetime] = None,
    ) -> ProcessBriefingsResponse:
        OwnerAssistantService.assert_owner_or_manager(actor_user)
        now_utc = as_of or datetime.now(timezone.utc)

        scheds = (
            await db.execute(
                select(ExecutiveBriefingSchedule).where(
                    ExecutiveBriefingSchedule.organization_id == organization_id,
                    ExecutiveBriefingSchedule.is_active.is_(True),
                )
            )
        ).scalars().all()

        res = ProcessBriefingsResponse(evaluated_schedules=len(scheds))
        from app.services.auth_service import AuthService

        for sched in scheds:
            _, tz = _safe_zoneinfo(sched.timezone)
            now_local = now_utc.astimezone(tz)
            local_date = now_local.date()
            hhmm_now = now_local.strftime("%H:%M")

            # Load target user summary (or fall back to actor_user if same user)
            if sched.user_id == actor_user.id:
                target_user = actor_user
            else:
                try:
                    target_user = await AuthService.get_user_profile(db, sched.user_id)
                except Exception:
                    continue

            due_types: List[str] = []
            if sched.morning_enabled and hhmm_now >= sched.morning_time:
                due_types.append("morning")
            if sched.evening_enabled and hhmm_now >= sched.evening_time:
                due_types.append("evening")

            if not due_types:
                res.skipped_not_due += 1
                res.details.append({"schedule_id": str(sched.id), "status": "not_due_yet", "local_hhmm": hhmm_now})
                continue

            for btype in due_types:
                run, created = await OwnerAssistantService.generate_briefing_for_user(
                    db=db,
                    user=target_user,
                    briefing_type=btype,
                    branch_id=sched.branch_id,
                    brief_date=local_date,
                    schedule=sched,
                    as_of=now_utc,
                )
                if created:
                    res.briefings_generated += 1
                    if run.notification_id:
                        res.whatsapp_dispatched += 1
                    res.details.append({"schedule_id": str(sched.id), "type": btype, "status": "generated", "run_id": str(run.id)})
                else:
                    res.skipped_already_sent += 1
                    res.details.append({"schedule_id": str(sched.id), "type": btype, "status": "already_sent"})

        return res
