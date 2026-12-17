"""Service Catalogue, Categories, Branch Availability and Pricing Endpoints."""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.catalog import (
    BranchServiceConfig,
    BranchServiceResponse,
    CategoryCreate,
    CategoryResponse,
    CategoryUpdate,
    PublicBranchCatalogResponse,
    ServiceCreate,
    ServicePriceCreate,
    ServicePriceResponse,
    ServiceResponse,
    ServiceUpdate,
)
from app.services.catalog_service import CatalogService

# Routers
categories_router = APIRouter(prefix="/service-categories", tags=["Service Categories"])
services_router = APIRouter(prefix="/services", tags=["Services Catalogue"])
branch_services_router = APIRouter(tags=["Branch Services"])
service_prices_router = APIRouter(prefix="/branch-services/{branch_service_id}/prices", tags=["Service Pricing"])
public_catalog_router = APIRouter(prefix="/public/branches/{branch_identifier}/catalog", tags=["Public Catalog"])


# =============================================================================
# CATEGORIES ENDPOINTS
# =============================================================================

@categories_router.get("", response_model=List[CategoryResponse])
async def list_categories(
    active_only: bool = False,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists all service categories within the user's organization."""
    return await CatalogService.list_categories(
        db=db, organization_id=user.organization_id, active_only=active_only
    )


@categories_router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    data: CategoryCreate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a new service category for organizing salon offerings."""
    return await CatalogService.create_category(
        db=db, organization_id=user.organization_id, data=data, user=user
    )


@categories_router.get("/{category_id}", response_model=CategoryResponse)
async def get_category(
    category_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Fetches details for a single service category."""
    cat = await CatalogService.get_category(
        db=db, organization_id=user.organization_id, category_id=category_id
    )
    return CategoryResponse.model_validate(cat)


@categories_router.patch("/{category_id}", response_model=CategoryResponse)
async def update_category(
    category_id: uuid.UUID,
    data: CategoryUpdate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Updates service category name, icon, description, or active status."""
    return await CatalogService.update_category(
        db=db, organization_id=user.organization_id, category_id=category_id, data=data, user=user
    )


@categories_router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Deletes a category and safely unassigns existing services without deleting them."""
    await CatalogService.delete_category(
        db=db, organization_id=user.organization_id, category_id=category_id, user=user
    )


# =============================================================================
# SERVICES CATALOGUE ENDPOINTS
# =============================================================================

@services_router.get("", response_model=List[ServiceResponse])
async def list_services(
    category_id: Optional[uuid.UUID] = Query(None, description="Filter by category"),
    branch_id: Optional[uuid.UUID] = Query(None, description="Filter by branch enrollment"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    search: Optional[str] = Query(None, description="Search service name or description"),
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists services in the organization catalogue with optional filtering."""
    return await CatalogService.list_services(
        db=db,
        organization_id=user.organization_id,
        category_id=category_id,
        branch_id=branch_id,
        is_active=is_active,
        search=search,
    )


@services_router.post("", response_model=ServiceResponse, status_code=status.HTTP_201_CREATED)
async def create_service(
    data: ServiceCreate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a new service in the catalogue with validation on price and duration."""
    return await CatalogService.create_service(
        db=db, organization_id=user.organization_id, data=data, user=user
    )


@services_router.get("/{service_id}", response_model=ServiceResponse)
async def get_service(
    service_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Fetches details for a specific salon service."""
    srv = await CatalogService.get_service(
        db=db, organization_id=user.organization_id, service_id=service_id
    )
    cat_name = srv.category.name if srv.category else None
    b_count = len([b for b in srv.branch_services if b.is_active])
    return ServiceResponse(
        id=srv.id,
        organization_id=srv.organization_id,
        category_id=srv.category_id,
        category_name=cat_name,
        name=srv.name,
        description=srv.description,
        default_duration_min=srv.default_duration_min,
        default_price=srv.default_price,
        image_urls=srv.image_urls or [],
        is_active=srv.is_active,
        requires_patch_test=srv.requires_patch_test,
        repeat_interval_days=srv.repeat_interval_days,
        sort_order=srv.sort_order,
        branches_count=b_count,
        created_at=srv.created_at,
        updated_at=srv.updated_at,
    )


@services_router.patch("/{service_id}", response_model=ServiceResponse)
async def update_service(
    service_id: uuid.UUID,
    data: ServiceUpdate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Updates master service parameters safely."""
    return await CatalogService.update_service(
        db=db, organization_id=user.organization_id, service_id=service_id, data=data, user=user
    )


@services_router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service(
    service_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """
    Soft-deletes a service from the catalogue.
    Ensures historic appointments, invoices and financial records are never corrupted.
    """
    await CatalogService.delete_service(
        db=db, organization_id=user.organization_id, service_id=service_id, user=user
    )


# =============================================================================
# BRANCH SERVICES CONFIGURATION ENDPOINTS
# =============================================================================

@branch_services_router.get("/branches/{branch_id}/services", response_model=List[BranchServiceResponse])
async def list_branch_services(
    branch_id: uuid.UUID,
    active_only: bool = False,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists services enabled/configured for a specific salon branch."""
    return await CatalogService.list_branch_services(
        db=db, branch_id=branch_id, organization_id=user.organization_id, active_only=active_only
    )


@branch_services_router.put(
    "/branches/{branch_id}/services/{service_id}", response_model=BranchServiceResponse
)
async def configure_branch_service(
    branch_id: uuid.UUID,
    service_id: uuid.UUID,
    config: BranchServiceConfig,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """
    Configures branch-specific duration, price override, buffers, advance requirements,
    and active status for a given service.
    """
    return await CatalogService.configure_branch_service(
        db=db,
        branch_id=branch_id,
        service_id=service_id,
        organization_id=user.organization_id,
        config=config,
        user=user,
    )


# =============================================================================
# SERVICE PRICING OVERRIDES
# =============================================================================

@service_prices_router.get("", response_model=List[ServicePriceResponse])
async def list_service_prices(
    branch_service_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Lists staff-specific or seasonal price overrides for a branch service."""
    return await CatalogService.list_service_prices(db=db, branch_service_id=branch_service_id)


@service_prices_router.put("", response_model=ServicePriceResponse)
async def create_service_price(
    branch_service_id: uuid.UUID,
    data: ServicePriceCreate,
    user: UserSummary = Depends(require_permission("services.manage")),
    db: AsyncSession = Depends(get_db),
):
    """Creates a staff or seasonal price override."""
    return await CatalogService.create_service_price(
        db=db,
        branch_service_id=branch_service_id,
        organization_id=user.organization_id,
        data=data,
        user=user,
    )


# =============================================================================
# PUBLIC / WHATSAPP BOOKING ENDPOINT
# =============================================================================

@public_catalog_router.get("", response_model=PublicBranchCatalogResponse)
async def get_public_catalog(
    branch_identifier: str,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Public catalog endpoint for WhatsApp Receptionist bot and customer booking webview.
    No authentication required. Returns active services grouped by category with duration
    and branch-specific pricing.
    """
    response.headers["Cache-Control"] = "public, s-maxage=60, stale-while-revalidate=300"
    return await CatalogService.get_public_catalog(db=db, branch_identifier=branch_identifier)
