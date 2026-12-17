"""Durable Asynchronous Email Outbox & Retry Worker Service."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import generate_uuid
from app.models.notification import EmailJob

logger = logging.getLogger(__name__)

MAX_EMAIL_ATTEMPTS = 5
STUCK_PROCESSING_MINUTES = 5


class EmailJobService:
    """Transactional outbox for booking confirmation emails with idempotency & backoff retries."""

    @staticmethod
    async def enqueue_booking_confirmation(
        db: AsyncSession,
        *,
        organization_id: uuid.UUID,
        branch_id: Optional[uuid.UUID],
        appointment_id: uuid.UUID,
        customer_id: Optional[uuid.UUID],
        recipient_email: Optional[str],
        payload: Dict[str, Any],
        appointment_version: int = 1,
    ) -> Optional[uuid.UUID]:
        clean_email = (recipient_email or "").strip().lower()
        if not clean_email:
            return None

        idem_key = f"email:booking_confirmation:{appointment_id}:v{appointment_version}"
        job_id = generate_uuid()
        now_utc = datetime.now(timezone.utc)

        # Idempotent insert (safe against duplicate triggers)
        stmt = (
            pg_insert(EmailJob)
            .values(
                id=job_id,
                organization_id=organization_id,
                branch_id=branch_id,
                appointment_id=appointment_id,
                customer_id=customer_id,
                recipient_email=clean_email,
                template_type="booking_confirmation",
                payload=payload,
                status="pending",
                attempt_count=0,
                max_attempts=MAX_EMAIL_ATTEMPTS,
                next_retry_at=now_utc,
                idempotency_key=idem_key,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(EmailJob.id)
        )
        res = await db.execute(stmt)
        inserted_id = res.scalar_one_or_none()
        if inserted_id:
            return inserted_id

        existing = (
            await db.execute(select(EmailJob.id).where(EmailJob.idempotency_key == idem_key))
        ).scalar_one_or_none()
        return existing

    @staticmethod
    async def process_due_jobs(
        db: AsyncSession,
        *,
        limit: int = 20,
        job_id: Optional[uuid.UUID] = None,
        as_of: Optional[datetime] = None,
    ) -> Dict[str, int]:
        from app.services.notifications.notification_service import NotificationService

        now_utc = as_of or datetime.now(timezone.utc)
        stuck_cutoff = now_utc - timedelta(minutes=STUCK_PROCESSING_MINUTES)

        due_cond = or_(
            and_(
                EmailJob.status == "pending",
                or_(EmailJob.next_retry_at.is_(None), EmailJob.next_retry_at <= now_utc),
            ),
            and_(
                EmailJob.status == "processing",
                EmailJob.last_attempted_at <= stuck_cutoff,
            ),
        )
        stmt = select(EmailJob).where(due_cond).order_by(EmailJob.created_at).limit(limit).with_for_update(skip_locked=True)
        if job_id is not None:
            stmt = select(EmailJob).where(EmailJob.id == job_id, due_cond).with_for_update(skip_locked=True)

        jobs: List[EmailJob] = list((await db.execute(stmt)).scalars().all())
        if not jobs:
            return {"claimed": 0, "sent": 0, "requeued": 0, "failed": 0}

        for job in jobs:
            job.status = "processing"
            job.last_attempted_at = now_utc
            job.attempt_count = int(job.attempt_count or 0) + 1
        await db.commit()

        sent_count = 0
        requeued_count = 0
        failed_count = 0

        for job in jobs:
            p = job.payload or {}
            try:
                start_at = datetime.fromisoformat(p["start_at_iso"])
                end_at = datetime.fromisoformat(p["end_at_iso"])
                sent_via_smtp = await asyncio.wait_for(
                    asyncio.to_thread(
                        NotificationService._send_smtp_booking_email_sync,
                        job.recipient_email,
                        p.get("customer_name", "Valued Guest"),
                        p.get("service_name", "Salon Service"),
                        p.get("stylist_name", "Assigned Stylist"),
                        p.get("branch_name", "Salon360"),
                        p.get("branch_address", ""),
                        p.get("branch_phone", ""),
                        p.get("appointment_time", ""),
                        int(p.get("duration_min", 30)),
                        p.get("booking_ref", ""),
                        p.get("status_label", "Booking Confirmed"),
                        str(p.get("subtotal", "0.00")),
                        str(p.get("discount_total", "0.00")),
                        str(p.get("wallet_applied", "0.00")),
                        str(p.get("grand_total", "0.00")),
                        str(p.get("balance_due", "0.00")),
                        str(job.appointment_id or ""),
                        start_at,
                        end_at,
                    ),
                    timeout=10.0,
                )
                if sent_via_smtp:
                    job.status = "sent"
                    job.sent_at = datetime.now(timezone.utc)
                    job.last_error = None
                    sent_count += 1
                else:
                    raise RuntimeError("SMTP host/credentials not configured.")
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {str(exc)[:250]}"
                job.last_error = err_msg
                if job.attempt_count >= job.max_attempts:
                    job.status = "failed"
                    failed_count += 1
                else:
                    backoff_sec = min(900, (2 ** job.attempt_count) * 15)
                    job.status = "pending"
                    job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_sec)
                    requeued_count += 1
                logger.warning("EmailJob %s attempt %s failed: %s", job.id, job.attempt_count, err_msg)

        await db.commit()
        return {
            "claimed": len(jobs),
            "sent": sent_count,
            "requeued": requeued_count,
            "failed": failed_count,
        }

    @staticmethod
    async def process_job_in_background(job_id: uuid.UUID) -> None:
        """Runs in FastAPI BackgroundTasks with an isolated AsyncSession."""
        try:
            from app.db.session import get_sessionmaker

            sm = get_sessionmaker()
            async with sm() as bg_db:
                await EmailJobService.process_due_jobs(bg_db, limit=1, job_id=job_id)
        except Exception as exc:
            logger.warning("Background email job %s failed (will retry via cron): %s", job_id, exc)
