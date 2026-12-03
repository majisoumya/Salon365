"""Unit & Integration Tests for Step 25: Branch-Scoped Inventory, Audited Ledger & Approved Consumption."""

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.deps import get_current_user
from app.core.errors import AppException
from app.db.session import get_db
from app.main import create_app
from app.models.appointment import Appointment, AppointmentService as DBAppointmentService
from app.models.catalog import BranchService
from app.models.inventory import (
    InventoryAlert,
    InventoryProduct,
    InventoryTransaction,
    ProductConsumption,
    ServiceProduct,
)
from app.models.tenancy import Branch
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.inventory import (
    ActualConsumptionItem,
    ProductCreate,
    RecordConsumptionRequest,
    ServiceProductRuleInput,
    ServiceProductSetRequest,
    StockMovementRequest,
)
from app.services.inventory_service import InventoryService


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _scalar_res(obj):
    res = MagicMock()
    res.scalar_one_or_none.return_value = obj
    res.scalar_one.return_value = obj
    scalars = MagicMock()
    scalars.all.return_value = [obj] if obj is not None else []
    res.scalars.return_value = scalars
    return res


def _list_res(items):
    res = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = list(items)
    res.scalars.return_value = scalars
    res.all.return_value = list(items)
    return res


def _user(perms=None, org_id=None, branch_id=None, role="owner") -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        organization_id=org_id or uuid.uuid4(),
        email=f"{role}@salon360.test",
        full_name=f"{role.title()} User",
        roles=[RoleBranchAssignment(role=role, branch_id=branch_id, permissions=list(perms or ["*"]))],
        permissions=list(perms or ["*"]),
        is_active=True,
    )


# ============================================================================
# 1. PRODUCT CREATION, UNIT VALIDATION & NO SILENT STOCK UPDATES
# ============================================================================


@pytest.mark.asyncio
async def test_product_creation_unit_validation_and_forbid_silent_stock():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    owner = _user(org_id=org_id, role="owner")
    branch = Branch(id=branch_id, organization_id=org_id, name="Main", is_active=True)

    # Fractional quantity rejected for discrete unit ('bottles')
    db_bad = _make_mock_db()
    db_bad.execute = AsyncMock(side_effect=[_scalar_res(branch), _scalar_res(None)])
    with pytest.raises(AppException) as exc_unit:
        await InventoryService.create_product(
            db=db_bad,
            organization_id=org_id,
            branch_id=branch_id,
            data=ProductCreate(
                sku="SHMP-1",
                name="Keratin Shampoo",
                unit="bottles",
                cost_price=Decimal("450"),
                reorder_level=Decimal("2"),
                opening_stock=Decimal("2.5"),
            ),
            actor_user=owner,
        )
    assert exc_unit.value.code == "INVALID_QUANTITY_FOR_UNIT"

    # Valid discrete creation records opening purchase transaction & triggers alert if <= reorder_level
    added_objs = []
    db_ok = _make_mock_db()
    db_ok.add = MagicMock(side_effect=lambda o: added_objs.append(o))
    db_ok.execute = AsyncMock(side_effect=[_scalar_res(branch), _scalar_res(None), _list_res([])])
    created = await InventoryService.create_product(
        db=db_ok,
        organization_id=org_id,
        branch_id=branch_id,
        data=ProductCreate(
            sku="ser-500",
            name="Argan Serum",
            unit="ml",
            cost_price=Decimal("800"),
            reorder_level=Decimal("100"),
            opening_stock=Decimal("250.5"),
        ),
        actor_user=owner,
    )
    assert created.sku == "SER-500"
    assert created.current_stock == Decimal("250.500")
    assert any(isinstance(o, InventoryTransaction) and o.tx_type == "purchase" and o.quantity == Decimal("250.500") for o in added_objs)

    # PATCH /products/{id} must forbid silent `current_stock` changes
    app = create_app()
    app.dependency_overrides[get_db] = lambda: _make_mock_db()
    app.dependency_overrides[get_current_user] = lambda: owner
    client = TestClient(app)
    res = client.patch(
        f"/api/v1/products/{created.id}",
        json={"name": "Tampered", "current_stock": 999},
    )
    assert res.status_code == 422


