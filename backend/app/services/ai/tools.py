"""Validated Receptionist Tool Layer with Pydantic Validation, Signed Slot Tokens,
Two-Step Confirmations, Service Reuse, Ownership Verification & Safe Action Logging.

Security & Grounding Guarantees:
1. All tool input schemas enforce `extra="forbid"`.
2. Tools NEVER accept `customer_id`, `organization_id`, or `branch_id` from model arguments;
   scope is injected exclusively from verified `ToolExecutionScope`.
3. Operational reads & mutations delegate directly to approved backend services
   (`CatalogService`, `PricingService`, `AvailabilityService`, `BookingService`,
   `CancellationService`, `SettingsService`, `StaffManagementService`, `WalletService`).
4. State-changing actions (`create_booking`, `reschedule_booking`, `cancel_booking`) strictly
   require an unconsumed, unexpired `AIPendingAction` created on an earlier conversation turn.
5. `get_available_slots` signs short-lived HMAC `slot_token` payloads bound to org & branch so
   models cannot fabricate times or bypass branch boundaries.
6. Every invocation records a PII-redacted `AIActionLog` entry (`ok` | `rejected` | `error`).
"""

import asyncio
import base64
import re
from datetime import date as dt_date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Callable, Coroutine, Dict, List, Literal, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import AppException, NotFoundError, SlotUnavailableError
from app.db.base import generate_uuid
from app.models.ai import AIActionLog, AIPendingAction, KnowledgeArticle
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.audit import AuditLog
from app.models.catalog import BranchService
from app.models.customer import Customer
from app.models.staff import Staff, StaffService as DBStaffService
from app.models.tenancy import Branch
from app.models.whatsapp import WhatsAppConversation
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentReschedule,
    AppointmentServiceCreate,
)
from app.schemas.auth import RoleBranchAssignment, UserSummary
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
SLOT_TOKEN_TTL_SECONDS = 900  # 15 minutes
PENDING_ACTION_TTL_MINUTES = 10
MAX_DAILY_AI_BOOKINGS_PER_PHONE = 5


class ToolExecutionScope(BaseModel):
    """Server-verified principal & branch scope derived from authenticated WhatsApp sender."""

    organization_id: uuid.UUID
    branch_id: uuid.UUID
    conversation_id: uuid.UUID
    customer_id: Optional[uuid.UUID] = None
    wa_phone: str
    turn_count: int = 0


class _StrictToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ============================================================================
# SIGNED SLOT TOKEN HELPERS (ANTI-HALLUCINATION & BRANCH ISOLATION)
# ============================================================================


class DecodedSlotToken(BaseModel):
    service_id: uuid.UUID
    staff_id: uuid.UUID
    starts_at: datetime
    exp: int


def _slot_signing_key() -> bytes:
    secret = get_settings().SECRET_KEY or "dev-insecure-secret-key"
    return hashlib.sha256(f"slot-token-v1:{secret}".encode("utf-8")).digest()


