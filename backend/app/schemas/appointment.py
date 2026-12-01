"""Pydantic schemas for Appointments, Status Machine, Rescheduling and Audit History."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class AppointmentServiceCreate(BaseModel):
    service_id: uuid.UUID
    staff_id: uuid.UUID
    starts_at: datetime
    duration_min: Optional[int] = None
    buffer_before_min: int = Field(default=0, ge=0, le=60)
    buffer_after_min: int = Field(default=0, ge=0, le=60)
    price: Optional[Decimal] = None


class AppointmentCreate(BaseModel):
    branch_id: uuid.UUID
    customer_id: uuid.UUID
    services: List[AppointmentServiceCreate] = Field(..., min_length=1)
    source: Literal["web", "whatsapp", "dashboard", "walk_in"] = "dashboard"
    notes: Optional[str] = Field(None, max_length=1000)
    idempotency_key: Optional[str] = Field(None, max_length=100)
    use_wallet: bool = Field(default=False, description="Apply available customer wallet credits FEFO")
    override_notice_restrictions: bool = Field(
        default=False,
        description="Allows managers/receptionists to book walk-ins on short notice.",
    )


class AppointmentReschedule(BaseModel):
    new_starts_at: datetime
    new_staff_id: Optional[uuid.UUID] = None
    reason: Optional[str] = Field(None, max_length=500)


class AppointmentStatusUpdate(BaseModel):
    status: Literal[
        "confirmed", "checked_in", "in_service", "completed", "cancelled", "no_show"
    ]
    reason: Optional[str] = Field(None, max_length=500)


class AppointmentServiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    service_id: uuid.UUID
    service_name: Optional[str] = None
    staff_id: uuid.UUID
    staff_name: Optional[str] = None
    starts_at: datetime
    ends_at: datetime
    buffer_before_min: int
    buffer_after_min: int
    duration_min: int
    price: Decimal
    status: str


class StatusHistoryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    from_status: Optional[str] = None
    to_status: str
    changed_by_type: str
    reason: Optional[str] = None
    created_at: datetime


class AppointmentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    branch_name: Optional[str] = None
    customer_id: uuid.UUID
    customer_name: Optional[str] = None
    customer_phone: Optional[str] = None
    status: str
    source: str
    start_at: datetime
    end_at: datetime
    grand_total: Decimal
    advance_required: Decimal
    advance_paid: Decimal
    balance_due: Decimal
    notes: Optional[str] = None
    version: int
    services_count: int = 1
    primary_service_name: Optional[str] = None
    primary_staff_name: Optional[str] = None
    primary_staff_id: Optional[uuid.UUID] = None
    services: List[AppointmentServiceSummary] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AppointmentDetailResponse(AppointmentSummaryResponse):
    subtotal: Decimal
    discount_total: Decimal
    surge_total: Decimal
    tax_total: Decimal
    wallet_applied: Decimal
    pricing_snapshot: dict = Field(default_factory=dict)
    cancellation_policy_snapshot: dict = Field(default_factory=dict)
    cancelled_at: Optional[datetime] = None
    cancel_reason: Optional[str] = None
    completed_at: Optional[datetime] = None
    services: List[AppointmentServiceSummary] = Field(default_factory=list)
    status_history: List[StatusHistoryEntry] = Field(default_factory=list)
