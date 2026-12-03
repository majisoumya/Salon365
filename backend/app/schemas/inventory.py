"""Pydantic Schemas for Step 25: Branch-Scoped Inventory, Movements, Consumption & Alerts."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

InventoryUnit = Literal["ml", "g", "L", "kg", "pcs", "bottles", "sachets", "tubes", "kits"]
InventoryTxType = Literal[
    "purchase",
    "consumption",
    "sale",
    "adjustment",
    "wastage",
    "transfer_in",
    "transfer_out",
]


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    category: Optional[str] = Field(None, max_length=80)
    unit: InventoryUnit
    cost_price: Decimal = Field(default=Decimal("0.00"), ge=0)
    retail_price: Optional[Decimal] = Field(None, ge=0)
    reorder_level: Decimal = Field(default=Decimal("0.000"), ge=0)
    opening_stock: Decimal = Field(default=Decimal("0.000"), ge=0)
    supplier_name: Optional[str] = Field(None, max_length=150)
    supplier_note: Optional[str] = Field(None, max_length=500)
    is_retail: bool = False
    is_active: bool = True

    @field_validator("sku")
    @classmethod
    def clean_sku(cls, v: str) -> str:
        return v.strip().upper()


class ProductUpdate(BaseModel):
    """Metadata & threshold updates only — `current_stock` cannot be edited directly."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(None, min_length=2, max_length=160)
    category: Optional[str] = Field(None, max_length=80)
    cost_price: Optional[Decimal] = Field(None, ge=0)
    retail_price: Optional[Decimal] = Field(None, ge=0)
    reorder_level: Optional[Decimal] = Field(None, ge=0)
    supplier_name: Optional[str] = Field(None, max_length=150)
    supplier_note: Optional[str] = Field(None, max_length=500)
    is_retail: Optional[bool] = None
    is_active: Optional[bool] = None


class InventoryProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    sku: str
    name: str
    category: Optional[str] = None
    unit: str
    cost_price: Decimal
    retail_price: Optional[Decimal] = None
    reorder_level: Decimal
    current_stock: Decimal
    is_low_stock: bool = False
    supplier_name: Optional[str] = None
    supplier_note: Optional[str] = None
    is_retail: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class StockMovementRequest(BaseModel):
    tx_type: InventoryTxType
    quantity: Decimal = Field(..., description="Positive for purchase/transfer_in, negative for usage/wastage/sale, non-zero +/- for adjustment")
    unit_cost: Optional[Decimal] = Field(None, ge=0)
    reason: Optional[str] = Field(None, max_length=500)
    reference_type: Optional[str] = Field(None, max_length=50)
    reference_id: Optional[uuid.UUID] = None
    idempotency_key: Optional[str] = Field(None, max_length=120)


class InventoryTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    unit: Optional[str] = None
    tx_type: str
    quantity: Decimal
    balance_after: Decimal
    unit_cost: Optional[Decimal] = None
    reference_type: Optional[str] = None
    reference_id: Optional[uuid.UUID] = None
    reason: Optional[str] = None
    actor_type: str
    actor_id: Optional[uuid.UUID] = None
    created_at: datetime


class InventoryAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    unit: Optional[str] = None
    alert_date: date
    current_stock: Decimal
    reorder_level: Decimal
    status: str
    resolved_at: Optional[datetime] = None
    created_at: datetime


class ServiceProductRuleInput(BaseModel):
    product_id: uuid.UUID
    default_quantity: Decimal = Field(..., gt=0)
    is_active: bool = True


class ServiceProductSetRequest(BaseModel):
    rules: List[ServiceProductRuleInput]


class ServiceProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    branch_id: uuid.UUID
    branch_service_id: uuid.UUID
    product_id: uuid.UUID
    product_name: Optional[str] = None
    product_sku: Optional[str] = None
    default_quantity: Decimal
    unit: str
    is_approved: bool
    approved_by: Optional[uuid.UUID] = None
    approved_at: Optional[datetime] = None
    is_active: bool


class ActualConsumptionItem(BaseModel):
    product_id: uuid.UUID
    actual_quantity: Decimal = Field(..., gt=0)
    notes: Optional[str] = Field(None, max_length=250)


class RecordConsumptionRequest(BaseModel):
    items: List[ActualConsumptionItem] = Field(..., min_length=1)


class ProductConsumptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    appointment_id: uuid.UUID
    appointment_service_id: uuid.UUID
    product_id: uuid.UUID
    planned_quantity: Decimal
    actual_quantity: Decimal
    unit: str
    status: str
    inventory_transaction_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    created_at: datetime
