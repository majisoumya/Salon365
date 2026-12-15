"""Dashboard Summary and Operational Status API Endpoint."""

import uuid
from datetime import datetime
from typing import Optional
import zoneinfo

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.models.audit import AuditLog
from app.models.catalog import Service, ServiceCategory
from app.models.customer import Customer
from app.models.identity import User, UserBranchRole
from app.models.staff import Staff
from app.models.tenancy import Branch, BranchClosure, BranchHours, Organization
from app.schemas.auth import UserSummary
from app.schemas.dashboard import DashboardSummaryResponse, ModuleStatusItem

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

MODULE_ROADMAP = [
    ModuleStatusItem(
        name="Tenancy & Multi-Branch Operations",
        path="/branches",
        status="live",
        step="Step 6",
        description="Multi-branch identity, operating hours, closures, and operational settings.",
    ),
    ModuleStatusItem(
        name="Staff RBAC & Identity",
        path="/roles",
        status="live",
        step="Step 5",
        description="Role-based access control with branch-scoped authorization and audit trail.",
    ),
    ModuleStatusItem(
        name="Service Catalogue & Dynamic Pricing Rules",
        path="/services",
        status="live",
        step="Step 9 & 15",
        description="Categories, service definitions, branch pricing, off-peak discounts, and urgent surge rules.",
    ),
    ModuleStatusItem(
        name="Client Management & History",
        path="/customers",
        status="live",
        step="Step 11",
        description="Customer directory, visit logs, sensitivities, communication preferences, and staff consultation notes.",
    ),
    ModuleStatusItem(
        name="Staff Profiles & Shift Schedules",
        path="/staff",
        status="live",
        step="Step 10",
        description="Staff profiles, bookability, shift scheduling, leaves, and service skill matrix.",
    ),
    ModuleStatusItem(
        name="Appointments & Multi-Stylist Calendar",
        path="/appointments",
        status="live",
        step="Step 14",
        description="Day/Week/List calendar views, manual booking with quotes, rescheduling, and lifecycle transitions.",
    ),
    ModuleStatusItem(
        name="Billing, Payments & Reconciliation",
        path="/payments",
        status="live",
        step="Step 16",
        description="Payment links, webhook verification, offline counter payments, refunds, and settlement reconciliation.",
    ),
    ModuleStatusItem(
        name="Wallets, Credits & Cancellation Policies",
        path="/wallets",
        status="live",
        step="Step 17",
        description="Configurable cancellation windows, advance forfeiture/carry-forward, FEFO wallet lots, expiry & extensions.",
    ),
    ModuleStatusItem(
        name="Inventory Management",
        path="/inventory",
        status="live",
        step="Step 25",
        description="Branch-scoped stock ledger, manual adjustments, low-stock alerts, and service consumption rules.",
    ),
    ModuleStatusItem(
        name="Marketing & WhatsApp Automation",
        path="/marketing",
        status="live",
        step="Step 21-23",
        description="Automated WhatsApp appointment reminders, retention rules, customer segments, and approved campaigns.",
    ),
    ModuleStatusItem(
        name="Financial & Staff Performance Reports",
        path="/reports",
        status="live",
        step="Step 26-27",
        description="Booked vs recognized revenue, cash collections, wallet liability, cancellations, staff utilisation, and audited CSV exports.",
    ),
]


