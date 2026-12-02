"""Pydantic Schemas for Step 21 Notifications, Reminders, Retries & Staff Escalations."""

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: Optional[uuid.UUID] = None
    customer_id: Optional[uuid.UUID] = None
    appointment_id: Optional[uuid.UUID] = None
    payment_id: Optional[uuid.UUID] = None
    conversation_id: Optional[uuid.UUID] = None
    recipient_phone: Optional[str] = None
    channel: str
    category: str
    notification_type: str
    template_key: Optional[str] = None
    status: str
    error_code: Optional[str] = None
    skip_or_error_reason: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    next_retry_at: Optional[datetime] = None
    scheduled_for: datetime
    appointment_version: Optional[int] = None
    wa_message_id: Optional[str] = None
    sent_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class ProcessRemindersResponse(BaseModel):
    checked: int = 0
    sent: int = 0
    retried_later: int = 0
    failed: int = 0
    skipped: int = 0
    cancelled_stale: int = 0
    details: List[Dict[str, Any]] = Field(default_factory=list)
