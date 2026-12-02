"""Pydantic schemas for Availability Engine, Slot Calculation and Slot Holds."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class AvailabilityQuery(BaseModel):
    """Query parameters for calculating real-time availability slots."""

    branch_id: uuid.UUID
    service_id: uuid.UUID
    target_date: date
    staff_id: Optional[uuid.UUID] = None
    slot_interval_min: int = Field(default=15, ge=5, le=60)


class AvailabilitySlot(BaseModel):
    """Single valid, un-conflicted booking candidate slot."""

    model_config = ConfigDict(from_attributes=True)

    start_at: datetime
    end_at: datetime
    local_start_time: str = Field(
        ..., description="Formatted in branch timezone e.g. '10:30 AM'"
    )
    local_end_time: str = Field(
        ..., description="Formatted in branch timezone e.g. '11:15 AM'"
    )
    staff_id: uuid.UUID
    staff_name: str
    service_id: uuid.UUID
    service_name: str
    duration_min: int
    buffer_before_min: int = 0
    buffer_after_min: int = 0
    price: Decimal


class EligibleStaffSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    staff_id: uuid.UUID
    display_name: str
    designation: str
    is_bookable: bool = True


class AvailabilityDayResponse(BaseModel):
    """Full availability results for a branch on a given date."""

    model_config = ConfigDict(from_attributes=True)

    branch_id: uuid.UUID
    branch_name: str
    timezone: str
    date: date
    is_open: bool
    closed_reason: Optional[str] = None
    eligible_staff: List[EligibleStaffSummary] = Field(default_factory=list)
    slots: List[AvailabilitySlot] = Field(default_factory=list)


# ============================================================================
# SLOT HOLDS (CONCURRENCY PRE-LOCKING)
# ============================================================================

class SlotHoldCreate(BaseModel):
    """Temporary hold on a time slot during user checkout / appointment draft."""

    branch_id: uuid.UUID
    service_id: uuid.UUID
    staff_id: uuid.UUID
    starts_at: datetime
    duration_min: Optional[int] = None
    buffer_before_min: int = Field(default=0, ge=0, le=60)
    buffer_after_min: int = Field(default=0, ge=0, le=60)
    hold_duration_minutes: int = Field(default=8, ge=1, le=15)
    replace_hold_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Optional previous tentative hold ID to release atomically in the same transaction",
    )


class SlotHoldResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hold_id: uuid.UUID
    staff_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    expires_at: datetime
    status: str = "held"
