"""Customer Profiles, Preferences, Staff Notes and Consent Tracking API Endpoints."""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.customer import (
    CustomerCreate,
    CustomerDetailResponse,
    CustomerLookupResponse,
    CustomerNoteCreate,
    CustomerNoteResponse,
    CustomerPreferenceSchema,
    CustomerSummaryResponse,
    CustomerUpdate,
)
from app.services.customer_service import CustomerService

router = APIRouter(prefix="/customers", tags=["Customer Management"])


# =============================================================================
# CUSTOMER DIRECTORY & SEARCH
# =============================================================================

@router.get("", response_model=List[CustomerSummaryResponse])
async def list_customers(
    search: Optional[str] = Query(None, description="Search by name, phone, or email"),
    preferred_branch_id: Optional[uuid.UUID] = Query(None, description="Filter by preferred branch"),
    marketing_opt_in: Optional[bool] = Query(None, description="Filter by marketing consent"),
    gender: Optional[str] = Query(None, description="Filter by gender"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists and searches centralized client profiles across the organization."""
    return await CustomerService.list_customers(
        db=db,
        organization_id=user.organization_id,
        search=search,
        preferred_branch_id=preferred_branch_id,
        marketing_opt_in=marketing_opt_in,
        gender=gender,
        limit=limit,
        offset=offset,
        user=user,
    )


@router.post("", response_model=CustomerSummaryResponse, status_code=status.HTTP_201_CREATED)
async def create_customer(
    data: CustomerCreate,
    user: UserSummary = Depends(require_permission("customers.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Registers a new client profile with E.164 phone duplicate detection
    and explicit marketing consent timestamping.
    """
    return await CustomerService.create_customer(
        db=db, organization_id=user.organization_id, data=data, user=user
    )


# =============================================================================
# FAST LOOKUP
# =============================================================================

@router.get("/lookup", response_model=Optional[CustomerLookupResponse])
async def lookup_customer_by_phone(
    phone: str = Query(..., description="Phone number to lookup (normalized to E.164)"),
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    """
    Fast phone lookup for reception desk and WhatsApp receptionist bot.
    Returns basic identity and sensitivity alerts.
    """
    return await CustomerService.lookup_by_phone(
        db=db, organization_id=user.organization_id, raw_phone=phone
    )


# =============================================================================
# CUSTOMER DETAIL, UPDATE & ARCHIVE
# =============================================================================

@router.get("/{customer_id}", response_model=CustomerDetailResponse)
async def get_customer(
    customer_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetches full customer profile, communication preferences, sensitivity alerts,
    and staff consultation notes with branch-scoped privacy enforcement.
    """
    return await CustomerService.get_customer(
        db=db, organization_id=user.organization_id, customer_id=customer_id, user=user
    )


@router.patch("/{customer_id}", response_model=CustomerSummaryResponse)
async def update_customer(
    customer_id: uuid.UUID,
    data: CustomerUpdate,
    user: UserSummary = Depends(require_permission("customers.write")),
    db: AsyncSession = Depends(get_db),
):
    """Updates customer profile details and records marketing consent transition timestamps."""
    return await CustomerService.update_customer(
        db=db, organization_id=user.organization_id, customer_id=customer_id, data=data, user=user
    )


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer(
    customer_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("customers.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Soft-deletes customer profile.
    Guarantees all historic appointment visits, payment ledgers, and invoices remain intact.
    """
    await CustomerService.delete_customer(
        db=db, organization_id=user.organization_id, customer_id=customer_id, user=user
    )


# =============================================================================
# PREFERENCES & NOTES
# =============================================================================

@router.put("/{customer_id}/preferences", response_model=CustomerPreferenceSchema)
async def update_customer_preferences(
    customer_id: uuid.UUID,
    data: CustomerPreferenceSchema,
    user: UserSummary = Depends(require_permission("customers.write")),
    db: AsyncSession = Depends(get_db),
):
    """Updates customer treatment preferences, chemical sensitivities, and quiet hours."""
    return await CustomerService.update_preferences(
        db=db, organization_id=user.organization_id, customer_id=customer_id, data=data, user=user
    )


@router.post(
    "/{customer_id}/notes",
    response_model=CustomerNoteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_customer_note(
    customer_id: uuid.UUID,
    data: CustomerNoteCreate,
    user: UserSummary = Depends(require_permission("customers.write")),
    db: AsyncSession = Depends(get_db),
):
    """Adds a staff consultation note with branch-specific or organization-wide visibility."""
    return await CustomerService.create_note(
        db=db, organization_id=user.organization_id, customer_id=customer_id, data=data, user=user
    )
