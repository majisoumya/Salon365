"""Domain Model: Payments, Payment Transactions, Refunds, Webhook Events, and Reconciliation."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, generate_uuid


class Payment(Base, TimestampMixin):
    """
    Payment record tracking advance deposits, balance settlements, and status lifecycle.
    Guarantees that payments can never be falsely confirmed without verified provider events.
    Never stores sensitive card numbers, CVV, or raw cardholder credentials (PCI SAQ-A posture).
    """

    __tablename__ = "payments"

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
        ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    purpose: Mapped[str] = mapped_column(
        String(50), default="advance", nullable=False, comment="'advance', 'balance', 'package', 'membership'"
    )
    attempt_no: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False, comment="Attempt counter for retries on the same appointment & purpose"
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    refunded_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )
    currency: Mapped[str] = mapped_column(
        String(10), default="INR", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(50),
        default="created",
        nullable=False,
        index=True,
        comment="'created', 'pending', 'paid', 'failed', 'expired', 'partially_refunded', 'refunded', 'cancelled'",
    )

    gateway: Mapped[str] = mapped_column(
        String(50), default="test_mode", nullable=False, comment="'test_mode', 'razorpay', 'offline'"
    )
    gateway_order_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    gateway_link_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    gateway_payment_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    method: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, comment="'upi', 'card', 'netbanking', 'cash', 'pos'"
    )
    payment_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    # Relationships
    appointment = relationship("Appointment", lazy="select")
    customer = relationship("Customer", lazy="select")
    branch = relationship("Branch", lazy="select")
    transactions: Mapped[List["PaymentTransaction"]] = relationship(
        "PaymentTransaction", back_populates="payment", cascade="all, delete-orphan", lazy="select"
    )
    refunds: Mapped[List["Refund"]] = relationship(
        "Refund", back_populates="payment", cascade="all, delete-orphan", lazy="select"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'pending', 'paid', 'failed', 'expired', 'partially_refunded', 'refunded', 'cancelled')",
            name="chk_payments_status",
        ),
        CheckConstraint(
            "purpose IN ('advance', 'balance', 'package', 'membership')",
            name="chk_payments_purpose",
        ),
        CheckConstraint("amount >= 0", name="chk_payments_amount_non_negative"),
        CheckConstraint("refunded_amount >= 0", name="chk_payments_refunded_non_negative"),
        UniqueConstraint("gateway", "gateway_payment_id", name="uq_payments_gateway_payment_id"),
        Index("idx_payments_appt_status", "appointment_id", "status"),
        Index("idx_payments_created_at", "created_at"),
    )


class PaymentTransaction(Base, TimestampMixin):
    """
    Append-only payment event ledger.
    Every gateway interaction, webhook capture, failure, or refund is recorded immutably.
    """

    __tablename__ = "payment_transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(
        String(80), nullable=False, comment="'link_created', 'webhook_payment_captured', 'payment_failed', 'refund_initiated', etc."
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    currency: Mapped[str] = mapped_column(
        String(10), default="INR", nullable=False
    )
    status_before: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status_after: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    gateway_event_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    raw_payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    # Relationship
    payment: Mapped["Payment"] = relationship("Payment", back_populates="transactions")

    __table_args__ = (
        Index("idx_payment_transactions_payment_date", "payment_id", "created_at"),
    )


class WebhookEvent(Base, TimestampMixin):
    """
    Idempotent webhook event registry enforcing unique (provider, event_id).
    Protects against duplicate, replayed, invalid-signature, and out-of-order deliveries.
    """

    __tablename__ = "webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(String(150), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    signature_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(
        String(50),
        default="received",
        nullable=False,
        comment="'received', 'processed', 'ignored_duplicate', 'ignored_out_of_order', 'flagged', 'failed', 'rejected_invalid_signature'",
    )
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_webhook_events_provider_event_id"),
        Index("idx_webhook_events_provider_status", "provider", "status", "created_at"),
    )


class Refund(Base, TimestampMixin):
    """Append-only refund tracking ledger tied to a verified captured payment."""

    __tablename__ = "refunds"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(50),
        default="created",
        nullable=False,
        comment="'created', 'processing', 'processed', 'failed', 'manual'",
    )
    gateway_refund_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    initiated_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_response: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    # Relationships
    payment: Mapped["Payment"] = relationship("Payment", back_populates="refunds")

    __table_args__ = (
        CheckConstraint("amount > 0", name="chk_refunds_amount_positive"),
        CheckConstraint(
            "status IN ('created', 'processing', 'processed', 'failed', 'manual')",
            name="chk_refunds_status",
        ),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_refunds_org_idempotency"),
    )


class PaymentReconciliationException(Base, TimestampMixin):
    """
    Captures discrepancies between local payment records and gateway confirmations:
    amount mismatches, late payments after appointment expiry/cancel, out-of-order events,
    or missing records found during gateway reconciliation.
    """

    __tablename__ = "payment_reconciliation_exceptions"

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
    payment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    gateway: Mapped[str] = mapped_column(String(50), nullable=False)
    gateway_payment_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    gateway_link_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    exception_type: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        index=True,
        comment="'amount_mismatch', 'currency_mismatch', 'late_payment_after_expiry', 'out_of_order_event', 'missing_local_payment', 'missing_gateway_payment', 'status_mismatch'",
    )
    expected_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    observed_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    details: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    status: Mapped[str] = mapped_column(
        String(30),
        default="open",
        nullable=False,
        index=True,
        comment="'open', 'resolved', 'ignored'",
    )
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'resolved', 'ignored')",
            name="chk_recon_exception_status",
        ),
        Index("idx_recon_exceptions_org_status", "organization_id", "status", "created_at"),
    )
