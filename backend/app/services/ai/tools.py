"""Strict Read-Only Receptionist Tool Layer with Pydantic Validation, Timeout & Action Logging.

Security & Grounding Guarantees:
1. All tool input schemas enforce `extra="forbid"`.
2. Tools NEVER accept `customer_id`, `organization_id`, or `branch_id` from model arguments;
   scope is injected exclusively from verified `ToolExecutionScope`.
3. Every tool pulls live operational facts from existing backend services (CatalogService,
   PricingService, AvailabilityService, StaffManagementService, CancellationService,
   SettingsService, BookingService, WalletService, KnowledgeArticle).
4. Zero booking/cancellation/payment write tools are exposed in Step 19.
5. Every invocation records an immutable `AIActionLog` entry (`ok` | `rejected` | `error`).
"""

import asyncio
from datetime import date as dt_date, datetime, timedelta, timezone
import logging
import time
from typing import Any, Callable, Coroutine, Dict, List, Literal, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.base import generate_uuid
from app.models.ai import AIActionLog, KnowledgeArticle
from app.models.audit import AuditLog
from app.models.catalog import BranchService
from app.models.staff import Staff, StaffService as DBStaffService
from app.models.tenancy import Branch
from app.models.whatsapp import WhatsAppConversation
from app.schemas.pricing import QuoteRequest, QuoteRequestItem
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.cancellation_service import CancellationService
from app.services.catalog_service import CatalogService
from app.services.pricing_service import PricingService
from app.services.settings_service import SettingsService
from app.services.staff_service import StaffManagementService
from app.services.wallet_service import WalletService

logger = logging.getLogger(__name__)

WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class ToolExecutionScope(BaseModel):
    """Server-verified principal & branch scope derived from authenticated WhatsApp sender."""

    organization_id: uuid.UUID
    branch_id: uuid.UUID
    conversation_id: uuid.UUID
    customer_id: Optional[uuid.UUID] = None
    wa_phone: str


class _StrictToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ============================================================================
# TOOL INPUT SCHEMAS
# ============================================================================


class GetServicesInput(_StrictToolInput):
    category: Optional[str] = Field(None, max_length=60, description="Optional category filter")
    query: Optional[str] = Field(None, max_length=80, description="Optional keyword search")


class GetServicePriceInput(_StrictToolInput):
    service_id: uuid.UUID = Field(..., description="Service UUID from get_services")
    staff_id: Optional[uuid.UUID] = Field(None, description="Optional stylist UUID")
    starts_at: Optional[datetime] = Field(
        None,
        description="Optional ISO datetime to compute time-based off-peak/surge quote",
    )


class GetStaffInput(_StrictToolInput):
    service_id: Optional[uuid.UUID] = Field(None, description="Optional service UUID to filter assigned stylists")


class GetAvailableSlotsInput(_StrictToolInput):
    service_id: uuid.UUID = Field(..., description="Service UUID from get_services")
    date: dt_date = Field(..., description="Target date YYYY-MM-DD (today through +7 days)")
    staff_id: Optional[uuid.UUID] = Field(None, description="Optional stylist UUID")


class GetBranchInfoInput(_StrictToolInput):
    pass


class GetPolicyTextInput(_StrictToolInput):
    topic: Literal["cancellation", "advance", "wallet", "booking", "hours"] = "cancellation"


class GetBookingDetailsInput(_StrictToolInput):
    scope: Literal["upcoming", "past"] = "upcoming"


class GetCustomerWalletInput(_StrictToolInput):
    pass


class SearchKnowledgeInput(_StrictToolInput):
    query: str = Field(..., min_length=2, max_length=120)


class EscalateToStaffInput(_StrictToolInput):
    reason: Literal[
        "human_requested",
        "complaint",
        "medical_or_allergy",
        "payment_or_refund_dispute",
        "policy_exception_or_discount",
        "unsupported_question",
        "system_fallback",
    ] = "human_requested"
    summary: str = Field(..., min_length=3, max_length=400)


# ============================================================================
# TOOL IMPLEMENTATIONS (READ-ONLY + ESCALATION)
# ============================================================================


