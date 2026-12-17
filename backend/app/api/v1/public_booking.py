"""Public Customer Booking API Endpoints.

Provides:
- POST /public/bookings: Public customer self-booking with inline customer enrollment,
  server-side price & deposit recalculation, and GiST exclusion conflict protection.
- GET /public/bookings/{appointment_id}/calendar.ics: Instant iCalendar file download.
"""

import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.schemas.public_booking import PublicBookingCreate, PublicBookingResponse
from app.services.public_booking_service import PublicBookingService, generate_ics

router = APIRouter(prefix="/public/bookings", tags=["Public Customer Booking"])


@router.post("", response_model=PublicBookingResponse, status_code=status.HTTP_201_CREATED)
async def create_public_booking(
    data: PublicBookingCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Public self-booking endpoint for online website and WhatsApp webview.
    - Resolves/registers customer by E.164 phone number
    - Re-evaluates prices, durations, and advance deposits server-side
    - Enforces GiST exclusion constraint (raises HTTP 409 if slot is taken)
    - Returns booking reference, status, and calendar integration
    """
    return await PublicBookingService.create_booking(
        db=db, data=data, background_tasks=background_tasks
    )


@router.get("/{appointment_id}/calendar.ics")
async def download_calendar_ics(
    appointment_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Generates standard iCalendar (.ics) file for 1-click import into Google Calendar or Apple Calendar."""
    res = await db.execute(
        select(Appointment)
        .options(
            selectinload(Appointment.branch),
            selectinload(Appointment.services).selectinload(DBAppointmentService.service),
            selectinload(Appointment.services).selectinload(DBAppointmentService.staff),
        )
        .where(Appointment.id == appointment_id)
    )
    appointment = res.scalar_one_or_none()
    if not appointment:
        raise NotFoundError(f"Appointment with ID '{appointment_id}' not found.")

    primary_service = appointment.services[0] if appointment.services else None
    service_name = primary_service.service.name if (primary_service and primary_service.service) else "Salon Service"
    stylist_name = primary_service.staff.display_name if (primary_service and primary_service.staff) else "Assigned Stylist"

    ics_content = generate_ics(
        summary=f"{service_name} at {appointment.branch.name}",
        description=f"Stylist: {stylist_name}\nService: {service_name}\nStatus: {appointment.status.upper()}",
        location=f"{appointment.branch.name}, {appointment.branch.address}, {appointment.branch.city}",
        start_dt=appointment.start_at,
        end_dt=appointment.end_at,
        uid=str(appointment.id),
    )

    return Response(
        content=ics_content,
        media_type="text/calendar",
        headers={
            "Content-Disposition": f"attachment; filename=appointment-{str(appointment.id)[:8]}.ics"
        },
    )
