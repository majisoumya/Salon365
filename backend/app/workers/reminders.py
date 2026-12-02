"""Scheduled Appointment Reminder & Failed Notification Retry Worker."""

import asyncio
from datetime import datetime
from typing import Any, Dict, Optional

from app.db.session import get_sessionmaker
from app.services.notifications.notification_service import NotificationService
from app.workers.celery_app import celery_app


async def run_due_reminders_async(as_of: Optional[datetime] = None) -> Dict[str, Any]:
    """Processes due scheduled reminders & retryable failed notifications idempotently."""
    session_factory = get_sessionmaker()
    async with session_factory() as db:
        res = await NotificationService.process_due_reminders(db=db, as_of=as_of)
        return res.model_dump(mode="json")


def _dispatch_sync_entrypoint() -> Dict[str, Any]:
    return asyncio.run(run_due_reminders_async())


if celery_app is not None:
    run_due_reminders_task = celery_app.task(
        name="app.workers.reminders.run_due_reminders_task"
    )(_dispatch_sync_entrypoint)
else:
    run_due_reminders_task = _dispatch_sync_entrypoint
