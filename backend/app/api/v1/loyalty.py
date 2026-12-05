"""Loyalty, Membership, Prepaid Package & Referral API Endpoints (Step 24)."""

from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import app_cache, cached_fetch
from app.core.deps import require_permission
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.loyalty import (
    CustomerMembershipResponse,
    CustomerPackageResponse,
    CustomerReferralSummaryResponse,
    LoyaltyAdjustRequest,
    LoyaltyRedeemRequest,
    LoyaltyRedeemResponse,
    LoyaltySettingsSchema,
    LoyaltySettingsUpdate,
    LoyaltySummaryResponse,
    MembershipCancelRequest,
    MembershipEnrollRequest,
    MembershipPlanCreate,
    MembershipPlanResponse,
    MembershipPlanUpdate,
    PackageConsumeRequest,
    PackagePlanCreate,
    PackagePlanResponse,
    PackagePlanUpdate,
    PackagePurchaseRequest,
    PackageReverseRequest,
    ReferralRegisterRequest,
    ReferralResponse,
    ReferralValidateRequest,
    ReferralValidateResponse,
)
from app.services.loyalty.benefits_service import BenefitsService
from app.services.loyalty.loyalty_service import LoyaltyService

loyalty_router = APIRouter(tags=["Loyalty, Memberships, Packages & Referrals"])


# ============================================================================
# LOYALTY SETTINGS, LEDGER & REDEMPTION
# ============================================================================


