"""Celery Application & Beat Schedule for Asynchronous Reminders, Retention & Campaigns."""

from app.core.config import get_settings

settings = get_settings()

BEAT_SCHEDULE = {
    "scan-due-appointment-reminders-every-5-min": {
        "task": "app.workers.reminders.run_due_reminders_task",
        "schedule": 300.0,
    },
    "scan-retention-and-campaigns-hourly": {
        "task": "app.workers.reminders.run_retention_and_campaigns_task",
        "schedule": 3600.0,
    },
}

try:
    from celery import Celery  # type: ignore[import-not-found]

    celery_app = Celery(
        "salon360",
        broker=settings.CELERY_BROKER_URL,
        backend=settings.CELERY_RESULT_BACKEND,
        include=["app.workers.reminders"],
    )
    celery_app.conf.update(
        timezone="UTC",
        enable_utc=True,
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        beat_schedule=BEAT_SCHEDULE,
    )
except ImportError:
    celery_app = None
