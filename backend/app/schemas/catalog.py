"""Pydantic schemas for Service Catalogue, Categories, Branch Overrides and Public APIs."""

from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ============================================================================
# CATEGORY SCHEMAS
# ============================================================================

class CategoryBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Category name (e.g. Haircuts, Facials)")
    description: Optional[str] = Field(None, max_length=1000)
    icon: str = Field(default="Sparkles", max_length=50, description="Lucide icon identifier")
    sort_order: int = Field(default=0, ge=0)
    is_active: bool = True


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=1000)
    icon: Optional[str] = Field(None, max_length=50)
    sort_order: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None


class CategoryResponse(CategoryBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    services_count: Optional[int] = 0
    created_at: datetime
    updated_at: datetime


# ============================================================================
# SERVICE SCHEMAS
# ============================================================================

class ServiceBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=150, description="Service name")
    category_id: Optional[UUID] = None
    description: Optional[str] = Field(None, max_length=2000)
    default_duration_min: int = Field(
        ..., gt=0, le=720, description="Duration in minutes (must be > 0 and <= 12 hours)"
    )
    default_price: Decimal = Field(
        ..., ge=Decimal("0.00"), description="Default base price in salon currency"
    )
    image_urls: List[str] = Field(default_factory=list, description="Array of image URLs")
    is_active: bool = True
    requires_patch_test: bool = False
    repeat_interval_days: Optional[int] = Field(
        None, gt=0, le=365, description="Recommended repeat cycle in days for client reminders"
    )
    sort_order: int = Field(default=0, ge=0)


class ServiceCreate(ServiceBase):
    # Optional immediate branch enablement flags
    enable_in_all_branches: bool = Field(
        default=True, description="Automatically enable this service across active branches"
    )


class ServiceUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=150)
    category_id: Optional[UUID] = None
    description: Optional[str] = Field(None, max_length=2000)
    default_duration_min: Optional[int] = Field(None, gt=0, le=720)
    default_price: Optional[Decimal] = Field(None, ge=Decimal("0.00"))
    image_urls: Optional[List[str]] = None
    is_active: Optional[bool] = None
    requires_patch_test: Optional[bool] = None
    repeat_interval_days: Optional[int] = Field(None, gt=0, le=365)
    sort_order: Optional[int] = Field(None, ge=0)
    sync_branch_pricing: bool = Field(
        default=False,
        description="If true, applies updated default_price and default_duration_min to all branch overrides.",
    )


class BranchServiceSummary(BaseModel):
    branch_id: UUID
    branch_name: str
    duration_min: int
    base_price: Decimal
    is_active: bool
    advance_type: str
    advance_value: Decimal


class ServiceResponse(ServiceBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    category_name: Optional[str] = None
    branches_count: Optional[int] = 0
    created_at: datetime
    updated_at: datetime


# ============================================================================
# BRANCH SERVICE CONFIGURATION SCHEMAS
# ============================================================================

class BranchServiceConfig(BaseModel):
    duration_min: Optional[int] = Field(None, gt=0, le=720)
    buffer_before_min: int = Field(default=0, ge=0, le=120)
    buffer_after_min: int = Field(default=0, ge=0, le=120)
    base_price: Optional[Decimal] = Field(None, ge=Decimal("0.00"))
    advance_type: Literal["none", "percent", "fixed"] = "none"
    advance_value: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    is_active: bool = True

    @model_validator(mode="after")
    def validate_advance_rules(self):
        if self.advance_type == "percent" and self.advance_value > Decimal("100.00"):
            raise ValueError("Advance percentage cannot exceed 100%")
        if self.advance_type == "none" and self.advance_value != Decimal("0.00"):
            self.advance_value = Decimal("0.00")
        return self


class BranchServiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    branch_id: UUID
    service_id: UUID
    service_name: str
    category_id: Optional[UUID] = None
    category_name: Optional[str] = None
    duration_min: int
    buffer_before_min: int
    buffer_after_min: int
    base_price: Decimal
    advance_type: str
    advance_value: Decimal
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ============================================================================
# SERVICE PRICE OVERRIDE SCHEMAS
# ============================================================================

class ServicePriceCreate(BaseModel):
    staff_id: Optional[UUID] = None
    price: Decimal = Field(..., ge=Decimal("0.00"))
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be strictly greater than valid_from")
        return self


class ServicePriceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    branch_service_id: UUID
    staff_id: Optional[UUID] = None
    price: Decimal
    valid_from: datetime
    valid_to: Optional[datetime] = None
    created_at: datetime


# ============================================================================
# PUBLIC / WHATSAPP BOOKING SCHEMAS
# ============================================================================

class PublicServiceItem(BaseModel):
    service_id: UUID
    branch_service_id: UUID
    name: str
    description: Optional[str] = None
    duration_min: int
    total_duration_min: int  # duration + buffer_after
    base_price: Decimal
    advance_type: str
    advance_value: Decimal
    requires_patch_test: bool
    repeat_interval_days: Optional[int] = None
    image_urls: List[str] = Field(default_factory=list)
    category_id: Optional[UUID] = None
    category_name: Optional[str] = None


class PublicCategoryCatalog(BaseModel):
    category_id: UUID
    name: str
    icon: str
    description: Optional[str] = None
    services: List[PublicServiceItem]


class PublicBranchCatalogResponse(BaseModel):
    branch_id: UUID
    branch_name: str
    currency: str = "INR"
    total_services: int
    categories: List[PublicCategoryCatalog]