async def _tool_get_services(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetServicesInput,
) -> Dict[str, Any]:
    items = await CatalogService.list_branch_services(
        db=db,
        branch_id=scope.branch_id,
        organization_id=scope.organization_id,
        active_only=True,
    )
    q_lower = args.query.strip().lower() if args.query else None
    cat_lower = args.category.strip().lower() if args.category else None

    filtered = []
    for item in items:
        if cat_lower and (item.category_name or "").lower() != cat_lower:
            continue
        if q_lower and q_lower not in item.service_name.lower() and q_lower not in (item.category_name or "").lower():
            continue
        filtered.append(
            {
                "service_id": str(item.service_id),
                "name": item.service_name,
                "category": item.category_name,
                "duration_min": item.duration_min,
                "base_price": str(item.base_price),
                "advance_type": item.advance_type,
                "advance_value": str(item.advance_value),
            }
        )

    return {"ok": True, "services": filtered[:12], "total_matching": len(filtered)}


async def _tool_get_service_price(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetServicePriceInput,
) -> Dict[str, Any]:
    target_time = args.starts_at or (datetime.now(timezone.utc) + timedelta(days=1))
    quote = await PricingService.calculate_quote(
        db=db,
        organization_id=scope.organization_id,
        request=QuoteRequest(
            branch_id=scope.branch_id,
            customer_id=None,
            use_wallet=False,
            services=[
                QuoteRequestItem(
                    service_id=args.service_id,
                    staff_id=args.staff_id,
                    starts_at=target_time,
                )
            ],
        ),
    )
    line = quote.lines[0] if quote.lines else None
    return {
        "ok": True,
        "service_id": str(args.service_id),
        "service_name": line.service_name if line else "Service",
        "duration_min": line.duration_min if line else None,
        "subtotal": str(quote.subtotal),
        "discount_total": str(quote.discount_total),
        "surge_total": str(quote.surge_total),
        "tax_total": str(quote.tax_total),
        "grand_total": str(quote.grand_total),
        "advance_required": str(quote.advance_required),
        "applied_rules": [r.rule_name for r in quote.applied_rules],
    }


async def _tool_get_staff(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetStaffInput,
) -> Dict[str, Any]:
    staff_items = await StaffManagementService.list_staff(
        db=db,
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        active_only=True,
        bookable_only=True,
    )
    eligible_ids: Optional[set[uuid.UUID]] = None
    if args.service_id:
        res = await db.execute(
            select(Staff.id)
            .join(DBStaffService, DBStaffService.staff_id == Staff.id)
            .join(BranchService, BranchService.id == DBStaffService.branch_service_id)
            .where(
                Staff.branch_id == scope.branch_id,
                Staff.is_active.is_(True),
                Staff.is_bookable.is_(True),
                BranchService.service_id == args.service_id,
                BranchService.branch_id == scope.branch_id,
            )
        )
        eligible_ids = set(res.scalars().all())

    out = []
    for st in staff_items:
        if eligible_ids is not None and st.id not in eligible_ids:
            continue
        out.append(
            {
                "staff_id": str(st.id),
                "display_name": st.display_name,
                "designation": st.designation,
                "bio": st.bio,
            }
        )
    return {"ok": True, "staff": out}


async def _tool_get_available_slots(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetAvailableSlotsInput,
) -> Dict[str, Any]:
    today_utc = datetime.now(timezone.utc).date()
    if args.date < today_utc or args.date > today_utc + timedelta(days=7):
        return {
            "ok": False,
            "code": "DATE_OUT_OF_RANGE",
            "message_for_ai": "Availability search is restricted to today through the next 7 days.",
        }

    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )
    interval_min = int(settings.get("booking.slot_interval_min", 15) or 15)
    notice_min = int(settings.get("booking.min_notice_minutes", 60) or 60)

    avail = await AvailabilityService.get_day_availability(
        db=db,
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        service_id=args.service_id,
        target_date=args.date,
        staff_id=args.staff_id,
        slot_interval_min=interval_min,
        min_notice_minutes=notice_min,
    )
    slots_payload = [
        {
            "start_at": s.start_at.isoformat(),
            "local_start_time": s.local_start_time,
            "local_end_time": s.local_end_time,
            "staff_id": str(s.staff_id),
            "staff_name": s.staff_name,
            "duration_min": s.duration_min,
            "price": str(s.price),
        }
        for s in avail.slots[:6]
    ]
    return {
        "ok": True,
        "date": str(avail.date),
        "timezone": avail.timezone,
        "is_open": avail.is_open,
        "closed_reason": avail.closed_reason,
        "service_name": avail.slots[0].service_name if avail.slots else None,
        "slots": slots_payload,
        "total_slots_found": len(avail.slots),
    }