# ============================================================================
# 2. STOCK MOVEMENTS, REASON MANDATE, LOW-STOCK ALERTS & RESOLUTION
# ============================================================================


@pytest.mark.asyncio
async def test_stock_movements_reason_validation_and_low_stock_alerts():
    org_id, branch_id = uuid.uuid4(), uuid.uuid4()
    manager = _user(perms=["inventory.manage"], org_id=org_id, branch_id=branch_id, role="branch_manager")
    prod = InventoryProduct(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        sku="COLOR-01",
        name="Hair Color Tube",
        unit="tubes",
        cost_price=Decimal("300"),
        reorder_level=Decimal("5"),
        current_stock=Decimal("7"),
        is_active=True,
    )

    # 2a. Adjustment without mandatory reason rejected
    db_no_reason = _make_mock_db()
    db_no_reason.execute = AsyncMock(side_effect=[_scalar_res(prod)])
    with pytest.raises(AppException) as exc_rsn:
        await InventoryService.record_stock_movement(
            db=db_no_reason,
            organization_id=org_id,
            product_id=prod.id,
            req=StockMovementRequest(tx_type="adjustment", quantity=Decimal("-2"), reason="  "),
            actor_user=manager,
        )
    assert exc_rsn.value.code == "REASON_REQUIRED"

    # 2b. Wastage with positive sign rejected
    db_bad_sign = _make_mock_db()
    db_bad_sign.execute = AsyncMock(side_effect=[_scalar_res(prod)])
    with pytest.raises(AppException) as exc_sign:
        await InventoryService.record_stock_movement(
            db=db_bad_sign,
            organization_id=org_id,
            product_id=prod.id,
            req=StockMovementRequest(tx_type="wastage", quantity=Decimal("2"), reason="Damaged box"),
            actor_user=manager,
        )
    assert exc_sign.value.code == "INVALID_QUANTITY_SIGN"

    # 2c. Negative movement dropping below 0 rejected when allow_negative_stock=False
    db_neg = _make_mock_db()
    db_neg.execute = AsyncMock(side_effect=[_scalar_res(prod)])
    with patch(
        "app.services.inventory_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"inventory.allow_negative_stock": False}),
    ):
        with pytest.raises(AppException) as exc_neg:
            await InventoryService.record_stock_movement(
                db=db_neg,
                organization_id=org_id,
                product_id=prod.id,
                req=StockMovementRequest(tx_type="adjustment", quantity=Decimal("-10"), reason="Audit recount"),
                actor_user=manager,
            )
    assert exc_neg.value.code == "INSUFFICIENT_STOCK"

    # 2d. Valid adjustment dropping stock to 4 (<= reorder_level 5) creates low-stock alert
    added_alert = []
    db_low = _make_mock_db()
    db_low.add = MagicMock(side_effect=lambda o: added_alert.append(o))
    db_low.execute = AsyncMock(side_effect=[_scalar_res(prod), _scalar_res(None)])
    with patch(
        "app.services.inventory_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"inventory.allow_negative_stock": False}),
    ):
        tx_low = await InventoryService.record_stock_movement(
            db=db_low,
            organization_id=org_id,
            product_id=prod.id,
            req=StockMovementRequest(tx_type="adjustment", quantity=Decimal("-3"), reason="Broken seals audit"),
            actor_user=manager,
        )
    assert tx_low.balance_after == Decimal("4.000")
    open_alert = next(o for o in added_alert if isinstance(o, InventoryAlert))
    assert open_alert.status == "open"

    # 2e. Restock purchase (+6 -> stock=10 > threshold 5) resolves open alert
    db_restock = _make_mock_db()
    db_restock.execute = AsyncMock(side_effect=[_scalar_res(prod), _list_res([open_alert])])
    with patch(
        "app.services.inventory_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"inventory.allow_negative_stock": False}),
    ):
        tx_up = await InventoryService.record_stock_movement(
            db=db_restock,
            organization_id=org_id,
            product_id=prod.id,
            req=StockMovementRequest(tx_type="purchase", quantity=Decimal("6"), reason="PO #102"),
            actor_user=manager,
        )
    assert tx_up.balance_after == Decimal("10.000")
    assert open_alert.status == "resolved"