@router.get(
    "/summary",
    response_model=DashboardSummaryResponse,
    summary="Get authenticated dashboard summary",
)
async def get_dashboard_summary(
    branch_id: Optional[uuid.UUID] = Query(None, description="Active branch ID override"),
    x_branch_id: Optional[str] = Header(None, alias="X-Branch-ID"),
    current_user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns authentic live database counts and operational status for the salon dashboard.
    Enforces tenant and branch security boundaries server-side.
    Zero mock or fake business data.
    """
    from app.core.cache import cached_fetch

    # 1. Resolve Target Branch ID and enforce branch isolation
    target_branch_uuid: Optional[uuid.UUID] = branch_id
    if not target_branch_uuid and x_branch_id:
        try:
            target_branch_uuid = uuid.UUID(x_branch_id)
        except ValueError:
            target_branch_uuid = None

    if not current_user.is_owner:
        assigned_branches = [r.branch_id for r in current_user.roles if r.branch_id is not None]
        if target_branch_uuid is not None:
            if not current_user.can_access_branch(target_branch_uuid):
                raise AppException(
                    code="BRANCH_ACCESS_DENIED",
                    message="You do not have access to the requested branch.",
                    status_code=403,
                )
        elif assigned_branches:
            target_branch_uuid = assigned_branches[0]

    scope_tag = "owner" if current_user.is_owner else "branch"
    cache_key = f"dashboard:summary:{current_user.organization_id}:{scope_tag}:{target_branch_uuid or 'default'}"

    async def _load() -> DashboardSummaryResponse:
        # 2. Combined Single-Round-Trip Aggregate Query (Org Name + 6 KPI Counts)
        org_id = current_user.organization_id
        staff_filter = [Staff.organization_id == org_id, Staff.deleted_at.is_(None), Staff.is_active.is_(True)]
        if not current_user.is_owner and target_branch_uuid is not None:
            staff_filter.append(Staff.branch_id == target_branch_uuid)

        agg_stmt = select(
            Organization.name.label("org_name"),
            select(func.count(Branch.id))
            .where(Branch.organization_id == org_id, Branch.deleted_at.is_(None))
            .scalar_subquery()
            .label("total_branches"),
            select(func.count(Staff.id))
            .where(*staff_filter)
            .scalar_subquery()
            .label("total_staff"),
            select(func.count(AuditLog.id))
            .where(AuditLog.organization_id == org_id)
            .scalar_subquery()
            .label("audit_count"),
            select(func.count(ServiceCategory.id))
            .where(ServiceCategory.organization_id == org_id, ServiceCategory.is_active.is_(True))
            .scalar_subquery()
            .label("categories_count"),
            select(func.count(Service.id))
            .where(Service.organization_id == org_id, Service.deleted_at.is_(None), Service.is_active.is_(True))
            .scalar_subquery()
            .label("active_services_count"),
            select(func.count(Customer.id))
            .where(Customer.organization_id == org_id, Customer.deleted_at.is_(None))
            .scalar_subquery()
            .label("total_customers"),
        ).where(Organization.id == org_id)

        agg_row = (await db.execute(agg_stmt)).first()
        org_name = (agg_row.org_name if agg_row else None) or "Salon360"
        total_branches = int((agg_row.total_branches if agg_row else 0) or 0)
        total_staff = int((agg_row.total_staff if agg_row else 0) or 0)
        audit_count = int((agg_row.audit_count if agg_row else 0) or 0)
        categories_count = int((agg_row.categories_count if agg_row else 0) or 0)
        active_services_count = int((agg_row.active_services_count if agg_row else 0) or 0)
        total_customers = int((agg_row.total_customers if agg_row else 0) or 0)

        # 3. Resolve Active Branch Context in single joined query
        from sqlalchemy.orm import joinedload

        active_branch: Optional[Branch] = None
        if target_branch_uuid:
            branch_stmt = (
                select(Branch)
                .where(
                    Branch.id == target_branch_uuid,
                    Branch.organization_id == org_id,
                    Branch.deleted_at.is_(None),
                )
                .options(joinedload(Branch.hours), joinedload(Branch.closures))
            )
            active_branch = (await db.execute(branch_stmt)).unique().scalar_one_or_none()

        if not active_branch:
            fallback_stmt = (
                select(Branch)
                .where(
                    Branch.organization_id == org_id,
                    Branch.deleted_at.is_(None),
                )
                .options(joinedload(Branch.hours), joinedload(Branch.closures))
                .limit(1)
            )
            active_branch = (await db.execute(fallback_stmt)).unique().scalar_one_or_none()

        is_open_today = False
        today_hours_str = "Not Configured"
        closures_count = 0

        if active_branch:
            try:
                tz = zoneinfo.ZoneInfo(active_branch.timezone)
            except Exception:
                tz = zoneinfo.ZoneInfo("UTC")

            now_local = datetime.now(tz)
            local_weekday = now_local.weekday()

            today_hour_row = next((h for h in active_branch.hours if h.weekday == local_weekday), None)
            if today_hour_row:
                if today_hour_row.is_closed:
                    is_open_today = False
                    today_hours_str = "Closed All Day"
                else:
                    is_open_today = True
                    today_hours_str = f"{today_hour_row.open_time.strftime('%I:%M %p')} - {today_hour_row.close_time.strftime('%I:%M %p')}"

            closures_count = len(active_branch.closures)

        return DashboardSummaryResponse(
            organization_name=org_name,
            organization_id=org_id,
            active_branch_id=active_branch.id if active_branch else None,
            active_branch_name=active_branch.name if active_branch else None,
            active_branch_city=active_branch.city if active_branch else None,
            active_branch_timezone=active_branch.timezone if active_branch else None,
            active_branch_is_open_today=is_open_today,
            active_branch_today_hours=today_hours_str,
            total_branches_count=total_branches,
            active_staff_count=total_staff,
            scheduled_closures_count=closures_count,
            audit_events_count=audit_count,
            active_services_count=active_services_count,
            categories_count=categories_count,
            total_customers_count=total_customers,
            modules=MODULE_ROADMAP,
        )

    return await cached_fetch(db, cache_key, 45.0, _load)
