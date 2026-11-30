"""Unit and Integration Tests for Service Catalogue, Categories, Branch Pricing, and Public APIs."""

import uuid
from decimal import Decimal
from datetime import datetime, timedelta
import pytest
from fastapi import FastAPI, Depends, status
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.deps import get_current_user, require_permission
from app.core.errors import AppException, register_error_handlers
from app.db.session import get_db
from app.main import create_app
from app.models.catalog import BranchService, Service, ServiceCategory, ServicePrice
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.catalog import (
    BranchServiceConfig,
    CategoryCreate,
    CategoryUpdate,
    PublicBranchCatalogResponse,
    PublicCategoryCatalog,
    PublicServiceItem,
    ServiceCreate,
    ServicePriceCreate,
    ServiceUpdate,
)
from app.services.catalog_service import CatalogService


# ---------------------------------------------------------------------------
# Test Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def owner_user(org_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="owner@salon.com",
        full_name="Salon Owner",
        organization_id=org_id,
        is_active=True,
        roles=[RoleBranchAssignment(role="owner", branch_id=None, permissions=["*"])],
        permissions=["*"],
    )


@pytest.fixture
def manager_user(org_id, branch_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="manager@salon.com",
        full_name="Branch Manager",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="branch_manager",
                branch_id=branch_id,
                permissions=["services.manage", "tenancy.branches.manage"],
            )
        ],
        permissions=["services.manage", "tenancy.branches.manage"],
    )


@pytest.fixture
def stylist_user(org_id, branch_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="stylist@salon.com",
        full_name="Hair Stylist",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="stylist",
                branch_id=branch_id,
                permissions=["appointments.read", "appointments.status"],
            )
        ],
        permissions=["appointments.read", "appointments.status"],
    )


# ---------------------------------------------------------------------------
# 1. Validation & Schema Unit Tests
# ---------------------------------------------------------------------------

def test_service_create_validation_valid():
    """ServiceCreate accepts valid payload with positive duration and price."""
    payload = ServiceCreate(
        name="Precision Haircut",
        default_duration_min=45,
        default_price=Decimal("1200.00"),
        requires_patch_test=False,
        repeat_interval_days=30,
        sort_order=1,
    )
    assert payload.name == "Precision Haircut"
    assert payload.default_duration_min == 45
    assert payload.default_price == Decimal("1200.00")
    assert payload.enable_in_all_branches is True


def test_service_create_rejects_negative_or_zero_duration():
    """Service validation rejects zero or negative duration."""
    with pytest.raises(ValueError):
        ServiceCreate(
            name="Invalid Duration",
            default_duration_min=0,
            default_price=Decimal("500.00"),
        )
    with pytest.raises(ValueError):
        ServiceCreate(
            name="Negative Duration",
            default_duration_min=-15,
            default_price=Decimal("500.00"),
        )


def test_service_create_rejects_negative_price():
    """Service validation rejects negative price."""
    with pytest.raises(ValueError):
        ServiceCreate(
            name="Negative Price",
            default_duration_min=30,
            default_price=Decimal("-10.00"),
        )


def test_branch_service_config_validation():
    """Branch service config properly validates advance deposit bounds."""
    # Valid fixed advance
    cfg_fixed = BranchServiceConfig(
        duration_min=45,
        buffer_after_min=10,
        base_price=Decimal("1500.00"),
        advance_type="fixed",
        advance_value=Decimal("300.00"),
    )
    assert cfg_fixed.advance_type == "fixed"
    assert cfg_fixed.advance_value == Decimal("300.00")

    # Percentage advance exceeding 100% must be rejected
    with pytest.raises(ValueError) as exc:
        BranchServiceConfig(
            duration_min=45,
            advance_type="percent",
            advance_value=Decimal("105.00"),
        )
    assert "Advance percentage cannot exceed 100%" in str(exc.value)

    # When advance_type is none, advance_value is normalized to 0
    cfg_none = BranchServiceConfig(
        duration_min=30,
        advance_type="none",
        advance_value=Decimal("50.00"),
    )
    assert cfg_none.advance_value == Decimal("0.00")


def test_service_price_date_validation():
    """ServicePriceCreate rejects valid_to <= valid_from."""
    now = datetime.utcnow()
    with pytest.raises(ValueError) as exc:
        ServicePriceCreate(
            price=Decimal("2000.00"),
            valid_from=now,
            valid_to=now - timedelta(hours=1),
        )
    assert "valid_to must be strictly greater than valid_from" in str(exc.value)


# ---------------------------------------------------------------------------
# 2. Authorization & Permission Gate Tests
# ---------------------------------------------------------------------------

@pytest.fixture
def test_app():
    return create_app()


