"""Customer Segments, Retention Rules & Marketing Campaigns API Endpoints (Steps 22-23)."""

from datetime import datetime
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import app_cache, cached_fetch
from app.core.deps import require_permission
from app.db.session import get_db
from app.models.marketing import Campaign
from app.models.pricing import PricingRule
from app.schemas.auth import UserSummary
from app.schemas.marketing import (
    CampaignAnalyticsResponse,
    CampaignApprovalDecision,
    CampaignCreate,
    CampaignPreviewResponse,
    CampaignResponse,
    CampaignRunSummaryResponse,
    CampaignStatusUpdate,
    CampaignUpdate,
    CustomerSegmentCreate,
    CustomerSegmentResponse,
    RetentionRuleResponse,
    RetentionRuleUpdate,
    RetentionRunSummaryResponse,
    SegmentPreviewRequest,
    SegmentPreviewResponse,
)
from app.schemas.pricing import PricingRuleResponse
from app.services.marketing.campaign_service import CampaignService
from app.services.marketing.retention_service import RetentionService
from app.services.marketing.segment_service import SegmentService

marketing_router = APIRouter(prefix="/marketing", tags=["Marketing, Segments & Retention"])


@marketing_router.get("/pricing-rules", response_model=List[PricingRuleResponse])
async def list_approved_offer_pricing_rules(
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists active promotional and off-peak pricing rules approved for linking to campaigns."""
    async def _load() -> List[PricingRuleResponse]:
        stmt = select(PricingRule).where(
            PricingRule.organization_id == user.organization_id,
            PricingRule.is_active.is_(True),
            PricingRule.rule_type.in_(("promotional", "off_peak_discount")),
        )
        if branch_id:
            stmt = stmt.where(
                or_(PricingRule.branch_id.is_(None), PricingRule.branch_id == branch_id)
            )
        stmt = stmt.order_by(PricingRule.priority.desc(), PricingRule.created_at.desc())
        rows = (await db.execute(stmt)).scalars().all()
        return [PricingRuleResponse.model_validate(r) for r in rows]

    return await cached_fetch(db, f"marketing:pricing_rules:{user.organization_id}:{branch_id}", 30.0, _load)


@marketing_router.get("/segments", response_model=List[CustomerSegmentResponse])
async def list_customer_segments(
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists built-in and custom customer segments for the organization."""
    async def _load() -> List[CustomerSegmentResponse]:
        rows = await SegmentService.list_or_init_segments(
            db=db, organization_id=user.organization_id, branch_id=branch_id
        )
        return [CustomerSegmentResponse.model_validate(r) for r in rows]

    return await cached_fetch(db, f"marketing:segments:{user.organization_id}:{branch_id}", 30.0, _load)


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
    app_cache.invalidate_prefix("marketing:")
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
    async def _load() -> List[RetentionRuleResponse]:
        rows = await RetentionService.list_or_init_rules(
            db=db, organization_id=user.organization_id, branch_id=branch_id
        )
        return [RetentionRuleResponse.model_validate(r) for r in rows]

    return await cached_fetch(db, f"marketing:retention:{user.organization_id}:{branch_id}", 30.0, _load)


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
    app_cache.invalidate_prefix("marketing:")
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
    """Lists draft, pending-approval, scheduled, paused, and completed marketing campaigns."""
    async def _load() -> List[CampaignResponse]:
        stmt = select(Campaign).where(Campaign.organization_id == user.organization_id)
        if branch_id:
            stmt = stmt.where((Campaign.branch_id.is_(None)) | (Campaign.branch_id == branch_id))
        stmt = stmt.order_by(desc(Campaign.schedule_at)).limit(50)
        rows = (await db.execute(stmt)).scalars().all()
        return [CampaignResponse.model_validate(r) for r in rows]

    return await cached_fetch(db, f"marketing:campaigns:{user.organization_id}:{branch_id}", 20.0, _load)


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
    """Creates a draft or pending-approval campaign bound to a validated offer/pricing rule."""
    camp = await CampaignService.create_campaign(
        db=db, organization_id=user.organization_id, data=data, actor_user=user
    )
    app_cache.invalidate_prefix("marketing:")
    return CampaignResponse.model_validate(camp)


@marketing_router.put("/campaigns/{campaign_id}", response_model=CampaignResponse)
async def update_campaign(
    campaign_id: uuid.UUID,
    data: CampaignUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Edits a draft, pending, or paused campaign and resets approval for modified offers/audiences."""
    camp = await CampaignService.update_campaign(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        data=data,
        actor_user=user,
    )
    app_cache.invalidate_prefix("marketing:")
    return CampaignResponse.model_validate(camp)


@marketing_router.post("/campaigns/{campaign_id}/preview", response_model=CampaignPreviewResponse)
async def preview_campaign(
    campaign_id: uuid.UUID,
    limit: int = Query(10, ge=1, le=50),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Returns rendered template preview, validated offer metadata, and masked audience sample."""
    return await CampaignService.preview_campaign(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        limit=limit,
    )


@marketing_router.post("/campaigns/{campaign_id}/submit", response_model=CampaignResponse)
async def submit_campaign_for_approval(
    campaign_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Submits a draft campaign for authorized approval."""
    camp = await CampaignService.submit_for_approval(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        actor_user=user,
    )
    return CampaignResponse.model_validate(camp)


@marketing_router.post("/campaigns/{campaign_id}/approve", response_model=CampaignResponse)
async def approve_campaign(
    campaign_id: uuid.UUID,
    data: Optional[CampaignApprovalDecision] = None,
    user: UserSummary = Depends(require_permission("marketing.approve")),
    db: AsyncSession = Depends(get_db),
):
    """Authorized approval endpoint activating linked promo rules and scheduling bulk delivery."""
    camp = await CampaignService.approve_campaign(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        actor_user=user,
        note=data.note if data else None,
    )
    return CampaignResponse.model_validate(camp)


@marketing_router.post("/campaigns/{campaign_id}/reject", response_model=CampaignResponse)
async def reject_campaign(
    campaign_id: uuid.UUID,
    data: Optional[CampaignApprovalDecision] = None,
    user: UserSummary = Depends(require_permission("marketing.approve")),
    db: AsyncSession = Depends(get_db),
):
    """Rejects a pending campaign and deactivates any linked campaign-only promo pricing rule."""
    camp = await CampaignService.reject_campaign(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        actor_user=user,
        note=data.note if data else None,
    )
    return CampaignResponse.model_validate(camp)


@marketing_router.post("/campaigns/{campaign_id}/status", response_model=CampaignResponse)
async def update_campaign_status(
    campaign_id: uuid.UUID,
    data: CampaignStatusUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Pauses, resumes, or cancels a campaign (cannot schedule unapproved campaigns)."""
    camp = await CampaignService.update_campaign_status(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
        new_status=data.status,
    )
    return CampaignResponse.model_validate(camp)


@marketing_router.get("/campaigns/{campaign_id}/analytics", response_model=CampaignAnalyticsResponse)
async def get_campaign_analytics(
    campaign_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Returns delivery, read, opt-out skip, frequency cap, and 7-day booking attribution metrics."""
    return await CampaignService.get_campaign_analytics(
        db=db,
        organization_id=user.organization_id,
        campaign_id=campaign_id,
    )


@marketing_router.post("/campaigns/process", response_model=CampaignRunSummaryResponse)
async def process_due_campaigns(
    as_of: Optional[datetime] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Processes approved due scheduled campaigns while enforcing consent and weekly caps."""
    return await RetentionService.process_due_campaigns(
        db=db, organization_id=user.organization_id, as_of=as_of
    )
