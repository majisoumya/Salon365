"""Step 26 Domain Models: Configurable Commission Rules & Auditable Staff Commission Ledger."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, generate_uuid


class CommissionRule(Base, TimestampMixin):
    """
    Configurable staff commission rule resolved in specificity order:
    1. staff + service
    2. staff default
    3. service default
    4. branch default
    5. organization default
    """

    __tablename__ = "commission_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=True, index=True
    )
    staff_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("staff.id", ondelete="CASCADE"), nullable=True, index=True
    )
    service_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("services.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rule_type: Mapped[str] = mapped_column(
        String(40), default="percent_of_service", nullable=False
    )  # percent_of_service | fixed_per_service
    rate_or_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    applies_after_discount: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    exclude_wallet_portion: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    min_service_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    effective_from: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    config: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    staff = relationship("Staff", lazy="joined")
    service = relationship("Service", lazy="joined")

    __table_args__ = (
        CheckConstraint(
            "rule_type IN ('percent_of_service', 'fixed_per_service')",
            name="chk_commission_rule_type",
        ),
        CheckConstraint("rate_or_amount >= 0", name="chk_commission_rate_non_neg"),
        CheckConstraint(
            "rule_type <> 'percent_of_service' OR rate_or_amount <= 100",
            name="chk_commission_percent_max_100",
        ),
        CheckConstraint(
            "min_service_price IS NULL OR min_service_price >= 0",
            name="chk_commission_min_price_non_neg",
        ),
        Index("idx_commission_rules_org_active", "organization_id", "is_active"),
    )


class StaffCommission(Base, TimestampMixin):
    """
    Append-only auditable ledger of staff commission accruals, refund/cancellation reversals,
    and manual corrections (`adjustment`). Historic rate & base snapshots are immutable.
    """

    __tablename__ = "staff_commissions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("staff.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    appointment_service_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointment_services.id", ondelete="SET NULL"), nullable=True, index=True
    )
    rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("commission_rules.id", ondelete="SET NULL"), nullable=True
    )
    parent_commission_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("staff_commissions.id", ondelete="SET NULL"), nullable=True, index=True
    )

    entry_type: Mapped[str] = mapped_column(
        String(20), default="accrual", nullable=False, index=True
    )  # accrual | reversal | adjustment
    status: Mapped[str] = mapped_column(
        String(20), default="accrued", nullable=False, index=True
    )  # accrued | approved | paid | reversed | voided

    # Immutable calculation snapshot (never silently rewritten)
    rule_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    rule_type_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    rate_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    gross_service_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    discount_share: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    wallet_share: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    eligible_base_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    commission_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    calculation_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    calculation_snapshot: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    period_month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)  # YYYY-MM
    service_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payout_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    payout_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)

    staff = relationship("Staff", lazy="joined")

    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('accrual', 'reversal', 'adjustment')",
            name="chk_staff_commission_entry_type",
        ),
        CheckConstraint(
            "status IN ('accrued', 'approved', 'paid', 'reversed', 'voided')",
            name="chk_staff_commission_status",
        ),
        UniqueConstraint("organization_id", "idempotency_key", name="uq_staff_commission_idempotency"),
        Index("idx_staff_comm_org_period_staff", "organization_id", "period_month", "staff_id"),
    )
