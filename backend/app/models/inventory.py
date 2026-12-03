"""Step 25 Domain Models: Branch-Scoped Inventory, Append-Only Ledger, Approved Consumption & Alerts."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, generate_uuid

VALID_INVENTORY_UNITS = ("ml", "g", "L", "kg", "pcs", "bottles", "sachets", "tubes", "kits")
DISCRETE_INVENTORY_UNITS = {"pcs", "bottles", "sachets", "tubes", "kits"}
VALID_INVENTORY_TX_TYPES = (
    "purchase",
    "consumption",
    "sale",
    "adjustment",
    "wastage",
    "transfer_in",
    "transfer_out",
)


class InventoryProduct(Base, TimestampMixin, SoftDeleteMixin):
    """Branch-scoped inventory item with reorder threshold and cached stock updated solely via transactions."""

    __tablename__ = "inventory_products"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    retail_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0.000"), nullable=False)
    current_stock: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0.000"), nullable=False)
    supplier_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    supplier_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_retail: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    transactions: Mapped[List["InventoryTransaction"]] = relationship(
        "InventoryTransaction",
        back_populates="product",
        order_by="InventoryTransaction.created_at.desc()",
        lazy="select",
    )

    __table_args__ = (
        CheckConstraint(
            "unit IN ('ml', 'g', 'L', 'kg', 'pcs', 'bottles', 'sachets', 'tubes', 'kits')",
            name="chk_inventory_product_unit",
        ),
        CheckConstraint("cost_price >= 0", name="chk_inventory_cost_non_neg"),
        CheckConstraint("retail_price IS NULL OR retail_price >= 0", name="chk_inventory_retail_non_neg"),
        CheckConstraint("reorder_level >= 0", name="chk_inventory_reorder_non_neg"),
        Index(
            "uq_inventory_products_branch_sku_active",
            "branch_id",
            "sku",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("idx_inventory_products_branch_active", "branch_id", "is_active"),
    )


class InventoryTransaction(Base, TimestampMixin):
    """Append-only auditable ledger for all stock movements."""

    __tablename__ = "inventory_transactions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tx_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    reference_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    reference_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor_type: Mapped[str] = mapped_column(String(30), default="user", nullable=False)
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    product: Mapped["InventoryProduct"] = relationship("InventoryProduct", back_populates="transactions")

    __table_args__ = (
        CheckConstraint("quantity <> 0", name="chk_inventory_tx_qty_non_zero"),
        CheckConstraint(
            "tx_type IN ('purchase', 'consumption', 'sale', 'adjustment', 'wastage', 'transfer_in', 'transfer_out')",
            name="chk_inventory_tx_type",
        ),
        UniqueConstraint("product_id", "idempotency_key", name="uq_inventory_tx_idempotency"),
        Index("idx_inventory_tx_product_created", "product_id", "created_at"),
        Index("idx_inventory_tx_branch_created", "branch_id", "created_at"),
    )


class ServiceProduct(Base, TimestampMixin):
    """Defined default product consumption rule per branch service; requires explicit approval before auto-deduction."""

    __tablename__ = "service_products"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branch_services.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    default_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    product: Mapped["InventoryProduct"] = relationship("InventoryProduct", lazy="joined")

    __table_args__ = (
        CheckConstraint("default_quantity > 0", name="chk_service_product_qty_pos"),
        UniqueConstraint("branch_service_id", "product_id", name="uq_service_products_bs_product"),
    )


class ProductConsumption(Base, TimestampMixin):
    """Actual product consumption recorded per appointment service line."""

    __tablename__ = "product_consumption"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    appointment_service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointment_services.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    planned_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    actual_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="recorded", nullable=False
    )  # recorded | insufficient_stock_skipped
    inventory_transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_transactions.id", ondelete="SET NULL"), nullable=True
    )
    recorded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("planned_quantity >= 0", name="chk_prod_cons_planned_non_neg"),
        CheckConstraint("actual_quantity >= 0", name="chk_prod_cons_actual_non_neg"),
        CheckConstraint(
            "status IN ('recorded', 'insufficient_stock_skipped')",
            name="chk_prod_cons_status",
        ),
        UniqueConstraint("appointment_service_id", "product_id", name="uq_prod_cons_appt_svc_product"),
    )


class InventoryAlert(Base, TimestampMixin):
    """Low-stock alert tracking (deduped once per product per day, auto-resolved on restock)."""

    __tablename__ = "inventory_alerts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory_products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_date: Mapped[date] = mapped_column(Date, nullable=False)
    current_stock: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open | resolved
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    product: Mapped["InventoryProduct"] = relationship("InventoryProduct", lazy="joined")

    __table_args__ = (
        CheckConstraint("status IN ('open', 'resolved')", name="chk_inventory_alert_status"),
        UniqueConstraint("product_id", "alert_date", name="uq_inventory_alert_product_day"),
        Index("idx_inventory_alerts_branch_status", "branch_id", "status"),
    )
