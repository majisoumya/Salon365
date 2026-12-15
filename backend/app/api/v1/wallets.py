"""Customer Wallet Ledger, Adjustments, Expiry & Liability Report API Endpoints."""

from decimal import Decimal
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import enforce_branch_access, require_permission, resolve_allowed_branch_ids
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.customer import Customer
from app.models.tenancy import Branch
from app.schemas.auth import UserSummary
from app.schemas.customer import normalize_phone_e164
from app.schemas.wallet import (
    BranchWalletsListResponse,
    WalletCreditAdjustmentRequest,
    WalletLiabilityReport,
    WalletLotExtendRequest,
    WalletSummaryResponse,
    WalletTransactionResponse,
)
from app.services.cancellation_service import CancellationService
from app.services.wallet_service import WalletService

router = APIRouter(prefix="/wallets", tags=["Customer Wallet & Credit Lots"])


@router.get("", response_model=BranchWalletsListResponse)
async def list_branch_wallets(
    branch_id: Optional[uuid.UUID] = Query(None, description="Optional branch filter (validated against user scope)"),
    search: Optional[str] = Query(None, description="Search by customer name or phone"),
    wallet_status: Optional[str] = Query(None, description="Filter: all, active, expiring_soon, expired, empty"),
    has_balance: Optional[str] = Query(None, description="Filter: positive, zero"),
    sort_by: str = Query("balance_desc", description="Sort: balance_desc, balance_asc, recent_tx_desc, name_asc"),
    expiring_within_days: int = Query(14, ge=1, le=90),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: UserSummary = Depends(require_permission("wallet.read")),
    db: AsyncSession = Depends(get_db),
):
    """
    Lists customer wallet records and branch summary totals strictly scoped
    to the authenticated user's authorized branch(es). Read-only endpoint.
    """
    if branch_id is not None:
        enforce_branch_access(user, "wallet.read", branch_id)
    allowed_branch_ids = resolve_allowed_branch_ids(user, "wallet.read")
    return await WalletService.list_branch_wallets(
        db=db,
        organization_id=user.organization_id,
        allowed_branch_ids=allowed_branch_ids,
        requested_branch_id=branch_id,
        search=search,
        wallet_status=wallet_status,
        has_balance=has_balance,
        sort_by=sort_by,
        expiring_within_days=expiring_within_days,
        limit=limit,
        offset=offset,
    )


@router.get("/public/eligibility")
async def get_public_wallet_eligibility(
    branch_id: uuid.UUID = Query(...),
    phone: str = Query(..., min_length=7),
    db: AsyncSession = Depends(get_db),
):
    """
    Lightweight booking checkout check: checks whether a returning phone number holds
    spendable wallet credit at the salon organization without exposing full ledger history.
    """
    from app.core.cache import cached_fetch

    async def _get_branch_org():
        branch_res = await db.execute(
            select(Branch).where(Branch.id == branch_id, Branch.is_active == True)
        )
        branch = branch_res.scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Branch '{branch_id}' not found.")
        return branch.organization_id

    branch_org_id = await cached_fetch(db, f"branch:org:{branch_id}", 60.0, _get_branch_org)

    try:
        normalized_phone = normalize_phone_e164(phone)
    except Exception:
        return {
            "customer_found": False,
            "customer_id": None,
            "available_balance": "0.00",
            "wallet_auto_apply": False,
            "wallet_max_apply_percent": 100,
        }

    cust_res = await db.execute(
        select(Customer).where(
            Customer.organization_id == branch_org_id,
            Customer.phone_e164 == normalized_phone,
            Customer.deleted_at.is_(None),
        )
    )
    customer = cust_res.scalar_one_or_none()
    policy = await CancellationService.get_policy(
        db=db, organization_id=branch_org_id, branch_id=branch_id
    )

    if not customer:
        return {
            "customer_found": False,
            "customer_id": None,
            "available_balance": "0.00",
            "wallet_auto_apply": policy.wallet_auto_apply,
            "wallet_max_apply_percent": policy.wallet_max_apply_percent,
        }

    available = await WalletService.get_available_balance(
        db=db, organization_id=branch_org_id, customer_id=customer.id
    )
    return {
        "customer_found": True,
        "customer_id": str(customer.id),
        "available_balance": str(available),
        "wallet_auto_apply": policy.wallet_auto_apply,
        "wallet_max_apply_percent": policy.wallet_max_apply_percent,
    }


