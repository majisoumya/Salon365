"""Notification & Reminder Domain Model with Idempotency, Delivery Tracking & Retries."""

from datetime import datetime
from typing import Any, Dict, Optional
import uuid

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, generate_uuid


class Notification(Base, TimestampMixin):
    """
    Persistent ledger for transactional WhatsApp notices, scheduled timezone-aware reminders,
    payment status alerts, and staff escalations with strict deduplication (`dedupe_key`).
    """

    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    payment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="SET NULL"),
        nullable=True,
    )

    recipient_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    channel: Mapped[str] = mapped_column(
        String(30), default="whatsapp", nullable=False
    )  # whatsapp | staff_dashboard
    category: Mapped[str] = mapped_column(
        String(30), default="transactional", nullable=False
    )  # transactional | escalation | marketing
    notification_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    template_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    template_vars: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    body_preview: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    dedupe_key: Mapped[str] = mapped_column(String(180), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="scheduled", nullable=False
    )  # scheduled | queued | sent | delivered | read | failed | skipped | cancelled
    error_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    skip_or_error_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    appointment_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    wa_message_id: Mapped[Optional[str]] = mapped_column(
        String(150), nullable=True, index=True
    )

    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("organization_id", "dedupe_key", name="uq_notifications_org_dedupe"),
        CheckConstraint("channel IN ('whatsapp', 'staff_dashboard')", name="chk_notif_channel"),
        CheckConstraint("category IN ('transactional', 'escalation', 'marketing')", name="chk_notif_category"),
        CheckConstraint(
            "status IN ('scheduled', 'queued', 'sent', 'delivered', 'read', 'failed', 'skipped', 'cancelled')",
            name="chk_notif_status",
        ),
        Index("idx_notif_due_lookup", "status", "scheduled_for"),
        Index("idx_notif_retry_lookup", "status", "next_retry_at"),
        Index("idx_notif_appt_status", "appointment_id", "status"),
    )

    customer = relationship("Customer")
    branch = relationship("Branch")


class EmailJob(Base, TimestampMixin):
    """Durable transactional outbox for asynchronous confirmation and status emails."""

    __tablename__ = "email_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    template_type: Mapped[str] = mapped_column(String(64), default="booking_confirmation", nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_attempted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'failed')",
            name="chk_email_jobs_status",
        ),
        Index("idx_email_jobs_due", "status", "next_retry_at", "created_at"),
    )
