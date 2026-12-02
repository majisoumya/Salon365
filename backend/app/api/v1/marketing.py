"""Customer Segments, Retention Rules & Scheduled Campaigns API Endpoints (Step 22)."""

from datetime import datetime
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.db.session import get_db
from app.models.marketing import Campaign
from app.schemas.auth import UserSummary
from app.schemas.marketing import (
    CampaignCreate,
    CampaignResponse,
    CampaignRunSummaryResponse,
    CampaignStatusUpdate,
    CustomerSegmentCreate,
    CustomerSegmentResponse,
    RetentionRuleResponse,
    RetentionRuleUpdate,
    RetentionRunSummaryResponse,
    SegmentPreviewRequest,
    SegmentPreviewResponse,
)
from app.services.marketing.retention_service import RetentionService
from app.services.marketing.segment_service import SegmentService

marketing_router = APIRouter(prefix="/marketing", tags=["Marketing, Segments & Retention"])


@marketing_router.get("/segments", response_model=List[CustomerSegmentResponse])
async def list_customer_segments(
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists built-in and custom customer segments for the organization."""
    rows = await SegmentService.list_or_init_segments(
        db=db, organization_id=user.organization_id, branch_id=branch_id
    )
    return [CustomerSegmentResponse.model_validate(r) for r in rows]


@marketing_router.post(
    "/segments",
    response_model=CustomerSegmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_customer_segment(
    data: CustomerSegmentCreate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a custom dynamic customer segment using whitelisted behavioral rules."""
    seg = await SegmentService.create_segment(
        db=db, organization_id=user.organization_id, data=data
    )
    return CustomerSegmentResponse.model_validate(seg)


@marketing_router.post("/segments/preview", response_model=SegmentPreviewResponse)
async def preview_customer_segment(
    data: SegmentPreviewRequest,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Evaluates segment criteria over real customer/visit history and returns privacy-masked sample."""
    return await SegmentService.preview_segment(
        db=db,
        organization_id=user.organization_id,
        criteria=data.criteria,
        branch_id=data.branch_id,
        include_opted_out_in_sample=data.include_opted_out_in_sample,
        limit=data.limit,
    )


@marketing_router.get("/retention-rules", response_model=List[RetentionRuleResponse])
async def list_retention_rules(
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists automated retention rules (repeat-service, inactive win-back, birthday, post-treatment)."""
    rows = await RetentionService.list_or_init_rules(
        db=db, organization_id=user.organization_id, branch_id=branch_id
    )
    return [RetentionRuleResponse.model_validate(r) for r in rows]


@marketing_router.put("/retention-rules/{rule_type}", response_model=RetentionRuleResponse)
async def configure_retention_rule(
    rule_type: str,
    data: RetentionRuleUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Enables, disables, or updates criteria/cooldown settings for a retention automation rule."""
    rule = await RetentionService.update_rule(
        db=db,
        organization_id=user.organization_id,
        rule_type=rule_type,
        data=data,
        actor_user=user,
    )
    return RetentionRuleResponse.model_validate(rule)


@marketing_router.post("/retention-rules/run", response_model=RetentionRunSummaryResponse)
async def run_retention_automation(
    branch_id: Optional[uuid.UUID] = Query(None),
    rule_type: Optional[str] = Query(None),
    as_of: Optional[datetime] = Query(None, description="Optional UTC clock override for verification"),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Evaluates enabled retention rules now, honoring consent, quiet hours, cooldowns, and frequency caps."""
    return await RetentionService.run_retention_rules(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        rule_types=[rule_type] if rule_type else None,
        as_of=as_of,
    )


@marketing_router.get("/campaigns", response_model=List[CampaignResponse])
async def list_campaigns(
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists scheduled, running, paused, and completed marketing campaigns."""
    stmt = select(Campaign).where(Campaign.organization_id == user.organization_id)
    if branch_id:
        stmt = stmt.where((Campaign.branch_id.is_(None)) | (Campaign.branch_id == branch_id))
    stmt = stmt.order_by(desc(Campaign.schedule_at)).limit(50)
    rows = (await db.execute(stmt)).scalars().all()
    return [CampaignResponse.model_validate(r) for r in rows]


@marketing_router.post(
    "/campaigns",
    response_model=CampaignResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_campaign(
    data: CampaignCreate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a scheduled template-based marketing campaign targeting a customer segment."""
    camp = await RetentionService.create_campaign(
        db=db, organization_id=user.organization_id, data=data
    )
    return CampaignResponse.model_validate(camp)


@marketing_router.post("/campaigns/{campaign_id}/status", response_model=CampaignResponse)
async def update_campaign_status(
    campaign_id: uuid.UUID,
    data: CampaignStatusUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Pauses, resumes, or cancels a scheduled marketing campaign."""
    camp = await RetentionService.update_campaign_status(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        new_status=data.status,
    )
    return CampaignResponse.model_validate(camp)


@marketing_router.post("/campaigns/process", response_model=CampaignRunSummaryResponse)
async def process_due_campaigns(
    as_of: Optional[datetime] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Processes due scheduled campaigns immediately while enforcing consent and weekly caps."""
    return await RetentionService.process_due_campaigns(
        db=db, organization_id=user.organization_id, as_of=as_of
    )
