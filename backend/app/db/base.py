"""SQLAlchemy 2.0 Declarative Base, Mixins, and Metadata Conventions."""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Strict naming convention for deterministic Alembic migrations and constraint naming
POSTGRES_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_`%(constraint_name)s`",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative root base for all application ORM models."""

    metadata = MetaData(naming_convention=POSTGRES_NAMING_CONVENTION)


def generate_uuid() -> uuid.UUID:
    """Generates UUID (UUIDv4/time-compatible) for primary keys."""
    return uuid.uuid4()


class TimestampMixin:
    """Timestamp mixin providing created_at and updated_at in UTC."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class SoftDeleteMixin:
    """Soft delete mixin for recoverable entities (services, staff, customers)."""

    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
        index=True,
    )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None
