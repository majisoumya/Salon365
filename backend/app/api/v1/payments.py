"""Payment Processing, Gateway Verification, Refunds, Webhooks, and Reconciliation Endpoints."""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import app_cache, cached_fetch, user_scope_key
from app.core.deps import get_optional_current_user, require_permission
from app.core.errors import NotFoundError
from app.db.session import get_db
from app.models.appointment import Appointment
from app.models.payment import Payment
from app.schemas.auth import UserSummary
from app.schemas.payment import (
    GatewayStatusSummary,
    PaymentCreateAdvanceLinkRequest,
    PaymentListResponse,
    PaymentPublicStatusResponse,
    PaymentRecordOfflineRequest,
    PaymentResponse,
    ReconciliationExceptionResponse,
    ReconciliationResolveRequest,
    ReconciliationRunRequest,
    ReconciliationRunResponse,
    RefundCreateRequest,
    RefundResponse,
)
from app.services.payment.payment_service import (
    PaymentService,
    get_gateway_configuration_summary,
)

router = APIRouter(prefix="/payments", tags=["Payment Processing & Reconciliation"])


@router.get("/gateway-status", response_model=GatewayStatusSummary)
async def get_gateway_status(
    user: UserSummary = Depends(require_permission("payments.read")),
):
    """Returns non-secret gateway configuration state (provider mode, sandbox/live readiness)."""
    return get_gateway_configuration_summary()


@router.post("/advance-link", response_model=PaymentResponse)
async def create_advance_payment_link(
    data: PaymentCreateAdvanceLinkRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    user: Optional[UserSummary] = Depends(get_optional_current_user),
):
    """
    Creates or retrieves an active hosted payment link for an appointment requiring an advance deposit.
    Enforces deposit eligibility and ensures appointments cannot be falsely confirmed without verification.
    """
    if user and user.organization_id:
        org_id = user.organization_id
    else:
        res = await db.execute(
            select(Appointment.organization_id).where(Appointment.id == data.appointment_id)
        )
        org_id = res.scalar_one_or_none()
        if not org_id:
            raise HTTPException(status_code=404, detail="Appointment not found.")

    payment = await PaymentService.create_advance_payment_link(
        db=db,
        organization_id=org_id,
        appointment_id=data.appointment_id,
        callback_url=data.callback_url,
        expire_minutes=data.expire_minutes or 15,
        retry_failed=data.retry_failed,
        idempotency_key=idempotency_key,
        user=user,
    )
    return payment


