"""Staff Commission Rules, Auditable Ledger, Adjustments, Exports & Performance Reports (Step 26)."""

from datetime import date, timedelta
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.commission import (
    CommissionAdjustmentRequest,
    CommissionRuleCreate,
    CommissionRuleResponse,
    CommissionRuleUpdate,
    CommissionStatusUpdateRequest,
    StaffCommissionResponse,
    StaffCommissionSummaryItem,
    StaffPerformanceMetricItem,
)
from app.services.commission_service import CommissionService

commissions_router = APIRouter(tags=["Commissions & Staff Performance"])


@commissions_router.get("/commission-rules", response_model=List[CommissionRuleResponse])
async def list_commission_rules(
    branch_id: Optional[uuid.UUID] = Query(None),
    staff_id: Optional[uuid.UUID] = Query(None),
    include_inactive: bool = Query(False),
    user: UserSummary = Depends(require_permission("commissions.view")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.list_rules(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        staff_id=staff_id,
        include_inactive=include_inactive,
    )


@commissions_router.post(
    "/commission-rules",
    response_model=CommissionRuleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_commission_rule(
    data: CommissionRuleCreate,
    user: UserSummary = Depends(require_permission("commissions.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.create_rule(
        db=db, organization_id=user.organization_id, data=data, actor_user=user
    )


@commissions_router.patch("/commission-rules/{rule_id}", response_model=CommissionRuleResponse)
async def update_commission_rule(
    rule_id: uuid.UUID,
    data: CommissionRuleUpdate,
    user: UserSummary = Depends(require_permission("commissions.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.update_rule(
        db=db, organization_id=user.organization_id, rule_id=rule_id, data=data, actor_user=user
    )


@commissions_router.get("/commissions", response_model=List[StaffCommissionResponse])
async def list_staff_commissions(
    branch_id: Optional[uuid.UUID] = Query(None),
    staff_id: Optional[uuid.UUID] = Query(None),
    period_month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(200, ge=1, le=500),
    user: UserSummary = Depends(require_permission("commissions.view")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.list_commissions(
        db=db,
        user=user,
        branch_id=branch_id,
        staff_id=staff_id,
        period_month=period_month,
        status_filter=status_filter,
        limit=limit,
    )


@commissions_router.get("/commissions/summary", response_model=List[StaffCommissionSummaryItem])
async def get_commission_summary(
    branch_id: Optional[uuid.UUID] = Query(None),
    staff_id: Optional[uuid.UUID] = Query(None),
    period_month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    user: UserSummary = Depends(require_permission("commissions.view")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.get_commission_summaries(
        db=db,
        user=user,
        branch_id=branch_id,
        staff_id=staff_id,
        period_month=period_month,
    )


@commissions_router.get("/commissions/export")
async def export_commissions_csv(
    branch_id: Optional[uuid.UUID] = Query(None),
    staff_id: Optional[uuid.UUID] = Query(None),
    period_month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    user: UserSummary = Depends(require_permission("commissions.view")),
    db: AsyncSession = Depends(get_db),
):
    csv_text = await CommissionService.export_commissions_csv(
        db=db,
        user=user,
        branch_id=branch_id,
        staff_id=staff_id,
        period_month=period_month,
    )
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="commissions-{period_month or "all"}.csv"'
        },
    )


@commissions_router.post(
    "/commissions/accrue/{appointment_id}", response_model=List[StaffCommissionResponse]
)
async def trigger_commission_accrual(
    appointment_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("commissions.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.accrue_for_appointment(
        db=db, organization_id=user.organization_id, appointment_id=appointment_id
    )


@commissions_router.post(
    "/commissions/adjustments",
    response_model=StaffCommissionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_commission_adjustment(
    data: CommissionAdjustmentRequest,
    user: UserSummary = Depends(require_permission("commissions.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.create_adjustment(
        db=db, organization_id=user.organization_id, req=data, actor_user=user
    )


@commissions_router.post(
    "/commissions/{commission_id}/status", response_model=StaffCommissionResponse
)
async def update_commission_status(
    commission_id: uuid.UUID,
    data: CommissionStatusUpdateRequest,
    user: UserSummary = Depends(require_permission("commissions.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await CommissionService.update_commission_status(
        db=db,
        organization_id=user.organization_id,
        commission_id=commission_id,
        req=data,
        actor_user=user,
    )


@commissions_router.get("/reports/staff-performance", response_model=List[StaffPerformanceMetricItem])
async def get_staff_performance_report(
    branch_id: Optional[uuid.UUID] = Query(None),
    staff_id: Optional[uuid.UUID] = Query(None),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    user: UserSummary = Depends(require_permission("commissions.view")),
    db: AsyncSession = Depends(get_db),
):
    """Returns staff KPIs (completed visits, net revenue, utilisation, repeat rate & commissions). Stylists see own record only."""
    end_d = to_date or date.today()
    start_d = from_date or (end_d - timedelta(days=29))
    return await CommissionService.get_staff_performance(
        db=db,
        user=user,
        from_date=start_d,
        to_date=end_d,
        branch_id=branch_id,
        staff_id=staff_id,
    )
