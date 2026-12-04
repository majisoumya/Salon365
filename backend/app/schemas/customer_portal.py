"""Pydantic Schemas for Customer Portal Auth, Profile, Wallet Coupons & Booking Tracking."""

from datetime import date, datetime
from decimal import Decimal
import re
from typing import List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.customer import normalize_phone_e164


class CustomerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    phone: str = Field(..., min_length=7, max_length=30)
    email: Optional[str] = Field(None, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    branch_id: Optional[uuid.UUID] = None
    profile_image_url: Optional[str] = Field(None, max_length=700000)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_phone_e164(v)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        cleaned = v.strip().lower()
        if not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", cleaned):
            raise ValueError("Invalid email format.")
        return cleaned

    @field_validator("profile_image_url")
    @classmethod
    def validate_avatar(cls, v: Optional[str]) -> Optional[str]:
        return _validate_profile_image_url(v)


class CustomerLoginRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=255, description="Phone number or email address")
    password: str = Field(..., min_length=1, max_length=128)
    branch_id: Optional[uuid.UUID] = None


class CustomerForgotPasswordRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=255, description="Phone number or email address")
    branch_id: Optional[uuid.UUID] = None


class CustomerResetPasswordRequest(BaseModel):
    challenge_token: str = Field(..., min_length=10)
    otp: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(..., min_length=6, max_length=128)


def _validate_profile_image_url(v: Optional[str]) -> Optional[str]:
    if not v or not v.strip():
        return None
    cleaned = v.strip()
    if cleaned.startswith(("https://", "http://", "/images/")):
        return cleaned
    if re.match(r"^data:image/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+$", cleaned):
        if len(cleaned) > 700000:
            raise ValueError("Uploaded profile image is too large (max ~500 KB).")
        return cleaned
    raise ValueError("Profile image must be a valid HTTP(S) URL, local image path, or PNG/JPEG/WEBP image upload.")


class CustomerProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=150)
    email: Optional[str] = Field(None, max_length=255)
    gender: Optional[str] = Field(None, max_length=20)
    date_of_birth: Optional[date] = None
    profile_image_url: Optional[str] = Field(None, max_length=700000)
    whatsapp_opt_in: Optional[bool] = None
    marketing_opt_in: Optional[bool] = None
    preferred_branch_id: Optional[uuid.UUID] = None
    allergies_sensitivities: Optional[str] = Field(None, max_length=500)
    is_sensitive: Optional[bool] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        cleaned = v.strip().lower()
        if not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", cleaned):
            raise ValueError("Invalid email format.")
        return cleaned

    @field_validator("profile_image_url")
    @classmethod
    def validate_avatar(cls, v: Optional[str]) -> Optional[str]:
        return _validate_profile_image_url(v)


class CustomerProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    full_name: str
    phone_e164: str
    email: Optional[str] = None
    gender: Optional[str] = None
    date_of_birth: Optional[date] = None
    profile_image_url: Optional[str] = None
    referral_code: Optional[str] = None
    whatsapp_opt_in: bool = True
    marketing_opt_in: bool = False
    preferred_branch_id: Optional[uuid.UUID] = None
    allergies_sensitivities: Optional[str] = None
    is_sensitive: bool = False
    wallet_balance: Decimal = Decimal("0.00")
    loyalty_points: int = 0
    loyalty_tier: str = "standard"
    total_bookings: int = 0
    upcoming_bookings_count: int = 0
    created_at: datetime


class CustomerAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    customer: CustomerProfileResponse


class CustomerCouponItem(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: Optional[str] = None
    adjustment_type: str
    adjustment_value: Decimal
    max_adjustment: Optional[Decimal] = None
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    branch_id: Optional[uuid.UUID] = None


class CustomerBookingServiceLine(BaseModel):
    id: uuid.UUID
    service_id: uuid.UUID
    service_name: str
    staff_id: uuid.UUID
    staff_name: str
    starts_at: datetime
    ends_at: datetime
    duration_min: int
    price: Decimal
    status: str


class CustomerBookingTimelineEvent(BaseModel):
    from_status: Optional[str] = None
    to_status: str
    changed_by_type: str
    reason: Optional[str] = None
    created_at: datetime


class CustomerTrackingStep(BaseModel):
    key: str
    label: str
    completed: bool
    current: bool
    timestamp: Optional[datetime] = None


class CustomerBookingRecord(BaseModel):
    id: uuid.UUID
    booking_reference: str
    branch_id: uuid.UUID
    branch_name: str
    branch_address: Optional[str] = None
    branch_phone: Optional[str] = None
    branch_timezone: str = "Asia/Kolkata"
    status: str
    status_label: str
    source: str
    start_at: datetime
    end_at: datetime
    subtotal: Decimal
    discount_total: Decimal
    surge_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    wallet_applied: Decimal
    advance_required: Decimal
    advance_paid: Decimal
    balance_due: Decimal
    notes: Optional[str] = None
    cancel_reason: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    latest_payment_status: Optional[str] = None
    payment_url: Optional[str] = None
    calendar_ics_url: str
    services: List[CustomerBookingServiceLine] = Field(default_factory=list)
    status_history: List[CustomerBookingTimelineEvent] = Field(default_factory=list)
    tracking_steps: List[CustomerTrackingStep] = Field(default_factory=list)
    created_at: datetime
