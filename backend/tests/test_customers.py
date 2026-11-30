"""Unit and Integration Tests for Customer Profiles, Preferences, Consultation Notes and Consent Auditing."""

import uuid
from datetime import date, datetime, timedelta
import pytest
from fastapi import FastAPI, Depends, status
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from app.core.deps import get_current_user, require_permission
from app.main import create_app
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.schemas.customer import (
    CustomerCreate,
    CustomerDetailResponse,
    CustomerLookupResponse,
    CustomerNoteCreate,
    CustomerNoteResponse,
    CustomerPreferenceSchema,
    CustomerSummaryResponse,
    CustomerUpdate,
    normalize_phone_e164,
)
from app.services.customer_service import CustomerService


# ---------------------------------------------------------------------------
# Test Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_a_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def branch_b_id() -> uuid.UUID:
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
def receptionist_user(org_id, branch_a_id) -> UserSummary:
    rec_perms = ["customers.read", "customers.write", "appointments.read", "appointments.write"]
    return UserSummary(
        id=uuid.uuid4(),
        email="reception@salon.com",
        full_name="Front Desk Receptionist",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="receptionist",
                branch_id=branch_a_id,
                permissions=rec_perms,
            )
        ],
        permissions=rec_perms,
    )


@pytest.fixture
def unprivileged_user(org_id, branch_a_id) -> UserSummary:
    return UserSummary(
        id=uuid.uuid4(),
        email="guest@salon.com",
        full_name="No Customer Permission User",
        organization_id=org_id,
        is_active=True,
        roles=[
            RoleBranchAssignment(
                role="guest",
                branch_id=branch_a_id,
                permissions=["audit.read"],
            )
        ],
        permissions=["audit.read"],
    )


# ---------------------------------------------------------------------------
# 1. Validation & Phone Normalization Unit Tests
# ---------------------------------------------------------------------------

def test_normalize_phone_e164_valid_formats():
    """Validates and standardizes varied phone number inputs to E.164."""
    # Already E.164
    assert normalize_phone_e164("+919830012345") == "+919830012345"
    # 10 digits assumed Indian +91
    assert normalize_phone_e164("9830012345") == "+919830012345"
    # Formatted with spaces and dashes
    assert normalize_phone_e164("+91 98300-12345") == "+919830012345"
    assert normalize_phone_e164("(+91) 98300 12345") == "+919830012345"
    # International US number
    assert normalize_phone_e164("+14155552671") == "+14155552671"


def test_normalize_phone_e164_invalid_rejected():
    """Rejects malformed or overly short phone numbers."""
    with pytest.raises(ValueError):
        normalize_phone_e164("123")
    with pytest.raises(ValueError):
        normalize_phone_e164("abcdefghij")
    with pytest.raises(ValueError):
        normalize_phone_e164("")


def test_customer_create_schema_validation():
    """Validates CustomerCreate schema with phone normalization and optional email."""
    data = CustomerCreate(
        full_name="Ananya Roy",
        phone_e164="9830022334",
        email="Ananya.Roy@Example.COM",
        marketing_opt_in=True,
        whatsapp_opt_in=True,
    )
    assert data.phone_e164 == "+919830022334"
    assert data.email == "ananya.roy@example.com"
    assert data.marketing_opt_in is True


def test_customer_create_schema_invalid_email_rejected():
    """Rejects invalid email format."""
    with pytest.raises(ValueError) as exc:
        CustomerCreate(
            full_name="Bad Email",
            phone_e164="+919830011111",
            email="not-an-email",
        )
    assert "Invalid email format" in str(exc.value)


# ---------------------------------------------------------------------------
# 2. Authorization & Permissions Tests
# ---------------------------------------------------------------------------

@pytest.fixture
def test_app():
    return create_app()


def test_unauthenticated_request_rejected(test_app):
    """Customer endpoints require authentication."""
    client = TestClient(test_app)
    res = client.get("/api/v1/customers")
    assert res.status_code == status.HTTP_401_UNAUTHORIZED


