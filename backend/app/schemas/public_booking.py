"""Pydantic schemas for Public Customer-Facing Self-Booking Flow."""

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.customer import normalize_phone_e164


class PublicBookingServiceItem(BaseModel):
    service_id: uuid.UUID
    staff_id: Optional[uuid.UUID] = Field(
        None, description="Optional chosen stylist; if omitted, the best available stylist is auto-assigned."
    )
    starts_at: datetime


class PublicBookingCreate(BaseModel):
    branch_id: uuid.UUID
    full_name: str = Field(..., min_length=2, max_length=150, description="Customer full name")
    phone: str = Field(..., description="Customer phone number (normalized to E.164)")
    email: Optional[str] = Field(None, max_length=255)
    services: List[PublicBookingServiceItem] = Field(..., min_length=1)
    notes: Optional[str] = Field(None, max_length=1000)
    is_sensitive: bool = Field(default=False, description="Flag for sensitive scalp, chemical or skin allergies")
    allergies_sensitivities: Optional[str] = Field(None, max_length=500)
    marketing_opt_in: bool = Field(default=False, description="Explicit promotional marketing consent")
    whatsapp_opt_in: bool = Field(default=True, description="Transactional WhatsApp booking confirmations")
    use_wallet: bool = Field(default=False, description="Apply eligible customer wallet credits FEFO")
    promo_code: Optional[str] = Field(None, max_length=32, description="Optional campaign promotional code")
    referral_code: Optional[str] = Field(None, max_length=50, description="Optional friend referral code")
    hold_id: Optional[uuid.UUID] = Field(None, description="Optional slot hold ID acquired during checkout to convert/release atomically")
    idempotency_key: Optional[str] = Field(None, max_length=100)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        return normalize_phone_e164(v)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        v = v.strip().lower()
        if not re.fullmatch(r"[^@]+@[^@]+\.[^@]+", v):
            raise ValueError("Invalid email format.")
        return v


class PublicBookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_reference: str
    appointment_id: uuid.UUID
    status: str
    status_label: str
    branch_name: str
    branch_address: Optional[str] = None
    branch_phone: Optional[str] = None
    stylist_name: str
    service_name: str
    duration_min: int
    start_at: datetime
    end_at: datetime
    local_start_time: str
    local_end_time: str
    local_date: str
    subtotal: Decimal
    discount_total: Decimal = Decimal("0.00")
    surge_total: Decimal = Decimal("0.00")
    grand_total: Decimal = Decimal("0.00")
    advance_required: Decimal
    advance_paid: Decimal
    wallet_applied: Decimal = Decimal("0.00")
    balance_due: Decimal
    deposit_policy_note: str
    calendar_ics: str
    payment_url: Optional[str] = None
