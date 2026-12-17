"""Notifications, Reminder Processor, Retry & Staff Escalation Queue Endpoints."""

import os
from datetime import datetime
from typing import Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.errors import AppException, NotFoundError
from app.db.session import get_db
from app.models.notification import EmailJob, Notification
from app.schemas.auth import UserSummary
from app.schemas.notification import NotificationResponse, ProcessRemindersResponse
from app.services.notifications.email_job_service import EmailJobService
from app.services.notifications.notification_service import NotificationService

notifications_router = APIRouter(prefix="/notifications", tags=["Notifications & Reminders"])


@notifications_router.get("", response_model=List[NotificationResponse])
async def list_notifications(
    branch_id: Optional[uuid.UUID] = Query(None),
    appointment_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    notification_type: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists outbound confirmations, payment notices, scheduled reminders, retries, and errors."""
    rows = await NotificationService.list_notifications(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        appointment_id=appointment_id,
        status_filter=status_filter,
        notification_type=notification_type,
        channel=channel,
        limit=limit,
    )
    return [NotificationResponse.model_validate(r) for r in rows]


@notifications_router.get("/escalations", response_model=List[NotificationResponse])
async def list_staff_escalations(
    branch_id: Optional[uuid.UUID] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
):
    """Lists staff escalation alerts across dashboard & WhatsApp escalation channels."""
    rows = await NotificationService.list_notifications(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        notification_type="staff_escalation",
        limit=limit,
    )
    return [NotificationResponse.model_validate(r) for r in rows]


@notifications_router.post("/reminders/process", response_model=ProcessRemindersResponse)
async def trigger_due_reminders_processing(
    as_of: Optional[datetime] = Query(None, description="Optional UTC timestamp override for sandbox/time-travel verification"),
    limit: int = Query(50, ge=1, le=200),
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """Processes due scheduled reminders and retryable queued notifications for the organization."""
    return await NotificationService.process_due_reminders(
        db=db,
        organization_id=user.organization_id,
        as_of=as_of,
        limit=limit,
    )


@notifications_router.post("/{notification_id}/retry", response_model=NotificationResponse)
async def retry_notification(
    notification_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("conversations.write")),
    db: AsyncSession = Depends(get_db),
):
    """Manually retries a failed or queued notification immediately."""
    res = await db.execute(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.organization_id == user.organization_id,
        )
    )
    notif = res.scalar_one_or_none()
    if not notif:
        raise NotFoundError(f"Notification '{notification_id}' not found.")

    if notif.status not in ("failed", "queued", "scheduled"):
        raise AppException(
            "NOT_RETRYABLE",
            f"Notification in '{notif.status}' status cannot be retried.",
            status_code=400,
        )

    if notif.status == "failed" and notif.retry_count <= notif.max_retries:
        notif.max_retries = max(notif.max_retries, notif.retry_count + 1)
    notif.status = "scheduled"
    notif.next_retry_at = None
    updated = await NotificationService.dispatch_notification(db=db, notif=notif)
    return NotificationResponse.model_validate(updated)


@notifications_router.post("/email-jobs/process")
async def process_email_jobs(
    limit: int = Query(20, ge=1, le=100),
    authorization: Optional[str] = Header(None),
    x_cron_secret: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """Processes due email_jobs from the durable outbox (protected by CRON_SECRET)."""
    expected = (os.getenv("CRON_SECRET") or "").strip()
    bearer = authorization[7:].strip() if (authorization and authorization.startswith("Bearer ")) else ""
    provided = (x_cron_secret or bearer or "").strip()
    if not expected or provided != expected:
        raise AppException("UNAUTHORIZED_CRON", "Invalid or missing CRON_SECRET.", status_code=401)
    return await EmailJobService.process_due_jobs(db=db, limit=limit)


@notifications_router.get("/email-jobs/stats")
async def get_email_job_stats(
    user: UserSummary = Depends(require_permission("conversations.read")),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, int]:
    """Returns counts of email_jobs by status for monitoring pending/failed/sent deliveries."""
    rows = (
        await db.execute(
            select(EmailJob.status, func.count(EmailJob.id))
            .where(EmailJob.organization_id == user.organization_id)
            .group_by(EmailJob.status)
        )
    ).all()
    counts = {"pending": 0, "processing": 0, "sent": 0, "failed": 0}
    for st, cnt in rows:
        counts[str(st)] = int(cnt)
    return counts