@router.get("/liability", response_model=WalletLiabilityReport)
async def get_wallet_liability_report(
    expiring_within_days: int = Query(14, ge=1, le=90),
    user: UserSummary = Depends(require_permission("wallet.read")),
    db: AsyncSession = Depends(get_db),
):
    """Returns organization-wide wallet liability grouped by expiry buckets and expiring-soon lots."""
    return await WalletService.get_liability_report(
        db=db,
        organization_id=user.organization_id,
        expiring_within_days=expiring_within_days,
    )


@router.post("/expire-due")
async def run_wallet_expiry_sweep(
    user: UserSummary = Depends(require_permission("wallet.adjust")),
    db: AsyncSession = Depends(get_db),
):
    """Executes idempotent expiry sweep on overdue credit lots."""
    res = await WalletService.expire_due_lots(
        db=db,
        organization_id=user.organization_id,
    )
    return {
        "expired_lots_count": res["expired_lots_count"],
        "expired_total_amount": str(res["expired_total_amount"]),
    }


@router.get("/customer/{customer_id}", response_model=WalletSummaryResponse)
async def get_customer_wallet(
    customer_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("wallet.read")),
    db: AsyncSession = Depends(get_db),
):
    """Returns customer wallet balance, active FEFO credit lots, and immutable transaction ledger."""
    allowed_branch_ids = resolve_allowed_branch_ids(user, "wallet.read")
    await WalletService.verify_customer_branch_access(
        db=db,
        organization_id=user.organization_id,
        customer_id=customer_id,
        allowed_branch_ids=allowed_branch_ids,
    )
    return await WalletService.get_wallet_summary(
        db=db,
        organization_id=user.organization_id,
        customer_id=customer_id,
    )


@router.post(
    "/customer/{customer_id}/adjust",
    response_model=WalletTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def adjust_customer_wallet(
    customer_id: uuid.UUID,
    data: WalletCreditAdjustmentRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    user: UserSummary = Depends(require_permission("wallet.adjust")),
    db: AsyncSession = Depends(get_db),
):
    """
    Authorized manual wallet credit (goodwill/referral) or manual debit adjustment.
    Mandatory reason and append-only ledger entry enforced.
    """
    from datetime import datetime, timedelta, timezone

    if data.adjustment_type == "debit_manual":
        return await WalletService.debit_wallet_fefo(
            db=db,
            organization_id=user.organization_id,
            customer_id=customer_id,
            amount=data.amount,
            reason=data.reason,
            tx_type="debit_manual",
            branch_id=data.branch_id,
            idempotency_key=idempotency_key,
            actor_type="user",
            actor_id=user.id,
        )

    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=data.expires_in_days)
        if data.expires_in_days
        else None
    )
    return await WalletService.credit_wallet(
        db=db,
        organization_id=user.organization_id,
        customer_id=customer_id,
        amount=data.amount,
        tx_type=data.adjustment_type,
        reason=data.reason,
        expires_at=expires_at,
        branch_id=data.branch_id,
        idempotency_key=idempotency_key,
        actor_type="user",
        actor_id=user.id,
    )


@router.post("/lots/{lot_id}/extend", response_model=WalletTransactionResponse)
async def extend_wallet_credit_lot(
    lot_id: uuid.UUID,
    data: WalletLotExtendRequest,
    user: UserSummary = Depends(require_permission("wallet.extend")),
    db: AsyncSession = Depends(get_db),
):
    """
    Extends the validity date of an open credit lot using reversal-and-reissue
    so original audit history remains immutable.
    """
    policy = await CancellationService.get_policy(db=db, organization_id=user.organization_id)
    return await WalletService.extend_credit_lot(
        db=db,
        organization_id=user.organization_id,
        lot_id=lot_id,
        new_expires_at=data.new_expires_at,
        reason=data.reason,
        user=user,
        max_extension_days=policy.max_extension_days,
    )
