"""Branch-Scoped Inventory, Stock Movements, Approved Consumption & Alerts API Endpoints (Step 25)."""

from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_permission
from app.db.session import get_db
from app.schemas.auth import UserSummary
from app.schemas.inventory import (
    InventoryAlertResponse,
    InventoryProductResponse,
    InventoryTransactionResponse,
    ProductConsumptionResponse,
    ProductCreate,
    ProductUpdate,
    RecordConsumptionRequest,
    ServiceProductResponse,
    ServiceProductSetRequest,
    StockMovementRequest,
)
from app.services.inventory_service import InventoryService

inventory_router = APIRouter(tags=["Inventory & Consumption"])


@inventory_router.get(
    "/branches/{branch_id}/products", response_model=List[InventoryProductResponse]
)
async def list_branch_products(
    branch_id: uuid.UUID,
    search: Optional[str] = Query(None),
    low_stock_only: bool = Query(False),
    include_inactive: bool = Query(False),
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.list_branch_products(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        search=search,
        low_stock_only=low_stock_only,
        include_inactive=include_inactive,
    )


@inventory_router.post(
    "/branches/{branch_id}/products",
    response_model=InventoryProductResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_branch_product(
    branch_id: uuid.UUID,
    data: ProductCreate,
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.create_product(
        db=db, organization_id=user.organization_id, branch_id=branch_id, data=data, actor_user=user
    )


@inventory_router.patch("/products/{product_id}", response_model=InventoryProductResponse)
async def update_product_metadata(
    product_id: uuid.UUID,
    data: ProductUpdate,
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.update_product(
        db=db, organization_id=user.organization_id, product_id=product_id, data=data, actor_user=user
    )


@inventory_router.post(
    "/products/{product_id}/stock", response_model=InventoryTransactionResponse
)
async def record_product_stock_movement(
    product_id: uuid.UUID,
    data: StockMovementRequest,
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.record_stock_movement(
        db=db, organization_id=user.organization_id, product_id=product_id, req=data, actor_user=user
    )


@inventory_router.get(
    "/products/{product_id}/transactions", response_model=List[InventoryTransactionResponse]
)
async def list_product_transactions(
    product_id: uuid.UUID,
    limit: int = Query(100, ge=1, le=500),
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.list_product_transactions(
        db=db, organization_id=user.organization_id, product_id=product_id, actor_user=user, limit=limit
    )


@inventory_router.get(
    "/branches/{branch_id}/inventory/transactions",
    response_model=List[InventoryTransactionResponse],
)
async def list_branch_transactions(
    branch_id: uuid.UUID,
    limit: int = Query(100, ge=1, le=500),
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.list_branch_transactions(
        db=db, organization_id=user.organization_id, branch_id=branch_id, limit=limit
    )


@inventory_router.get(
    "/branches/{branch_id}/inventory/alerts",
    response_model=List[InventoryAlertResponse],
)
async def list_branch_inventory_alerts(
    branch_id: uuid.UUID,
    include_resolved: bool = Query(False),
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.list_low_stock_alerts(
        db=db,
        organization_id=user.organization_id,
        branch_id=branch_id,
        include_resolved=include_resolved,
    )


@inventory_router.get(
    "/branch-services/{branch_service_id}/products",
    response_model=List[ServiceProductResponse],
)
async def get_branch_service_consumption_rules(
    branch_service_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.get_branch_service_products(
        db=db,
        organization_id=user.organization_id,
        branch_service_id=branch_service_id,
        actor_user=user,
    )


@inventory_router.put(
    "/branch-services/{branch_service_id}/products",
    response_model=List[ServiceProductResponse],
)
async def set_branch_service_consumption_rules(
    branch_service_id: uuid.UUID,
    data: ServiceProductSetRequest,
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.set_branch_service_products(
        db=db,
        organization_id=user.organization_id,
        branch_service_id=branch_service_id,
        req=data,
        actor_user=user,
    )


@inventory_router.post(
    "/branch-services/{branch_service_id}/products/approve",
    response_model=List[ServiceProductResponse],
)
async def approve_branch_service_consumption_rules(
    branch_service_id: uuid.UUID,
    user: UserSummary = Depends(require_permission("inventory.manage")),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.approve_service_consumption_rules(
        db=db,
        organization_id=user.organization_id,
        branch_service_id=branch_service_id,
        actor_user=user,
    )


@inventory_router.post(
    "/appointment-services/{appointment_service_id}/consumption",
    response_model=List[ProductConsumptionResponse],
)
async def record_appointment_service_consumption(
    appointment_service_id: uuid.UUID,
    data: RecordConsumptionRequest,
    user: UserSummary = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await InventoryService.record_actual_consumption(
        db=db,
        organization_id=user.organization_id,
        appointment_service_id=appointment_service_id,
        req=data,
        actor_user=user,
    )