@router.get("/public/{payment_id}/status", response_model=PaymentPublicStatusResponse)
async def get_public_payment_status(
    payment_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Safe customer checkout/return status lookup.
    Never modifies payment status from client query parameters.
    """
    res = await db.execute(select(Payment).where(Payment.id == payment_id))
    payment = res.scalar_one_or_none()
    if not payment:
        raise NotFoundError(f"Payment '{payment_id}' not found.")

    return PaymentPublicStatusResponse(
        payment_id=payment.id,
        appointment_id=payment.appointment_id,
        status=payment.status,
        amount=payment.amount,
        currency=payment.currency,
        gateway=payment.gateway,
        gateway_link_id=payment.gateway_link_id,
        payment_url=payment.payment_url,
        expires_at=payment.expires_at,
        paid_at=payment.paid_at,
        failure_reason=payment.failure_reason,
    )


@router.post("/public/{payment_id}/sync", response_model=PaymentPublicStatusResponse)
async def sync_public_payment_status(
    payment_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """
    Customer return-page status refresh.
    Calls the trusted gateway API directly; NEVER trusts client/AI payment claims.
    """
    res = await db.execute(select(Payment).where(Payment.id == payment_id))
    payment_row = res.scalar_one_or_none()
    if not payment_row:
        raise NotFoundError(f"Payment '{payment_id}' not found.")

    # Wait: in test_mode, auto-poll only changes status if explicitly seeded on gateway.
    sync_res = await PaymentService.verify_payment_with_gateway(
        db=db,
        organization_id=payment_row.organization_id,
        payment_id=payment_id,
    )
    p = sync_res["payment"]
    return PaymentPublicStatusResponse(
        payment_id=p.id,
        appointment_id=p.appointment_id,
        status=p.status,
        amount=p.amount,
        currency=p.currency,
        gateway=p.gateway,
        gateway_link_id=p.gateway_link_id,
        payment_url=p.payment_url,
        expires_at=p.expires_at,
        paid_at=p.paid_at,
        failure_reason=p.failure_reason,
        sync_status=sync_res["sync_status"],
    )


@router.post("/{payment_id}/verify", response_model=PaymentResponse)
async def verify_payment_status_authorized(
    payment_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("payments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Staff-triggered authoritative gateway status fetch / delayed-webhook sync."""
    res = await PaymentService.verify_payment_with_gateway(
        db=db,
        organization_id=user.organization_id,
        payment_id=payment_id,
    )
    return res["payment"]


@router.post("/record-offline", response_model=PaymentResponse)
async def record_offline_payment(
    data: PaymentRecordOfflineRequest,
    user: UserSummary = Depends(require_permission("payments.record")),
    db: AsyncSession = Depends(get_db),
):
    """
    Records an in-person / POS settlement by authorized salon staff.
    Accurately updates advance_paid, balance_due, and appointment lifecycle state.
    """
    return await PaymentService.record_offline_payment(
        db=db,
        organization_id=user.organization_id,
        appointment_id=data.appointment_id,
        amount=data.amount,
        method=data.method,
        notes=data.notes,
        user=user,
    )


@router.post("/{payment_id}/refund", response_model=RefundResponse)
async def initiate_refund(
    payment_id: uuid.UUID,
    data: RefundCreateRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    user: UserSummary = Depends(require_permission("payments.refund")),
    db: AsyncSession = Depends(get_db),
):
    """Initiates a partial or full refund against a captured payment with audit logging."""
    return await PaymentService.initiate_refund(
        db=db,
        organization_id=user.organization_id,
        payment_id=payment_id,
        amount=data.amount,
        reason=data.reason,
        idempotency_key=idempotency_key,
        user=user,
    )


@router.post("/expire-stale")
async def expire_stale_pending_payments(
    user: UserSummary = Depends(require_permission("payments.record")),
    db: AsyncSession = Depends(get_db),
):
    """Expires overdue pending payment links and releases unpaid appointment slots."""
    count = await PaymentService.expire_stale_pending_payments(
        db=db,
        organization_id=user.organization_id,
    )
    return {"expired_count": count}


@router.post("/reconcile", response_model=ReconciliationRunResponse)
async def run_payment_reconciliation(
    data: ReconciliationRunRequest,
    user: UserSummary = Depends(require_permission("payments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Compares local payments against gateway records and logs discrepancy exceptions."""
    return await PaymentService.run_reconciliation(
        db=db,
        organization_id=user.organization_id,
        from_dt=data.from_dt,
        to_dt=data.to_dt,
        gateway=data.gateway,
    )


@router.get("/reconciliation/exceptions", response_model=List[ReconciliationExceptionResponse])
async def list_reconciliation_exceptions(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("payments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists payment reconciliation exceptions (amount mismatches, late payments, missing rows)."""
    return await PaymentService.list_reconciliation_exceptions(
        db=db,
        organization_id=user.organization_id,
        status=status_filter,
        limit=limit,
    )


@router.post(
    "/reconciliation/exceptions/{exception_id}/resolve",
    response_model=ReconciliationExceptionResponse,
)
async def resolve_reconciliation_exception(
    exception_id: uuid.UUID,
    data: ReconciliationResolveRequest,
    user: UserSummary = Depends(require_permission("payments.record")),
    db: AsyncSession = Depends(get_db),
):
    """Marks a reconciliation exception as resolved or ignored with mandatory audit notes."""
    return await PaymentService.resolve_reconciliation_exception(
        db=db,
        organization_id=user.organization_id,
        exception_id=exception_id,
        resolution_note=data.resolution_note,
        status_choice=data.status,
        user=user,
    )


@router.post("/webhook/{provider}")
async def handle_payment_webhook(
    provider: str,
    request: Request,
    x_webhook_signature: Optional[str] = Header(None, alias="X-Webhook-Signature"),
    x_razorpay_signature: Optional[str] = Header(None, alias="X-Razorpay-Signature"),
    x_razorpay_event_id: Optional[str] = Header(None, alias="X-Razorpay-Event-Id"),
    x_webhook_event_id: Optional[str] = Header(None, alias="X-Webhook-Event-Id"),
    db: AsyncSession = Depends(get_db),
):
    """
    Receives and processes incoming asynchronous gateway webhook events.
    Cryptographically validates HMAC signature against raw body bytes.
    Idempotent via webhook_events (provider, event_id).
    """
    raw_body = await request.body()
    signature = x_razorpay_signature or x_webhook_signature or ""
    event_id_header = x_razorpay_event_id or x_webhook_event_id

    return await PaymentService.process_webhook(
        db=db,
        provider_name=provider,
        payload_bytes=raw_body,
        signature=signature,
        event_id_header=event_id_header,
    )


@router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment_detail(
    payment_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("payments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves full payment dossier including transaction audit trail and refund ledger."""
    return await PaymentService.get_payment_detail(
        db=db,
        organization_id=user.organization_id,
        payment_id=payment_id,
        user=user,
    )


@router.get("", response_model=PaymentListResponse)
async def list_payments(
    branch_id: Optional[uuid.UUID] = Query(None, description="Filter payments by branch"),
    appointment_id: Optional[uuid.UUID] = Query(None, description="Filter payments by appointment"),
    status: Optional[str] = Query(None, description="Filter by status (pending, paid, etc.)"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: UserSummary = Depends(require_permission("payments.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists payments and associated transaction logs for the organization."""
    cache_key = (
        f"payments:list:{user.organization_id}:{user_scope_key(user)}:"
        f"{branch_id}:{appointment_id}:{status}:{limit}:{offset}"
    )

    async def _load() -> PaymentListResponse:
        raw = await PaymentService.list_payments(
            db=db,
            organization_id=user.organization_id,
            branch_id=branch_id,
            appointment_id=appointment_id,
            status=status,
            limit=limit,
            offset=offset,
            user=user,
        )
        return PaymentListResponse.model_validate(raw)

    return await cached_fetch(db, cache_key, 15.0, _load)
