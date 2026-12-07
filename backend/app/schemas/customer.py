"""Pydantic schemas for Customers, Preferences, Staff Consultation Notes and Consent Tracking."""

import re
from datetime import date, datetime
from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalize_phone_e164(v: str) -> str:
    """Normalizes and validates phone numbers into standard E.164 format (+[country][number])."""
    cleaned = re.sub(r"[\s\-\(\)\.]", "", v)
    if not cleaned:
        raise ValueError("Phone number cannot be empty.")
    
    # Handle 0-prefixed 10-digit Indian local numbers (e.g. 09830012345)
    if re.fullmatch(r"0\d{10}", cleaned):
        cleaned = f"+91{cleaned[1:]}"
    # If 10 digits without country code, assume India (+91)
    elif re.fullmatch(r"\d{10}", cleaned):
        cleaned = f"+91{cleaned}"
    elif not cleaned.startswith("+"):
        cleaned = f"+{cleaned}"

    if not re.fullmatch(r"^\+[1-9]\d{7,14}$", cleaned):
        raise ValueError(
            f"Invalid E.164 phone number '{v}'. Expected format like +919830012345."
        )
    return cleaned


# ============================================================================
# PREFERENCES & NOTES SCHEMAS
# ============================================================================

class CustomerPreferenceSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    allergies_sensitivities: Optional[str] = Field(
        None, max_length=1000, description="Scalp, chemical, latex, or cosmetic product sensitivities"
    )
    is_sensitive: bool = Field(
        default=False, description="Flag for stylists to review sensitivity precautions before treatment"
    )
    preferred_time_of_day: Optional[str] = Field(
        None, description="'morning', 'afternoon', 'evening', or 'weekend'"
    )
    quiet_hours: bool = Field(
        default=False, description="Client prefers a relaxing, silent treatment session"
    )
    communication_channel: Literal["whatsapp", "sms", "email", "phone"] = "whatsapp"


class CustomerNoteCreate(BaseModel):
    branch_id: UUID = Field(..., description="Branch where the note was recorded")
    note: str = Field(..., min_length=1, max_length=2000, description="Treatment notes or formula")
    visibility: Literal["branch", "org"] = Field(
        default="branch", description="'branch' (local only) or 'org' (visible across all branches)"
    )


class CustomerNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    branch_id: UUID
    branch_name: Optional[str] = None
    author_user_id: UUID
    author_name: Optional[str] = None
    note: str
    visibility: str
    created_at: datetime
    updated_at: datetime


# ============================================================================
# CUSTOMER PROFILE SCHEMAS
# ============================================================================

class CustomerBase(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=150, description="Client's full name")
    phone_e164: str = Field(..., description="E.164 formatted contact number (+919830012345)")
    email: Optional[str] = Field(None, max_length=255, description="Client email address")
    gender: Optional[Literal["female", "male", "non_binary", "prefer_not_to_say"]] = None
    date_of_birth: Optional[date] = Field(
        None, description="Client date of birth (used exclusively for birthday greetings)"
    )
    source: str = Field(
        default="walk_in", description="'walk_in', 'web', 'whatsapp', 'referral', 'import'"
    )
    referral_code: Optional[str] = Field(None, max_length=50)
    marketing_opt_in: bool = Field(
        default=False, description="Express consent to receive promotional campaigns and offers"
    )
    whatsapp_opt_in: bool = Field(
        default=True, description="Transactional WhatsApp messages (reminders, booking confirmations)"
    )
    preferred_language: str = Field(default="en", max_length=10)
    preferred_branch_id: Optional[UUID] = None
    preferred_staff_id: Optional[UUID] = None

    @field_validator("phone_e164")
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


class CustomerCreate(CustomerBase):
    preferences: Optional[CustomerPreferenceSchema] = None
    initial_note: Optional[str] = Field(None, max_length=2000)


class CustomerUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=1, max_length=150)
    phone_e164: Optional[str] = None
    email: Optional[str] = None
    gender: Optional[Literal["female", "male", "non_binary", "prefer_not_to_say"]] = None
    date_of_birth: Optional[date] = None
    source: Optional[str] = None
    referral_code: Optional[str] = None
    marketing_opt_in: Optional[bool] = None
    whatsapp_opt_in: Optional[bool] = None
    preferred_language: Optional[str] = None
    preferred_branch_id: Optional[UUID] = None
    preferred_staff_id: Optional[UUID] = None

    @field_validator("phone_e164")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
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


class CustomerSummaryResponse(CustomerBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    preferred_branch_name: Optional[str] = None
    preferred_staff_name: Optional[str] = None
    is_sensitive: bool = False
    allergies_summary: Optional[str] = None
    first_visit_at: Optional[datetime] = None
    last_visit_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class CustomerDetailResponse(CustomerSummaryResponse):
    marketing_opt_in_at: Optional[datetime] = None
    marketing_opt_out_at: Optional[datetime] = None
    preferences: Optional[CustomerPreferenceSchema] = None
    notes: List[CustomerNoteResponse] = Field(default_factory=list)


# ============================================================================
# LOOKUP & DUPLICATE DETECTION SCHEMAS
# ============================================================================

class CustomerLookupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    phone_e164: str
    email: Optional[str] = None
    preferred_branch_id: Optional[UUID] = None
    preferred_staff_id: Optional[UUID] = None
    is_sensitive: bool = False
    last_visit_at: Optional[datetime] = None
