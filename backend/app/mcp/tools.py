"""Salon360 Custom MCP Tool Definitions & Service-Layer Adapters."""

from dataclasses import dataclass
from datetime import date as date_type, datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppException, NotFoundError
from app.mcp.auth import MCPContext, build_mcp_service_user
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.customer import Customer
from app.models.payment import Payment
from app.models.tenancy import Branch
from app.schemas.appointment import AppointmentReschedule
from app.schemas.availability import SlotHoldCreate
from app.schemas.public_booking import PublicBookingCreate, PublicBookingServiceItem
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.cancellation_service import CancellationService
from app.services.catalog_service import CatalogService
from app.services.payment.payment_service import PaymentService
from app.services.public_booking_service import PublicBookingService
from app.services.staff_service import StaffManagementService


class _StrictMCPInput(BaseModel):
    """Rejects undeclared fields such as injected organization_id or customer_id."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Input Schemas (5 Read-Only + 7 Mutation)
# ---------------------------------------------------------------------------


class GetBranchesInput(_StrictMCPInput):
    active_only: bool = True


class GetServicesInput(_StrictMCPInput):
    branch_id: Optional[uuid.UUID] = None
    category_name: Optional[str] = Field(default=None, max_length=100)


class GetStylistsInput(_StrictMCPInput):
    branch_id: Optional[uuid.UUID] = None
    service_id: Optional[uuid.UUID] = None


class CheckAvailabilityInput(_StrictMCPInput):
    branch_id: Optional[uuid.UUID] = None
    date: date_type
    service_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=5)
    staff_id: Optional[uuid.UUID] = None


class GetCustomerBookingsInput(_StrictMCPInput):
    status: Optional[str] = Field(default=None, max_length=40)
    limit: int = Field(default=10, ge=1, le=25)


class HoldSlotInput(_StrictMCPInput):
    branch_id: Optional[uuid.UUID] = None
    service_id: uuid.UUID
    staff_id: uuid.UUID
    starts_at: datetime
    hold_duration_minutes: int = Field(default=10, ge=2, le=20)
    replace_hold_id: Optional[uuid.UUID] = None


class ReleaseSlotInput(_StrictMCPInput):
    hold_id: uuid.UUID


class CreatePaymentLinkInput(_StrictMCPInput):
    appointment_id: uuid.UUID
    callback_url: Optional[str] = Field(default=None, max_length=500)
    expire_minutes: int = Field(default=15, ge=5, le=60)
    idempotency_key: Optional[str] = Field(default=None, max_length=100)


class VerifyPaymentInput(_StrictMCPInput):
    payment_id: uuid.UUID


class ConfirmBookingInput(_StrictMCPInput):
    branch_id: Optional[uuid.UUID] = None
    full_name: str = Field(..., min_length=2, max_length=150)
    email: Optional[str] = Field(default=None, max_length=255)
    service_id: uuid.UUID
    staff_id: Optional[uuid.UUID] = None
    starts_at: datetime
    hold_id: Optional[uuid.UUID] = None
    notes: Optional[str] = Field(default=None, max_length=1000)
    use_wallet: bool = False
    promo_code: Optional[str] = Field(default=None, max_length=32)
    idempotency_key: str = Field(..., min_length=4, max_length=100)


class RescheduleBookingInput(_StrictMCPInput):
    appointment_id: uuid.UUID
    new_starts_at: datetime
    new_staff_id: Optional[uuid.UUID] = None
    reason: Optional[str] = Field(default=None, max_length=500)


class CancelBookingInput(_StrictMCPInput):
    appointment_id: uuid.UUID
    reason: str = Field(default="Cancelled via WhatsApp AI receptionist", min_length=2, max_length=500)
    preferred_resolution: str = Field(default="wallet_credit", pattern="^(wallet_credit|refund)$")


# ---------------------------------------------------------------------------
# Security & Scope Helpers
# ---------------------------------------------------------------------------


async def _resolve_scoped_branch_id(
    db: AsyncSession,
    ctx: MCPContext,
    requested_branch_id: Optional[uuid.UUID],
) -> uuid.UUID:
    """Enforces branch isolation: a branch-scoped context cannot cross to another branch."""
    if ctx.branch_id is not None:
        if requested_branch_id is not None and requested_branch_id != ctx.branch_id:
            raise AppException(
                code="MCP_BRANCH_FORBIDDEN",
                message="Cross-branch access denied for this conversation context.",
                status_code=403,
            )
        return ctx.branch_id

    if requested_branch_id is None:
        raise AppException(
            code="MCP_BRANCH_REQUIRED",
            message="branch_id is required when no branch is bound to the conversation context.",
            status_code=400,
        )

    br_res = await db.execute(
        select(Branch).where(
            Branch.id == requested_branch_id,
            Branch.organization_id == ctx.organization_id,
            Branch.is_active.is_(True),
            Branch.deleted_at.is_(None),
        )
    )
    if not br_res.scalar_one_or_none():
        raise NotFoundError(f"Branch '{requested_branch_id}' not found in organization.")
    return requested_branch_id


async def _resolve_trusted_customer(db: AsyncSession, ctx: MCPContext) -> Customer:
    """Resolves the verified Customer record strictly from trusted conversation context."""
    if ctx.customer_id is not None:
        res = await db.execute(
            select(Customer).where(
                Customer.id == ctx.customer_id,
                Customer.organization_id == ctx.organization_id,
                Customer.deleted_at.is_(None),
            )
        )
        cust = res.scalar_one_or_none()
        if cust:
            return cust

    if ctx.customer_phone:
        res = await db.execute(
            select(Customer).where(
                Customer.organization_id == ctx.organization_id,
                Customer.phone_e164 == ctx.customer_phone,
                Customer.deleted_at.is_(None),
            )
        )
        cust = res.scalar_one_or_none()
        if cust:
            return cust

    raise AppException(
        code="MCP_CUSTOMER_UNVERIFIED",
        message="Trusted customer identity could not be resolved from conversation context.",
        status_code=403,
    )


async def _get_owned_appointment(
    db: AsyncSession,
    ctx: MCPContext,
    appointment_id: uuid.UUID,
) -> Appointment:
    """Fetches an appointment and verifies it belongs to the trusted customer and org/branch."""
    customer = await _resolve_trusted_customer(db, ctx)
    res = await db.execute(
        select(Appointment)
        .options(selectinload(Appointment.services))
        .where(
            Appointment.id == appointment_id,
            Appointment.organization_id == ctx.organization_id,
        )
    )
    appt = res.scalar_one_or_none()
    if not appt:
        raise NotFoundError(f"Appointment '{appointment_id}' not found.")
    if appt.customer_id != customer.id:
        raise AppException(
            code="MCP_APPOINTMENT_FORBIDDEN",
            message="Appointment does not belong to the authenticated conversation customer.",
            status_code=403,
        )
    if ctx.branch_id is not None and appt.branch_id != ctx.branch_id:
        raise AppException(
            code="MCP_BRANCH_FORBIDDEN",
            message="Appointment belongs to a different branch.",
            status_code=403,
        )
    return appt


# ---------------------------------------------------------------------------
# Tool Handlers (All Delegate to Existing Services)
# ---------------------------------------------------------------------------


async def tool_get_branches(db: AsyncSession, ctx: MCPContext, args: GetBranchesInput) -> Dict[str, Any]:
    stmt = select(Branch).where(
        Branch.organization_id == ctx.organization_id,
        Branch.deleted_at.is_(None),
    )
    if args.active_only:
        stmt = stmt.where(Branch.is_active.is_(True))
    if ctx.branch_id is not None:
        stmt = stmt.where(Branch.id == ctx.branch_id)
    stmt = stmt.order_by(Branch.name.asc())
    branches = list((await db.execute(stmt)).scalars().all())
    return {
        "branches": [
            {
                "id": str(b.id),
                "name": b.name,
                "code": b.code,
                "city": b.city,
                "address": b.address,
                "phone": b.phone,
                "timezone": b.timezone,
            }
            for b in branches
        ]
    }


async def tool_get_services(db: AsyncSession, ctx: MCPContext, args: GetServicesInput) -> Dict[str, Any]:
    branch_id = await _resolve_scoped_branch_id(db, ctx, args.branch_id)
    catalog = await CatalogService.get_public_catalog(db=db, branch_identifier=str(branch_id))
    categories = []
    filter_cat = (args.category_name or "").strip().lower()
    for cat in catalog.categories:
        if filter_cat and filter_cat not in (cat.name or "").lower():
            continue
        categories.append(
            {
                "category_id": str(cat.category_id),
                "category_name": cat.name,
                "services": [
                    {
                        "service_id": str(s.service_id),
                        "branch_service_id": str(s.branch_service_id),
                        "name": s.name,
                        "duration_min": s.duration_min,
                        "price": str(s.base_price),
                        "advance_type": s.advance_type,
                        "advance_value": str(s.advance_value),
                    }
                    for s in cat.services
                ],
            }
        )
    return {"branch_id": str(branch_id), "categories": categories}


async def tool_get_stylists(db: AsyncSession, ctx: MCPContext, args: GetStylistsInput) -> Dict[str, Any]:
    branch_id = await _resolve_scoped_branch_id(db, ctx, args.branch_id)
    branch_service_id: Optional[uuid.UUID] = None
    if args.service_id is not None:
        catalog = await CatalogService.get_public_catalog(db=db, branch_identifier=str(branch_id))
        for cat in catalog.categories:
            for svc in cat.services:
                if svc.service_id == args.service_id:
                    branch_service_id = svc.branch_service_id
                    break
            if branch_service_id:
                break
        if not branch_service_id:
            raise NotFoundError(f"Service '{args.service_id}' is not offered at branch '{branch_id}'.")

    staff_list = await StaffManagementService.get_public_staff(
        db=db,
        branch_identifier=str(branch_id),
        branch_service_id=branch_service_id,
    )
    return {
        "branch_id": str(branch_id),
        "stylists": [
            {
                "staff_id": str(st.staff_id),
                "display_name": st.display_name,
                "designation": st.designation,
                "bio": st.bio,
            }
            for st in staff_list
        ],
    }


async def tool_check_availability(
    db: AsyncSession, ctx: MCPContext, args: CheckAvailabilityInput
) -> Dict[str, Any]:
    branch_id = await _resolve_scoped_branch_id(db, ctx, args.branch_id)
    avail = await AvailabilityService.get_day_availability(
        db=db,
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        service_id=args.service_ids[0],
        target_date=args.date,
        staff_id=args.staff_id,
    )
    return {
        "branch_id": str(branch_id),
        "date": str(avail.date),
        "timezone": avail.timezone,
        "is_open": avail.is_open,
        "closed_reason": avail.closed_reason,
        "slots": [
            {
                "starts_at": slot.start_at.isoformat(),
                "ends_at": slot.end_at.isoformat(),
                "local_time": slot.local_start_time,
                "staff_id": str(slot.staff_id),
                "staff_name": slot.staff_name,
                "duration_min": slot.duration_min,
                "price": str(slot.price),
            }
            for slot in avail.slots
        ],
    }


async def tool_get_customer_bookings(
    db: AsyncSession, ctx: MCPContext, args: GetCustomerBookingsInput
) -> Dict[str, Any]:
    customer = await _resolve_trusted_customer(db, ctx)
    stmt = (
        select(Appointment)
        .options(selectinload(Appointment.services))
        .where(
            Appointment.organization_id == ctx.organization_id,
            Appointment.customer_id == customer.id,
        )
        .order_by(desc(Appointment.start_at))
        .limit(args.limit)
    )
    if ctx.branch_id is not None:
        stmt = stmt.where(Appointment.branch_id == ctx.branch_id)
    if args.status:
        stmt = stmt.where(Appointment.status == args.status)
    rows = list((await db.execute(stmt)).scalars().all())
    return {
        "customer_id": str(customer.id),
        "bookings": [
            {
                "appointment_id": str(a.id),
                "branch_id": str(a.branch_id),
                "status": a.status,
                "payment_status": a.payment_status,
                "starts_at": a.start_at.isoformat(),
                "ends_at": a.end_at.isoformat(),
                "grand_total": str(a.grand_total),
                "balance_due": str(a.balance_due),
                "services": [
                    {
                        "service_id": str(s.service_id),
                        "staff_id": str(s.staff_id),
                        "starts_at": s.starts_at.isoformat(),
                        "ends_at": s.ends_at.isoformat(),
                    }
                    for s in (a.services or [])
                ],
            }
            for a in rows
        ],
    }


async def tool_hold_slot(db: AsyncSession, ctx: MCPContext, args: HoldSlotInput) -> Dict[str, Any]:
    branch_id = await _resolve_scoped_branch_id(db, ctx, args.branch_id)
    hold = await BookingService.create_slot_hold(
        db=db,
        organization_id=ctx.organization_id,
        data=SlotHoldCreate(
            branch_id=branch_id,
            service_id=args.service_id,
            staff_id=args.staff_id,
            starts_at=args.starts_at,
            hold_duration_minutes=args.hold_duration_minutes,
            replace_hold_id=args.replace_hold_id,
        ),
    )
    return {
        "hold_id": str(hold.hold_id),
        "branch_id": str(branch_id),
        "staff_id": str(hold.staff_id),
        "starts_at": hold.starts_at.isoformat(),
        "ends_at": hold.ends_at.isoformat(),
        "expires_at": hold.expires_at.isoformat(),
        "status": hold.status,
    }


async def tool_release_slot(db: AsyncSession, ctx: MCPContext, args: ReleaseSlotInput) -> Dict[str, Any]:
    if ctx.branch_id is not None:
        hold_res = await db.execute(
            select(DBAppointmentService)
            .where(DBAppointmentService.id == args.hold_id)
        )
        hold_row = hold_res.scalar_one_or_none()
        if hold_row and hold_row.appointment_id is not None:
            raise AppException(
                code="MCP_HOLD_ALREADY_BOOKED",
                message="Cannot release a slot already bound to an appointment.",
                status_code=409,
            )
    released = await BookingService.release_slot_hold(db=db, hold_id=args.hold_id)
    return {"hold_id": str(args.hold_id), "released": released}


async def tool_create_payment_link(
    db: AsyncSession, ctx: MCPContext, args: CreatePaymentLinkInput
) -> Dict[str, Any]:
    appt = await _get_owned_appointment(db, ctx, args.appointment_id)
    service_user = build_mcp_service_user(ctx, branch_id=appt.branch_id)
    payment = await PaymentService.create_advance_payment_link(
        db=db,
        organization_id=ctx.organization_id,
        appointment_id=appt.id,
        callback_url=args.callback_url,
        expire_minutes=args.expire_minutes,
        idempotency_key=args.idempotency_key,
        user=service_user,
    )
    return {
        "payment_id": str(payment.id),
        "appointment_id": str(payment.appointment_id),
        "status": payment.status,
        "amount": str(payment.amount),
        "gateway": payment.gateway,
        "gateway_payment_url": payment.gateway_payment_url,
        "expires_at": payment.expires_at.isoformat() if payment.expires_at else None,
    }


async def tool_verify_payment(db: AsyncSession, ctx: MCPContext, args: VerifyPaymentInput) -> Dict[str, Any]:
    customer = await _resolve_trusted_customer(db, ctx)
    pay_res = await db.execute(
        select(Payment).where(
            Payment.id == args.payment_id,
            Payment.organization_id == ctx.organization_id,
        )
    )
    pay = pay_res.scalar_one_or_none()
    if not pay:
        raise NotFoundError(f"Payment '{args.payment_id}' not found.")
    if pay.customer_id and pay.customer_id != customer.id:
        raise AppException(
            code="MCP_PAYMENT_FORBIDDEN",
            message="Payment does not belong to the authenticated conversation customer.",
            status_code=403,
        )
    if ctx.branch_id is not None and pay.branch_id != ctx.branch_id:
        raise AppException(
            code="MCP_BRANCH_FORBIDDEN",
            message="Payment belongs to a different branch.",
            status_code=403,
        )

    result = await PaymentService.verify_payment_with_gateway(
        db=db,
        organization_id=ctx.organization_id,
        payment_id=args.payment_id,
    )
    verified_pay = result["payment"]
    return {
        "payment_id": str(verified_pay.id),
        "appointment_id": str(verified_pay.appointment_id),
        "status": verified_pay.status,
        "sync_status": result.get("sync_status"),
        "amount": str(verified_pay.amount),
        "gateway": verified_pay.gateway,
    }


async def tool_confirm_booking(db: AsyncSession, ctx: MCPContext, args: ConfirmBookingInput) -> Dict[str, Any]:
    branch_id = await _resolve_scoped_branch_id(db, ctx, args.branch_id)
    phone = ctx.customer_phone
    if not phone:
        customer = await _resolve_trusted_customer(db, ctx)
        phone = customer.phone_e164
    if not phone:
        raise AppException(
            code="MCP_CUSTOMER_PHONE_REQUIRED",
            message="Trusted customer phone is required to confirm a booking.",
            status_code=400,
        )

    booking = await PublicBookingService.create_booking(
        db=db,
        data=PublicBookingCreate(
            branch_id=branch_id,
            full_name=args.full_name,
            phone=phone,
            email=args.email,
            services=[
                PublicBookingServiceItem(
                    service_id=args.service_id,
                    staff_id=args.staff_id,
                    starts_at=args.starts_at,
                )
            ],
            notes=args.notes,
            whatsapp_opt_in=True,
            use_wallet=args.use_wallet,
            promo_code=args.promo_code,
            hold_id=args.hold_id,
            idempotency_key=args.idempotency_key,
        ),
    )
    return booking.model_dump(mode="json")


async def tool_reschedule_booking(
    db: AsyncSession, ctx: MCPContext, args: RescheduleBookingInput
) -> Dict[str, Any]:
    appt = await _get_owned_appointment(db, ctx, args.appointment_id)
    service_user = build_mcp_service_user(ctx, branch_id=appt.branch_id)
    updated = await BookingService.reschedule_appointment(
        db=db,
        organization_id=ctx.organization_id,
        appointment_id=appt.id,
        data=AppointmentReschedule(
            new_starts_at=args.new_starts_at,
            new_staff_id=args.new_staff_id,
            reason=args.reason,
        ),
        user=service_user,
    )
    return updated.model_dump(mode="json")


async def tool_cancel_booking(db: AsyncSession, ctx: MCPContext, args: CancelBookingInput) -> Dict[str, Any]:
    appt = await _get_owned_appointment(db, ctx, args.appointment_id)
    service_user = build_mcp_service_user(ctx, branch_id=appt.branch_id)
    record = await CancellationService.process_cancellation(
        db=db,
        organization_id=ctx.organization_id,
        appointment_id=appt.id,
        initiated_by="customer",
        reason=args.reason,
        preferred_resolution=args.preferred_resolution,
        user=service_user,
        as_of=datetime.now(timezone.utc),
    )
    return record.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Tool Registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[AsyncSession, MCPContext, Any], Awaitable[Dict[str, Any]]]
    read_only: bool = True


MCP_TOOL_REGISTRY: Dict[str, MCPToolSpec] = {
    "get_branches": MCPToolSpec(
        name="get_branches",
        description="List active Salon360 branches accessible to the current conversation scope.",
        input_model=GetBranchesInput,
        handler=tool_get_branches,
        read_only=True,
    ),
    "get_services": MCPToolSpec(
        name="get_services",
        description="List active salon services, durations, and prices for a branch.",
        input_model=GetServicesInput,
        handler=tool_get_services,
        read_only=True,
    ),
    "get_stylists": MCPToolSpec(
        name="get_stylists",
        description="List active bookable stylists for a branch, optionally filtered by service capability.",
        input_model=GetStylistsInput,
        handler=tool_get_stylists,
        read_only=True,
    ),
    "check_availability": MCPToolSpec(
        name="check_availability",
        description="Check real-time bookable appointment slots using the Salon360 availability engine.",
        input_model=CheckAvailabilityInput,
        handler=tool_check_availability,
        read_only=True,
    ),
    "get_customer_bookings": MCPToolSpec(
        name="get_customer_bookings",
        description="Retrieve appointments belonging strictly to the authenticated conversation customer.",
        input_model=GetCustomerBookingsInput,
        handler=tool_get_customer_bookings,
        read_only=True,
    ),
    "hold_slot": MCPToolSpec(
        name="hold_slot",
        description="Place a temporary concurrency-protected hold on a staff time slot.",
        input_model=HoldSlotInput,
        handler=tool_hold_slot,
        read_only=False,
    ),
    "release_slot": MCPToolSpec(
        name="release_slot",
        description="Release a previously held time slot immediately.",
        input_model=ReleaseSlotInput,
        handler=tool_release_slot,
        read_only=False,
    ),
    "create_payment_link": MCPToolSpec(
        name="create_payment_link",
        description="Create or retrieve an idempotent advance payment link for an owned appointment.",
        input_model=CreatePaymentLinkInput,
        handler=tool_create_payment_link,
        read_only=False,
    ),
    "verify_payment": MCPToolSpec(
        name="verify_payment",
        description="Verify payment settlement directly against the authoritative payment gateway.",
        input_model=VerifyPaymentInput,
        handler=tool_verify_payment,
        read_only=False,
    ),
    "confirm_booking": MCPToolSpec(
        name="confirm_booking",
        description="Create or return an idempotent customer appointment using the Salon360 booking engine.",
        input_model=ConfirmBookingInput,
        handler=tool_confirm_booking,
        read_only=False,
    ),
    "reschedule_booking": MCPToolSpec(
        name="reschedule_booking",
        description="Atomically reschedule an owned appointment to a new start time or stylist.",
        input_model=RescheduleBookingInput,
        handler=tool_reschedule_booking,
        read_only=False,
    ),
    "cancel_booking": MCPToolSpec(
        name="cancel_booking",
        description="Cancel an owned appointment according to branch cancellation policy and wallet/refund rules.",
        input_model=CancelBookingInput,
        handler=tool_cancel_booking,
        read_only=False,
    ),
}
