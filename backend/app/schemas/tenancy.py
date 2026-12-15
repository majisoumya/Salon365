"""Organization, Branch, Hours, Closures, and Settings Schemas."""

import uuid
from datetime import date, time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
import zoneinfo


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    legal_name: Optional[str] = None
    slug: str
    currency: str
    timezone: str
    default_language: str
    logo_url: Optional[str] = None
    brand_colors: Dict[str, Any] = Field(default_factory=dict)


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    legal_name: Optional[str] = None
    currency: Optional[str] = Field(None, min_length=3, max_length=3)
    timezone: Optional[str] = None
    default_language: Optional[str] = None
    logo_url: Optional[str] = None
    brand_colors: Optional[Dict[str, Any]] = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            try:
                zoneinfo.ZoneInfo(v)
            except Exception:
                raise ValueError(f"Invalid IANA timezone string: '{v}'. Example: 'Asia/Kolkata'")
        return v


class BranchHoursItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    weekday: int = Field(..., ge=0, le=6, description="0=Monday, 6=Sunday")
    open_time: str = Field(..., description="Opening time HH:MM (e.g. '09:00')")
    close_time: str = Field(..., description="Closing time HH:MM (e.g. '20:00')")
    is_closed: bool = Field(default=False, description="Whether the branch is closed on this weekday")

    @field_validator("open_time", "close_time")
    @classmethod
    def validate_time_format(cls, v: str) -> str:
        parts = v.split(":")
        if len(parts) not in (2, 3):
            raise ValueError("Time must be in format HH:MM or HH:MM:SS")
        h, m = int(parts[0]), int(parts[1])
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError("Invalid hour or minute")
        return f"{h:02d}:{m:02d}:00"


class BranchHoursUpdate(BaseModel):
    hours: List[BranchHoursItem] = Field(..., min_length=7, max_length=7, description="All 7 weekdays (0-6)")


class BranchClosureCreate(BaseModel):
    start_date: date
    end_date: date
    reason: str = Field(..., min_length=2, max_length=255)
    override_open_time: Optional[str] = None
    override_close_time: Optional[str] = None

    @field_validator("end_date")
    @classmethod
    def validate_dates(cls, v: date, info) -> date:
        start_date = info.data.get("start_date")
        if start_date and v < start_date:
            raise ValueError("end_date cannot be earlier than start_date")
        return v


class BranchClosureRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str
    override_open_time: Optional[str] = None
    override_close_time: Optional[str] = None


class BranchCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    code: str = Field(..., min_length=2, max_length=50, description="Short branch identifier, e.g. 'CCU-01'")
    address: str = Field(..., min_length=5, max_length=500)
    city: str = Field(..., min_length=2, max_length=100)
    phone: str = Field(..., min_length=7, max_length=32)
    whatsapp_phone_number_id: Optional[str] = None
    timezone: str = Field(default="Asia/Kolkata", description="IANA Timezone (e.g. 'Asia/Kolkata')")
    public_slug: Optional[str] = None
    clone_from_branch_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Optional existing branch ID to clone operating hours and operational policies from.",
    )

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str) -> str:
        try:
            zoneinfo.ZoneInfo(v)
        except Exception:
            raise ValueError(f"Invalid IANA timezone string: '{v}'. Example: 'Asia/Kolkata'")
        return v


class BranchUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    address: Optional[str] = None
    city: Optional[str] = None
    phone: Optional[str] = None
    whatsapp_phone_number_id: Optional[str] = None
    timezone: Optional[str] = None
    is_active: Optional[bool] = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            try:
                zoneinfo.ZoneInfo(v)
            except Exception:
                raise ValueError(f"Invalid IANA timezone string: '{v}'. Example: 'Asia/Kolkata'")
        return v


class BranchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str
    address: str
    city: str
    phone: str
    whatsapp_phone_number_id: Optional[str] = None
    timezone: str
    is_active: bool
    public_slug: str
    hours: List[BranchHoursItem] = Field(default_factory=list)
    closures: List[BranchClosureRead] = Field(default_factory=list)


class BusinessSettingsUpdate(BaseModel):
    settings: Dict[str, Any] = Field(
        ...,
        description="Key-value dictionary of business settings to upsert (e.g. {'booking.slot_interval_min': 15})",
    )


class CloneBranchSettingsRequest(BaseModel):
    source_branch_id: uuid.UUID = Field(
        ...,
        description="ID of source branch to copy operational hours and settings from.",
    )
