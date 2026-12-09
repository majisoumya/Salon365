"""Availability Engine API Endpoints.

Provides:
- GET /availability: Real-time calculated booking slots for any branch, date, service, and stylist
- POST /availability/holds: Temporary 8-minute checkout holds protected by the GiST exclusion constraint
- DELETE /availability/holds/{hold_id}: Manual release of held slot
"""

import uuid
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cached_fetch
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.tenancy import Branch
from app.schemas.availability import (
    AvailabilityDayResponse,
    SlotHoldCreate,
    SlotHoldResponse,
)
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService

router = APIRouter(prefix="/availability", tags=["Availability & Scheduling Engine"])


@router.get("", response_model=AvailabilityDayResponse)
async def get_availability(
    branch_id: uuid.UUID = Query(..., description="Salon branch ID"),
    service_id: uuid.UUID = Query(..., description="Service ID to check availability for"),
    target_date: date = Query(..., alias="date", description="Target calendar date (YYYY-MM-DD)"),
    staff_id: Optional[uuid.UUID] = Query(None, description="Optional specific stylist/staff ID"),
    slot_interval_min: Optional[int] = Query(
        None,
        ge=5,
        le=480,
        description="Slot frequency in minutes (defaults to the service duration)",
    ),
    min_notice_minutes: int = Query(60, ge=0, description="Minimum notice before booking in minutes"),
    db: AsyncSession = Depends(get_db),
):
    """
    Calculates live booking candidate slots based strictly on persisted database data:
    salon opening hours, branch timezone, staff work shifts minus breaks, approved leave,
    existing bookings, and buffer times. Zero mocked or fabricated slots.
    """
    async def _get_branch_org():
        branch_res = await db.execute(select(Branch).where(Branch.id == branch_id, Branch.is_active == True))
        branch = branch_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Active salon branch with ID '{branch_id}' not found.")
        return branch.organization_id

    org_id = await cached_fetch(db, f"branch:org:{branch_id}", 60.0, _get_branch_org)

    cache_key = (
        f"availability:{branch_id}:{service_id}:{target_date.isoformat()}:"
        f"{staff_id or 'any'}:{slot_interval_min}:{min_notice_minutes}"
    )

    return await cached_fetch(
        db,
        cache_key,
        10.0,
        lambda: AvailabilityService.get_day_availability(
            db=db,
            organization_id=org_id,
            branch_id=branch_id,
            service_id=service_id,
            target_date=target_date,
            staff_id=staff_id,
            slot_interval_min=slot_interval_min,
            min_notice_minutes=min_notice_minutes,
        ),
    )


@router.post("/holds", response_model=SlotHoldResponse, status_code=status.HTTP_201_CREATED)
async def create_slot_hold(
    data: SlotHoldCreate,
    db: AsyncSession = Depends(get_db),
):
    """
    Places a temporary 8-minute hold on a stylist's time slot.
    Immediately enforced by PostgreSQL GiST exclusion constraint against any concurrent bookings.
    """
    branch_res = await db.execute(select(Branch).where(Branch.id == data.branch_id, Branch.is_active == True))
    branch = branch_res.scalar_one_or_none()
    if not branch:
        raise NotFoundError(f"Active branch with ID '{data.branch_id}' not found.")

    return await BookingService.create_slot_hold(
        db=db,
        organization_id=branch.organization_id,
        data=data,
    )


@router.delete("/holds/{hold_id}", status_code=status.HTTP_204_NO_CONTENT)
async def release_slot_hold(
    hold_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Releases a temporary slot hold, returning the slot to available inventory."""
    await BookingService.release_slot_hold(db=db, hold_id=hold_id)