async def _tool_get_branch_info(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetBranchInfoInput,
) -> Dict[str, Any]:
    res = await db.execute(
        select(Branch)
        .options(selectinload(Branch.hours), selectinload(Branch.closures))
        .where(Branch.id == scope.branch_id, Branch.organization_id == scope.organization_id)
    )
    br = res.scalar_one_or_none()
    if not br:
        return {"ok": False, "code": "BRANCH_NOT_FOUND", "message_for_ai": "Branch details not found."}

    try:
        tz = ZoneInfo(br.timezone or "Asia/Kolkata")
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    today_local = datetime.now(tz)
    today_wd = today_local.weekday()

    weekly_hours = []
    today_hours_str = "Not configured"
    for h in sorted(br.hours or [], key=lambda x: x.weekday):
        label = (
            "Closed"
            if h.is_closed
            else f"{h.open_time.strftime('%I:%M %p')} - {h.close_time.strftime('%I:%M %p')}"
        )
        weekly_hours.append({"day": WEEKDAY_NAMES[h.weekday], "hours": label})
        if h.weekday == today_wd:
            today_hours_str = label

    upcoming_closures = [
        {"start_date": str(c.start_date), "end_date": str(c.end_date), "reason": c.reason}
        for c in (br.closures or [])
        if c.end_date >= today_local.date()
    ]

    return {
        "ok": True,
        "name": br.name,
        "address": br.address,
        "city": br.city,
        "phone": br.phone,
        "timezone": br.timezone,
        "today_hours": today_hours_str,
        "weekly_hours": weekly_hours,
        "upcoming_closures": upcoming_closures[:5],
    }


async def _tool_get_policy_text(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetPolicyTextInput,
) -> Dict[str, Any]:
    policy = await CancellationService.get_policy(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )
    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )

    if args.topic == "cancellation":
        rules_desc = "; ".join(
            f"{w.hours_before_min}h+ notice -> {w.credit_percent}% {w.outcome.replace('_', ' ')}"
            for w in sorted(policy.windows, key=lambda x: x.hours_before_min, reverse=True)
        )
        summary = (
            f"Cancellation policy: {rules_desc}. "
            f"No-shows result in {policy.no_show_outcome}. "
            f"Carry-forward credits remain valid for {policy.credit_validity_days} days."
        )
    elif args.topic == "wallet":
        summary = (
            f"Wallet policy: Credits remain valid for {policy.credit_validity_days} days "
            f"(up to {policy.wallet_max_apply_percent}% of booking total can be paid via wallet credits)."
        )
    elif args.topic == "advance":
        summary = (
            f"Advance deposit policy: Default advance deposit is {settings.get('payment.advance_default_value', 20)}% "
            f"({settings.get('payment.advance_default_type', 'percent')}), subject to service configuration."
        )
    elif args.topic == "booking":
        summary = (
            f"Booking policy: Minimum {settings.get('booking.min_notice_minutes', 60)} mins advance notice; "
            f"bookings accepted up to {settings.get('booking.max_advance_days', 30)} days ahead."
        )
    else:
        summary = str(settings.get("whatsapp.business_hours_message") or "Please check branch operating hours.")

    return {"ok": True, "topic": args.topic, "policy_summary": summary}


async def _tool_get_booking_details(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetBookingDetailsInput,
) -> Dict[str, Any]:
    if not scope.customer_id:
        return {"ok": True, "appointments": []}

    now_utc = datetime.now(timezone.utc)
    appts = await BookingService.list_appointments(
        db=db,
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        customer_id=scope.customer_id,
        start_date=now_utc if args.scope == "upcoming" else None,
        end_date=now_utc if args.scope == "past" else None,
        limit=5,
    )
    formatted = []
    for a in appts:
        formatted.append(
            {
                "appointment_id": str(a.id),
                "status": a.status,
                "service_name": a.primary_service_name or "Salon Service",
                "staff_name": a.primary_staff_name or "Stylist",
                "local_start": a.start_at.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %I:%M %p"),
                "grand_total": str(a.grand_total),
                "balance_due": str(a.balance_due),
            }
        )
    return {"ok": True, "appointments": formatted}