def sign_slot_token(
    *,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    staff_id: uuid.UUID,
    starts_at: datetime,
    ttl_seconds: int = SLOT_TOKEN_TTL_SECONDS,
) -> str:
    """Signs a compact, short-lived slot token bound to organization, branch, service, staff, and start time."""
    exp = int((datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).timestamp())
    payload = {
        "v": 1,
        "org_id": str(organization_id),
        "branch_id": str(branch_id),
        "service_id": str(service_id),
        "staff_id": str(staff_id),
        "starts_at": starts_at.astimezone(timezone.utc).isoformat(),
        "exp": exp,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_slot_signing_key(), b64_payload.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{b64_payload}.{b64_sig}"


def verify_slot_token(
    token: str,
    scope: ToolExecutionScope,
    expected_service_id: Optional[uuid.UUID] = None,
) -> Tuple[Optional[DecodedSlotToken], Optional[Tuple[str, str]]]:
    """
    Validates HMAC signature, TTL expiry, organization/branch match, and optional service match.
    Returns `(DecodedSlotToken, None)` or `(None, (error_code, message_for_ai))`.
    """
    if not token or "." not in token:
        return None, ("INVALID_SLOT_TOKEN", "Invalid slot token format. Please check available slots again.")

    try:
        b64_payload, b64_sig = token.strip().split(".", 1)
        expected_sig = base64.urlsafe_b64encode(
            hmac.new(_slot_signing_key(), b64_payload.encode("ascii"), hashlib.sha256).digest()
        ).decode("ascii").rstrip("=")
        if not hmac.compare_digest(b64_sig, expected_sig):
            return None, ("INVALID_SLOT_TOKEN", "Slot token signature verification failed.")

        padded = b64_payload + "=" * (-len(b64_payload) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception:
        return None, ("INVALID_SLOT_TOKEN", "Slot token could not be decoded. Please select a fresh slot.")

    now_ts = int(datetime.now(timezone.utc).timestamp())
    exp = int(payload.get("exp") or 0)
    if exp <= now_ts:
        return None, ("EXPIRED_SLOT_TOKEN", "That slot option expired. Let me fetch fresh available slots.")

    if payload.get("org_id") != str(scope.organization_id) or payload.get("branch_id") != str(scope.branch_id):
        return None, ("BRANCH_SCOPE_MISMATCH", "That slot does not belong to this salon branch.")

    try:
        service_id = uuid.UUID(payload["service_id"])
        staff_id = uuid.UUID(payload["staff_id"])
        starts_at = datetime.fromisoformat(payload["starts_at"])
        if starts_at.tzinfo is None:
            starts_at = starts_at.replace(tzinfo=timezone.utc)
    except Exception:
        return None, ("INVALID_SLOT_TOKEN", "Malformed slot token contents.")

    if expected_service_id and service_id != expected_service_id:
        return None, ("SERVICE_MISMATCH", "Selected slot is for a different service than your appointment.")

    return DecodedSlotToken(
        service_id=service_id,
        staff_id=staff_id,
        starts_at=starts_at,
        exp=exp,
    ), None


# ============================================================================
# SHARED AUTHORIZATION, VALIDATION & LOGGING HELPERS
# ============================================================================


def _build_ai_actor_user(scope: ToolExecutionScope) -> UserSummary:
    """Builds a minimal scoped UserSummary for internal BookingService invocations."""
    return UserSummary(
        id=scope.conversation_id,
        organization_id=scope.organization_id,
        email="ai-receptionist@salon360.internal",
        full_name="WhatsApp AI Receptionist",
        roles=[
            RoleBranchAssignment(
                role="ai_receptionist",
                branch_id=scope.branch_id,
                permissions=["appointments.write", "appointments.read"],
            )
        ],
        permissions=["appointments.write", "appointments.read"],
        is_active=True,
    )


async def _resolve_verified_customer(
    db: AsyncSession,
    scope: ToolExecutionScope,
) -> Optional[Customer]:
    """Resolves verified customer strictly from server scope / verified WhatsApp phone."""
    stmt = select(Customer).where(
        Customer.organization_id == scope.organization_id,
        Customer.deleted_at.is_(None),
    )
    if scope.customer_id:
        stmt = stmt.where(Customer.id == scope.customer_id)
    else:
        stmt = stmt.where(Customer.phone_e164 == scope.wa_phone)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


async def _get_owned_appointment(
    db: AsyncSession,
    scope: ToolExecutionScope,
    customer_id: uuid.UUID,
    appointment_id: uuid.UUID,
) -> Optional[Appointment]:
    """Fetches appointment only when owned by verified customer AND scoped to current org+branch."""
    res = await db.execute(
        select(Appointment)
        .options(
            selectinload(Appointment.branch),
            selectinload(Appointment.customer),
            selectinload(Appointment.services).selectinload(DBAppointmentService.service),
            selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
        )
        .where(
            Appointment.id == appointment_id,
            Appointment.organization_id == scope.organization_id,
            Appointment.branch_id == scope.branch_id,
            Appointment.customer_id == customer_id,
        )
    )
    return res.scalar_one_or_none()


def _sanitize_tool_args_for_log(tool_name: str, raw_args: Any) -> Dict[str, Any]:
    """Masks sensitive PII or long signed tokens before persisting AIActionLog rows."""
    if not isinstance(raw_args, dict):
        return {}
    sanitized: Dict[str, Any] = {}
    for k, v in raw_args.items():
        key = str(k)
        if key in ("slot_token",) and isinstance(v, str):
            sanitized[key] = f"slot_tok:{hashlib.sha256(v.encode('utf-8')).hexdigest()[:12]}"
        elif key in ("customer_name", "phone", "email") and isinstance(v, str):
            sanitized[key] = f"[REDACTED:{len(v)}ch]"
        else:
            sanitized[key] = v
    return sanitized


def _compute_summary_hash(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _validate_notice_horizon_and_availability(
    db: AsyncSession,
    scope: ToolExecutionScope,
    branch: Branch,
    staff: Staff,
    starts_at: datetime,
    ends_at: datetime,
    require_min_notice: bool = True,
) -> Optional[Tuple[str, str]]:
    """
    Reuses exact SettingsService policies + BookingService._validate_availability_rules
    so AI bookings/reschedules cannot bypass web booking notice, hours, closures, breaks, or leave.
    """
    now_utc = datetime.now(timezone.utc)
    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )
    min_notice_min = int(settings.get("booking.min_notice_minutes", 60) or 60)
    max_advance_days = int(settings.get("booking.max_advance_days", 30) or 30)

    if require_min_notice and starts_at < now_utc + timedelta(minutes=min_notice_min):
        return (
            "POLICY_VIOLATION",
            f"Bookings require at least {min_notice_min} minutes advance notice. Please speak with our team for last-minute requests.",
        )
    if starts_at > now_utc + timedelta(days=max_advance_days):
        return (
            "POLICY_VIOLATION",
            f"Bookings are limited to {max_advance_days} days in advance.",
        )

    try:
        await BookingService._validate_availability_rules(
            db=db,
            branch=branch,
            staff=staff,
            starts_at=starts_at,
            ends_at=ends_at,
        )
    except AppException as exc:
        return exc.code, exc.message

    return None


async def _fetch_alternative_slots(
    db: AsyncSession,
    scope: ToolExecutionScope,
    service_id: uuid.UUID,
    target_date: dt_date,
) -> List[Dict[str, Any]]:
    """Best-effort lookup of up to 3 alternative open slots with signed tokens."""
    try:
        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
        )
        interval_min = int(settings.get("booking.slot_interval_min", 15) or 15)
        notice_min = int(settings.get("booking.min_notice_minutes", 60) or 60)
        avail = await AvailabilityService.get_day_availability(
            db=db,
            organization_id=scope.organization_id,
            branch_id=scope.branch_id,
            service_id=service_id,
            target_date=target_date,
            slot_interval_min=interval_min,
            min_notice_minutes=notice_min,
        )
        return [
            {
                "local_start_time": s.local_start_time,
                "local_end_time": s.local_end_time,
                "staff_name": s.staff_name,
                "price": str(s.price),
                "slot_token": sign_slot_token(
                    organization_id=scope.organization_id,
                    branch_id=scope.branch_id,
                    service_id=service_id,
                    staff_id=s.staff_id,
                    starts_at=s.start_at,
                ),
            }
            for s in (avail.slots or [])[:3]
        ]
    except Exception:
        return []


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
    topic: Literal["cancellation", "advance", "wallet", "booking", "reschedule", "hours"] = "cancellation"


class GetBookingDetailsInput(_StrictToolInput):
    appointment_id: Optional[uuid.UUID] = Field(
        None, description="Optional specific appointment UUID belonging to this authenticated customer"
    )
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


class PrepareBookingInput(_StrictToolInput):
    slot_token: str = Field(..., min_length=16, max_length=1000, description="Signed slot_token from get_available_slots")
    customer_name: Optional[str] = Field(
        None, min_length=2, max_length=120, description="Customer full name (required for first-time clients)"
    )
    use_wallet: bool = Field(default=True, description="Auto-apply available wallet credits per salon policy")
    notes: Optional[str] = Field(None, max_length=500)


class CreateBookingInput(_StrictToolInput):
    confirmation_id: uuid.UUID = Field(..., description="Pending confirmation_id from prepare_booking")
    slot_token: Optional[str] = Field(
        None, min_length=16, max_length=1000, description="Optional slot_token cross-check"
    )
    notes: Optional[str] = Field(None, max_length=500)


class PrepareRescheduleInput(_StrictToolInput):
    appointment_id: uuid.UUID = Field(..., description="Customer's upcoming appointment UUID")
    slot_token: str = Field(..., min_length=16, max_length=1000, description="Signed slot_token for the new time")


class RescheduleBookingInput(_StrictToolInput):
    appointment_id: uuid.UUID = Field(..., description="Customer's upcoming appointment UUID")
    confirmation_id: uuid.UUID = Field(..., description="Pending confirmation_id from prepare_reschedule")
    reason: Optional[str] = Field(None, max_length=400)


class PrepareCancelInput(_StrictToolInput):
    appointment_id: uuid.UUID = Field(..., description="Customer's appointment UUID to preview cancellation")


class CancelBookingInput(_StrictToolInput):
    appointment_id: uuid.UUID = Field(..., description="Customer's appointment UUID to cancel")
    confirmation_id: uuid.UUID = Field(..., description="Pending confirmation_id from prepare_cancel")
    reason: Optional[str] = Field(None, max_length=400)


# ============================================================================
# TOOL IMPLEMENTATIONS (READ-ONLY)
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

    def _serialize_service(item: Any) -> Dict[str, Any]:
        return {
            "service_id": str(item.service_id),
            "name": item.service_name,
            "category": item.category_name,
            "duration_min": item.duration_min,
            "base_price": str(item.base_price),
            "advance_type": item.advance_type,
            "advance_value": str(item.advance_value),
        }

    # Support natural-language tokens like "haircut" matching "Hair Styling & Cuts" / "Cut & Blowout"
    q_tokens = [tok for tok in re.split(r"[\s,&/-]+", q_lower) if len(tok) >= 3] if q_lower else []
    expanded_tokens = set(q_tokens)
    for tok in q_tokens:
        if tok == "haircut":
            expanded_tokens.update(["hair", "cut"])
        elif tok == "facial":
            expanded_tokens.update(["facial", "skin"])
        elif tok == "color":
            expanded_tokens.update(["color", "balayage", "gloss"])

    filtered = []
    for item in items:
        if cat_lower and (item.category_name or "").lower() != cat_lower:
            continue
        haystack = f"{item.service_name} {item.category_name or ''}".lower()
        if q_lower and q_lower not in haystack and not any(t in haystack for t in expanded_tokens):
            continue
        filtered.append(_serialize_service(item))

    # If the customer's search term didn't match a specific service name, return all active
    # branch services so the receptionist can present real options instead of seeing an empty list.
    fallback_all = False
    if not filtered and items and (q_lower or cat_lower):
        filtered = [_serialize_service(item) for item in items]
        fallback_all = True

    return {
        "ok": True,
        "services": filtered[:12],
        "total_matching": len(filtered),
        "fallback_all_services": fallback_all,
    }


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
            "slot_token": sign_slot_token(
                organization_id=scope.organization_id,
                branch_id=scope.branch_id,
                service_id=args.service_id,
                staff_id=s.staff_id,
                starts_at=s.start_at,
            ),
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
    elif args.topic == "reschedule":
        min_notice = int(settings.get("booking.min_notice_minutes", 60) or 60)
        max_days = int(settings.get("booking.max_advance_days", 30) or 30)
        summary = (
            f"Reschedule policy: Confirmed or pending appointments may be rescheduled with at least "
            f"{min_notice} mins notice prior to the existing start time and new slot (up to {max_days} days ahead). "
            f"Any off-peak or surge price difference is disclosed before confirmation."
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
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        return {
            "ok": False,
            "code": "CUSTOMER_NOT_VERIFIED",
            "appointments": [],
            "message_for_ai": "No verified customer account matches this WhatsApp phone number.",
        }

    if args.appointment_id:
        appt = await _get_owned_appointment(db, scope, customer.id, args.appointment_id)
        if not appt:
            return {
                "ok": False,
                "code": "BOOKING_NOT_FOUND_FOR_CUSTOMER",
                "appointments": [],
                "message_for_ai": "No booking with that ID was found for your phone number at this branch.",
            }
        try:
            tz = ZoneInfo((appt.branch.timezone if appt.branch else None) or "Asia/Kolkata")
        except Exception:
            tz = ZoneInfo("Asia/Kolkata")
        first_svc = appt.services[0] if appt.services else None
        return {
            "ok": True,
            "appointments": [
                {
                    "appointment_id": str(appt.id),
                    "status": appt.status,
                    "service_name": first_svc.service.name if (first_svc and first_svc.service) else "Salon Service",
                    "staff_name": first_svc.staff.display_name if (first_svc and first_svc.staff) else "Stylist",
                    "local_start": appt.start_at.astimezone(tz).strftime("%Y-%m-%d %I:%M %p"),
                    "grand_total": str(appt.grand_total),
                    "advance_required": str(appt.advance_required),
                    "wallet_applied": str(appt.wallet_applied),
                    "balance_due": str(appt.balance_due),
                }
            ],
        }

    now_utc = datetime.now(timezone.utc)
    appts = await BookingService.list_appointments(
        db=db,
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        customer_id=customer.id,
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
                "advance_required": str(a.advance_required),
                "balance_due": str(a.balance_due),
            }
        )
    return {"ok": True, "appointments": formatted}


async def _tool_get_customer_wallet(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: GetCustomerWalletInput,
) -> Dict[str, Any]:
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        return {"ok": True, "available_balance": "0.00", "expiring_soon": False}

    summary = await WalletService.get_wallet_summary(
        db=db,
        organization_id=scope.organization_id,
        customer_id=customer.id,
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
# TWO-STEP CONFIRMATION GATE & MUTATING TOOLS (STEP 20)
# ============================================================================


async def _resolve_pending_for_execution(
    db: AsyncSession,
    scope: ToolExecutionScope,
    confirmation_id: uuid.UUID,
    expected_action_type: str,
) -> Tuple[Optional[AIPendingAction], Optional[Dict[str, Any]]]:
    """
    Validates pending confirmation atomically:
    - Bound strictly to `(organization_id, branch_id, conversation_id)`
    - Handles idempotent replay if already `consumed` (no duplicate writes!)
    - Blocks same-turn execution (`scope.turn_count <= pending.created_at_turn`)
    - Blocks expired or cancelled pending confirmations
    """
    now_utc = datetime.now(timezone.utc)
    res = await db.execute(
        select(AIPendingAction)
        .where(
            AIPendingAction.id == confirmation_id,
            AIPendingAction.organization_id == scope.organization_id,
            AIPendingAction.branch_id == scope.branch_id,
            AIPendingAction.conversation_id == scope.conversation_id,
        )
        .with_for_update()
    )
    pending = res.scalar_one_or_none()
    if not pending:
        return None, {
            "ok": False,
            "code": "CONFIRMATION_NOT_FOUND",
            "message_for_ai": "Confirmation request not found or expired. Please prepare the action again and ask the customer to confirm.",
        }

    if pending.action_type != expected_action_type:
        return None, {
            "ok": False,
            "code": "CONFIRMATION_ACTION_MISMATCH",
            "message_for_ai": "That confirmation ID belongs to a different action.",
        }

    # Layer 1 Idempotency: exact action already completed cleanly -> return stored result snapshot
    if pending.status == "consumed":
        return pending, {
            "ok": True,
            "idempotent_replay": True,
            "confirmed_action": expected_action_type,
            **(pending.result_snapshot or {}),
        }

    if pending.status != "pending":
        return None, {
            "ok": False,
            "code": "CONFIRMATION_NOT_ACTIVE",
            "message_for_ai": f"Confirmation is no longer active (status: {pending.status}). Please prepare again.",
        }

    if pending.expires_at <= now_utc:
        pending.status = "expired"
        pending.updated_at = now_utc
        await db.flush()
        return None, {
            "ok": False,
            "code": "CONFIRMATION_EXPIRED",
            "message_for_ai": "That confirmation expired after 10 minutes. Please re-check availability and confirm again.",
        }

    # Security Gate: Confirmation must arrive in a subsequent user turn AFTER prepare_* ran
    if scope.turn_count > 0 and scope.turn_count <= pending.created_at_turn:
        return None, {
            "ok": False,
            "code": "CONFIRMATION_REQUIRED",
            "message_for_ai": (
                "Explicit customer confirmation in a subsequent message is required before executing. "
                "Share the summary with the customer and ask them to reply 'Confirm' or 'Yes'."
            ),
        }

    return pending, None


async def _tool_prepare_booking(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: PrepareBookingInput,
) -> Dict[str, Any]:
    decoded, tok_err = verify_slot_token(args.slot_token, scope)
    if tok_err:
        return {"ok": False, "code": tok_err[0], "message_for_ai": tok_err[1]}

    # 1. Customer Identification Verification
    customer = await _resolve_verified_customer(db, scope)
    resolved_customer_name = customer.full_name if customer else (args.customer_name or "").strip()
    if not customer and len(resolved_customer_name) < 2:
        return {
            "ok": False,
            "code": "CUSTOMER_IDENTIFICATION_REQUIRED",
            "message_for_ai": "Please ask the customer for their full name before preparing their appointment.",
        }

    # 2. Reuse active pending confirmation OR replay consumed booking for identical slot_token
    now_utc = datetime.now(timezone.utc)
    idem_key = f"prep:book:{scope.conversation_id}:{hashlib.sha256(args.slot_token.encode('utf-8')).hexdigest()[:24]}"
    existing_res = await db.execute(
        select(AIPendingAction).where(
            AIPendingAction.organization_id == scope.organization_id,
            AIPendingAction.idempotency_key == idem_key,
        )
    )
    existing_pending = existing_res.scalar_one_or_none()
    if existing_pending:
        if existing_pending.status == "pending" and existing_pending.expires_at > now_utc:
            payload = dict(existing_pending.payload or {})
            payload.pop("slot_token", None)
            return {
                "ok": True,
                "confirmation_required": True,
                "confirmation_id": str(existing_pending.id),
                "expires_in_minutes": PENDING_ACTION_TTL_MINUTES,
                **payload,
            }
        if existing_pending.status == "consumed" and existing_pending.result_snapshot:
            return {
                "ok": True,
                "idempotent_replay": True,
                "confirmed_action": "create_booking",
                **existing_pending.result_snapshot,
            }

    # 3. Validate Branch, Service, Staff & Availability Rules
    br_res = await db.execute(
        select(Branch).where(
            Branch.id == scope.branch_id,
            Branch.organization_id == scope.organization_id,
            Branch.is_active.is_(True),
            Branch.deleted_at.is_(None),
        )
    )
    branch = br_res.scalar_one_or_none()
    if not branch:
        return {"ok": False, "code": "BRANCH_NOT_FOUND", "message_for_ai": "Branch not found or inactive."}

    bs_res = await db.execute(
        select(BranchService)
        .options(selectinload(BranchService.service))
        .where(
            BranchService.branch_id == scope.branch_id,
            BranchService.service_id == decoded.service_id,
            BranchService.is_active.is_(True),
        )
    )
    bs = bs_res.scalar_one_or_none()
    if not bs or not bs.service or not bs.service.is_active:
        return {"ok": False, "code": "SERVICE_NOT_FOUND", "message_for_ai": "That service is unavailable at this branch."}

    st_res = await db.execute(
        select(Staff)
        .join(DBStaffService, DBStaffService.staff_id == Staff.id)
        .where(
            Staff.id == decoded.staff_id,
            Staff.branch_id == scope.branch_id,
            Staff.is_active.is_(True),
            Staff.is_bookable.is_(True),
            DBStaffService.branch_service_id == bs.id,
        )
    )
    staff_member = st_res.scalar_one_or_none()
    if not staff_member:
        return {"ok": False, "code": "STAFF_INELIGIBLE", "message_for_ai": "Selected stylist is unavailable for this service."}

    duration_min = bs.duration_min or bs.service.default_duration_min
    ends_at = decoded.starts_at + timedelta(minutes=duration_min)
    rule_err = await _validate_notice_horizon_and_availability(
        db=db,
        scope=scope,
        branch=branch,
        staff=staff_member,
        starts_at=decoded.starts_at,
        ends_at=ends_at,
        require_min_notice=True,
    )
    if rule_err:
        return {"ok": False, "code": rule_err[0], "message_for_ai": rule_err[1]}

    # 4. Calculate Live Pricing Quote, Wallet Auto-Apply & Cancellation Policy
    use_wallet = bool(args.use_wallet and customer is not None)
    quote = await PricingService.calculate_quote(
        db=db,
        organization_id=scope.organization_id,
        request=QuoteRequest(
            branch_id=scope.branch_id,
            customer_id=customer.id if use_wallet else None,
            use_wallet=use_wallet,
            services=[
                QuoteRequestItem(
                    service_id=decoded.service_id,
                    staff_id=decoded.staff_id,
                    starts_at=decoded.starts_at,
                )
            ],
        ),
    )
    policy = await CancellationService.get_policy(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )

    wallet_applied = quote.wallet_applied if use_wallet else Decimal("0.00")
    advance_required = max(Decimal("0.00"), quote.advance_required - wallet_applied)
    balance_due = max(Decimal("0.00"), quote.grand_total - wallet_applied)

    try:
        tz = ZoneInfo(branch.timezone or "Asia/Kolkata")
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    local_dt = decoded.starts_at.astimezone(tz)
    local_time_label = local_dt.strftime("%Y-%m-%d %I:%M %p")

    top_rule = max(policy.windows, key=lambda w: w.hours_before_min, default=None)
    policy_note = (
        f"{top_rule.hours_before_min}h+ notice -> {top_rule.credit_percent}% {top_rule.outcome.replace('_', ' ')}"
        if top_rule
        else "Standard salon cancellation policy applies"
    )

    summary_payload = {
        "customer_name": resolved_customer_name,
        "service_id": str(decoded.service_id),
        "service_name": bs.service.name,
        "staff_id": str(decoded.staff_id),
        "staff_name": staff_member.display_name,
        "duration_min": duration_min,
        "starts_at": decoded.starts_at.isoformat(),
        "local_start": local_time_label,
        "local_start_time": local_dt.strftime("%H:%M"),
        "subtotal": str(quote.subtotal),
        "discount_total": str(quote.discount_total),
        "surge_total": str(quote.surge_total),
        "tax_total": str(quote.tax_total),
        "grand_total": str(quote.grand_total),
        "wallet_applied": str(wallet_applied),
        "advance_required": str(advance_required),
        "balance_due": str(balance_due),
        "use_wallet": use_wallet,
        "notes": args.notes.strip() if args.notes else None,
        "policy_note": policy_note,
        "slot_token": args.slot_token,
    }

    pending = AIPendingAction(
        id=generate_uuid(),
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        conversation_id=scope.conversation_id,
        customer_id=customer.id if customer else None,
        action_type="create_booking",
        idempotency_key=f"pending:{generate_uuid()}" if existing_pending else idem_key,
        payload=summary_payload,
        summary_hash=_compute_summary_hash(summary_payload),
        status="pending",
        created_at_turn=scope.turn_count,
        expires_at=now_utc + timedelta(minutes=PENDING_ACTION_TTL_MINUTES),
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(pending)
    await db.flush()

    return {
        "ok": True,
        "confirmation_required": True,
        "confirmation_id": str(pending.id),
        "expires_in_minutes": PENDING_ACTION_TTL_MINUTES,
        **{k: v for k, v in summary_payload.items() if k != "slot_token"},
    }


async def _tool_create_booking(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: CreateBookingInput,
) -> Dict[str, Any]:
    pending, err_or_replay = await _resolve_pending_for_execution(
        db=db,
        scope=scope,
        confirmation_id=args.confirmation_id,
        expected_action_type="create_booking",
    )
    if err_or_replay:
        return err_or_replay

    assert pending is not None
    payload = dict(pending.payload or {})
    token_str = args.slot_token or payload.get("slot_token") or ""
    decoded, tok_err = verify_slot_token(token_str, scope)
    if tok_err:
        return {"ok": False, "code": tok_err[0], "message_for_ai": tok_err[1]}

    if args.slot_token and (
        str(decoded.service_id) != payload.get("service_id")
        or str(decoded.staff_id) != payload.get("staff_id")
        or decoded.starts_at.isoformat() != payload.get("starts_at")
    ):
        return {
            "ok": False,
            "code": "CONFIRMATION_MISMATCH",
            "message_for_ai": "Slot token does not match the prepared booking summary.",
        }

    # Daily booking abuse cap per WhatsApp phone
    day_ago = datetime.now(timezone.utc) - timedelta(hours=24)
    recent_book_count_res = await db.execute(
        select(func.count(AIPendingAction.id)).where(
            AIPendingAction.organization_id == scope.organization_id,
            AIPendingAction.conversation_id == scope.conversation_id,
            AIPendingAction.action_type == "create_booking",
            AIPendingAction.status == "consumed",
            AIPendingAction.consumed_at >= day_ago,
        )
    )
    if int(recent_book_count_res.scalar_one() or 0) >= MAX_DAILY_AI_BOOKINGS_PER_PHONE:
        return {
            "ok": False,
            "code": "DAILY_BOOKING_LIMIT_REACHED",
            "message_for_ai": "Daily self-service booking limit reached for this phone. Please contact our salon team.",
        }

    # Ensure customer record exists & bind to conversation
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        cust_name = (payload.get("customer_name") or "").strip()
        if len(cust_name) < 2:
            return {
                "ok": False,
                "code": "CUSTOMER_IDENTIFICATION_REQUIRED",
                "message_for_ai": "Customer full name is required before confirming the booking.",
            }
        now_utc = datetime.now(timezone.utc)
        customer = Customer(
            id=generate_uuid(),
            organization_id=scope.organization_id,
            full_name=cust_name,
            phone_e164=scope.wa_phone,
            source="whatsapp",
            whatsapp_opt_in=True,
            preferred_branch_id=scope.branch_id,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(customer)
        await db.flush()

        conv_res = await db.execute(
            select(WhatsAppConversation).where(WhatsAppConversation.id == scope.conversation_id)
        )
        conv = conv_res.scalar_one_or_none()
        if conv:
            conv.customer_id = customer.id
        scope.customer_id = customer.id

    # Re-check min_notice & horizon rules right before execution
    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )
    min_notice_min = int(settings.get("booking.min_notice_minutes", 60) or 60)
    if decoded.starts_at < datetime.now(timezone.utc) + timedelta(minutes=min_notice_min):
        return {
            "ok": False,
            "code": "POLICY_VIOLATION",
            "message_for_ai": f"That slot is now inside the {min_notice_min}-minute minimum notice window. Please pick a later time.",
        }

    # Delegate atomically to shared BookingService.create_appointment
    booking_idem_key = f"ai_action:{scope.conversation_id}:{pending.id}"
    create_req = AppointmentCreate(
        branch_id=scope.branch_id,
        customer_id=customer.id,
        services=[
            AppointmentServiceCreate(
                service_id=decoded.service_id,
                staff_id=decoded.staff_id,
                starts_at=decoded.starts_at,
            )
        ],
        source="whatsapp",
        notes=(args.notes or payload.get("notes")),
        idempotency_key=booking_idem_key,
        use_wallet=bool(payload.get("use_wallet", True)),
        override_notice_restrictions=False,
    )

    try:
        detail = await BookingService.create_appointment(
            db=db,
            organization_id=scope.organization_id,
            data=create_req,
            user=_build_ai_actor_user(scope),
        )
    except SlotUnavailableError:
        alts = await _fetch_alternative_slots(db, scope, decoded.service_id, decoded.starts_at.date())
        return {
            "ok": False,
            "code": "SLOT_UNAVAILABLE",
            "message_for_ai": "That time slot was just booked by another guest. Please share these alternative slots.",
            "alternatives": alts,
        }
    except AppException as exc:
        return {"ok": False, "code": exc.code, "message_for_ai": exc.message}

    now_utc = datetime.now(timezone.utc)
    result_snapshot = {
        "confirmed_action": "create_booking",
        "appointment_id": str(detail.id),
        "booking_reference": f"S360-{str(detail.id)[:8].upper()}",
        "status": detail.status,
        "service_name": detail.primary_service_name or payload.get("service_name"),
        "staff_name": detail.primary_staff_name or payload.get("staff_name"),
        "local_start": payload.get("local_start"),
        "local_start_time": payload.get("local_start_time"),
        "grand_total": str(detail.grand_total),
        "wallet_applied": str(detail.wallet_applied),
        "advance_required": str(detail.advance_required),
        "balance_due": str(detail.balance_due),
    }

    pending.customer_id = customer.id
    pending.status = "consumed"
    pending.consumed_at = now_utc
    pending.result_snapshot = result_snapshot
    await db.flush()

    return {"ok": True, **result_snapshot}


async def _tool_prepare_reschedule(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: PrepareRescheduleInput,
) -> Dict[str, Any]:
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        return {
            "ok": False,
            "code": "CUSTOMER_NOT_VERIFIED",
            "message_for_ai": "No verified customer account matches this phone number.",
        }

    appt = await _get_owned_appointment(db, scope, customer.id, args.appointment_id)
    if not appt:
        return {
            "ok": False,
            "code": "BOOKING_NOT_FOUND_FOR_CUSTOMER",
            "message_for_ai": "I could not find that booking for your phone number at this branch.",
        }

    if appt.status not in ("pending_payment", "confirmed"):
        return {
            "ok": False,
            "code": "NOT_RESCHEDULABLE",
            "message_for_ai": f"Appointments in '{appt.status}' status cannot be rescheduled. Please contact our salon team.",
        }

    if not appt.services:
        return {"ok": False, "code": "NO_SERVICES", "message_for_ai": "Booking has no service lines."}

    primary_line = appt.services[0]
    decoded, tok_err = verify_slot_token(
        args.slot_token, scope, expected_service_id=primary_line.service_id
    )
    if tok_err:
        return {"ok": False, "code": tok_err[0], "message_for_ai": tok_err[1]}

    # Check reschedule notice cutoff on existing appointment AND new slot
    now_utc = datetime.now(timezone.utc)
    settings = await SettingsService.get_effective_settings(
        db=db, organization_id=scope.organization_id, branch_id=scope.branch_id
    )
    min_notice_min = int(settings.get("booking.min_notice_minutes", 60) or 60)
    if (appt.start_at - now_utc) < timedelta(minutes=min_notice_min):
        return {
            "ok": False,
            "code": "POLICY_VIOLATION",
            "message_for_ai": (
                f"Online rescheduling requires at least {min_notice_min} minutes notice before the current appointment. "
                "Please speak with our staff for assistance."
            ),
        }

    br_res = await db.execute(
        select(Branch).where(Branch.id == scope.branch_id, Branch.organization_id == scope.organization_id)
    )
    branch = br_res.scalar_one_or_none()
    if not branch:
        return {"ok": False, "code": "BRANCH_NOT_FOUND", "message_for_ai": "Branch unavailable."}

    st_res = await db.execute(
        select(Staff)
        .join(DBStaffService, DBStaffService.staff_id == Staff.id)
        .where(
            Staff.id == decoded.staff_id,
            Staff.branch_id == scope.branch_id,
            Staff.is_active.is_(True),
            Staff.is_bookable.is_(True),
            DBStaffService.branch_service_id == primary_line.branch_service_id,
        )
    )
    new_staff = st_res.scalar_one_or_none()
    if not new_staff:
        return {"ok": False, "code": "STAFF_INELIGIBLE", "message_for_ai": "Requested stylist is unavailable for that service."}

    total_duration = appt.end_at - appt.start_at
    new_end = decoded.starts_at + total_duration
    rule_err = await _validate_notice_horizon_and_availability(
        db=db,
        scope=scope,
        branch=branch,
        staff=new_staff,
        starts_at=decoded.starts_at,
        ends_at=new_end,
        require_min_notice=True,
    )
    if rule_err:
        return {"ok": False, "code": rule_err[0], "message_for_ai": rule_err[1]}

    # Compute live price quote for new time & disclose any price difference
    quote = await PricingService.calculate_quote(
        db=db,
        organization_id=scope.organization_id,
        request=QuoteRequest(
            branch_id=scope.branch_id,
            customer_id=None,
            use_wallet=False,
            services=[
                QuoteRequestItem(
                    service_id=primary_line.service_id,
                    staff_id=decoded.staff_id,
                    starts_at=decoded.starts_at,
                )
            ],
        ),
    )
    old_total = Decimal(str(appt.grand_total or "0.00"))
    new_total = Decimal(str(quote.grand_total))
    price_diff = (new_total - old_total).quantize(Decimal("0.01"))

    try:
        tz = ZoneInfo(branch.timezone or "Asia/Kolkata")
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    old_local = appt.start_at.astimezone(tz).strftime("%Y-%m-%d %I:%M %p")
    new_local_dt = decoded.starts_at.astimezone(tz)
    new_local = new_local_dt.strftime("%Y-%m-%d %I:%M %p")

    payload = {
        "appointment_id": str(appt.id),
        "service_name": primary_line.service.name if primary_line.service else "Salon Service",
        "old_local_start": old_local,
        "new_local_start": new_local,
        "local_start_time": new_local_dt.strftime("%H:%M"),
        "new_starts_at": decoded.starts_at.isoformat(),
        "new_staff_id": str(decoded.staff_id),
        "new_staff_name": new_staff.display_name,
        "old_grand_total": str(old_total),
        "new_grand_total": str(new_total),
        "price_difference": str(price_diff),
        "slot_token": args.slot_token,
    }

    pending = AIPendingAction(
        id=generate_uuid(),
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        conversation_id=scope.conversation_id,
        customer_id=customer.id,
        action_type="reschedule_booking",
        idempotency_key=f"prep:resched:{generate_uuid()}",
        payload=payload,
        summary_hash=_compute_summary_hash(payload),
        status="pending",
        created_at_turn=scope.turn_count,
        expires_at=now_utc + timedelta(minutes=PENDING_ACTION_TTL_MINUTES),
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(pending)
    await db.flush()

    return {
        "ok": True,
        "confirmation_required": True,
        "confirmation_id": str(pending.id),
        "expires_in_minutes": PENDING_ACTION_TTL_MINUTES,
        **{k: v for k, v in payload.items() if k != "slot_token"},
    }


async def _tool_reschedule_booking(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: RescheduleBookingInput,
) -> Dict[str, Any]:
    pending, err_or_replay = await _resolve_pending_for_execution(
        db=db,
        scope=scope,
        confirmation_id=args.confirmation_id,
        expected_action_type="reschedule_booking",
    )
    if err_or_replay:
        return err_or_replay

    assert pending is not None
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        return {"ok": False, "code": "CUSTOMER_NOT_VERIFIED", "message_for_ai": "Customer verification failed."}

    payload = dict(pending.payload or {})
    if str(args.appointment_id) != payload.get("appointment_id"):
        return {
            "ok": False,
            "code": "CONFIRMATION_MISMATCH",
            "message_for_ai": "Confirmation ID does not match this appointment.",
        }

    appt = await _get_owned_appointment(db, scope, customer.id, args.appointment_id)
    if not appt:
        return {"ok": False, "code": "BOOKING_NOT_FOUND_FOR_CUSTOMER", "message_for_ai": "Booking not found for customer."}

    decoded, tok_err = verify_slot_token(payload.get("slot_token") or "", scope)
    if tok_err:
        return {"ok": False, "code": tok_err[0], "message_for_ai": tok_err[1]}

    try:
        detail = await BookingService.reschedule_appointment(
            db=db,
            organization_id=scope.organization_id,
            appointment_id=appt.id,
            data=AppointmentReschedule(
                new_starts_at=decoded.starts_at,
                new_staff_id=decoded.staff_id,
                reason=args.reason or "Rescheduled by customer via WhatsApp AI receptionist",
            ),
            user=_build_ai_actor_user(scope),
        )
    except SlotUnavailableError:
        alts = await _fetch_alternative_slots(db, scope, decoded.service_id, decoded.starts_at.date())
        return {
            "ok": False,
            "code": "SLOT_UNAVAILABLE",
            "message_for_ai": "That new time slot is no longer free. Please choose one of the alternative times.",
            "alternatives": alts,
        }
    except AppException as exc:
        return {"ok": False, "code": exc.code, "message_for_ai": exc.message}

    now_utc = datetime.now(timezone.utc)
    result_snapshot = {
        "confirmed_action": "reschedule_booking",
        "appointment_id": str(detail.id),
        "status": detail.status,
        "service_name": detail.primary_service_name or payload.get("service_name"),
        "staff_name": detail.primary_staff_name or payload.get("new_staff_name"),
        "local_start": payload.get("new_local_start"),
        "local_start_time": payload.get("local_start_time"),
        "grand_total": str(detail.grand_total),
    }

    pending.status = "consumed"
    pending.consumed_at = now_utc
    pending.result_snapshot = result_snapshot
    await db.flush()

    return {"ok": True, **result_snapshot}


async def _tool_prepare_cancel(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: PrepareCancelInput,
) -> Dict[str, Any]:
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        return {
            "ok": False,
            "code": "CUSTOMER_NOT_VERIFIED",
            "message_for_ai": "No verified customer account matches this phone number.",
        }

    appt = await _get_owned_appointment(db, scope, customer.id, args.appointment_id)
    if not appt:
        return {
            "ok": False,
            "code": "BOOKING_NOT_FOUND_FOR_CUSTOMER",
            "message_for_ai": "I could not find that booking for your phone number at this branch.",
        }

    eval_res = await CancellationService.evaluate_cancellation(
        db=db,
        organization_id=scope.organization_id,
        appointment_id=appt.id,
        initiated_by="customer",
        preferred_resolution="wallet_credit",
    )
    if not eval_res.can_cancel:
        return {
            "ok": False,
            "code": "NOT_CANCELLABLE",
            "message_for_ai": f"This booking cannot be cancelled because its status is '{eval_res.appointment_status}'.",
        }

    now_utc = datetime.now(timezone.utc)
    first_svc = appt.services[0] if appt.services else None
    try:
        tz = ZoneInfo((appt.branch.timezone if appt.branch else None) or "Asia/Kolkata")
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")

    payload = {
        "appointment_id": str(appt.id),
        "service_name": first_svc.service.name if (first_svc and first_svc.service) else "Salon Service",
        "local_start": appt.start_at.astimezone(tz).strftime("%Y-%m-%d %I:%M %p"),
        "local_start_time": appt.start_at.astimezone(tz).strftime("%H:%M"),
        "outcome": eval_res.outcome,
        "credited_amount": str(eval_res.credited_amount),
        "refunded_amount": str(eval_res.refunded_amount),
        "forfeited_amount": str(eval_res.forfeited_amount),
        "explanation": eval_res.explanation,
    }

    pending = AIPendingAction(
        id=generate_uuid(),
        organization_id=scope.organization_id,
        branch_id=scope.branch_id,
        conversation_id=scope.conversation_id,
        customer_id=customer.id,
        action_type="cancel_booking",
        idempotency_key=f"prep:cancel:{generate_uuid()}",
        payload=payload,
        summary_hash=_compute_summary_hash(payload),
        status="pending",
        created_at_turn=scope.turn_count,
        expires_at=now_utc + timedelta(minutes=PENDING_ACTION_TTL_MINUTES),
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(pending)
    await db.flush()

    return {
        "ok": True,
        "confirmation_required": True,
        "confirmation_id": str(pending.id),
        "expires_in_minutes": PENDING_ACTION_TTL_MINUTES,
        **payload,
    }


async def _tool_cancel_booking(
    db: AsyncSession,
    scope: ToolExecutionScope,
    args: CancelBookingInput,
) -> Dict[str, Any]:
    pending, err_or_replay = await _resolve_pending_for_execution(
        db=db,
        scope=scope,
        confirmation_id=args.confirmation_id,
        expected_action_type="cancel_booking",
    )
    if err_or_replay:
        return err_or_replay

    assert pending is not None
    customer = await _resolve_verified_customer(db, scope)
    if not customer:
        return {"ok": False, "code": "CUSTOMER_NOT_VERIFIED", "message_for_ai": "Customer verification failed."}

    payload = dict(pending.payload or {})
    if str(args.appointment_id) != payload.get("appointment_id"):
        return {
            "ok": False,
            "code": "CONFIRMATION_MISMATCH",
            "message_for_ai": "Confirmation ID does not match this appointment.",
        }

    appt = await _get_owned_appointment(db, scope, customer.id, args.appointment_id)
    if not appt:
        return {"ok": False, "code": "BOOKING_NOT_FOUND_FOR_CUSTOMER", "message_for_ai": "Booking not found for customer."}

    try:
        rec = await CancellationService.process_cancellation(
            db=db,
            organization_id=scope.organization_id,
            appointment_id=appt.id,
            initiated_by="customer",
            reason=(args.reason or "Cancelled by customer via WhatsApp AI receptionist").strip(),
            preferred_resolution="wallet_credit",
            user=None,
        )
    except AppException as exc:
        return {"ok": False, "code": exc.code, "message_for_ai": exc.message}

    now_utc = datetime.now(timezone.utc)
    result_snapshot = {
        "confirmed_action": "cancel_booking",
        "appointment_id": str(rec.appointment_id),
        "service_name": payload.get("service_name"),
        "local_start": payload.get("local_start"),
        "local_start_time": payload.get("local_start_time"),
        "outcome": rec.outcome,
        "credited_amount": str(rec.credited_amount),
        "refunded_amount": str(rec.refunded_amount),
        "forfeited_amount": str(rec.forfeited_amount),
    }

    pending.status = "consumed"
    pending.consumed_at = now_utc
    pending.result_snapshot = result_snapshot
    await db.flush()

    return {"ok": True, **result_snapshot}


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
        "Query real available appointment slots with signed slot_tokens for a service and date (max 7 days ahead).",
    ),
    "get_branch_info": (
        GetBranchInfoInput,
        _tool_get_branch_info,
        "Fetch branch address, phone, operating hours, and upcoming closures.",
    ),
    "get_policy_text": (
        GetPolicyTextInput,
        _tool_get_policy_text,
        "Retrieve configured salon cancellation, reschedule, wallet, advance, or booking policy text.",
    ),
    "get_booking_details": (
        GetBookingDetailsInput,
        _tool_get_booking_details,
        "Read upcoming, past, or specific booking details strictly for the authenticated WhatsApp customer.",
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
        "Hand over the conversation to a human staff member for unsupported, medical, discount, or policy-exception requests.",
    ),
}

RECEPTIONIST_TOOLS: Dict[str, ToolSpec] = {
    **RECEPTIONIST_READ_ONLY_TOOLS,
    "prepare_booking": (
        PrepareBookingInput,
        _tool_prepare_booking,
        "Validate a slot_token, customer identity, live quote, and wallet credit; creates a confirmation_id to show before booking.",
    ),
    "create_booking": (
        CreateBookingInput,
        _tool_create_booking,
        "Execute a prepared booking ONLY after the customer explicitly confirmed in a subsequent message.",
    ),
    "prepare_reschedule": (
        PrepareRescheduleInput,
        _tool_prepare_reschedule,
        "Validate ownership, reschedule notice policy, new slot_token, and price difference; returns confirmation_id.",
    ),
    "reschedule_booking": (
        RescheduleBookingInput,
        _tool_reschedule_booking,
        "Execute a prepared reschedule ONLY after explicit customer confirmation.",
    ),
    "prepare_cancel": (
        PrepareCancelInput,
        _tool_prepare_cancel,
        "Preview dry-run cancellation outcome (wallet credit/refund/forfeit) and create confirmation_id.",
    ),
    "cancel_booking": (
        CancelBookingInput,
        _tool_cancel_booking,
        "Execute a prepared booking cancellation ONLY after explicit customer confirmation.",
    ),
}


def get_receptionist_tool_schemas() -> List[Dict[str, Any]]:
    """Exports OpenAI-compatible JSON schemas for all authorized receptionist tools."""
    schemas = []
    for name, (model_cls, _, desc) in RECEPTIONIST_TOOLS.items():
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
    timeout_seconds: float = 10.0,
) -> Dict[str, Any]:
    """
    Validates tool existence & Pydantic input schema, executes within time bound,
    and writes an immutable PII-safe AIActionLog record regardless of outcome.
    """
    start_ts = time.perf_counter()
    safe_raw_args = _sanitize_tool_args_for_log(tool_name, raw_args)
    spec = RECEPTIONIST_TOOLS.get(tool_name)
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
                arguments=safe_raw_args,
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
            "message_for_ai": f"Tool '{tool_name}' is not permitted for the receptionist.",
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
                arguments=safe_raw_args,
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

    safe_validated_args = _sanitize_tool_args_for_log(tool_name, validated.model_dump(mode="json"))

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
                arguments=safe_validated_args,
                result_summary={
                    "ok": bool(result.get("ok", True)),
                    "code": result.get("code"),
                    "confirmed_action": result.get("confirmed_action"),
                    "idempotent_replay": bool(result.get("idempotent_replay", False)),
                },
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
        logger.warning("Receptionist tool '%s' timed out after %.1fs", tool_name, timeout_seconds)
        try:
            await db.rollback()
        except Exception:
            pass
        try:
            db.add(
                AIActionLog(
                    id=generate_uuid(),
                    organization_id=scope.organization_id,
                    branch_id=scope.branch_id,
                    conversation_id=scope.conversation_id,
                    actor_kind="receptionist",
                    tool_name=tool_name,
                    arguments=safe_validated_args,
                    result_summary={"ok": False, "code": "TOOL_TIMEOUT"},
                    status="error",
                    latency_ms=elapsed,
                    llm_model=llm_model,
                    prompt_version=prompt_version,
                )
            )
            await db.flush()
        except Exception:
            pass
        return {
            "ok": False,
            "code": "TOOL_TIMEOUT",
            "message_for_ai": "Operational lookup timed out. Please apologize and escalate to staff.",
        }
    except Exception as exc:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        logger.exception("Receptionist tool '%s' failed: %s", tool_name, type(exc).__name__)
        try:
            await db.rollback()
        except Exception:
            pass
        try:
            db.add(
                AIActionLog(
                    id=generate_uuid(),
                    organization_id=scope.organization_id,
                    branch_id=scope.branch_id,
                    conversation_id=scope.conversation_id,
                    actor_kind="receptionist",
                    tool_name=tool_name,
                    arguments=safe_validated_args,
                    result_summary={"ok": False, "code": "TOOL_ERROR", "error_type": type(exc).__name__},
                    status="error",
                    latency_ms=elapsed,
                    llm_model=llm_model,
                    prompt_version=prompt_version,
                )
            )
            await db.flush()
        except Exception:
            pass
        return {
            "ok": False,
            "code": "TOOL_ERROR",
            "message_for_ai": "Unable to complete operational action safely right now.",
        }
