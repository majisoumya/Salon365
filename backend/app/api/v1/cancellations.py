"""Cancellation Policies, Eligibility Evaluation, Execution & Audit History Endpoints."""

from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_current_user, require_permission
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.cancellation import (
    CancellationEligibilityResponse,
    CancellationEvaluateRequest,
    CancellationExecuteRequest,
    CancellationPolicyConfig,
    CancellationRecordResponse,
)
from app.services.cancellation_service import CancellationService

router = APIRouter(prefix="/cancellations", tags=["Cancellation Policies & Outcomes"])


@router.get("/policy", response_model=CancellationPolicyConfig)
async def get_cancellation_policy(
    branch_id: Optional[uuid.UUID] = Query(None, description="Optional branch override scope"),
    db: AsyncSession = Depends(get_db),
    user: Optional[UserSummary] = Depends(get_optional_current_user),
):
    """
    Retrieves effective cancellation and wallet policy for the organization/branch.
    Accessible to authenticated staff and booking widgets (when branch_id is supplied).
    """
    if user and user.organization_id:
        org_id = user.organization_id
    elif branch_id:
        from app.core.cache import cached_fetch

        async def _get_branch_org():
            br_res = await db.execute(select(Branch).where(Branch.id == branch_id, Branch.is_active == True))
            br = br_res.scalar_one_or_none()
            if not br:
                raise NotFoundError(f"Branch '{branch_id}' not found.")
            return br.organization_id

        org_id = await cached_fetch(db, f"branch:org:{branch_id}", 60.0, _get_branch_org)
    else:
        raise NotFoundError("branch_id is required when requesting policy publicly.")

    return await CancellationService.get_policy(
        db=db,
        organization_id=org_id,
        branch_id=branch_id,
    )


@router.put("/policy", response_model=CancellationPolicyConfig)
async def update_cancellation_policy(
    data: CancellationPolicyConfig,
    branch_id: Optional[uuid.UUID] = Query(None, description="Apply to specific branch or org-wide if omitted"),
    user: UserSummary = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Updates configurable cancellation windows, credit validity, and wallet rules."""
    if branch_id:
        br_res = await db.execute(
            select(Branch).where(Branch.id == branch_id, Branch.organization_id == user.organization_id)
        )
        if not br_res.scalar_one_or_none():
            raise NotFoundError(f"Branch '{branch_id}' not found.")

    return await CancellationService.update_policy(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        policy=data,
        actor_user=user,
    )


@router.post("/evaluate", response_model=CancellationEligibilityResponse)
async def evaluate_cancellation_eligibility(
    data: CancellationEvaluateRequest,
    user: UserSummary = Depends(require_permission("appointments.read")),
    db: AsyncSession = Depends(get_db),
):
    """
    Dry-run cancellation eligibility check computing advance forfeiture, carry-forward credit,
    or refund-to-source outcome from the booking's snapshotted policy.
    """
    return await CancellationService.evaluate_cancellation(
        db=db,
        organization_id=user.organization_id,
        appointment_id=data.appointment_id,
        initiated_by=data.initiated_by,
        preferred_resolution=data.preferred_resolution,
        force_majeure_override=data.force_majeure_override,
        mark_no_show=data.mark_no_show,
        as_of=data.as_of,
        user=user,
    )


@router.post("/execute", response_model=CancellationRecordResponse)
async def execute_cancellation(
    data: CancellationExecuteRequest,
    user: UserSummary = Depends(require_permission("appointments.write")),
    db: AsyncSession = Depends(get_db),
):
    """
    Atomically executes cancellation or no-show resolution, releasing slots and issuing
    wallet carry-forward credits, refunds, or forfeiture records idempotently.
    """
    return await CancellationService.process_cancellation(
        db=db,
        organization_id=user.organization_id,
        appointment_id=data.appointment_id,
        initiated_by=data.initiated_by,
        reason=data.reason,
        preferred_resolution=data.preferred_resolution,
        force_majeure_override=data.force_majeure_override,
        mark_no_show=data.mark_no_show,
        user=user,
    )


@router.get("/history", response_model=List[CancellationRecordResponse])
async def list_cancellation_history(
    branch_id: Optional[uuid.UUID] = Query(None),
    customer_id: Optional[uuid.UUID] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("appointments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists cancellation audit records with financial forfeiture/credit/refund outcomes."""
    from app.core.cache import cached_fetch, user_scope_key

    cache_key = (
        f"cancellations:hist:{user.organization_id}:{user_scope_key(user)}:"
        f"{branch_id}:{customer_id}:{limit}"
    )
    return await cached_fetch(
        db,
        cache_key,
        20.0,
        lambda: CancellationService.list_cancellations(
            db=db,
            organization_id=user.organization_id,
            branch_id=branch_id,
            customer_id=customer_id,
            limit=limit,
            user=user,
        ),
    )