async def _tool_get_customer_wallet(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetCustomerWalletInput,
) -> Dict[str, Any]:
    if not scope.customer_id:
        return {"ok": True, "available_balance": "0.00", "expiring_soon": False}

    summary = await WalletService.get_wallet_summary(
        db=db,
        organization_id=scope.organization_id,
        customer_id=scope.customer_id,
    )
    return {
        "ok": True,
        "available_balance": str(summary.available_balance),
        "currency": summary.currency,
        "next_expiry_at": summary.next_expiry_at.isoformat() if summary.next_expiry_at else None,
    }


async def _tool_search_knowledge(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: SearchKnowledgeInput,
) -> Dict[str, Any]:
    q = f"%{args.query.strip()}%"
    res = await db.execute(
        select(KnowledgeArticle)
        .where(
            KnowledgeArticle.organization_id == scope.organization_id,
            or_(
                KnowledgeArticle.branch_id.is_(None),
                KnowledgeArticle.branch_id == scope.branch_id,
            ),
            KnowledgeArticle.is_active.is_(True),
            or_(
                KnowledgeArticle.title.ilike(q),
                KnowledgeArticle.content.ilike(q),
            ),
        )
        .limit(3)
    )
    articles = [
        {"title": a.title, "category": a.category, "content": a.content}
        for a in res.scalars().all()
    ]
    return {"ok": True, "articles": articles}


async def _tool_escalate_to_staff(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: EscalateToStaffInput,
) -> Dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    conv_res = await db.execute(
        select(WhatsAppConversation).where(
            WhatsAppConversation.id == scope.conversation_id,
            WhatsAppConversation.organization_id == scope.organization_id,
        )
    )
    conv = conv_res.scalar_one_or_none()
    if conv:
        conv.status = "human"
        next_state = dict(conv.state or {})
        next_state["escalation"] = {
            "reason": args.reason,
            "summary": args.summary,
            "escalated_at": now_utc.isoformat(),
        }
        conv.state = next_state
        conv.updated_at = now_utc

    db.add(
        AuditLog(
            id=generate_uuid(),
            organization_id=scope.organization_id,
            branch_id=scope.branch_id,
            actor_type="ai",
            actor_id="receptionist",
            action="whatsapp.escalated_to_staff",
            entity_type="whatsapp_conversations",
            entity_id=str(scope.conversation_id),
            after_state={"reason": args.reason, "summary": args.summary},
        )
    )
    await db.flush()
    return {"ok": True, "escalated": True, "reason": args.reason}


# ============================================================================
# TOOL REGISTRY & SCHEMA EXPORT
# ============================================================================

ToolSpec = Tuple[
    type[_StrictToolInput],
    Callable[[AsyncSession, ToolExecutionScope, Any], Coroutine[Any, Any, Dict[str, Any]]],
    str,
]

RECEPTIONIST_READ_ONLY_TOOLS: Dict[str, ToolSpec] = {
    "get_services": (
        GetServicesInput,
        _tool_get_services,
        "List active salon services, durations, and base prices for the branch.",
    ),
    "get_service_price": (
        GetServicePriceInput,
        _tool_get_service_price,
        "Calculate live quote including discounts, surge pricing, tax, and advance deposit for a service.",
    ),
    "get_staff": (
        GetStaffInput,
        _tool_get_staff,
        "List active bookable stylists for the branch (public profile only).",
    ),
    "get_available_slots": (
        GetAvailableSlotsInput,
        _tool_get_available_slots,
        "Query real available appointment slots for a service and date (max 7 days ahead).",
    ),
    "get_branch_info": (
        GetBranchInfoInput,
        _tool_get_branch_info,
        "Fetch branch address, phone, operating hours, and upcoming closures.",
    ),
    "get_policy_text": (
        GetPolicyTextInput,
        _tool_get_policy_text,
        "Retrieve configured salon cancellation, wallet, advance, or booking policy text.",
    ),
    "get_booking_details": (
        GetBookingDetailsInput,
        _tool_get_booking_details,
        "Read upcoming or past bookings for the authenticated WhatsApp customer.",
    ),
    "get_customer_wallet": (
        GetCustomerWalletInput,
        _tool_get_customer_wallet,
        "Retrieve available wallet credit balance and next expiry for the authenticated customer.",
    ),
    "search_knowledge": (
        SearchKnowledgeInput,
        _tool_search_knowledge,
        "Search approved static FAQs, aftercare instructions, and salon guides.",
    ),
    "escalate_to_staff": (
        EscalateToStaffInput,
        _tool_escalate_to_staff,
        "Hand over the conversation to a human staff member for unsupported, medical, discount, or write requests.",
    ),
}


