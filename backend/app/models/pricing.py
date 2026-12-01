"""Domain Model: Dynamic & Configurable Pricing Rules."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional
from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, generate_uuid


class PricingRule(Base, TimestampMixin):
    """
    Configurable pricing rule for dynamic booking quotes.
    Supports off-peak discounts, urgent surge pricing, and promotional adjustments.
    Includes priority ranking and non-stackable disambiguation to prevent ambiguous overlapping rules.
    """

    __tablename__ = "pricing_rules"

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
        comment="Null implies applies to all branches in organization",
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    rule_type: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="'surge_urgent', 'off_peak_discount', 'promotional', 'custom'"
    )
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    conditions: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
        comment="Matching criteria: weekdays, time_windows, max_notice_hours, service_ids, min_subtotal",
    )

    adjustment_type: Mapped[str] = mapped_column(
        String(20), default="percent", nullable=False, comment="'percent' or 'fixed'"
    )
    adjustment_value: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, comment="Percentage (e.g. 15.00) or fixed amount (e.g. 150.00)"
    )
    max_adjustment: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(10, 2), nullable=True, comment="Cap limit for percentage-based adjustments"
    )

    priority: Mapped[int] = mapped_column(
        Integer, default=10, nullable=False, comment="Higher priority evaluates first"
    )
    stackable: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, comment="Whether this rule can combine with others of same type"
    )

    valid_from: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    # Relationships
    branch = relationship("Branch", lazy="select")

    __table_args__ = (
        CheckConstraint(
            "rule_type IN ('surge_urgent', 'off_peak_discount', 'promotional', 'custom')",
            name="chk_pricing_rules_type",
        ),
        CheckConstraint(
            "adjustment_type IN ('percent', 'fixed')",
            name="chk_pricing_rules_adjustment_type",
        ),
        CheckConstraint("adjustment_value >= 0", name="chk_pricing_rules_value_non_negative"),
        CheckConstraint(
            "valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from",
            name="chk_pricing_rules_dates",
        ),
        Index("idx_pricing_rules_lookup", "organization_id", "branch_id", "rule_type", "is_active"),
    )