@loyalty_router.get("/loyalty/settings", response_model=LoyaltySettingsSchema)
async def get_loyalty_settings(
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await LoyaltyService.get_settings(
        db=db, organization_id=user.organization_id, branch_id=branch_id
    )


@loyalty_router.put("/loyalty/settings", response_model=LoyaltySettingsSchema)
async def update_loyalty_settings(
    data: LoyaltySettingsUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await LoyaltyService.update_settings(
        db=db, organization_id=user.organization_id, data=data, actor_user=user
    )


@loyalty_router.get("/customers/{customer_id}/loyalty", response_model=LoyaltySummaryResponse)
async def get_customer_loyalty(
    customer_id: uuid.UUID,
    branch_id: Optional[uuid.UUID] = Query(None),
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await LoyaltyService.get_customer_loyalty(
        db=db, organization_id=user.organization_id, customer_id=customer_id, branch_id=branch_id
    )


@loyalty_router.post(
    "/customers/{customer_id}/loyalty/redeem", response_model=LoyaltyRedeemResponse
)
async def redeem_customer_loyalty_points(
    customer_id: uuid.UUID,
    data: LoyaltyRedeemRequest,
    user: UserSummary = Depends(require_permission("payments.record")),
    db: AsyncSession = Depends(get_db),
):
    return await LoyaltyService.redeem_points(
        db=db, organization_id=user.organization_id, customer_id=customer_id, req=data, actor_user=user
    )


@loyalty_router.post(
    "/customers/{customer_id}/loyalty/adjust", response_model=LoyaltySummaryResponse
)
async def adjust_customer_loyalty_points(
    customer_id: uuid.UUID,
    data: LoyaltyAdjustRequest,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await LoyaltyService.adjust_points(
        db=db, organization_id=user.organization_id, customer_id=customer_id, req=data, actor_user=user
    )


# ============================================================================
# MEMBERSHIP PLANS & CUSTOMER SUBSCRIPTIONS
# ============================================================================


@loyalty_router.get("/membership-plans", response_model=List[MembershipPlanResponse])
async def list_membership_plans(
    include_inactive: bool = Query(False),
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await cached_fetch(
        db,
        f"loyalty:membership_plans:{user.organization_id}:{include_inactive}",
        45.0,
        lambda: BenefitsService.list_membership_plans(
            db=db, organization_id=user.organization_id, include_inactive=include_inactive
        ),
    )


@loyalty_router.post(
    "/membership-plans", response_model=MembershipPlanResponse, status_code=status.HTTP_201_CREATED
)
async def create_membership_plan(
    data: MembershipPlanCreate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await BenefitsService.create_membership_plan(
        db=db, organization_id=user.organization_id, data=data, actor_user=user
    )
    app_cache.invalidate_prefix("loyalty:")
    return res


@loyalty_router.put("/membership-plans/{plan_id}", response_model=MembershipPlanResponse)
async def update_membership_plan(
    plan_id: uuid.UUID,
    data: MembershipPlanUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await BenefitsService.update_membership_plan(
        db=db, organization_id=user.organization_id, plan_id=plan_id, data=data, actor_user=user
    )
    app_cache.invalidate_prefix("loyalty:")
    return res


@loyalty_router.get(
    "/customers/{customer_id}/memberships", response_model=List[CustomerMembershipResponse]
)
async def list_customer_memberships(
    customer_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.list_customer_memberships(
        db=db, organization_id=user.organization_id, customer_id=customer_id
    )


@loyalty_router.post(
    "/customers/{customer_id}/memberships",
    response_model=CustomerMembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
async def enroll_customer_membership(
    customer_id: uuid.UUID,
    data: MembershipEnrollRequest,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.enroll_customer_membership(
        db=db, organization_id=user.organization_id, customer_id=customer_id, req=data, actor_user=user
    )


@loyalty_router.post(
    "/customers/{customer_id}/memberships/{membership_id}/cancel",
    response_model=CustomerMembershipResponse,
)
async def cancel_customer_membership(
    customer_id: uuid.UUID,
    membership_id: uuid.UUID,
    data: MembershipCancelRequest,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.cancel_customer_membership(
        db=db,
        organization_id=user.organization_id,
        customer_id=customer_id,
        membership_id=membership_id,
        reason=data.reason,
        actor_user=user,
    )


# ============================================================================
# PREPAID PACKAGES & SESSION CONSUMPTION
# ============================================================================


@loyalty_router.get("/package-plans", response_model=List[PackagePlanResponse])
async def list_package_plans(
    include_inactive: bool = Query(False),
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await cached_fetch(
        db,
        f"loyalty:package_plans:{user.organization_id}:{include_inactive}",
        45.0,
        lambda: BenefitsService.list_package_plans(
            db=db, organization_id=user.organization_id, include_inactive=include_inactive
        ),
    )


@loyalty_router.post(
    "/package-plans", response_model=PackagePlanResponse, status_code=status.HTTP_201_CREATED
)
async def create_package_plan(
    data: PackagePlanCreate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await BenefitsService.create_package_plan(
        db=db, organization_id=user.organization_id, data=data, actor_user=user
    )
    app_cache.invalidate_prefix("loyalty:")
    return res


@loyalty_router.put("/package-plans/{plan_id}", response_model=PackagePlanResponse)
async def update_package_plan(
    plan_id: uuid.UUID,
    data: PackagePlanUpdate,
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await BenefitsService.update_package_plan(
        db=db, organization_id=user.organization_id, plan_id=plan_id, data=data, actor_user=user
    )
    app_cache.invalidate_prefix("loyalty:")
    return res


@loyalty_router.get(
    "/customers/{customer_id}/packages", response_model=List[CustomerPackageResponse]
)
async def list_customer_packages(
    customer_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.list_customer_packages(
        db=db, organization_id=user.organization_id, customer_id=customer_id
    )


@loyalty_router.post(
    "/customers/{customer_id}/packages",
    response_model=CustomerPackageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def sell_customer_package(
    customer_id: uuid.UUID,
    data: PackagePurchaseRequest,
    user: UserSummary = Depends(require_permission("payments.record")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.sell_customer_package(
        db=db, organization_id=user.organization_id, customer_id=customer_id, req=data, actor_user=user
    )


@loyalty_router.post(
    "/customers/{customer_id}/packages/{package_id}/consume",
    response_model=CustomerPackageResponse,
)
async def consume_customer_package_session(
    customer_id: uuid.UUID,
    package_id: uuid.UUID,
    data: PackageConsumeRequest,
    user: UserSummary = Depends(require_permission("appointments.write")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.consume_package_session(
        db=db,
        organization_id=user.organization_id,
        customer_id=customer_id,
        package_id=package_id,
        req=data,
        actor_user=user,
    )


@loyalty_router.post(
    "/customers/{customer_id}/packages/{package_id}/transactions/{tx_id}/reverse",
    response_model=CustomerPackageResponse,
)
async def reverse_customer_package_session(
    customer_id: uuid.UUID,
    package_id: uuid.UUID,
    tx_id: uuid.UUID,
    data: PackageReverseRequest,
    user: UserSummary = Depends(require_permission("payments.record")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.reverse_package_session(
        db=db,
        organization_id=user.organization_id,
        customer_id=customer_id,
        package_id=package_id,
        tx_id=tx_id,
        req=data,
        actor_user=user,
    )


# ============================================================================
# REFERRAL VALIDATION & TRACKING
# ============================================================================


@loyalty_router.get("/referrals", response_model=List[ReferralResponse])
async def list_organization_referrals(
    status_filter: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("marketing.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await cached_fetch(
        db,
        f"loyalty:referrals:{user.organization_id}:{status_filter}:{limit}",
        30.0,
        lambda: BenefitsService.list_referrals(
            db=db, organization_id=user.organization_id, status_filter=status_filter, limit=limit
        ),
    )


@loyalty_router.get(
    "/customers/{customer_id}/referrals", response_model=CustomerReferralSummaryResponse
)
async def get_customer_referral_summary(
    customer_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.get_customer_referral_summary(
        db=db, organization_id=user.organization_id, customer_id=customer_id
    )


@loyalty_router.post("/referrals/validate", response_model=ReferralValidateResponse)
async def validate_referral_authenticated(
    data: ReferralValidateRequest,
    user: UserSummary = Depends(require_permission("customers.read")),
    db: AsyncSession = Depends(get_db),
):
    return await BenefitsService.validate_referral_code(
        db=db, organization_id=user.organization_id, req=data
    )


@loyalty_router.post("/public/referrals/validate", response_model=ReferralValidateResponse)
async def validate_referral_public(
    data: ReferralValidateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Public booking referral validation endpoint scoped strictly by active branch."""
    if not data.branch_id:
        return ReferralValidateResponse(
            valid=False, code=data.code.strip().upper(), message="Branch ID is required."
        )
    branch = (
        await db.execute(
            select(Branch).where(Branch.id == data.branch_id, Branch.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if not branch:
        raise NotFoundError(f"Branch '{data.branch_id}' not found.")
    return await BenefitsService.validate_referral_code(
        db=db, organization_id=branch.organization_id, req=data
    )


@loyalty_router.post(
    "/referrals/register", response_model=ReferralResponse, status_code=status.HTTP_201_CREATED
)
async def register_customer_referral(
    data: ReferralRegisterRequest,
    user: UserSummary = Depends(require_permission("customers.write")),
    db: AsyncSession = Depends(get_db),
):
    ref = await BenefitsService.register_referral(
        db=db, organization_id=user.organization_id, req=data, actor_user=user
    )
    return ReferralResponse.model_validate(ref)
