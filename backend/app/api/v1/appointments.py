"""Appointments and Booking Management API Endpoints.

Provides:
- GET /appointments: Filtered listing of visits with customer & service line previews
- POST /appointments: Atomic booking creation with GiST no-double-booking guarantee
- GET /appointments/{id}: Detailed visit dossier with service lines and status history
- PATCH /appointments/{id}/reschedule: Atomic schedule shift with overlap protection
- PATCH /appointments/{id}/status: Status lifecycle transitions (checked-in, in-service, complete)
- DELETE /appointments/{id}: Booking cancellation with occupied slot release
"""

import uuid
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.db.session import get_db
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentDetailResponse,
    AppointmentReschedule,
    AppointmentStatusUpdate,
    AppointmentSummaryResponse,
)
from app.schemas.auth import UserSummary
from app.services.booking_service import BookingService

router = APIRouter(prefix="/appointments", tags=["Appointment Booking & Management"])


@router.get("", response_model=List[AppointmentSummaryResponse])
async def list_appointments(
    branch_id: Optional[uuid.UUID] = Query(None, description="Filter by salon branch"),
    customer_id: Optional[uuid.UUID] = Query(None, description="Filter by customer ID"),
    staff_id: Optional[uuid.UUID] = Query(None, description="Filter by assigned stylist"),
    status: Optional[str] = Query(None, description="Filter by status (confirmed, in_service, etc.)"),
    search: Optional[str] = Query(None, description="Search by customer name, phone, or notes"),
    start_date: Optional[datetime] = Query(None, description="Start date/time lower bound (UTC)"),
    end_date: Optional[datetime] = Query(None, description="End date/time upper bound (UTC)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: UserSummary = Depends(require_permission("appointments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists appointments with branch scoping, customer details, and eager service count."""
    return await BookingService.list_appointments(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        customer_id=customer_id,
        staff_id=staff_id,
        status_filter=status,
        search=search,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
        user=user,
    )


@router.post("", response_model=AppointmentDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_appointment(
    data: AppointmentCreate,
    background_tasks: BackgroundTasks,
    user: UserSummary = Depends(require_permission("appointments.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Creates an appointment booking.
    Guarantees NO DOUBLE BOOKING via PostgreSQL GiST exclusion constraint.
    Raises HTTP 409 Conflict if any requested staff slot is occupied.
    """
    return await BookingService.create_appointment(
        db=db,
        organization_id=user.organization_id,
        data=data,
        user=user,
        background_tasks=background_tasks,
    )


@router.get("/stylist/notifications")
async def get_stylist_notifications(
    branch_id: Optional[uuid.UUID] = Query(None, description="Optional branch scope filter"),
    limit: int = Query(40, ge=1, le=100),
    user: UserSummary = Depends(require_permission("appointments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Returns real-time appointment assignment, reschedule, and cancellation events for the authenticated stylist."""
    return await BookingService.get_stylist_notifications(
        db=db,
        organization_id=user.organization_id,
        user=user,
        branch_id=branch_id,
        limit=limit,
    )


@router.get("/{appointment_id}", response_model=AppointmentDetailResponse)
async def get_appointment(
    appointment_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("appointments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Fetches full appointment details including services, stylists, prices and status history."""
    return await BookingService.get_appointment(
        db=db,
        organization_id=user.organization_id,
        appointment_id=appointment_id,
        user=user,
    )


@router.patch("/{appointment_id}/reschedule", response_model=AppointmentDetailResponse)
async def reschedule_appointment(
    appointment_id: uuid.UUID,
    data: AppointmentReschedule,
    user: UserSummary = Depends(require_permission("appointments.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Atomically reschedules appointment to a new time or stylist.
    The GiST exclusion constraint verifies that the new slot is completely free.
    """
    return await BookingService.reschedule_appointment(
        db=db,
        organization_id=user.organization_id,
        appointment_id=appointment_id,
        data=data,
        user=user,
    )


@router.patch("/{appointment_id}/status", response_model=AppointmentDetailResponse)
async def update_appointment_status(
    appointment_id: uuid.UUID,
    data: AppointmentStatusUpdate,
    user: UserSummary = Depends(require_permission("appointments.status")),
    db: AsyncSession = Depends(get_db),
):
    """
    Transitions appointment status (checked_in, in_service, completed, cancelled, no_show).
    When cancelled, automatically releases the GiST exclusion constraint so the slot becomes free.
    """
    return await BookingService.update_status(
        db=db,
        organization_id=user.organization_id,
        appointment_id=appointment_id,
        data=data,
        user=user,
    )


@router.delete("/{appointment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_appointment(
    appointment_id: uuid.UUID,
    reason: Optional[str] = Query("Cancelled by staff", description="Reason for cancellation"),
    user: UserSummary = Depends(require_permission("appointments.write")),
    db: AsyncSession = Depends(get_db),
):
    """Cancels appointment and frees up all stylist occupied time slots."""
    await BookingService.update_status(
        db=db,
        organization_id=user.organization_id,
        appointment_id=appointment_id,
        data=AppointmentStatusUpdate(status="cancelled", reason=reason),
        user=user,
    )