def test_unauthenticated_request_rejected(test_app):
    """Accessing protected catalog endpoints without credentials returns 401."""
    client = TestClient(test_app)
    res = client.get("/api/v1/services")
    assert res.status_code == status.HTTP_401_UNAUTHORIZED

    res_cat = client.get("/api/v1/service-categories")
    assert res_cat.status_code == status.HTTP_401_UNAUTHORIZED


def test_unauthorized_staff_lacking_permission_rejected(test_app, stylist_user):
    """Staff without 'services.manage' (e.g. stylist) receives 403 Forbidden."""
    test_app.dependency_overrides[get_current_user] = lambda: stylist_user
    client = TestClient(test_app)

    # Attempt to list services
    res = client.get("/api/v1/services")
    assert res.status_code == status.HTTP_403_FORBIDDEN
    data = res.json()
    err_msg = data.get("error", {}).get("message", "") or data.get("message", "")
    assert "services.manage" in err_msg

    # Attempt to create category
    res_cat = client.post("/api/v1/service-categories", json={"name": "New Cat"})
    assert res_cat.status_code == status.HTTP_403_FORBIDDEN

    test_app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 3. Functional Catalog & Public Booking Endpoint Tests
# ---------------------------------------------------------------------------

def test_public_catalog_endpoint_no_auth_required(test_app, branch_id):
    """
    Public catalog endpoint for WhatsApp / Web Booking requires NO auth
    and returns categorized bookable services with prices and durations.
    """
    mock_response = PublicBranchCatalogResponse(
        branch_id=branch_id,
        branch_name="Kolkata Flagship",
        currency="INR",
        total_services=2,
        categories=[
            PublicCategoryCatalog(
                category_id=uuid.uuid4(),
                name="Hair",
                icon="Scissors",
                description="Hair styling",
                services=[
                    PublicServiceItem(
                        service_id=uuid.uuid4(),
                        branch_service_id=uuid.uuid4(),
                        name="Precision Cut",
                        duration_min=45,
                        total_duration_min=55,
                        base_price=Decimal("1200.00"),
                        advance_type="none",
                        advance_value=Decimal("0.00"),
                        requires_patch_test=False,
                        image_urls=[],
                        category_name="Hair",
                    )
                ],
            )
        ],
    )

    with patch.object(
        CatalogService, "get_public_catalog", new=AsyncMock(return_value=mock_response)
    ):
        client = TestClient(test_app)
        res = client.get(f"/api/v1/public/branches/{branch_id}/catalog")
        assert res.status_code == status.HTTP_200_OK
        data = res.json()
        assert data["branch_name"] == "Kolkata Flagship"
        assert data["currency"] == "INR"
        assert len(data["categories"]) == 1
        assert data["categories"][0]["services"][0]["name"] == "Precision Cut"
        assert data["categories"][0]["services"][0]["total_duration_min"] == 55


def test_authorized_owner_service_lifecycle(test_app, owner_user, org_id):
    """
    Owner can list services, create a service, and delete (soft-delete) a service safely.
    """
    test_app.dependency_overrides[get_current_user] = lambda: owner_user
    client = TestClient(test_app)

    srv_id = uuid.uuid4()
    mock_service_resp = {
        "id": str(srv_id),
        "organization_id": str(org_id),
        "category_id": None,
        "category_name": "Haircuts",
        "name": "Luxury Haircut",
        "description": "Premium haircut & wash",
        "default_duration_min": 45,
        "default_price": "1500.00",
        "image_urls": ["https://example.com/hair.jpg"],
        "is_active": True,
        "requires_patch_test": False,
        "repeat_interval_days": 30,
        "sort_order": 1,
        "branches_count": 1,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat(),
    }

    with patch.object(CatalogService, "list_services", new=AsyncMock(return_value=[mock_service_resp])):
        res = client.get("/api/v1/services")
        assert res.status_code == status.HTTP_200_OK
        items = res.json()
        assert len(items) == 1
        assert items[0]["name"] == "Luxury Haircut"

    with patch.object(CatalogService, "create_service", new=AsyncMock(return_value=mock_service_resp)):
        create_payload = {
            "name": "Luxury Haircut",
            "default_duration_min": 45,
            "default_price": "1500.00",
            "image_urls": ["https://example.com/hair.jpg"],
            "requires_patch_test": False,
            "repeat_interval_days": 30,
            "enable_in_all_branches": True,
        }
        res_create = client.post("/api/v1/services", json=create_payload)
        assert res_create.status_code == status.HTTP_201_CREATED
        assert res_create.json()["name"] == "Luxury Haircut"

    with patch.object(CatalogService, "delete_service", new=AsyncMock(return_value=None)):
        res_del = client.delete(f"/api/v1/services/{srv_id}")
        assert res_del.status_code == status.HTTP_204_NO_CONTENT

    test_app.dependency_overrides.clear()
