"""WhatsApp Integration Domain Models: Conversations & Message Tracking."""

from datetime import datetime
from typing import Any, Dict, List, Optional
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


class WhatsAppConversation(Base, TimestampMixin):
    """Per-(branch, phone) WhatsApp conversation thread & 24h service window tracker."""

    __tablename__ = "whatsapp_conversations"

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
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    wa_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    phone_number_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="customer", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="bot", nullable=False)
    state: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    last_inbound_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_message_preview: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unread_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    assigned_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("branch_id", "wa_phone", name="uq_wa_conv_branch_phone"),
        CheckConstraint("kind IN ('customer', 'owner')", name="chk_wa_conv_kind"),
        CheckConstraint("status IN ('bot', 'human', 'closed')", name="chk_wa_conv_status"),
        Index("idx_wa_conv_org_status_updated", "organization_id", "status", "updated_at"),
    )

    # Relationships
    customer = relationship("Customer")
    branch = relationship("Branch")
    messages: Mapped[List["WhatsAppMessage"]] = relationship(
        "WhatsAppMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="WhatsAppMessage.created_at",
    )


class WhatsAppMessage(Base, TimestampMixin):
    """Inbound/outbound WhatsApp messages with provider deduplication & delivery tracking."""

    __tablename__ = "whatsapp_messages"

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
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    wa_message_id: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    msg_type: Mapped[str] = mapped_column(String(40), default="text", nullable=False)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    template_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    media: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    interactive_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("wa_message_id", name="uq_wa_messages_wa_message_id"),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_wa_messages_org_idempotency"),
        CheckConstraint("direction IN ('inbound', 'outbound')", name="chk_wa_msg_direction"),
        CheckConstraint(
            "status IN ('queued', 'sent', 'delivered', 'read', 'failed', 'received')",
            name="chk_wa_msg_status",
        ),
        Index("idx_wa_messages_conv_created", "conversation_id", "created_at"),
    )

    # Relationships
    conversation: Mapped["WhatsAppConversation"] = relationship(
        "WhatsAppConversation", back_populates="messages"
    )