def test_lacking_customer_read_permission_rejected(test_app, unprivileged_user):
    """User without 'customers.read' receives 403 Forbidden."""
    test_app.dependency_overrides[get_current_user] = lambda: unprivileged_user
    client = TestClient(test_app)

    res = client.get("/api/v1/customers")
    assert res.status_code == status.HTTP_403_FORBIDDEN
    err_msg = res.json().get("error", {}).get("message", "")
    assert "customers.read" in err_msg

    test_app.dependency_overrides.clear()


def test_lacking_customer_write_permission_rejected(test_app, unprivileged_user):
    """User without 'customers.write' receives 403 Forbidden on create."""
    test_app.dependency_overrides[get_current_user] = lambda: unprivileged_user
    client = TestClient(test_app)

    payload = {
        "full_name": "Test User",
        "phone_e164": "+919830099999",
    }
    res = client.post("/api/v1/customers", json=payload)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    err_msg = res.json().get("error", {}).get("message", "")
    assert "customers.write" in err_msg

    test_app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 3. Functional Customer Lifecycle & Lookup Tests
# ---------------------------------------------------------------------------

def test_authorized_receptionist_customer_lifecycle(
    test_app, receptionist_user, org_id, branch_a_id
):
    """Authorized front desk receptionist can list, create, and lookup customers."""
    test_app.dependency_overrides[get_current_user] = lambda: receptionist_user
    client = TestClient(test_app)

    cust_id = uuid.uuid4()
    mock_summary = CustomerSummaryResponse(
        id=cust_id,
        organization_id=org_id,
        full_name="Ananya Roy",
        phone_e164="+919830022334",
        email="ananya.roy@example.com",
        gender="female",
        date_of_birth=date(1994, 8, 14),
        source="whatsapp",
        referral_code=None,
        marketing_opt_in=True,
        whatsapp_opt_in=True,
        preferred_language="en",
        preferred_branch_id=branch_a_id,
        preferred_branch_name="Kolkata Flagship",
        preferred_staff_id=None,
        preferred_staff_name=None,
        is_sensitive=True,
        allergies_summary="Sensitive scalp to ammonia",
        first_visit_at=datetime.utcnow(),
        last_visit_at=datetime.utcnow(),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    with patch.object(
        CustomerService, "list_customers", new=AsyncMock(return_value=[mock_summary])
    ):
        res = client.get("/api/v1/customers?search=Ananya")
        assert res.status_code == status.HTTP_200_OK
        data = res.json()
        assert len(data) == 1
        assert data[0]["full_name"] == "Ananya Roy"
        assert data[0]["is_sensitive"] is True

    with patch.object(
        CustomerService, "create_customer", new=AsyncMock(return_value=mock_summary)
    ):
        create_payload = {
            "full_name": "Ananya Roy",
            "phone_e164": "+919830022334",
            "email": "ananya.roy@example.com",
            "marketing_opt_in": True,
            "whatsapp_opt_in": True,
        }
        res_create = client.post("/api/v1/customers", json=create_payload)
        assert res_create.status_code == status.HTTP_201_CREATED
        assert res_create.json()["full_name"] == "Ananya Roy"

    mock_lookup = CustomerLookupResponse(
        id=cust_id,
        full_name="Ananya Roy",
        phone_e164="+919830022334",
        email="ananya.roy@example.com",
        preferred_branch_id=branch_a_id,
        preferred_staff_id=None,
        is_sensitive=True,
        last_visit_at=datetime.utcnow(),
    )
    with patch.object(
        CustomerService, "lookup_by_phone", new=AsyncMock(return_value=mock_lookup)
    ):
        res_lookup = client.get("/api/v1/customers/lookup?phone=9830022334")
        assert res_lookup.status_code == status.HTTP_200_OK
        assert res_lookup.json()["full_name"] == "Ananya Roy"
        assert res_lookup.json()["phone_e164"] == "+919830022334"

    test_app.dependency_overrides.clear()
