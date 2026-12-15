"""Pydantic schemas for Staff Profiles, Working Schedules, Breaks, Leave, and Service Assignments."""

from datetime import date, datetime, time
from decimal import Decimal
from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _parse_time_str(val: str) -> time:
    """Helper to parse HH:MM or HH:MM:SS string to datetime.time."""
    parts = val.split(":")
    return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 else 0)


# ============================================================================
# SCHEDULE & BREAK SCHEMAS
# ============================================================================

class ScheduleItem(BaseModel):
    weekday: int = Field(..., ge=0, le=6, description="0=Monday, 6=Sunday")
    start_time: str = Field(..., description="Start time in HH:MM format (e.g. 10:00)")
    end_time: str = Field(..., description="End time in HH:MM format (e.g. 19:00)")
    kind: Literal["work", "break"] = "work"
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_time_format(cls, v: str) -> str:
        try:
            t = _parse_time_str(v)
            return t.strftime("%H:%M:%S")
        except Exception:
            raise ValueError(f"Invalid time format '{v}'. Expected HH:MM or HH:MM:SS.")

    @model_validator(mode="after")
    def validate_start_before_end(self):
        t_start = _parse_time_str(self.start_time)
        t_end = _parse_time_str(self.end_time)
        if t_end <= t_start:
            raise ValueError(f"end_time ({self.end_time}) must be after start_time ({self.start_time})")
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to cannot be earlier than valid_from")
        return self


class WeeklyScheduleUpdate(BaseModel):
    schedules: List[ScheduleItem] = Field(..., description="List of work shifts and break periods")

    @model_validator(mode="after")
    def validate_shift_overlaps(self):
        """Ensures work shifts do not overlap with other work shifts on the same weekday."""
        by_day: dict[int, list[ScheduleItem]] = {}
        for item in self.schedules:
            by_day.setdefault(item.weekday, []).append(item)

        for day, items in by_day.items():
            work_shifts = [i for i in items if i.kind == "work"]
            # Sort by start_time
            sorted_work = sorted(work_shifts, key=lambda x: _parse_time_str(x.start_time))
            for i in range(len(sorted_work) - 1):
                cur_end = _parse_time_str(sorted_work[i].end_time)
                next_start = _parse_time_str(sorted_work[i + 1].start_time)
                if cur_end > next_start:
                    raise ValueError(
                        f"Overlapping work shifts detected on weekday {day}: "
                        f"{sorted_work[i].start_time}-{sorted_work[i].end_time} overlaps with "
                        f"{sorted_work[i + 1].start_time}-{sorted_work[i + 1].end_time}."
                    )
        return self


class ScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    staff_id: UUID
    weekday: int
    start_time: str
    end_time: str
    kind: str
    valid_from: date
    valid_to: Optional[date] = None


# ============================================================================
# STAFF LEAVE SCHEMAS
# ============================================================================

class StaffLeaveCreate(BaseModel):
    start_time: datetime = Field(..., description="Leave start timestamp (ISO 8601)")
    end_time: datetime = Field(..., description="Leave end timestamp (ISO 8601)")
    reason: str = Field(..., min_length=2, max_length=500, description="Reason for leave/absence")

    @model_validator(mode="after")
    def validate_leave_interval(self):
        if self.end_time <= self.start_time:
            raise ValueError("Leave end_time must be strictly after start_time.")
        return self


class StaffLeaveUpdate(BaseModel):
    status: Literal["approved", "pending", "rejected", "cancelled"]


class StaffLeaveResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    staff_id: UUID
    start_time: datetime
    end_time: datetime
    reason: str
    status: str
    created_by: Optional[UUID] = None
    created_at: datetime


# ============================================================================
# STAFF SERVICE ASSIGNMENT SCHEMAS
# ============================================================================

class StaffServiceAssignment(BaseModel):
    branch_service_id: UUID
    duration_override_min: Optional[int] = Field(
        None, gt=0, le=720, description="Custom duration if this stylist takes more or less time"
    )


