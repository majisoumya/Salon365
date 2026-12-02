"""Scheduled Appointment Reminder, Failed Notification Retry & Retention Worker Tasks."""

import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from app.db.session import get_sessionmaker
from app.models.tenancy import Organization
from app.services.marketing.retention_service import RetentionService
from app.services.notifications.notification_service import NotificationService
from app.workers.celery_app import celery_app


async def run_due_reminders_async(as_of: Optional[datetime] = None) -> Dict[str, Any]:
    """Processes due scheduled reminders & retryable failed notifications idempotently."""
    session_factory = get_sessionmaker()
    async with session_factory() as db:
        res = await NotificationService.process_due_reminders(db=db, as_of=as_of)
        return res.model_dump(mode="json")


async def run_retention_and_campaigns_async(as_of: Optional[datetime] = None) -> Dict[str, Any]:
    """Evaluates enabled retention rules and due campaigns across active organizations."""
    session_factory = get_sessionmaker()
    async with session_factory() as db:
        org_ids = list((await db.execute(select(Organization.id))).scalars().all())
        rule_results: List[Dict[str, Any]] = []
        for oid in org_ids:
            r = await RetentionService.run_retention_rules(db=db, organization_id=oid, as_of=as_of)
            rule_results.append({"organization_id": str(oid), **r.model_dump(mode="json")})
        camp_res = await RetentionService.process_due_campaigns(db=db, as_of=as_of)
        return {
            "retention_runs": rule_results,
            "campaigns": camp_res.model_dump(mode="json"),
        }


def _dispatch_sync_entrypoint() -> Dict[str, Any]:
    return asyncio.run(run_due_reminders_async())


def _dispatch_retention_sync_entrypoint() -> Dict[str, Any]:
    return asyncio.run(run_retention_and_campaigns_async())


if celery_app is not None:
    run_due_reminders_task = celery_app.task(
        name="app.workers.reminders.run_due_reminders_task"
    )(_dispatch_sync_entrypoint)
    run_retention_and_campaigns_task = celery_app.task(
        name="app.workers.reminders.run_retention_and_campaigns_task"
    )(_dispatch_retention_sync_entrypoint)
else:
    run_due_reminders_task = _dispatch_sync_entrypoint
    run_retention_and_campaigns_task = _dispatch_retention_sync_entrypoint
