"""Customer Domain Models: Centralized Profiles, Preferences, Staff Notes and Consent Tracking."""

import uuid
from datetime import date, datetime, timezone
from typing import List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, generate_uuid


class Customer(Base, TimestampMixin, SoftDeleteMixin):
    """Centralized client record across all branches in the salon organization."""

    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(30), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    gender: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(
        String(30), default="walk_in", nullable=False
    )
    referral_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    marketing_opt_in_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    marketing_opt_out_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    preferred_branch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    preferred_staff_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("staff.id", ondelete="SET NULL"),
        nullable=True,
    )
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    profile_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    first_visit_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_visit_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_customers_org_phone_active", "organization_id", "phone_e164"),
        Index("idx_customers_org_name_active", "organization_id", "full_name"),
    )

    # Relationships
    preferred_branch = relationship("Branch", foreign_keys=[preferred_branch_id], lazy="joined")
    preferred_staff = relationship("Staff", foreign_keys=[preferred_staff_id], lazy="joined")
    preferences: Mapped[Optional["CustomerPreference"]] = relationship(
        "CustomerPreference", uselist=False, back_populates="customer", cascade="all, delete-orphan"
    )
    notes: Mapped[List["CustomerNote"]] = relationship(
        "CustomerNote", back_populates="customer", cascade="all, delete-orphan"
    )


class CustomerPreference(Base):
    """Client preferences, scalp/chemical sensitivities, and communication settings."""

    __tablename__ = "customer_preferences"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        primary_key=True,
    )
    allergies_sensitivities: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    preferred_time_of_day: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    quiet_hours: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    communication_channel: Mapped[str] = mapped_column(
        String(30), default="whatsapp", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", back_populates="preferences")


class CustomerNote(Base, TimestampMixin):
    """Staff treatment and consultation notes with branch-scoped or org-wide visibility."""

    __tablename__ = "customer_notes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    author_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    note: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(
        String(20), default="branch", nullable=False
    )

    __table_args__ = (
        CheckConstraint("visibility IN ('branch', 'org')", name="chk_customer_notes_visibility"),
        Index("idx_customer_notes_lookup", "customer_id", "branch_id", "visibility"),
    )

    # Relationships
    customer: Mapped["Customer"] = relationship("Customer", back_populates="notes")
    author = relationship("User", lazy="joined")
    branch = relationship("Branch", lazy="joined")
