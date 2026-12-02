"""Customer Segments, Retention Rules & Marketing Campaigns Domain Models (Step 22)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import (
    Boolean,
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


class CustomerSegment(Base, TimestampMixin):
    """Rule-based dynamic customer audience evaluated safely via whitelisted SQLAlchemy criteria."""

    __tablename__ = "customer_segments"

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
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    segment_key: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    criteria: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        Index("idx_segments_org_active", "organization_id", "is_active"),
    )


class RetentionRule(Base, TimestampMixin):
    """
    Configurable owner/staff automation rule for repeat-service reminders,
    inactive win-back, birthday campaigns, and post-treatment follow-ups.
    """

    __tablename__ = "retention_rules"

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
    segment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_segments.id", ondelete="SET NULL"),
        nullable=True,
    )
    rule_type: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # repeat_service | inactive_winback | birthday_campaign | post_treatment_followup
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    template_key: Mapped[str] = mapped_column(String(120), nullable=False)
    config: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    cooldown_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "rule_type IN ('repeat_service', 'inactive_winback', 'birthday_campaign', 'post_treatment_followup')",
            name="chk_retention_rule_type",
        ),
        CheckConstraint("cooldown_days >= 0", name="chk_retention_cooldown_nonneg"),
        Index("idx_retention_org_enabled", "organization_id", "is_enabled"),
    )


class Campaign(Base, TimestampMixin):
    """Scheduled marketing campaign bound to a customer segment and approved WhatsApp template."""

    __tablename__ = "campaigns"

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
        index=True,
    )
    segment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customer_segments.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    campaign_type: Mapped[str] = mapped_column(String(50), default="festive_offer", nullable=False)
    template_key: Mapped[str] = mapped_column(String(120), default="festive_offer", nullable=False)
    template_vars: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    pricing_rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("pricing_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    offer_details: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    schedule_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(30), default="draft", nullable=False
    )  # draft | pending_approval | scheduled | running | paused | completed | cancelled
    approval_status: Mapped[str] = mapped_column(
        String(30), default="pending_approval", nullable=False
    )  # pending_approval | approved | rejected
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    approval_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stats: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'scheduled', 'running', 'paused', 'completed', 'cancelled')",
            name="chk_campaign_status",
        ),
        CheckConstraint(
            "approval_status IN ('pending_approval', 'approved', 'rejected')",
            name="chk_campaign_approval_status",
        ),
        Index("idx_campaigns_org_status_sched", "organization_id", "status", "schedule_at"),
    )

    recipients: Mapped[List["CampaignRecipient"]] = relationship(
        "CampaignRecipient", back_populates="campaign", cascade="all, delete-orphan"
    )


class CampaignRecipient(Base, TimestampMixin):
    """Per-customer campaign delivery & deduplication tracking row."""

    __tablename__ = "campaign_recipients"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    notification_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("notifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    booked_appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30), default="queued", nullable=False
    )  # queued | sent | delivered | read | failed | skipped_opt_out | skipped_freq_cap
    skip_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("campaign_id", "customer_id", name="uq_campaign_recipient"),
        CheckConstraint(
            "status IN ('queued', 'sent', 'delivered', 'read', 'failed', 'skipped_opt_out', 'skipped_freq_cap')",
            name="chk_campaign_recipient_status",
        ),
    )

    campaign: Mapped["Campaign"] = relationship("Campaign", back_populates="recipients")
