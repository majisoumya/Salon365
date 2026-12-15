"""Pricing & Quotation Engine API Endpoints."""

import uuid
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_optional_current_user, require_permission
from app.core.errors import AppException, NotFoundError
from app.db.session import get_db
from app.models.pricing import PricingRule
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.pricing import (
    PricingQuote,
    PricingRuleCreate,
    PricingRuleResponse,
    PricingRuleUpdate,
    QuoteRequest,
)
from app.services.pricing_service import PricingService

router = APIRouter(prefix="/pricing", tags=["Pricing & Rules Engine"])


@router.get("/public/offers")
async def list_public_offers(
    branch_id: Optional[uuid.UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Returns active promotional and off-peak offers for the public customer landing page."""
    from datetime import date
    from app.core.cache import cached_fetch

    async def _load():
        today = date.today()
        stmt = select(PricingRule).where(
            PricingRule.is_active.is_(True),
            PricingRule.rule_type.in_(("promotional", "off_peak_discount")),
            or_(PricingRule.valid_from.is_(None), PricingRule.valid_from <= today),
            or_(PricingRule.valid_to.is_(None), PricingRule.valid_to >= today),
        )
        if branch_id:
            stmt = stmt.where(
                or_(PricingRule.branch_id.is_(None), PricingRule.branch_id == branch_id)
            )
        stmt = stmt.order_by(PricingRule.priority.desc(), PricingRule.created_at.desc()).limit(6)
        rows = (await db.execute(stmt)).scalars().all()
        offers = []
        for r in rows:
            val_str = f"{int(r.adjustment_value)}%" if r.adjustment_type == "percent" and r.adjustment_value == int(r.adjustment_value) else (
                f"{r.adjustment_value}%" if r.adjustment_type == "percent" else f"₹{r.adjustment_value}"
            )
            badge = f"{val_str} OFF"
            offers.append({
                "id": str(r.id),
                "code": (r.conditions or {}).get("promo_code") or r.rule_type.upper(),
                "title": r.name,
                "description": r.description,
                "badgeText": badge,
            })
        return offers

    cache_key = f"public:offers:{branch_id or 'all'}"
    return await cached_fetch(db, cache_key, 60.0, _load)


@router.post("/quote", response_model=PricingQuote)
async def calculate_quote(
    request: QuoteRequest,
    db: AsyncSession = Depends(get_db),
    user: Optional[UserSummary] = Depends(get_optional_current_user),
):
    """
    Calculates a real-time booking quote with itemized discounts, notice-based surge pricing,
    advance deposit requirements, and immutable audit snapshot.
    Accessible publicly by booking widgets as well as authorized front-desk staff.
    """
    if user and user.organization_id:
        org_id = user.organization_id
    else:
        from app.core.cache import cached_fetch

        async def _get_branch_org():
            branch_res = await db.execute(
                select(Branch).where(Branch.id == request.branch_id, Branch.is_active == True)
            )
            branch = branch_res.scalar_one_or_none()
            if not branch:
                raise NotFoundError(f"Branch '{request.branch_id}' not found or inactive.")
            return branch.organization_id

        org_id = await cached_fetch(db, f"branch:org:{request.branch_id}", 60.0, _get_branch_org)

    return await PricingService.calculate_quote(
        db=db,
        organization_id=org_id,
        request=request,
    )


@router.get("/rules", response_model=List[PricingRuleResponse])
async def list_pricing_rules(
    branch_id: Optional[uuid.UUID] = Query(None, description="Filter rules by specific salon branch"),
    rule_type: Optional[str] = Query(None, description="Filter by rule type (off_peak_discount, surge_urgent, etc.)"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists configurable pricing rules for the organization and its branches."""
    from app.core.cache import cached_fetch

    cache_key = f"pricing:rules:{user.organization_id}:{branch_id}:{rule_type}:{is_active}"

    async def _load() -> List[PricingRuleResponse]:
        conditions = [PricingRule.organization_id == user.organization_id]
        if branch_id:
            conditions.append(or_(PricingRule.branch_id == branch_id, PricingRule.branch_id.is_(None)))
        if rule_type:
            conditions.append(PricingRule.rule_type == rule_type)
        if is_active is not None:
            conditions.append(PricingRule.is_active == is_active)

        stmt = select(PricingRule).where(*conditions).order_by(PricingRule.priority.desc(), PricingRule.created_at.desc())
        res = await db.execute(stmt)
        return [PricingRuleResponse.model_validate(r) for r in res.scalars().all()]

    return await cached_fetch(db, cache_key, 45.0, _load)


@router.post("/rules", response_model=PricingRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_pricing_rule(
    data: PricingRuleCreate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a new pricing or surge rule."""
    if data.branch_id:
        # Verify branch belongs to org
        br_res = await db.execute(
            select(Branch).where(Branch.id == data.branch_id, Branch.organization_id == user.organization_id)
        )
        if not br_res.scalar_one_or_none():
            raise NotFoundError(f"Branch '{data.branch_id}' not found in your organization.")

    now_utc = datetime.now(timezone.utc)
    rule = PricingRule(
        id=uuid.uuid4(),
        organization_id=user.organization_id,
        branch_id=data.branch_id,
        name=data.name.strip(),
        rule_type=data.rule_type,
        description=data.description.strip() if data.description else None,
        conditions=data.conditions,
        adjustment_type=data.adjustment_type,
        adjustment_value=data.adjustment_value,
        max_adjustment=data.max_adjustment,
        priority=data.priority,
        stackable=data.stackable,
        valid_from=data.valid_from,
        valid_to=data.valid_to,
        is_active=data.is_active,
        created_at=now_utc,
        updated_at=now_utc,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    from app.core.cache import app_cache
    app_cache.invalidate_prefix("pricing:")
    app_cache.invalidate_prefix("public:offers")
    return rule


@router.patch("/rules/{rule_id}", response_model=PricingRuleResponse)
async def update_pricing_rule(
    rule_id: uuid.UUID,
    data: PricingRuleUpdate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Updates an existing pricing rule."""
    res = await db.execute(
        select(PricingRule).where(
            PricingRule.id == rule_id,
            PricingRule.organization_id == user.organization_id,
        )
    )
    rule = res.scalar_one_or_none()
    if not rule:
        raise NotFoundError(f"Pricing rule '{rule_id}' not found.")

    update_dict = data.model_dump(exclude_unset=True)
    for field, val in update_dict.items():
        setattr(rule, field, val)

    await db.commit()
    await db.refresh(rule)
    from app.core.cache import app_cache
    app_cache.invalidate_prefix("pricing:")
    app_cache.invalidate_prefix("public:offers")
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_pricing_rule(
    rule_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Deletes a pricing rule."""
    res = await db.execute(
        select(PricingRule).where(
            PricingRule.id == rule_id,
            PricingRule.organization_id == user.organization_id,
        )
    )
    rule = res.scalar_one_or_none()
    if not rule:
        raise NotFoundError(f"Pricing rule '{rule_id}' not found.")

    await db.delete(rule)
    await db.commit()
    from app.core.cache import app_cache
    app_cache.invalidate_prefix("pricing:")
    app_cache.invalidate_prefix("public:offers")
    return None