# ============================================================================
# 3. SERVICE CONSUMPTION ONLY WHEN DEFINED & EXPLICITLY APPROVED
# ============================================================================


@pytest.mark.asyncio
async def test_service_consumption_requires_defined_and_approved_rules():
    org_id, branch_id, bs_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    appt_id, appt_svc_id = uuid.uuid4(), uuid.uuid4()
    owner = _user(org_id=org_id, role="owner")

    bs = BranchService(id=bs_id, branch_id=branch_id, service_id=uuid.uuid4(), duration_min=60, base_price=Decimal("1500"))
    prod = InventoryProduct(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        sku="MASK-1",
        name="Hair Mask",
        unit="ml",
        cost_price=Decimal("500"),
        reorder_level=Decimal("50"),
        current_stock=Decimal("200"),
        is_active=True,
    )

    # Defining rules starts in unapproved state (is_approved=False)
    rule_unapproved = ServiceProduct(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_id,
        branch_service_id=bs_id,
        product_id=prod.id,
        default_quantity=Decimal("30.000"),
        unit="ml",
        is_approved=False,
        is_active=True,
        product=prod,
    )
    db_set = _make_mock_db()
    db_set.execute = AsyncMock(
        side_effect=[_scalar_res(bs), _list_res([]), _scalar_res(prod), _scalar_res(bs), _list_res([rule_unapproved])]
    )
    rules = await InventoryService.set_branch_service_products(
        db=db_set,
        organization_id=org_id,
        branch_service_id=bs_id,
        req=ServiceProductSetRequest(rules=[ServiceProductRuleInput(product_id=prod.id, default_quantity=Decimal("30"))]),
        actor_user=owner,
    )
    assert rules[0].is_approved is False

    # Completing an appointment with ONLY unapproved rule performs ZERO consumption!
    appt = Appointment(
        id=appt_id,
        organization_id=org_id,
        branch_id=branch_id,
        customer_id=uuid.uuid4(),
        status="completed",
        services=[
            DBAppointmentService(
                id=appt_svc_id,
                appointment_id=appt_id,
                branch_service_id=bs_id,
                service_id=bs.service_id,
                staff_id=uuid.uuid4(),
                starts_at=datetime.now(timezone.utc),
                ends_at=datetime.now(timezone.utc),
                occupied=None,
                price=Decimal("1500"),
                duration_min=60,
            )
        ],
    )
    db_unapp_comp = _make_mock_db()
    db_unapp_comp.execute = AsyncMock(side_effect=[_scalar_res(appt), _list_res([])])
    with patch(
        "app.services.inventory_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"inventory.auto_consume_on_completion": True, "inventory.allow_negative_stock": False}),
    ):
        auto_none = await InventoryService.consume_for_completed_appointment(
            db=db_unapp_comp, organization_id=org_id, appointment_id=appt_id
        )
    assert auto_none == []
    assert prod.current_stock == Decimal("200")

    # Manual record_actual_consumption also rejects unapproved rule
    appt_svc_with_appt = DBAppointmentService(
        id=appt_svc_id,
        appointment_id=appt_id,
        branch_service_id=bs_id,
        service_id=bs.service_id,
        staff_id=uuid.uuid4(),
        starts_at=datetime.now(timezone.utc),
        ends_at=datetime.now(timezone.utc),
        occupied=None,
        price=Decimal("1500"),
        duration_min=60,
        appointment=Appointment(id=appt_id, organization_id=org_id, branch_id=branch_id, status="in_service"),
    )
    db_manual_rej = _make_mock_db()
    db_manual_rej.execute = AsyncMock(side_effect=[_scalar_res(appt_svc_with_appt), _scalar_res(None)])
    with patch(
        "app.services.inventory_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"inventory.allow_negative_stock": False}),
    ):
        with pytest.raises(AppException) as exc_not_app:
            await InventoryService.record_actual_consumption(
                db=db_manual_rej,
                organization_id=org_id,
                appointment_service_id=appt_svc_id,
                req=RecordConsumptionRequest(items=[ActualConsumptionItem(product_id=prod.id, actual_quantity=Decimal("25"))]),
                actor_user=owner,
            )
    assert exc_not_app.value.code == "CONSUMPTION_RULE_NOT_APPROVED"

    # Explicitly approve rule -> auto-consumption on completed visit deducts 30 ml once
    db_app = _make_mock_db()
    db_app.execute = AsyncMock(
        side_effect=[_scalar_res(bs), _list_res([rule_unapproved]), _scalar_res(bs), _list_res([rule_unapproved])]
    )
    approved_rules = await InventoryService.approve_service_consumption_rules(
        db=db_app, organization_id=org_id, branch_service_id=bs_id, actor_user=owner
    )
    assert approved_rules[0].is_approved is True

    db_cons = _make_mock_db()
    db_cons.execute = AsyncMock(
        side_effect=[_scalar_res(appt), _list_res([rule_unapproved]), _scalar_res(None), _scalar_res(prod), _scalar_res(None)]
    )
    with patch(
        "app.services.inventory_service.SettingsService.get_effective_settings",
        new=AsyncMock(return_value={"inventory.auto_consume_on_completion": True, "inventory.allow_negative_stock": False}),
    ):
        cons_list = await InventoryService.consume_for_completed_appointment(
            db=db_cons, organization_id=org_id, appointment_id=appt_id
        )
    assert len(cons_list) == 1
    assert cons_list[0].actual_quantity == Decimal("30.000")
    assert cons_list[0].status == "recorded"
    assert prod.current_stock == Decimal("170.000")


