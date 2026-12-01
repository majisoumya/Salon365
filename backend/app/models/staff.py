"""Staff Domain Models: Profiles, Working Hours, Breaks, Leave, and Service Assignments."""

import uuid
from datetime import date, datetime, time, timezone
from typing import List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, generate_uuid


class Staff(Base, TimestampMixin, SoftDeleteMixin):
    """Staff member profile for salon operations and scheduling."""

    __tablename__ = "staff"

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
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    photo_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    bio: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    designation: Mapped[str] = mapped_column(
        String(100), default="Stylist", nullable=False
    )
    is_bookable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    commission_rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    __table_args__ = (
        Index("idx_staff_branch_active_bookable", "branch_id", "is_active", "is_bookable"),
    )

    # Relationships
    branch = relationship("Branch", lazy="joined")
    user = relationship("User", lazy="joined")
    schedules: Mapped[List["StaffSchedule"]] = relationship(
        "StaffSchedule", back_populates="staff", cascade="all, delete-orphan"
    )
    leave_records: Mapped[List["StaffLeave"]] = relationship(
        "StaffLeave", back_populates="staff", cascade="all, delete-orphan"
    )
    staff_services: Mapped[List["StaffService"]] = relationship(
        "StaffService", back_populates="staff", cascade="all, delete-orphan"
    )


class StaffSchedule(Base, TimestampMixin):
    """Recurring weekly working hours and breaks for a staff member."""

    __tablename__ = "staff_schedules"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("staff.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, comment="0=Monday, 6=Sunday"
    )
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    kind: Mapped[str] = mapped_column(
        String(20), default="work", nullable=False, comment="'work' or 'break'"
    )
    valid_from: Mapped[date] = mapped_column(Date, default=date.today, nullable=False)
    valid_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    __table_args__ = (
        CheckConstraint("weekday >= 0 AND weekday <= 6", name="chk_staff_schedules_weekday"),
        CheckConstraint("end_time > start_time", name="chk_staff_schedules_time"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from", name="chk_staff_schedules_dates"
        ),
        Index("idx_staff_schedules_lookup", "staff_id", "weekday", "kind"),
    )

    # Relationships
    staff: Mapped["Staff"] = relationship("Staff", back_populates="schedules")


class StaffLeave(Base, TimestampMixin):
    """Staff leave and schedule exception intervals."""

    __tablename__ = "staff_leave"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=generate_uuid
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("staff.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="approved", nullable=False, comment="'approved', 'pending', 'rejected', 'cancelled'"
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint("end_time > start_time", name="chk_staff_leave_time"),
        Index("idx_staff_leave_staff_dates", "staff_id", "start_time", "end_time"),
    )

    # Relationships
    staff: Mapped["Staff"] = relationship("Staff", back_populates="leave_records")


class StaffService(Base):
    """Association of which staff can perform which branch services."""

    __tablename__ = "staff_services"

    staff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("staff.id", ondelete="CASCADE"),
        primary_key=True,
    )
    branch_service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("branch_services.id", ondelete="CASCADE"),
        primary_key=True,
    )
    duration_override_min: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        CheckConstraint(
            "duration_override_min IS NULL OR duration_override_min > 0",
            name="chk_staff_service_duration_override",
        ),
        Index("idx_staff_services_branch_service", "branch_service_id"),
    )

    # Relationships
    staff: Mapped["Staff"] = relationship("Staff", back_populates="staff_services")
    branch_service = relationship("BranchService", lazy="joined")
