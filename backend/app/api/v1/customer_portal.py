"""Customer Portal Authentication, Profile, Wallet, Coupons & Live Booking Tracking Endpoints."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.deps import get_current_customer
from app.core.errors import AppException, NotFoundError
from app.core.security import (
    create_customer_access_token,
    hash_password,
    verify_password,
)
from app.db.base import generate_uuid
from app.db.session import get_db
from app.models.appointment import (
    Appointment,
    AppointmentService as DBAppointmentService,
    AppointmentStatusHistory,
)
from app.models.customer import Customer, CustomerPreference
from app.models.loyalty import LoyaltyAccount
from app.models.payment import Payment
from app.models.pricing import PricingRule
from app.models.tenancy import Branch, Organization
from app.schemas.auth import PasswordResetChallengeResponse
from app.schemas.customer import normalize_phone_e164
from app.schemas.customer_portal import (
    CustomerAuthResponse,
    CustomerBookingRecord,
    CustomerBookingServiceLine,
    CustomerBookingTimelineEvent,
    CustomerCouponItem,
    CustomerForgotPasswordRequest,
    CustomerLoginRequest,
    CustomerProfileResponse,
    CustomerProfileUpdateRequest,
    CustomerRegisterRequest,
    CustomerResetPasswordRequest,
    CustomerTrackingStep,
)
from app.schemas.wallet import WalletSummaryResponse
from app.services.password_reset_service import PasswordResetService
from app.services.wallet_service import WalletService

router = APIRouter(prefix="/public/customer", tags=["Customer Portal & Wallet"])

CUSTOMER_COOKIE_NAME = "salon360_customer_token"
CUSTOMER_TOKEN_TTL_SECONDS = 24 * 3600

STATUS_LABELS: Dict[str, str] = {
    "pending_payment": "Awaiting Advance Payment",
    "confirmed": "Confirmed",
    "checked_in": "Checked In at Salon",
    "in_service": "Service In Progress",
    "completed": "Completed",
    "cancelled": "Cancelled",
    "no_show": "No-Show",
}

TRACKING_PIPELINE = [
    ("booked", "Booking Requested"),
    ("confirmed", "Confirmed"),
    ("checked_in", "Checked In"),
    ("in_service", "In Service"),
    ("completed", "Completed"),
]

# Valid Argon2id dummy hash for timing-safe unknown-user verification
_DUMMY_ARGON2_HASH = hash_password("salon360-customer-timing-pad-not-valid")


def _set_customer_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=CUSTOMER_COOKIE_NAME,
        value=token,
        max_age=CUSTOMER_TOKEN_TTL_SECONDS,
        expires=CUSTOMER_TOKEN_TTL_SECONDS,
        path="/api/v1/public/customer",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN != "localhost" else None,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


def _clear_customer_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=CUSTOMER_COOKIE_NAME,
        path="/api/v1/public/customer",
        domain=settings.COOKIE_DOMAIN if settings.COOKIE_DOMAIN != "localhost" else None,
        secure=settings.COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


async def _resolve_organization_id(
    db: AsyncSession, branch_id: Optional[uuid.UUID] = None
) -> uuid.UUID:
    if branch_id:
        br_res = await db.execute(
            select(Branch).where(Branch.id == branch_id, Branch.is_active == True)
        )
        branch = br_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Branch '{branch_id}' not found.")
        return branch.organization_id

    org_res = await db.execute(
        select(Organization)
        .order_by(asc(Organization.created_at))
        .limit(1)
    )
    org = org_res.scalar_one_or_none()
    if not org:
        raise NotFoundError("No active salon organization configured.")
    return org.id


async def _build_customer_profile(
    db: AsyncSession, customer: Customer
) -> CustomerProfileResponse:
    wallet_balance = await WalletService.get_available_balance(
        db=db, organization_id=customer.organization_id, customer_id=customer.id
    )

    pref_res = await db.execute(
        select(CustomerPreference).where(CustomerPreference.customer_id == customer.id)
    )
    pref = pref_res.scalar_one_or_none()

    loy_res = await db.execute(
        select(LoyaltyAccount).where(
            LoyaltyAccount.organization_id == customer.organization_id,
            LoyaltyAccount.customer_id == customer.id,
        )
    )
    loyalty = loy_res.scalar_one_or_none()

    total_res = await db.execute(
        select(func.count(Appointment.id)).where(
            Appointment.organization_id == customer.organization_id,
            Appointment.customer_id == customer.id,
        )
    )
    total_bookings = int(total_res.scalar_one() or 0)

    now_utc = datetime.now(timezone.utc)
    upcoming_res = await db.execute(
        select(func.count(Appointment.id)).where(
            Appointment.organization_id == customer.organization_id,
            Appointment.customer_id == customer.id,
            Appointment.start_at >= now_utc,
            Appointment.status.in_(("pending_payment", "confirmed", "checked_in", "in_service")),
        )
    )
    upcoming_count = int(upcoming_res.scalar_one() or 0)

    return CustomerProfileResponse(
        id=customer.id,
        organization_id=customer.organization_id,
        full_name=customer.full_name,
        phone_e164=customer.phone_e164,
        email=customer.email,
        gender=customer.gender,
        date_of_birth=customer.date_of_birth,
        profile_image_url=customer.profile_image_url,
        referral_code=customer.referral_code,
        whatsapp_opt_in=True if customer.whatsapp_opt_in is None else bool(customer.whatsapp_opt_in),
        marketing_opt_in=bool(customer.marketing_opt_in),
        preferred_branch_id=customer.preferred_branch_id,
        allergies_sensitivities=pref.allergies_sensitivities if pref else None,
        is_sensitive=bool(pref.is_sensitive) if pref else False,
        wallet_balance=wallet_balance,
        loyalty_points=loyalty.points_balance if loyalty else 0,
        loyalty_tier=loyalty.tier if loyalty else "standard",
        total_bookings=total_bookings,
        upcoming_bookings_count=upcoming_count,
        created_at=customer.created_at,
    )


def _build_tracking_steps(
    appt: Appointment, history_rows: List[AppointmentStatusHistory]
) -> List[CustomerTrackingStep]:
    ts_by_status: Dict[str, datetime] = {}
    for h in sorted(history_rows, key=lambda x: x.created_at):
        if h.to_status not in ts_by_status:
            ts_by_status[h.to_status] = h.created_at

    if appt.status in ("cancelled", "no_show"):
        terminal_label = "Cancelled" if appt.status == "cancelled" else "No-Show"
        return [
            CustomerTrackingStep(
                key="booked",
                label="Booking Placed",
                completed=True,
                current=False,
                timestamp=appt.created_at,
            ),
            CustomerTrackingStep(
                key=appt.status,
                label=terminal_label,
                completed=True,
                current=True,
                timestamp=appt.cancelled_at or ts_by_status.get(appt.status) or appt.updated_at,
            ),
        ]

    stage_order = {
        "pending_payment": 0,
        "confirmed": 1,
        "checked_in": 2,
        "in_service": 3,
        "completed": 4,
    }
    current_idx = stage_order.get(appt.status, 0)

    steps: List[CustomerTrackingStep] = []
    for idx, (key, label) in enumerate(TRACKING_PIPELINE):
        effective_label = (
            "Awaiting Deposit" if (idx == 0 and appt.status == "pending_payment") else label
        )
        step_ts = None
        if idx == 0:
            step_ts = appt.created_at
        elif key == "completed":
            step_ts = appt.completed_at or ts_by_status.get("completed")
        else:
            step_ts = ts_by_status.get(key)
        steps.append(
            CustomerTrackingStep(
                key=key,
                label=effective_label,
                completed=idx <= current_idx,
                current=idx == current_idx,
                timestamp=step_ts,
            )
        )
    return steps


async def _serialize_booking(
    db: AsyncSession,
    appt: Appointment,
    latest_pay: Optional[Payment] = None,
    preload_payment: bool = False,
) -> CustomerBookingRecord:
    if not preload_payment:
        pay_res = await db.execute(
            select(Payment)
            .where(Payment.appointment_id == appt.id)
            .order_by(desc(Payment.created_at))
            .limit(1)
        )
        latest_pay = pay_res.scalar_one_or_none()

    history_rows = sorted(
        list(appt.status_history or []), key=lambda h: h.created_at
    )
    services = [
        CustomerBookingServiceLine(
            id=line.id,
            service_id=line.service_id,
            service_name=line.service.name if line.service else "Salon Service",
            staff_id=line.staff_id,
            staff_name=line.staff.display_name if line.staff else "Assigned Stylist",
            starts_at=line.starts_at,
            ends_at=line.ends_at,
            duration_min=line.duration_min,
            price=line.price,
            status=line.status,
        )
        for line in sorted(list(appt.services or []), key=lambda s: s.starts_at)
    ]

    return CustomerBookingRecord(
        id=appt.id,
        booking_reference=f"S360-{str(appt.id)[:8].upper()}",
        branch_id=appt.branch_id,
        branch_name=appt.branch.name if appt.branch else "Salon360 Studio",
        branch_address=appt.branch.address if appt.branch else None,
        branch_phone=appt.branch.phone if appt.branch else None,
        branch_timezone=(appt.branch.timezone if appt.branch else None) or "Asia/Kolkata",
        status=appt.status,
        status_label=STATUS_LABELS.get(appt.status, appt.status.replace("_", " ").title()),
        source=appt.source,
        start_at=appt.start_at,
        end_at=appt.end_at,
        subtotal=appt.subtotal,
        discount_total=appt.discount_total,
        surge_total=appt.surge_total,
        tax_total=appt.tax_total,
        grand_total=appt.grand_total,
        wallet_applied=appt.wallet_applied or Decimal("0.00"),
        advance_required=appt.advance_required,
        advance_paid=appt.advance_paid,
        balance_due=appt.balance_due,
        notes=appt.notes,
        cancel_reason=appt.cancel_reason,
        cancelled_at=appt.cancelled_at,
        completed_at=appt.completed_at,
        latest_payment_status=latest_pay.status if latest_pay else None,
        payment_url=(
            latest_pay.payment_url
            if (latest_pay and latest_pay.status in ("created", "pending") and appt.status == "pending_payment")
            else None
        ),
        calendar_ics_url=f"/api/v1/public/bookings/{appt.id}/calendar.ics",
        services=services,
        status_history=[
            CustomerBookingTimelineEvent(
                from_status=h.from_status,
                to_status=h.to_status,
                changed_by_type=h.changed_by_type,
                reason=h.reason,
                created_at=h.created_at,
            )
            for h in history_rows
        ],
        tracking_steps=_build_tracking_steps(appt, history_rows),
        created_at=appt.created_at,
    )


@router.post(
    "/register",
    response_model=CustomerAuthResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_customer_account(
    payload: CustomerRegisterRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Registers a customer portal account or claims an existing walk-in/guest customer record
    matching the same phone number (preserving existing wallet balance and booking history).
    """
    org_id = await _resolve_organization_id(db, payload.branch_id)
    now_utc = datetime.now(timezone.utc)

    existing_res = await db.execute(
        select(Customer).where(
            Customer.organization_id == org_id,
            Customer.phone_e164 == payload.phone,
            Customer.deleted_at.is_(None),
        )
    )
    customer = existing_res.scalar_one_or_none()

    if customer and customer.password_hash:
        raise AppException(
            code="ACCOUNT_ALREADY_EXISTS",
            message="An account with this phone number already exists. Please sign in instead.",
            status_code=status.HTTP_409_CONFLICT,
        )

    if payload.email:
        email_dup = (
            await db.execute(
                select(Customer).where(
                    Customer.organization_id == org_id,
                    func.lower(Customer.email) == payload.email.lower(),
                    Customer.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if email_dup and (not customer or email_dup.id != customer.id):
            raise AppException(
                code="EMAIL_ALREADY_USED",
                message="This email is already linked to another customer account.",
                status_code=status.HTTP_409_CONFLICT,
            )

    hashed_pw = hash_password(payload.password)

    if customer:
        customer.password_hash = hashed_pw
        if payload.full_name.strip():
            customer.full_name = payload.full_name.strip()
        if payload.email and not customer.email:
            customer.email = payload.email
        if payload.profile_image_url:
            customer.profile_image_url = payload.profile_image_url
        if payload.branch_id and not customer.preferred_branch_id:
            customer.preferred_branch_id = payload.branch_id
        if not customer.referral_code:
            customer.referral_code = f"REF-{str(customer.id)[:6].upper()}"
        customer.updated_at = now_utc
    else:
        new_id = generate_uuid()
        customer = Customer(
            id=new_id,
            organization_id=org_id,
            full_name=payload.full_name.strip(),
            phone_e164=payload.phone,
            email=payload.email,
            source="web",
            referral_code=f"REF-{str(new_id)[:6].upper()}",
            preferred_branch_id=payload.branch_id,
            password_hash=hashed_pw,
            profile_image_url=payload.profile_image_url,
            whatsapp_opt_in=True,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(customer)
        await db.flush()
        db.add(CustomerPreference(customer_id=customer.id, updated_at=now_utc))

    await db.commit()
    await db.refresh(customer)

    return await _issue_customer_auth_response(db, response, customer)


async def _find_customer_by_identifier(
    db: AsyncSession, org_id: uuid.UUID, identifier: str
) -> Optional[Customer]:
    """Resolves an active customer record by email address or E.164 phone number."""
    ident = identifier.strip()
    if "@" in ident:
        res = await db.execute(
            select(Customer)
            .where(
                Customer.organization_id == org_id,
                func.lower(Customer.email) == ident.lower(),
                Customer.deleted_at.is_(None),
            )
            .order_by(Customer.password_hash.is_(None), desc(Customer.updated_at))
            .limit(1)
        )
        return res.scalars().first()

    try:
        normalized_phone = normalize_phone_e164(ident)
    except Exception:
        normalized_phone = ident
    res = await db.execute(
        select(Customer)
        .where(
            Customer.organization_id == org_id,
            Customer.phone_e164 == normalized_phone,
            Customer.deleted_at.is_(None),
        )
        .order_by(Customer.password_hash.is_(None), desc(Customer.updated_at))
        .limit(1)
    )
    return res.scalars().first()


async def _issue_customer_auth_response(
    db: AsyncSession, response: Response, customer: Customer
) -> CustomerAuthResponse:
    token = create_customer_access_token(
        customer_id=str(customer.id),
        org_id=str(customer.organization_id),
        phone_e164=customer.phone_e164,
    )
    _set_customer_cookie(response, token)
    profile = await _build_customer_profile(db, customer)
    return CustomerAuthResponse(
        access_token=token,
        expires_in=CUSTOMER_TOKEN_TTL_SECONDS,
        customer=profile,
    )


@router.post("/login", response_model=CustomerAuthResponse)
async def login_customer_account(
    payload: CustomerLoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Authenticates a salon customer via phone number or email and password."""
    org_id = await _resolve_organization_id(db, payload.branch_id)
    customer = await _find_customer_by_identifier(db, org_id, payload.identifier)

    if not customer or not customer.password_hash:
        verify_password(payload.password, _DUMMY_ARGON2_HASH)
        if customer and not customer.password_hash:
            raise AppException(
                code="ACCOUNT_NOT_ACTIVATED",
                message="Your salon phone number exists from a prior visit, but no password is set yet. Please use 'Create Account' with your phone number to claim your profile and wallet.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        raise AppException(
            code="INVALID_CREDENTIALS",
            message="Invalid phone/email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if not verify_password(payload.password, customer.password_hash):
        raise AppException(
            code="INVALID_CREDENTIALS",
            message="Invalid phone/email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    return await _issue_customer_auth_response(db, response, customer)


@router.post("/forgot-password", response_model=PasswordResetChallengeResponse)
async def forgot_customer_password(
    payload: CustomerForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generates a 6-digit OTP reset challenge for a customer phone number or email."""
    org_id = await _resolve_organization_id(db, payload.branch_id)
    customer = await _find_customer_by_identifier(db, org_id, payload.identifier)

    challenge = await PasswordResetService.issue_challenge(
        subject_id=str(customer.id) if customer else None,
        org_id=str(customer.organization_id) if customer else str(org_id),
        token_type="customer_pw_reset",
        current_password_hash=customer.password_hash if customer else None,
        recipient_email=customer.email if customer else None,
        recipient_name=customer.full_name if customer else None,
    )
    return PasswordResetChallengeResponse(**challenge)


@router.post("/reset-password", response_model=CustomerAuthResponse)
async def reset_customer_password(
    payload: CustomerResetPasswordRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Verifies the OTP challenge, sets the new password, and signs the customer in."""
    sub, pw_fp, jti, exp_ts = PasswordResetService.verify_challenge(
        challenge_token=payload.challenge_token,
        otp=payload.otp,
        expected_token_type="customer_pw_reset",
    )
    try:
        customer_uuid = uuid.UUID(sub)
    except ValueError:
        raise AppException(
            code="INVALID_RESET_TOKEN",
            message="Invalid reset verification session.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    res = await db.execute(
        select(Customer).where(
            Customer.id == customer_uuid,
            Customer.deleted_at.is_(None),
        )
    )
    customer = res.scalar_one_or_none()
    if not customer:
        raise AppException(
            code="ACCOUNT_NOT_FOUND",
            message="Customer account could not be found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    PasswordResetService.assert_password_fingerprint(customer.password_hash, pw_fp)

    now_utc = datetime.now(timezone.utc)
    customer.password_hash = hash_password(payload.new_password)
    if not customer.referral_code:
        customer.referral_code = f"REF-{str(customer.id)[:6].upper()}"
    customer.updated_at = now_utc

    await db.commit()
    await db.refresh(customer)
    PasswordResetService.consume_jti(jti, exp_ts)

    return await _issue_customer_auth_response(db, response, customer)


@router.post("/logout")
async def logout_customer_account(response: Response) -> dict:
    _clear_customer_cookie(response)
    return {"status": "logged_out"}


@router.get("/me", response_model=CustomerProfileResponse)
async def get_customer_profile(
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Returns the signed-in customer's profile, avatar, wallet balance, loyalty, and booking counts."""
    return await _build_customer_profile(db, customer)


@router.patch("/me", response_model=CustomerProfileResponse)
async def update_customer_profile(
    payload: CustomerProfileUpdateRequest,
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Updates customer profile info, uploaded profile image, and salon preferences."""
    now_utc = datetime.now(timezone.utc)
    fields = payload.model_fields_set

    if "full_name" in fields and payload.full_name:
        customer.full_name = payload.full_name.strip()
    if "email" in fields:
        if payload.email:
            email_dup = (
                await db.execute(
                    select(Customer).where(
                        Customer.organization_id == customer.organization_id,
                        func.lower(Customer.email) == payload.email.lower(),
                        Customer.id != customer.id,
                        Customer.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if email_dup:
                raise AppException(
                    code="EMAIL_ALREADY_USED",
                    message="This email is already associated with another customer account.",
                    status_code=status.HTTP_409_CONFLICT,
                )
        customer.email = payload.email
    if "gender" in fields:
        customer.gender = payload.gender
    if "date_of_birth" in fields:
        customer.date_of_birth = payload.date_of_birth
    if "profile_image_url" in fields:
        customer.profile_image_url = payload.profile_image_url
    if "whatsapp_opt_in" in fields and payload.whatsapp_opt_in is not None:
        customer.whatsapp_opt_in = payload.whatsapp_opt_in
    if "marketing_opt_in" in fields and payload.marketing_opt_in is not None:
        customer.marketing_opt_in = payload.marketing_opt_in
        if payload.marketing_opt_in:
            customer.marketing_opt_in_at = now_utc
        else:
            customer.marketing_opt_out_at = now_utc
    if "preferred_branch_id" in fields:
        customer.preferred_branch_id = payload.preferred_branch_id

    customer.updated_at = now_utc

    if "allergies_sensitivities" in fields or "is_sensitive" in fields:
        pref_res = await db.execute(
            select(CustomerPreference).where(CustomerPreference.customer_id == customer.id)
        )
        pref = pref_res.scalar_one_or_none()
        if not pref:
            pref = CustomerPreference(customer_id=customer.id, updated_at=now_utc)
            db.add(pref)
        if "allergies_sensitivities" in fields:
            pref.allergies_sensitivities = payload.allergies_sensitivities
        if "is_sensitive" in fields and payload.is_sensitive is not None:
            pref.is_sensitive = payload.is_sensitive
        pref.updated_at = now_utc

    await db.commit()
    await db.refresh(customer)
    return await _build_customer_profile(db, customer)


@router.get("/wallet", response_model=WalletSummaryResponse)
async def get_customer_portal_wallet(
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Returns signed-in customer's spendable wallet balance, credit lots, and transaction history."""
    return await WalletService.get_wallet_summary(
        db=db,
        organization_id=customer.organization_id,
        customer_id=customer.id,
    )


@router.get("/coupons", response_model=List[CustomerCouponItem])
async def list_customer_available_coupons(
    branch_id: Optional[uuid.UUID] = Query(None),
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Lists active promotional coupon codes available for the signed-in customer's organization/branch."""
    today_d = date.today()
    conditions = [
        PricingRule.organization_id == customer.organization_id,
        PricingRule.is_active.is_(True),
        PricingRule.rule_type == "promotional",
        or_(PricingRule.valid_from.is_(None), PricingRule.valid_from <= today_d),
        or_(PricingRule.valid_to.is_(None), PricingRule.valid_to >= today_d),
    ]
    if branch_id:
        conditions.append(
            or_(PricingRule.branch_id.is_(None), PricingRule.branch_id == branch_id)
        )

    rows = (
        await db.execute(
            select(PricingRule)
            .where(*conditions)
            .order_by(desc(PricingRule.priority), desc(PricingRule.created_at))
        )
    ).scalars().all()

    items: List[CustomerCouponItem] = []
    for r in rows:
        code = str((r.conditions or {}).get("promo_code") or "").strip().upper()
        if not code:
            continue
        items.append(
            CustomerCouponItem(
                id=r.id,
                code=code,
                name=r.name,
                description=r.description,
                adjustment_type=r.adjustment_type,
                adjustment_value=r.adjustment_value,
                max_adjustment=r.max_adjustment,
                valid_from=r.valid_from,
                valid_to=r.valid_to,
                branch_id=r.branch_id,
            )
        )
    return items


@router.get("/bookings", response_model=List[CustomerBookingRecord])
async def list_customer_bookings(
    limit: int = Query(50, ge=1, le=100),
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Lists all previous and upcoming appointments for the signed-in customer with tracking steps."""
    res = await db.execute(
        select(Appointment)
        .options(
            selectinload(Appointment.branch),
            selectinload(Appointment.services).selectinload(DBAppointmentService.service),
            selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
            selectinload(Appointment.status_history),
        )
        .where(
            Appointment.organization_id == customer.organization_id,
            Appointment.customer_id == customer.id,
        )
        .order_by(desc(Appointment.start_at))
        .limit(limit)
    )
    appointments = res.scalars().all()
    if not appointments:
        return []

    # Batch load latest payment per appointment in 1 query (eliminates N+1 round-trips)
    appt_ids = [a.id for a in appointments]
    pay_rows = (
        await db.execute(
            select(Payment)
            .where(Payment.appointment_id.in_(appt_ids))
            .order_by(desc(Payment.created_at))
        )
    ).scalars().all()
    latest_pay_map: Dict[uuid.UUID, Payment] = {}
    for p in pay_rows:
        if p.appointment_id and p.appointment_id not in latest_pay_map:
            latest_pay_map[p.appointment_id] = p

    return [
        await _serialize_booking(db, appt, latest_pay=latest_pay_map.get(appt.id), preload_payment=True)
        for appt in appointments
    ]


@router.get("/bookings/{appointment_id}", response_model=CustomerBookingRecord)
async def get_customer_booking_detail(
    appointment_id: uuid.UUID,
    customer: Customer = Depends(get_current_customer),
    db: AsyncSession = Depends(get_db),
):
    """Returns detailed booking status tracking for a single customer appointment."""
    res = await db.execute(
        select(Appointment)
        .options(
            selectinload(Appointment.branch),
            selectinload(Appointment.services).selectinload(DBAppointmentService.service),
            selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
            selectinload(Appointment.status_history),
        )
        .where(
            Appointment.id == appointment_id,
            Appointment.organization_id == customer.organization_id,
            Appointment.customer_id == customer.id,
        )
    )
    appt = res.scalar_one_or_none()
    if not appt:
        raise NotFoundError(f"Booking '{appointment_id}' not found.")
    return await _serialize_booking(db, appt)