# ============================================================================
# 4. BRANCH ISOLATION & RBAC PERMISSION ENFORCEMENT
# ============================================================================


@pytest.mark.asyncio
async def test_inventory_branch_scoping_and_rbac_permissions():
    org_id = uuid.uuid4()
    branch_a, branch_b = uuid.uuid4(), uuid.uuid4()
    stylist = _user(perms=["appointments.read"], org_id=org_id, branch_id=branch_a, role="stylist")
    mgr_branch_a = _user(perms=["inventory.manage"], org_id=org_id, branch_id=branch_a, role="branch_manager")

    prod_b = InventoryProduct(
        id=uuid.uuid4(),
        organization_id=org_id,
        branch_id=branch_b,
        sku="B-SKU",
        name="Branch B Product",
        unit="pcs",
        cost_price=Decimal("100"),
        reorder_level=Decimal("2"),
        current_stock=Decimal("10"),
        is_active=True,
    )

    # Branch A manager cannot mutate Branch B product stock
    db_cross = _make_mock_db()
    db_cross.execute = AsyncMock(side_effect=[_scalar_res(prod_b)])
    with pytest.raises(AppException) as exc_branch:
        await InventoryService.record_stock_movement(
            db=db_cross,
            organization_id=org_id,
            product_id=prod_b.id,
            req=StockMovementRequest(tx_type="purchase", quantity=Decimal("5"), reason="Cross branch attempt"),
            actor_user=mgr_branch_a,
        )
    assert exc_branch.value.status_code == 403

    # HTTP route checks: stylist blocked from catalog/alerts/stock, branch_a manager blocked from branch_b route
    app = create_app()
    app.dependency_overrides[get_db] = lambda: _make_mock_db()
    app.dependency_overrides[get_current_user] = lambda: stylist
    client = TestClient(app)

    assert client.get(f"/api/v1/branches/{branch_a}/products").status_code == 403
    assert client.get(f"/api/v1/branches/{branch_a}/inventory/alerts").status_code == 403
    assert client.post(
        f"/api/v1/products/{uuid.uuid4()}/stock",
        json={"tx_type": "purchase", "quantity": 5},
    ).status_code == 403

    app.dependency_overrides[get_current_user] = lambda: mgr_branch_a
    assert client.get(f"/api/v1/branches/{branch_b}/products").status_code == 403
