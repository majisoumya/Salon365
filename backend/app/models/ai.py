"""AI Action Logs & Approved Salon Knowledge Article Domain Models."""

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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, generate_uuid


class AIActionLog(Base):
    """Immutable log of every AI tool invocation, validation outcome, latency, and token usage."""

    __tablename__ = "ai_action_logs"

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
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_kind: Mapped[str] = mapped_column(
        String(40), default="receptionist", nullable=False
    )  # receptionist | owner_assistant
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    arguments: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    result_summary: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # ok | rejected | error
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    llm_model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        CheckConstraint("actor_kind IN ('receptionist', 'owner_assistant')", name="chk_ai_log_actor"),
        CheckConstraint("status IN ('ok', 'rejected', 'error')", name="chk_ai_log_status"),
        Index("idx_ai_logs_conv_created", "conversation_id", "created_at"),
    )


class KnowledgeArticle(Base, TimestampMixin):
    """
    Static, staff-approved salon FAQs, aftercare tips, and policy descriptions.
    Never used to answer prices, availability, bookings, or wallet balances.
    """

    __tablename__ = "knowledge_articles"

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
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(
        String(40), default="faq", nullable=False
    )  # faq | aftercare | product | policy
    content: Mapped[str] = mapped_column(Text, nullable=False)
    keywords: Mapped[List[str]] = mapped_column(JSONB, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    __table_args__ = (
        CheckConstraint(
            "category IN ('faq', 'aftercare', 'product', 'policy')",
            name="chk_knowledge_category",
        ),
        Index("idx_knowledge_org_active", "organization_id", "is_active"),
    )


class AIPendingAction(Base, TimestampMixin):
    """
    Two-step confirmation gate for mutating AI actions (`create_booking`, `reschedule_booking`,
    `cancel_booking`). Binds pending summary, expiry, idempotency, and turn counter to
    prevent hallucinated or single-turn unconfirmed mutations.
    """

    __tablename__ = "ai_pending_actions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # create_booking | reschedule_booking | cancel_booking
    idempotency_key: Mapped[str] = mapped_column(String(150), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    result_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    summary_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending", nullable=False
    )  # pending | consumed | expired | cancelled
    created_at_turn: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    consumed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "action_type IN ('create_booking', 'reschedule_booking', 'cancel_booking')",
            name="chk_ai_pending_action_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'consumed', 'expired', 'cancelled')",
            name="chk_ai_pending_status",
        ),
        Index("idx_ai_pending_conv_status", "conversation_id", "status", "expires_at"),
        Index("uq_ai_pending_org_idem", "organization_id", "idempotency_key", unique=True),
    )


class OwnerAssistantSession(Base, TimestampMixin):
    """Conversational session state for authenticated owner/manager business assistant."""

    __tablename__ = "owner_assistant_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), default="Executive Session", nullable=False)
    messages: Mapped[List[Dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    turn_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_owner_ai_sessions_user", "organization_id", "user_id", "last_active_at"),
    )


class OwnerAssistantPendingAction(Base, TimestampMixin):
    """
    Two-step confirmation gate for validated owner/manager AI mutations
    (e.g., offer & campaign creation). Requires explicit confirmation by the same
    authenticated user before writing any campaign or pricing rule.
    """

    __tablename__ = "owner_assistant_pending_actions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owner_assistant_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(150), nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    preview_summary: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    result_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    summary_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "action_type IN ('create_campaign_offer')",
            name="chk_owner_ai_pending_action_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'confirmed', 'cancelled', 'expired')",
            name="chk_owner_ai_pending_status",
        ),
        Index("idx_owner_ai_pending_user_status", "user_id", "status", "expires_at"),
        Index("uq_owner_ai_pending_org_idem", "organization_id", "idempotency_key", unique=True),
    )


class ExecutiveBriefingSchedule(Base, TimestampMixin):
    """
    Configurable Morning & Evening AI executive briefing schedule per organization/branch/user.
    """

    __tablename__ = "executive_briefing_schedules"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    morning_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    morning_time: Mapped[str] = mapped_column(String(5), default="08:30", nullable=False)
    evening_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    evening_time: Mapped[str] = mapped_column(String(5), default="20:30", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    delivery_channel: Mapped[str] = mapped_column(String(20), default="dashboard", nullable=False)
    recipient_phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "delivery_channel IN ('dashboard', 'whatsapp', 'both')",
            name="chk_briefing_delivery_channel",
        ),
        Index("uq_briefing_sched_org_user_branch", "organization_id", "user_id", "branch_id", unique=True),
    )


class ExecutiveBriefingRun(Base, TimestampMixin):
    """
    Idempotent generated Morning/Evening briefing record backed strictly by real database metrics.
    """

    __tablename__ = "executive_briefing_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    schedule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("executive_briefing_schedules.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    briefing_type: Mapped[str] = mapped_column(String(20), nullable=False)  # morning | evening
    brief_date: Mapped[str] = mapped_column(String(10), nullable=False)  # YYYY-MM-DD local
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    grounded_metrics: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    suggestions: Mapped[List[str]] = mapped_column(JSONB, default=list, nullable=False)
    limitations: Mapped[List[str]] = mapped_column(JSONB, default=list, nullable=False)
    delivery_channel: Mapped[str] = mapped_column(String(20), default="dashboard", nullable=False)
    notification_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("notifications.id", ondelete="SET NULL"),
        nullable=True,
    )
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "briefing_type IN ('morning', 'evening')",
            name="chk_briefing_run_type",
        ),
        Index("uq_briefing_run_org_dedupe", "organization_id", "dedupe_key", unique=True),
        Index("idx_briefing_run_user_date", "organization_id", "user_id", "brief_date"),
    )
