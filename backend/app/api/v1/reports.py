"""Step 27: Financial Reconciliation, Revenue Definitions & Operational Reports API."""

from datetime import date
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.reports import (
    CancellationReportResponse,
    CustomerTrendsResponse,
    FinanceReportResponse,
    ReportsOverviewResponse,
    ServiceAnalyticsResponse,
    WalletLiabilityResponse,
)
from app.services.reporting_service import ReportingService

reports_router = APIRouter(prefix="/reports", tags=["Reports & Business Analytics"])


@reports_router.get("/overview", response_model=ReportsOverviewResponse)
async def get_reports_overview(
    from_date: Optional[date] = Query(None, description="Inclusive start calendar date (YYYY-MM-DD)"),
    to_date: Optional[date] = Query(None, description="Inclusive end calendar date (YYYY-MM-DD)"),
    branch_id: Optional[uuid.UUID] = Query(None, description="Optional branch scope"),
    source: Optional[str] = Query(None, description="Optional appointment booking source filter"),
    staff_id: Optional[uuid.UUID] = Query(None, description="Optional staff filter"),
    user: UserSummary = Depends(require_permission("reports.view")),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns live database appointment statuses, explicit revenue definitions
    (booked, completed/recognized, collected, refunds, wallet applied, receivables),
    source mix, daily trends, and prior-period comparison deltas.
    """
    return await ReportingService.get_overview_report(
        db=db,
        user=user,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
        source_filter=source,
        staff_id=staff_id,
    )


@reports_router.get("/finance", response_model=FinanceReportResponse)
async def get_finance_report(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("reports.finance")),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns payment collections by tender & purpose, deposit funnel reconciliation,
    refund totals, and completed unpaid appointments (accounts receivable).
    """
    return await ReportingService.get_finance_report(
        db=db,
        user=user,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
    )


@reports_router.get("/cancellations", response_model=CancellationReportResponse)
async def get_cancellation_report(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("reports.view")),
    db: AsyncSession = Depends(get_db),
):
    """Returns cancellation/no-show rates, lost booking value, policy outcomes, and recent logs."""
    return await ReportingService.get_cancellation_report(
        db=db,
        user=user,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
    )


@reports_router.get("/wallet-liability", response_model=WalletLiabilityResponse)
async def get_wallet_liability_report(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("reports.finance")),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns organization-wide customer wallet liability, open-lot audit reconciliation,
    expiring credit windows (14d/30d), period flows, and top wallet holders.
    """
    return await ReportingService.get_wallet_liability_report(
        db=db,
        user=user,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
    )


@reports_router.get("/services", response_model=ServiceAnalyticsResponse)
async def get_service_analytics(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    branch_id: Optional[uuid.UUID] = Query(None),
    staff_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("reports.view")),
    db: AsyncSession = Depends(get_db),
):
    """Returns recognized line revenue, volume, and revenue share by service and category."""
    return await ReportingService.get_service_analytics(
        db=db,
        user=user,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
        staff_id=staff_id,
    )


@reports_router.get("/customers", response_model=CustomerTrendsResponse)
async def get_customer_trends(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("reports.view")),
    db: AsyncSession = Depends(get_db),
):
    """Returns new vs returning visitors, profile signups, opt-in rates, acquisition sources, and top clients."""
    return await ReportingService.get_customer_trends(
        db=db,
        user=user,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
    )


@reports_router.get("/export")
async def export_report_csv(
    report_type: str = Query(
        "overview",
        pattern=r"^(overview|finance|cancellations|services|customers)$",
        description="Report dataset to export",
    ),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("reports.finance")),
    db: AsyncSession = Depends(get_db),
):
    """Exports the selected report as a formula-safe CSV file and records an immutable audit event."""
    csv_text = await ReportingService.export_report_csv(
        db=db,
        user=user,
        report_type=report_type,
        from_date=from_date,
        to_date=to_date,
        branch_id=branch_id,
    )
    filename = f"salon360-{report_type}-{(from_date.isoformat() if from_date else 'recent')}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
