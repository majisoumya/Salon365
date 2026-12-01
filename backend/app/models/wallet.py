"""Domain Models: Customer Wallet Ledger, Credit Lots (FEFO), and Cancellation Records."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, generate_uuid


class Wallet(Base, TimestampMixin):
    """
    Customer prepaid / carry-forward credit wallet scoped to an organization.
    `cached_balance` must always match SUM(amount) of `wallet_transactions`
    and SUM(remaining_amount) of active non-expired credit lots.
    """

    __tablename__ = "wallets"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cached_balance: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )
    currency: Mapped[str] = mapped_column(
        String(10), default="INR", nullable=False
    )
    version: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False
    )

    # Relationships
    customer = relationship("Customer", lazy="select")
    transactions: Mapped[List["WalletTransaction"]] = relationship(
        "WalletTransaction",
        back_populates="wallet",
        order_by="WalletTransaction.created_at.desc()",
        lazy="select",
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "customer_id", name="uq_wallets_org_customer"),
        CheckConstraint("cached_balance >= 0", name="chk_wallets_balance_non_negative"),
    )


class WalletTransaction(Base, TimestampMixin):
    """
    Append-only wallet ledger combining credit lots (`amount > 0`, tracked `remaining_amount`)
    and debits/expiries/reversals (`amount < 0`).
    Debits consume credit lots in First-Expiring-First-Out (FEFO) order.
    """

    __tablename__ = "wallet_transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    wallet_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("wallets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )

    tx_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
        comment=(
            "'credit_advance_carry', 'credit_refund', 'credit_goodwill', "
            "'credit_referral', 'debit_booking', 'debit_expiry', 'debit_manual', "
            "'extension', 'reversal'"
        ),
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, comment="Signed delta: >0 for credit/extension, <0 for debit/expiry/reversal"
    )
    remaining_amount: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False, comment="Unspent balance on credit lots for FEFO consumption"
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    source_appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_tx_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True, comment="Linked credit lot ID for extensions/reversals"
    )
    lot_allocations: Mapped[list] = mapped_column(
        JSONB, default=list, nullable=False, comment="List of {lot_id, amount_consumed} for debit entries"
    )

    actor_type: Mapped[str] = mapped_column(
        String(30), default="system", nullable=False, comment="'customer', 'user', 'system', 'ai'"
    )
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    # Relationships
    wallet: Mapped["Wallet"] = relationship("Wallet", back_populates="transactions")

    __table_args__ = (
        CheckConstraint("amount <> 0", name="chk_wallet_tx_amount_non_zero"),
        CheckConstraint("remaining_amount >= 0", name="chk_wallet_tx_remaining_non_negative"),
        CheckConstraint(
            "tx_type IN ('credit_advance_carry', 'credit_refund', 'credit_goodwill', "
            "'credit_referral', 'debit_booking', 'debit_expiry', 'debit_manual', "
            "'extension', 'reversal')",
            name="chk_wallet_tx_type",
        ),
        UniqueConstraint("wallet_id", "idempotency_key", name="uq_wallet_tx_idempotency"),
        Index(
            "idx_wallet_tx_fefo_open_lots",
            "wallet_id",
            "expires_at",
            postgresql_where=text("remaining_amount > 0"),
        ),
        Index("idx_wallet_tx_wallet_created", "wallet_id", "created_at"),
    )


class CancellationRecord(Base, TimestampMixin):
    """
    Immutable financial audit record of an appointment cancellation or no-show resolution.
    Documents policy window matched, advance forfeiture, wallet carry-forward credit, or refund.
    """

    __tablename__ = "cancellation_records"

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
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("appointments.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    initiated_by: Mapped[str] = mapped_column(
        String(30), nullable=False, comment="'customer', 'staff', 'salon', 'system'"
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    hours_before_start: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    outcome: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        comment="'wallet_credit', 'refund_to_source', 'forfeit', 'partial', 'no_advance_paid'",
    )

    advance_paid_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    credited_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    refunded_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    forfeited_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)

    wallet_tx_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("wallet_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    refund_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("refunds.id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    force_majeure_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    appointment = relationship("Appointment", lazy="select")
    customer = relationship("Customer", lazy="select")

    __table_args__ = (
        CheckConstraint(
            "outcome IN ('wallet_credit', 'refund_to_source', 'forfeit', 'partial', 'no_advance_paid')",
            name="chk_cancellation_outcome",
        ),
        Index("idx_cancellation_org_created", "organization_id", "created_at"),
    )
