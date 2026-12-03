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
    # 1. Resolve Target Branch ID
    target_branch_uuid: Optional[uuid.UUID] = branch_id
    if not target_branch_uuid and x_branch_id:
        try:
            target_branch_uuid = uuid.UUID(x_branch_id)
        except ValueError:
            target_branch_uuid = None

    # 2. Query Organization Info
    org_stmt = select(Organization).where(Organization.id == current_user.organization_id)
    org = (await db.execute(org_stmt)).scalar_one_or_none()
    org_name = org.name if org else "Salon360"

    # 3. Query Real Database Counts
    # Branch count
    branch_count_stmt = select(func.count(Branch.id)).where(
        Branch.organization_id == current_user.organization_id,
        Branch.deleted_at.is_(None),
    )
    total_branches = (await db.execute(branch_count_stmt)).scalar() or 0

    # Staff workforce count
    staff_count_stmt = select(func.count(Staff.id)).where(
        Staff.organization_id == current_user.organization_id,
        Staff.deleted_at.is_(None),
        Staff.is_active.is_(True),
    )
    total_staff = (await db.execute(staff_count_stmt)).scalar() or 0

    # Audit log count
    audit_count_stmt = select(func.count(AuditLog.id)).where(
        AuditLog.organization_id == current_user.organization_id
    )
    audit_count = (await db.execute(audit_count_stmt)).scalar() or 0

    # Service & Category counts
    cat_count_stmt = select(func.count(ServiceCategory.id)).where(
        ServiceCategory.organization_id == current_user.organization_id,
        ServiceCategory.is_active.is_(True),
    )
    categories_count = (await db.execute(cat_count_stmt)).scalar() or 0

    srv_count_stmt = select(func.count(Service.id)).where(
        Service.organization_id == current_user.organization_id,
        Service.deleted_at.is_(None),
        Service.is_active.is_(True),
    )
    active_services_count = (await db.execute(srv_count_stmt)).scalar() or 0

    # Total customers count
    cust_count_stmt = select(func.count(Customer.id)).where(
        Customer.organization_id == current_user.organization_id,
        Customer.deleted_at.is_(None),
    )
    total_customers = (await db.execute(cust_count_stmt)).scalar() or 0

    # 4. Resolve Active Branch Context
    active_branch: Optional[Branch] = None
    if target_branch_uuid:
        # Verify access & existence
        branch_stmt = (
            select(Branch)
            .where(
                Branch.id == target_branch_uuid,
                Branch.organization_id == current_user.organization_id,
                Branch.deleted_at.is_(None),
            )
            .options(
                selectinload(Branch.hours),
                selectinload(Branch.closures),
            )
        )
        active_branch = (await db.execute(branch_stmt)).scalar_one_or_none()

    # Fallback to first available branch if none selected or invalid
    if not active_branch:
        fallback_stmt = (
            select(Branch)
            .where(
                Branch.organization_id == current_user.organization_id,
                Branch.deleted_at.is_(None),
            )
            .options(
                selectinload(Branch.hours),
                selectinload(Branch.closures),
            )
            .limit(1)
        )
        active_branch = (await db.execute(fallback_stmt)).scalar_one_or_none()

    # Determine branch today hours & open status
    is_open_today = False
    today_hours_str = "Not Configured"
    closures_count = 0

    if active_branch:
        # Determine local weekday in branch timezone
        try:
            tz = zoneinfo.ZoneInfo(active_branch.timezone)
        except Exception:
            tz = zoneinfo.ZoneInfo("UTC")

        now_local = datetime.now(tz)
        local_weekday = now_local.weekday()  # 0=Monday, 6=Sunday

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
        organization_id=current_user.organization_id,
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