class StaffServicesUpdate(BaseModel):
    assignments: List[StaffServiceAssignment] = Field(default_factory=list)


class StaffAssignedServiceResponse(BaseModel):
    branch_service_id: UUID
    service_id: UUID
    service_name: str
    category_name: Optional[str] = None
    standard_duration_min: int
    effective_duration_min: int
    base_price: Decimal
    is_active: bool


# ============================================================================
# STAFF PROFILE SCHEMAS
# ============================================================================

class StaffBase(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=150, description="Stylist/staff name")
    phone: Optional[str] = Field(None, max_length=30)
    photo_url: Optional[str] = Field(None, max_length=1024)
    bio: Optional[str] = Field(None, max_length=2000)
    designation: str = Field(
        default="Stylist", max_length=100, description="Job title (e.g. Master Stylist, Aesthetician)"
    )
    is_bookable: bool = Field(default=True, description="Whether available for client appointments")
    is_active: bool = Field(default=True, description="Active employment status")
    user_id: Optional[UUID] = Field(None, description="Optional linked staff login account")


class StaffCreate(StaffBase):
    branch_id: UUID = Field(..., description="Branch where this staff member operates")


class StaffUpdate(BaseModel):
    display_name: Optional[str] = Field(None, min_length=1, max_length=150)
    phone: Optional[str] = Field(None, max_length=30)
    photo_url: Optional[str] = Field(None, max_length=1024)
    bio: Optional[str] = Field(None, max_length=2000)
    designation: Optional[str] = Field(None, max_length=100)
    is_bookable: Optional[bool] = None
    is_active: Optional[bool] = None
    user_id: Optional[UUID] = None
    branch_id: Optional[UUID] = None


class StaffSummaryResponse(StaffBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    branch_id: UUID
    branch_name: Optional[str] = None
    services_count: int = 0
    created_at: datetime
    updated_at: datetime


class StaffDetailResponse(StaffSummaryResponse):
    schedules: List[ScheduleResponse] = Field(default_factory=list)
    assigned_services: List[StaffAssignedServiceResponse] = Field(default_factory=list)
    leave_records: List[StaffLeaveResponse] = Field(default_factory=list)


# ============================================================================
# PUBLIC / WHATSAPP BOOKING STAFF SCHEMAS
# ============================================================================

class PublicStaffItem(BaseModel):
    staff_id: UUID
    display_name: str
    designation: str
    photo_url: Optional[str] = None
    bio: Optional[str] = None
    supported_branch_service_ids: List[UUID] = Field(default_factory=list)


class StaffBranchAssignmentItem(BaseModel):
    branch_id: Optional[UUID] = None
    branch_name: Optional[str] = None
    role: str


class StaffDirectoryItem(BaseModel):
    entry_id: str
    staff_id: Optional[UUID] = None
    user_id: Optional[UUID] = None
    organization_id: UUID
    branch_id: Optional[UUID] = None
    branch_name: Optional[str] = None
    assigned_branches: List[StaffBranchAssignmentItem] = Field(default_factory=list)
    role: Literal["branch_manager", "receptionist", "stylist", "owner"]
    display_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    photo_url: Optional[str] = None
    bio: Optional[str] = None
    designation: str
    is_bookable: bool = False
    account_is_active: Optional[bool] = None
    employment_is_active: bool = True
    services_count: int = 0
    schedules: List[ScheduleResponse] = Field(default_factory=list)
    leave_records: List[StaffLeaveResponse] = Field(default_factory=list)
    created_at: datetime


class StaffDirectoryResponse(BaseModel):
    items: List[StaffDirectoryItem] = Field(default_factory=list)
    total: int
    counts_by_role: dict = Field(default_factory=dict)
    limit: int
    offset: int


class EnsureStaffProfileRequest(BaseModel):
    user_id: UUID
    branch_id: UUID
