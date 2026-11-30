"""Tenancy Domain Models: Organizations, Branches, Operating Hours, and Closures."""

import uuid
from datetime import date, time
from typing import List, Optional
from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, SmallInteger, String, Time, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, generate_uuid


class Organization(Base, TimestampMixin):
    """Tenant Root business entity."""

    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    legal_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    default_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    logo_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    brand_colors: Mapped[dict] = mapped_column(
        JSONB,
        default=lambda: {
            "primary": "#E11D48",
            "accent": "#FFF1F2",
            "background": "#FAFAFA",
        },
        nullable=False,
    )

    # Relationships
    branches: Mapped[List["Branch"]] = relationship("Branch", back_populates="organization", cascade="all, delete-orphan")


class Branch(Base, TimestampMixin, SoftDeleteMixin):
    """Physical salon location - unit of operational isolation."""

    __tablename__ = "branches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    whatsapp_phone_number_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    public_slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="branches")
    hours: Mapped[List["BranchHours"]] = relationship(
        "BranchHours", back_populates="branch", cascade="all, delete-orphan", order_by="BranchHours.weekday"
    )
    closures: Mapped[List["BranchClosure"]] = relationship(
        "BranchClosure", back_populates="branch", cascade="all, delete-orphan", order_by="BranchClosure.start_date"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_branches_org_code"),
        Index("ix_branches_org_active", "organization_id", "is_active"),
    )


class BranchHours(Base, TimestampMixin):
    """Weekly operating hours per weekday for a branch."""

    __tablename__ = "branch_hours"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # 0=Monday, 6=Sunday
    open_time: Mapped[time] = mapped_column(Time, default=time(9, 0), nullable=False)
    close_time: Mapped[time] = mapped_column(Time, default=time(20, 0), nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    branch: Mapped["Branch"] = relationship("Branch", back_populates="hours")

    __table_args__ = (
        UniqueConstraint("branch_id", "weekday", name="uq_branch_hours_branch_weekday"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="chk_branch_hours_weekday"),
        CheckConstraint("is_closed = TRUE OR close_time > open_time", name="chk_branch_hours_times"),
    )


class BranchClosure(Base, TimestampMixin):
    """Special holidays, seasonal closures, or custom overridden branch hours."""

    __tablename__ = "branch_closures"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    override_open_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    override_close_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)

    # Relationships
    branch: Mapped["Branch"] = relationship("Branch", back_populates="closures")

    __table_args__ = (
        Index("ix_branch_closures_branch_dates", "branch_id", "start_date", "end_date"),
        CheckConstraint("end_date >= start_date", name="chk_branch_closures_dates"),
    )
