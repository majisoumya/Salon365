"""Service Catalogue Domain Models: Categories, Services, Branch Services, and Pricing."""

import uuid
from datetime import datetime, timezone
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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, generate_uuid


class ServiceCategory(Base, TimestampMixin):
    """Grouping for services within an organization (e.g. Hair, Skin, Nails)."""

    __tablename__ = "service_categories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    icon: Mapped[str] = mapped_column(String(50), default="Sparkles", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_service_categories_org_name"),
        Index("idx_service_categories_org_active", "organization_id", "is_active", "sort_order"),
    )

    # Relationships
    services: Mapped[List["Service"]] = relationship(
        "Service", back_populates="category", cascade="all, delete-orphan"
    )


class Service(Base, TimestampMixin, SoftDeleteMixin):
    """Organization-level salon service definition."""

    __tablename__ = "services"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("service_categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    default_duration_min: Mapped[int] = mapped_column(
        Integer, nullable=False, default=30
    )
    default_price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    image_urls: Mapped[list] = mapped_column(
        JSONB, default=list, nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_patch_test: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    repeat_interval_days: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        CheckConstraint("default_duration_min > 0", name="chk_services_duration_positive"),
        CheckConstraint("default_price >= 0", name="chk_services_price_non_negative"),
        CheckConstraint(
            "repeat_interval_days IS NULL OR repeat_interval_days > 0",
            name="chk_services_repeat_positive",
        ),
        Index("idx_services_org_cat_active", "organization_id", "category_id", "is_active"),
    )

    # Relationships
    category: Mapped[Optional["ServiceCategory"]] = relationship(
        "ServiceCategory", back_populates="services"
    )
    branch_services: Mapped[List["BranchService"]] = relationship(
        "BranchService", back_populates="service", cascade="all, delete-orphan"
    )


class BranchService(Base, TimestampMixin):
    """Branch-specific configuration, pricing, buffers and advance rules for a service."""

    __tablename__ = "branch_services"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("services.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    duration_min: Mapped[int] = mapped_column(Integer, nullable=False)
    buffer_before_min: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    buffer_after_min: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    advance_type: Mapped[str] = mapped_column(String(20), default="none", nullable=False)
    advance_value: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0.00"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint("branch_id", "service_id", name="uq_branch_services"),
        CheckConstraint("duration_min > 0", name="chk_branch_services_duration_positive"),
        CheckConstraint("buffer_before_min >= 0", name="chk_branch_services_buf_before"),
        CheckConstraint("buffer_after_min >= 0", name="chk_branch_services_buf_after"),
        CheckConstraint("base_price >= 0", name="chk_branch_services_price_non_negative"),
        CheckConstraint(
            "advance_type IN ('none', 'percent', 'fixed')",
            name="chk_branch_services_advance_type",
        ),
        CheckConstraint("advance_value >= 0", name="chk_branch_services_advance_value"),
        Index("idx_branch_services_branch_active", "branch_id", "is_active"),
    )

    # Relationships
    service: Mapped["Service"] = relationship(
        "Service", back_populates="branch_services"
    )
    prices: Mapped[List["ServicePrice"]] = relationship(
        "ServicePrice", back_populates="branch_service", cascade="all, delete-orphan"
    )


class ServicePrice(Base):
    """Overrides or tier pricing for staff/seasonal timeframes."""

    __tablename__ = "service_prices"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    branch_service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branch_services.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    staff_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    valid_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        CheckConstraint("price >= 0", name="chk_service_prices_non_negative"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name="chk_price_dates",
        ),
        Index("idx_service_prices_lookup", "branch_service_id", "staff_id"),
    )

    # Relationships
    branch_service: Mapped["BranchService"] = relationship(
        "BranchService", back_populates="prices"
    )
