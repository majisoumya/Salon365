"""Inventory Service: Branch-Scoped Stock, Ledger Movements, Approved Consumption & Alerts."""

from datetime import datetime, timezone
from decimal import Decimal
import logging
from typing import List, Optional
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cached_fetch, commit_and_invalidate
from app.core.errors import AppException, NotFoundError
from app.db.base import generate_uuid
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.audit import AuditLog
from app.models.catalog import BranchService
from app.models.inventory import (
    DISCRETE_INVENTORY_UNITS,
    InventoryAlert,
    InventoryProduct,
    InventoryTransaction,
    ProductConsumption,
    ServiceProduct,
)
from app.models.tenancy import Branch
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
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


def _validate_unit_quantity(unit: str, qty: Decimal) -> Decimal:
    """Validates precision & integer constraint for discrete units."""
    abs_qty = abs(qty)
    if unit in DISCRETE_INVENTORY_UNITS:
        if abs_qty != abs_qty.to_integral_value():
            raise AppException(
                "INVALID_QUANTITY_FOR_UNIT",
                f"Unit '{unit}' requires whole integer quantities (got {qty}).",
                status_code=400,
            )
    return qty.quantize(Decimal("0.001"))


def _to_product_response(p: InventoryProduct) -> InventoryProductResponse:
    return InventoryProductResponse(
        id=p.id,
        organization_id=p.organization_id,
        branch_id=p.branch_id,
        sku=p.sku,
        name=p.name,
        category=p.category,
        unit=p.unit,
        cost_price=p.cost_price,
        retail_price=p.retail_price,
        reorder_level=p.reorder_level,
        current_stock=p.current_stock,
        is_low_stock=p.is_active and p.current_stock <= p.reorder_level,
        supplier_name=p.supplier_name,
        supplier_note=p.supplier_note,
        is_retail=p.is_retail,
        is_active=p.is_active,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _to_tx_response(tx: InventoryTransaction, prod: Optional[InventoryProduct] = None) -> InventoryTransactionResponse:
    p = prod or getattr(tx, "product", None)
    return InventoryTransactionResponse(
        id=tx.id,
        organization_id=tx.organization_id,
        branch_id=tx.branch_id,
        product_id=tx.product_id,
        product_name=p.name if p else None,
        product_sku=p.sku if p else None,
        unit=p.unit if p else None,
        tx_type=tx.tx_type,
        quantity=tx.quantity,
        balance_after=tx.balance_after,
        unit_cost=tx.unit_cost,
        reference_type=tx.reference_type,
        reference_id=tx.reference_id,
        reason=tx.reason,
        actor_type=tx.actor_type,
        actor_id=tx.actor_id,
        created_at=tx.created_at,
    )


class InventoryService:
    """Core auditable inventory & approved consumption service."""

    @staticmethod
    def _assert_branch_permission(
        user: UserSummary, branch_id: uuid.UUID, perm: str = "inventory.manage"
    ) -> None:
        if not user.has_permission(perm, branch_id=branch_id):
            raise AppException(
                "PERMISSION_DENIED",
                f"Access denied: missing '{perm}' permission for branch '{branch_id}'.",
                status_code=403,
            )

    @staticmethod
    async def _evaluate_low_stock_alert(
        db: AsyncSession, product: InventoryProduct, now_utc: datetime
    ) -> None:
        """Creates today's deduped alert when current_stock <= reorder_level, or resolves open alerts on restock."""
        today = now_utc.date()
        if product.is_active and product.current_stock <= product.reorder_level:
            existing = (
                await db.execute(
                    select(InventoryAlert).where(
                        InventoryAlert.product_id == product.id,
                        InventoryAlert.alert_date == today,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                existing.current_stock = product.current_stock
                existing.reorder_level = product.reorder_level
                existing.status = "open"
                existing.resolved_at = None
                existing.updated_at = now_utc
            else:
                db.add(
                    InventoryAlert(
                        id=generate_uuid(),
                        organization_id=product.organization_id,
                        branch_id=product.branch_id,
                        product_id=product.id,
                        alert_date=today,
                        current_stock=product.current_stock,
                        reorder_level=product.reorder_level,
                        status="open",
                        created_at=now_utc,
                        updated_at=now_utc,
                    )
                )
        else:
            open_alerts = (
                await db.execute(
                    select(InventoryAlert).where(
                        InventoryAlert.product_id == product.id,
                        InventoryAlert.status == "open",
                    )
                )
            ).scalars().all()
            for al in open_alerts:
                al.status = "resolved"
                al.current_stock = product.current_stock
                al.resolved_at = now_utc
                al.updated_at = now_utc

    @staticmethod
    async def list_branch_products(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        search: Optional[str] = None,
        low_stock_only: bool = False,
        include_inactive: bool = False,
    ) -> List[InventoryProductResponse]:
        cache_key = f"inventory:products:{organization_id}:{branch_id}:{search}:{low_stock_only}:{include_inactive}"

        async def _load() -> List[InventoryProductResponse]:
            stmt = select(InventoryProduct).where(
                InventoryProduct.organization_id == organization_id,
                InventoryProduct.branch_id == branch_id,
                InventoryProduct.deleted_at.is_(None),
            )
            if not include_inactive:
                stmt = stmt.where(InventoryProduct.is_active.is_(True))
            if low_stock_only:
                stmt = stmt.where(InventoryProduct.current_stock <= InventoryProduct.reorder_level)
            if search:
                like = f"%{search.strip()}%"
                stmt = stmt.where((InventoryProduct.name.ilike(like)) | (InventoryProduct.sku.ilike(like)))
            rows = (await db.execute(stmt.order_by(InventoryProduct.name.asc()))).scalars().all()
            return [_to_product_response(p) for p in rows]

        return await cached_fetch(db, cache_key, 30.0, _load)

    @staticmethod
    async def create_product(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        data: ProductCreate,
        actor_user: UserSummary,
    ) -> InventoryProductResponse:
        InventoryService._assert_branch_permission(actor_user, branch_id)

        branch = (
            await db.execute(
                select(Branch).where(
                    Branch.id == branch_id,
                    Branch.organization_id == organization_id,
                    Branch.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if not branch:
            raise NotFoundError(f"Active branch '{branch_id}' not found.")

        dup = (
            await db.execute(
                select(InventoryProduct.id).where(
                    InventoryProduct.branch_id == branch_id,
                    InventoryProduct.sku == data.sku,
                    InventoryProduct.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if dup:
            raise AppException("DUPLICATE_SKU", f"SKU '{data.sku}' already exists in this branch.", 400)

        reorder = _validate_unit_quantity(data.unit, data.reorder_level)
        opening = _validate_unit_quantity(data.unit, data.opening_stock)
        now_utc = datetime.now(timezone.utc)

        prod = InventoryProduct(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=branch_id,
            sku=data.sku,
            name=data.name.strip(),
            category=data.category.strip() if data.category else None,
            unit=data.unit,
            cost_price=data.cost_price,
            retail_price=data.retail_price,
            reorder_level=reorder,
            current_stock=opening,
            supplier_name=data.supplier_name.strip() if data.supplier_name else None,
            supplier_note=data.supplier_note.strip() if data.supplier_note else None,
            is_retail=data.is_retail,
            is_active=data.is_active,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(prod)
        await db.flush()

        if opening > Decimal("0.000"):
            db.add(
                InventoryTransaction(
                    id=generate_uuid(),
                    organization_id=organization_id,
                    branch_id=branch_id,
                    product_id=prod.id,
                    tx_type="purchase",
                    quantity=opening,
                    balance_after=opening,
                    unit_cost=data.cost_price,
                    reason="Initial opening stock on product creation",
                    actor_type="user",
                    actor_id=actor_user.id,
                    idempotency_key=f"opening:{prod.id}",
                    created_at=now_utc,
                    updated_at=now_utc,
                )
            )

        await InventoryService._evaluate_low_stock_alert(db, prod, now_utc)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="inventory.product_created",
                entity_type="inventory_products",
                entity_id=str(prod.id),
                after_state={"sku": prod.sku, "opening_stock": str(opening), "reorder_level": str(reorder)},
            )
        )
        await commit_and_invalidate(db, "inventory:")
        await db.refresh(prod)
        return _to_product_response(prod)

    @staticmethod
    async def update_product(
        db: AsyncSession,
        organization_id: uuid.UUID,
        product_id: uuid.UUID,
        data: ProductUpdate,
        actor_user: UserSummary,
    ) -> InventoryProductResponse:
        prod = (
            await db.execute(
                select(InventoryProduct).where(
                    InventoryProduct.id == product_id,
                    InventoryProduct.organization_id == organization_id,
                    InventoryProduct.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not prod:
            raise NotFoundError(f"Inventory product '{product_id}' not found.")
        InventoryService._assert_branch_permission(actor_user, prod.branch_id)

        if data.name is not None:
            prod.name = data.name.strip()
        if data.category is not None:
            prod.category = data.category.strip()
        if data.cost_price is not None:
            prod.cost_price = data.cost_price
        if data.retail_price is not None:
            prod.retail_price = data.retail_price
        if data.reorder_level is not None:
            prod.reorder_level = _validate_unit_quantity(prod.unit, data.reorder_level)
        if data.supplier_name is not None:
            prod.supplier_name = data.supplier_name.strip()
        if data.supplier_note is not None:
            prod.supplier_note = data.supplier_note.strip()
        if data.is_retail is not None:
            prod.is_retail = data.is_retail
        if data.is_active is not None:
            prod.is_active = data.is_active

        now_utc = datetime.now(timezone.utc)
        prod.updated_at = now_utc
        await InventoryService._evaluate_low_stock_alert(db, prod, now_utc)
        await commit_and_invalidate(db, "inventory:")
        await db.refresh(prod)
        return _to_product_response(prod)

    @staticmethod
    async def record_stock_movement(
        db: AsyncSession,
        organization_id: uuid.UUID,
        product_id: uuid.UUID,
        req: StockMovementRequest,
        actor_user: UserSummary,
        auto_commit: bool = True,
    ) -> InventoryTransactionResponse:
        """Records an auditable stock movement & atomically updates cached stock under FOR UPDATE lock."""
        prod = (
            await db.execute(
                select(InventoryProduct)
                .where(
                    InventoryProduct.id == product_id,
                    InventoryProduct.organization_id == organization_id,
                    InventoryProduct.deleted_at.is_(None),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not prod:
            raise NotFoundError(f"Inventory product '{product_id}' not found.")
        InventoryService._assert_branch_permission(actor_user, prod.branch_id)

        if req.idempotency_key:
            existing_tx = (
                await db.execute(
                    select(InventoryTransaction).where(
                        InventoryTransaction.product_id == prod.id,
                        InventoryTransaction.idempotency_key == req.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_tx:
                return _to_tx_response(existing_tx, prod)

        if req.quantity == Decimal("0"):
            raise AppException("ZERO_QUANTITY_NOT_ALLOWED", "Stock movement quantity cannot be zero.", 400)

        qty = _validate_unit_quantity(prod.unit, req.quantity)
        if req.tx_type in ("purchase", "transfer_in") and qty <= Decimal("0"):
            raise AppException("INVALID_QUANTITY_SIGN", f"'{req.tx_type}' requires a positive quantity.", 400)
        if req.tx_type in ("consumption", "sale", "wastage", "transfer_out") and qty >= Decimal("0"):
            raise AppException("INVALID_QUANTITY_SIGN", f"'{req.tx_type}' requires a negative quantity.", 400)

        reason_clean = (req.reason or "").strip()
        if req.tx_type in ("adjustment", "wastage") and len(reason_clean) < 3:
            raise AppException(
                "REASON_REQUIRED",
                f"A descriptive reason (min 3 chars) is mandatory for '{req.tx_type}'.",
                status_code=400,
            )

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=prod.branch_id
        )
        allow_negative = bool(settings.get("inventory.allow_negative_stock", False))
        next_stock = (prod.current_stock + qty).quantize(Decimal("0.001"))
        if not allow_negative and next_stock < Decimal("0"):
            raise AppException(
                "INSUFFICIENT_STOCK",
                f"Insufficient stock for '{prod.name}': available {prod.current_stock} {prod.unit}, change {qty}.",
                status_code=400,
            )

        now_utc = datetime.now(timezone.utc)
        prod.current_stock = next_stock
        prod.updated_at = now_utc

        tx = InventoryTransaction(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=prod.branch_id,
            product_id=prod.id,
            tx_type=req.tx_type,
            quantity=qty,
            balance_after=next_stock,
            unit_cost=req.unit_cost if req.unit_cost is not None else prod.cost_price,
            reference_type=req.reference_type,
            reference_id=req.reference_id,
            reason=reason_clean or f"Stock {req.tx_type}",
            actor_type="user",
            actor_id=actor_user.id,
            idempotency_key=req.idempotency_key,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(tx)
        await InventoryService._evaluate_low_stock_alert(db, prod, now_utc)
        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=prod.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action=f"inventory.stock_{req.tx_type}",
                entity_type="inventory_products",
                entity_id=str(prod.id),
                after_state={"tx_type": req.tx_type, "quantity": str(qty), "balance_after": str(next_stock)},
            )
        )
        if auto_commit:
            await commit_and_invalidate(db, "inventory:")
            await db.refresh(tx)
        else:
            await db.flush()
        return _to_tx_response(tx, prod)

    @staticmethod
    async def list_product_transactions(
        db: AsyncSession,
        organization_id: uuid.UUID,
        product_id: uuid.UUID,
        actor_user: UserSummary,
        limit: int = 100,
    ) -> List[InventoryTransactionResponse]:
        prod = (
            await db.execute(
                select(InventoryProduct).where(
                    InventoryProduct.id == product_id,
                    InventoryProduct.organization_id == organization_id,
                    InventoryProduct.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if not prod:
            raise NotFoundError(f"Inventory product '{product_id}' not found.")
        InventoryService._assert_branch_permission(actor_user, prod.branch_id)

        txs = (
            await db.execute(
                select(InventoryTransaction)
                .where(InventoryTransaction.product_id == prod.id)
                .order_by(desc(InventoryTransaction.created_at))
                .limit(limit)
            )
        ).scalars().all()
        return [_to_tx_response(t, prod) for t in txs]

    @staticmethod
    async def list_branch_transactions(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        limit: int = 100,
    ) -> List[InventoryTransactionResponse]:
        txs = (
            await db.execute(
                select(InventoryTransaction)
                .options(selectinload(InventoryTransaction.product))
                .where(
                    InventoryTransaction.organization_id == organization_id,
                    InventoryTransaction.branch_id == branch_id,
                )
                .order_by(desc(InventoryTransaction.created_at))
                .limit(limit)
            )
        ).scalars().all()
        return [_to_tx_response(t) for t in txs]

    @staticmethod
    async def list_low_stock_alerts(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        include_resolved: bool = False,
    ) -> List[InventoryAlertResponse]:
        cache_key = f"inventory:alerts:{organization_id}:{branch_id}:{include_resolved}"

        async def _load() -> List[InventoryAlertResponse]:
            stmt = (
                select(InventoryAlert)
                .options(selectinload(InventoryAlert.product))
                .where(
                    InventoryAlert.organization_id == organization_id,
                    InventoryAlert.branch_id == branch_id,
                )
            )
            if not include_resolved:
                stmt = stmt.where(InventoryAlert.status == "open")
            rows = (await db.execute(stmt.order_by(desc(InventoryAlert.alert_date), desc(InventoryAlert.created_at)))).scalars().all()
            return [
                InventoryAlertResponse(
                    id=a.id,
                    branch_id=a.branch_id,
                    product_id=a.product_id,
                    product_name=a.product.name if a.product else None,
                    product_sku=a.product.sku if a.product else None,
                    unit=a.product.unit if a.product else None,
                    alert_date=a.alert_date,
                    current_stock=a.current_stock,
                    reorder_level=a.reorder_level,
                    status=a.status,
                    resolved_at=a.resolved_at,
                    created_at=a.created_at,
                )
                for a in rows
            ]

        return await cached_fetch(db, cache_key, 20.0, _load)

    # =========================================================================
    # SERVICE CONSUMPTION RULES (EXPLICIT DEFINITION & APPROVAL REQUIRED)
    # =========================================================================

    @staticmethod
    async def get_branch_service_products(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_service_id: uuid.UUID,
        actor_user: UserSummary,
    ) -> List[ServiceProductResponse]:
        bs = (
            await db.execute(select(BranchService).where(BranchService.id == branch_service_id))
        ).scalar_one_or_none()
        if not bs:
            raise NotFoundError(f"Branch service '{branch_service_id}' not found.")
        InventoryService._assert_branch_permission(actor_user, bs.branch_id)

        rows = (
            await db.execute(
                select(ServiceProduct)
                .options(selectinload(ServiceProduct.product))
                .where(
                    ServiceProduct.organization_id == organization_id,
                    ServiceProduct.branch_service_id == branch_service_id,
                    ServiceProduct.is_active.is_(True),
                )
            )
        ).scalars().all()
        return [
            ServiceProductResponse(
                id=r.id,
                branch_id=r.branch_id,
                branch_service_id=r.branch_service_id,
                product_id=r.product_id,
                product_name=r.product.name if r.product else None,
                product_sku=r.product.sku if r.product else None,
                default_quantity=r.default_quantity,
                unit=r.unit,
                is_approved=r.is_approved,
                approved_by=r.approved_by,
                approved_at=r.approved_at,
                is_active=r.is_active,
            )
            for r in rows
        ]

    @staticmethod
    async def set_branch_service_products(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_service_id: uuid.UUID,
        req: ServiceProductSetRequest,
        actor_user: UserSummary,
    ) -> List[ServiceProductResponse]:
        """Defines/updates default service consumption rules in unapproved ('is_approved=False') state."""
        bs = (
            await db.execute(select(BranchService).where(BranchService.id == branch_service_id))
        ).scalar_one_or_none()
        if not bs:
            raise NotFoundError(f"Branch service '{branch_service_id}' not found.")
        InventoryService._assert_branch_permission(actor_user, bs.branch_id)

        existing_rows = (
            await db.execute(
                select(ServiceProduct).where(
                    ServiceProduct.organization_id == organization_id,
                    ServiceProduct.branch_service_id == branch_service_id,
                )
            )
        ).scalars().all()
        by_product = {r.product_id: r for r in existing_rows}

        now_utc = datetime.now(timezone.utc)
        seen_pids = set()
        for item in req.rules:
            if item.product_id in seen_pids:
                raise AppException("DUPLICATE_RULE_PRODUCT", "Duplicate product in service rules.", 400)
            seen_pids.add(item.product_id)

            prod = (
                await db.execute(
                    select(InventoryProduct).where(
                        InventoryProduct.id == item.product_id,
                        InventoryProduct.organization_id == organization_id,
                        InventoryProduct.branch_id == bs.branch_id,
                        InventoryProduct.deleted_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if not prod:
                raise AppException(
                    "PRODUCT_BRANCH_MISMATCH",
                    f"Product '{item.product_id}' not found in branch '{bs.branch_id}'.",
                    status_code=400,
                )

            qty = _validate_unit_quantity(prod.unit, item.default_quantity)
            if item.product_id in by_product:
                rule = by_product[item.product_id]
                rule.default_quantity = qty
                rule.unit = prod.unit
                rule.is_active = item.is_active
                # Modifications invalidate prior approval until re-approved
                rule.is_approved = False
                rule.approved_by = None
                rule.approved_at = None
                rule.updated_at = now_utc
            else:
                db.add(
                    ServiceProduct(
                        id=generate_uuid(),
                        organization_id=organization_id,
                        branch_id=bs.branch_id,
                        branch_service_id=branch_service_id,
                        product_id=prod.id,
                        default_quantity=qty,
                        unit=prod.unit,
                        is_approved=False,
                        is_active=item.is_active,
                        created_at=now_utc,
                        updated_at=now_utc,
                    )
                )

        # Deactivate omitted rules & require re-approval
        for pid, rule in by_product.items():
            if pid not in seen_pids:
                rule.is_active = False
                rule.is_approved = False
                rule.updated_at = now_utc

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=bs.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="inventory.consumption_rules_defined",
                entity_type="branch_services",
                entity_id=str(branch_service_id),
                after_state={"rules_count": len(req.rules), "is_approved": False},
            )
        )
        await commit_and_invalidate(db, "inventory:")
        return await InventoryService.get_branch_service_products(
            db=db, organization_id=organization_id, branch_service_id=branch_service_id, actor_user=actor_user
        )

    @staticmethod
    async def approve_service_consumption_rules(
        db: AsyncSession,
        organization_id: uuid.UUID,
        branch_service_id: uuid.UUID,
        actor_user: UserSummary,
    ) -> List[ServiceProductResponse]:
        bs = (
            await db.execute(select(BranchService).where(BranchService.id == branch_service_id))
        ).scalar_one_or_none()
        if not bs:
            raise NotFoundError(f"Branch service '{branch_service_id}' not found.")
        InventoryService._assert_branch_permission(actor_user, bs.branch_id)

        rules = (
            await db.execute(
                select(ServiceProduct).where(
                    ServiceProduct.organization_id == organization_id,
                    ServiceProduct.branch_service_id == branch_service_id,
                    ServiceProduct.is_active.is_(True),
                )
            )
        ).scalars().all()
        if not rules:
            raise AppException("NO_RULES_DEFINED", "Define active product consumption rules before approving.", 400)

        now_utc = datetime.now(timezone.utc)
        for r in rules:
            r.is_approved = True
            r.approved_by = actor_user.id
            r.approved_at = now_utc
            r.updated_at = now_utc

        db.add(
            AuditLog(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=bs.branch_id,
                actor_type="user",
                actor_id=str(actor_user.id),
                action="inventory.consumption_rules_approved",
                entity_type="branch_services",
                entity_id=str(branch_service_id),
                after_state={"approved_rules": len(rules)},
            )
        )
        await commit_and_invalidate(db, "inventory:")
        return await InventoryService.get_branch_service_products(
            db=db, organization_id=organization_id, branch_service_id=branch_service_id, actor_user=actor_user
        )

    @staticmethod
    async def _apply_consumption_entry(
        db: AsyncSession,
        *,
        organization_id: uuid.UUID,
        branch_id: uuid.UUID,
        appointment_id: uuid.UUID,
        appointment_service_id: uuid.UUID,
        rule: ServiceProduct,
        actual_qty: Decimal,
        actor_type: str,
        actor_id: Optional[uuid.UUID],
        notes: Optional[str],
        allow_negative: bool,
    ) -> Optional[ProductConsumption]:
        """Executes single idempotent approved consumption ledger write."""
        existing_cons = (
            await db.execute(
                select(ProductConsumption).where(
                    ProductConsumption.appointment_service_id == appointment_service_id,
                    ProductConsumption.product_id == rule.product_id,
                )
            )
        ).scalar_one_or_none()
        if existing_cons:
            return existing_cons

        prod = (
            await db.execute(
                select(InventoryProduct)
                .where(
                    InventoryProduct.id == rule.product_id,
                    InventoryProduct.organization_id == organization_id,
                    InventoryProduct.deleted_at.is_(None),
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if not prod or not prod.is_active:
            return None

        qty_clean = _validate_unit_quantity(prod.unit, actual_qty)
        now_utc = datetime.now(timezone.utc)
        next_stock = (prod.current_stock - qty_clean).quantize(Decimal("0.001"))

        if not allow_negative and next_stock < Decimal("0"):
            cons = ProductConsumption(
                id=generate_uuid(),
                organization_id=organization_id,
                branch_id=branch_id,
                appointment_id=appointment_id,
                appointment_service_id=appointment_service_id,
                product_id=prod.id,
                planned_quantity=rule.default_quantity,
                actual_quantity=Decimal("0.000"),
                unit=prod.unit,
                status="insufficient_stock_skipped",
                recorded_by=actor_id,
                notes=notes or f"Skipped deduction ({qty_clean} {prod.unit} needed, only {prod.current_stock} available).",
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.add(cons)
            await InventoryService._evaluate_low_stock_alert(db, prod, now_utc)
            return cons

        prod.current_stock = next_stock
        prod.updated_at = now_utc
        inv_tx = InventoryTransaction(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=branch_id,
            product_id=prod.id,
            tx_type="consumption",
            quantity=-qty_clean,
            balance_after=next_stock,
            unit_cost=prod.cost_price,
            reference_type="appointment_service",
            reference_id=appointment_service_id,
            reason=notes or f"Approved treatment consumption (Appointment {str(appointment_id)[:8]})",
            actor_type=actor_type,
            actor_id=actor_id,
            idempotency_key=f"appt_cons:{appointment_service_id}:{prod.id}",
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(inv_tx)
        await db.flush()

        cons = ProductConsumption(
            id=generate_uuid(),
            organization_id=organization_id,
            branch_id=branch_id,
            appointment_id=appointment_id,
            appointment_service_id=appointment_service_id,
            product_id=prod.id,
            planned_quantity=rule.default_quantity,
            actual_quantity=qty_clean,
            unit=prod.unit,
            status="recorded",
            inventory_transaction_id=inv_tx.id,
            recorded_by=actor_id,
            notes=notes,
            created_at=now_utc,
            updated_at=now_utc,
        )
        db.add(cons)
        await InventoryService._evaluate_low_stock_alert(db, prod, now_utc)
        return cons

    @staticmethod
    async def consume_for_completed_appointment(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_id: uuid.UUID,
    ) -> List[ProductConsumptionResponse]:
        """Auto-consumes products ONLY for defined & explicitly approved service consumption rules."""
        appt = (
            await db.execute(
                select(Appointment)
                .options(selectinload(Appointment.services))
                .where(
                    Appointment.id == appointment_id,
                    Appointment.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if not appt or appt.status != "completed":
            return []

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=appt.branch_id
        )
        if not bool(settings.get("inventory.auto_consume_on_completion", True)):
            return []
        allow_negative = bool(settings.get("inventory.allow_negative_stock", False))

        recorded: List[ProductConsumptionResponse] = []
        for svc_line in appt.services:
            approved_rules = (
                await db.execute(
                    select(ServiceProduct).where(
                        ServiceProduct.organization_id == organization_id,
                        ServiceProduct.branch_service_id == svc_line.branch_service_id,
                        ServiceProduct.is_active.is_(True),
                        ServiceProduct.is_approved.is_(True),
                    )
                )
            ).scalars().all()

            for rule in approved_rules:
                cons = await InventoryService._apply_consumption_entry(
                    db=db,
                    organization_id=organization_id,
                    branch_id=appt.branch_id,
                    appointment_id=appt.id,
                    appointment_service_id=svc_line.id,
                    rule=rule,
                    actual_qty=rule.default_quantity,
                    actor_type="system",
                    actor_id=None,
                    notes=None,
                    allow_negative=allow_negative,
                )
                if cons:
                    recorded.append(ProductConsumptionResponse.model_validate(cons))

        if recorded:
            await commit_and_invalidate(db, "inventory:")
        return recorded

    @staticmethod
    async def record_actual_consumption(
        db: AsyncSession,
        organization_id: uuid.UUID,
        appointment_service_id: uuid.UUID,
        req: RecordConsumptionRequest,
        actor_user: UserSummary,
    ) -> List[ProductConsumptionResponse]:
        """Records explicit actual treatment consumption strictly against approved service rules."""
        svc_line = (
            await db.execute(
                select(DBAppointmentService)
                .options(selectinload(DBAppointmentService.appointment))
                .where(DBAppointmentService.id == appointment_service_id)
            )
        ).scalar_one_or_none()
        if not svc_line or not svc_line.appointment or svc_line.appointment.organization_id != organization_id:
            raise NotFoundError(f"Appointment service '{appointment_service_id}' not found.")

        appt = svc_line.appointment
        if not (
            actor_user.has_permission("inventory.manage", branch_id=appt.branch_id)
            or actor_user.has_permission("appointments.status", branch_id=appt.branch_id)
        ):
            raise AppException("PERMISSION_DENIED", "Missing permission to record treatment consumption.", 403)

        settings = await SettingsService.get_effective_settings(
            db=db, organization_id=organization_id, branch_id=appt.branch_id
        )
        allow_negative = bool(settings.get("inventory.allow_negative_stock", False))

        results: List[ProductConsumptionResponse] = []
        for item in req.items:
            rule = (
                await db.execute(
                    select(ServiceProduct).where(
                        ServiceProduct.organization_id == organization_id,
                        ServiceProduct.branch_service_id == svc_line.branch_service_id,
                        ServiceProduct.product_id == item.product_id,
                        ServiceProduct.is_active.is_(True),
                        ServiceProduct.is_approved.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if not rule:
                raise AppException(
                    "CONSUMPTION_RULE_NOT_APPROVED",
                    f"No active & approved consumption rule exists for product '{item.product_id}' on this service.",
                    status_code=400,
                )
            cons = await InventoryService._apply_consumption_entry(
                db=db,
                organization_id=organization_id,
                branch_id=appt.branch_id,
                appointment_id=appt.id,
                appointment_service_id=svc_line.id,
                rule=rule,
                actual_qty=item.actual_quantity,
                actor_type="user",
                actor_id=actor_user.id,
                notes=item.notes,
                allow_negative=allow_negative,
            )
            if cons:
                results.append(ProductConsumptionResponse.model_validate(cons))

        await commit_and_invalidate(db, "inventory:")
        return results