def get_receptionist_tool_schemas() -> List[Dict[str, Any]]:
    """Exports OpenAI-compatible JSON schemas for all read-only receptionist tools."""
    schemas = []
    for name, (model_cls, _, desc) in RECEPTIONIST_READ_ONLY_TOOLS.items():
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": desc,
                    "parameters": model_cls.model_json_schema(),
                },
            }
        )
    return schemas


async def execute_receptionist_tool(
    db: AsyncSession,
    scope: ToolExecutionScope,
    tool_name: str,
    raw_args: Dict[str, Any],
    llm_model: str,
    prompt_version: str,
    timeout_seconds: float = 5.0,
) -> Dict[str, Any]:
    """
    Validates tool existence & Pydantic input schema, executes within time bound,
    and writes an immutable AIActionLog record regardless of outcome.
    """
    start_ts = time.perf_counter()
    spec = RECEPTIONIST_READ_ONLY_TOOLS.get(tool_name)
    if not spec:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=scope.conversation_id,
                actor_kind="receptionist",
                tool_name=tool_name[:100],
                arguments=raw_args if isinstance(raw_args, dict) else {},
                result_summary={"ok": False, "code": "TOOL_NOT_ALLOWED"},
                status="rejected",
                latency_ms=elapsed,
                llm_model=llm_model,
                prompt_version=prompt_version,
            )
        )
        await db.flush()
        return {
            "ok": False,
            "code": "TOOL_NOT_ALLOWED",
            "message_for_ai": f"Tool '{tool_name}' is unavailable or disabled in read-only mode.",
        }

    schema_cls, fn, _ = spec
    try:
        validated = schema_cls.model_validate(raw_args or {})
    except ValidationError as exc:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        err_summary = {"ok": False, "code": "INVALID_ARGUMENTS", "errors": len(exc.errors())}
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=scope.conversation_id,
                actor_kind="receptionist",
                tool_name=tool_name,
                arguments=raw_args if isinstance(raw_args, dict) else {},
                result_summary=err_summary,
                status="rejected",
                latency_ms=elapsed,
                llm_model=llm_model,
                prompt_version=prompt_version,
            )
        )
        await db.flush()
        return {
            "ok": False,
            "code": "INVALID_ARGUMENTS",
            "message_for_ai": f"Invalid arguments for '{tool_name}': {exc.errors()[0].get('msg', 'validation failed')}",
        }

    try:
        result = await asyncio.wait_for(fn(db, scope, validated), timeout=timeout_seconds)
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=scope.conversation_id,
                actor_kind="receptionist",
                tool_name=tool_name,
                arguments=validated.model_dump(mode="json"),
                result_summary={"ok": bool(result.get("ok", True))},
                status="ok" if result.get("ok", True) else "rejected",
                latency_ms=elapsed,
                llm_model=llm_model,
                prompt_version=prompt_version,
            )
        )
        await db.flush()
        return result
    except asyncio.TimeoutError:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=scope.conversation_id,
                actor_kind="receptionist",
                tool_name=tool_name,
                arguments=validated.model_dump(mode="json"),
                result_summary={"ok": False, "code": "TOOL_TIMEOUT"},
                status="error",
                latency_ms=elapsed,
                llm_model=llm_model,
                prompt_version=prompt_version,
            )
        )
        await db.flush()
        return {
            "ok": False,
            "code": "TOOL_TIMEOUT",
            "message_for_ai": "Operational lookup timed out. Please apologize and escalate to staff.",
        }
    except Exception as exc:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        logger.error("Receptionist tool '%s' failed: %s", tool_name, type(exc).__name__)
        db.add(
            AIActionLog(
                id=generate_uuid(),
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                conversation_id=scope.conversation_id,
                actor_kind="receptionist",
                tool_name=tool_name,
                arguments=validated.model_dump(mode="json"),
                result_summary={"ok": False, "code": "TOOL_ERROR", "error_type": type(exc).__name__},
                status="error",
                latency_ms=elapsed,
                llm_model=llm_model,
                prompt_version=prompt_version,
            )
        )
        await db.flush()
        return {
            "ok": False,
            "code": "TOOL_ERROR",
            "message_for_ai": "Unable to complete operational lookup safely right now.",
        }
