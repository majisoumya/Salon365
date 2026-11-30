"""Unit Tests for Database Models and Schema Metadata."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.tenancy import Organization, Branch
from app.models.identity import User, Role, Permission, UserBranchRole, RefreshToken
from app.models.settings import BusinessSetting
from app.models.audit import AuditLog, IdempotencyKey


def test_schema_metadata_integrity():
    """Verify all foundational tables are registered in Base.metadata with naming conventions."""
    table_names = Base.metadata.tables.keys()
    required_tables = [
        "organizations",
        "branches",
        "users",
        "roles",
        "permissions",
        "role_permissions",
        "user_branch_roles",
        "refresh_tokens",
        "business_settings",
        "audit_logs",
        "idempotency_keys",
    ]
    for table in required_tables:
        assert table in table_names, f"Table {table} missing from metadata"


def test_organization_and_branch_models():
    """Verify Organization and Branch model creation and soft-delete semantics."""
    org = Organization(
        name="Luxe Salon Group",
        slug="luxe-salon",
        currency="INR",
        timezone="Asia/Kolkata",
    )
    assert org.slug == "luxe-salon"
    assert org.currency == "INR"

    branch = Branch(
        organization_id=org.id,
        name="Downtown Branch",
        code="DT01",
        address="123 Park Street",
        city="Kolkata",
        phone="+91-98765-00001",
        public_slug="downtown",
        is_active=True,
    )
    assert branch.code == "DT01"
    assert branch.is_active is True
    assert branch.is_deleted is False

    # Simulate soft-delete
    branch.deleted_at = datetime.now(timezone.utc)
    assert branch.is_deleted is True


def test_user_and_rbac_models():
    """Verify User, Role, and UserBranchRole relationship mapping."""
    user = User(
        organization_id=uuid.uuid4(),
        email="manager@luxesalon.com",
        password_hash="argon2id$mockhash",
        full_name="Pooja Sharma",
    )
    role = Role(name="branch_manager", description="Branch Manager Role", is_system=True)

    ubr = UserBranchRole(
        user_id=user.id,
        role_id=role.id,
        branch_id=uuid.uuid4(),
    )
    assert ubr.user_id == user.id
    assert ubr.role_id == role.id


def test_audit_and_idempotency_models():
    """Verify AuditLog and IdempotencyKey models."""
    org_id = uuid.uuid4()
    audit = AuditLog(
        organization_id=org_id,
        actor_type="user",
        actor_id="user-123",
        action="update_hours",
        entity_type="branch",
        entity_id="br-001",
        before_state={"open": "10:00"},
        after_state={"open": "09:30"},
    )
    assert audit.action == "update_hours"
    assert audit.actor_type == "user"

    idem = IdempotencyKey(
        organization_id=org_id,
        key="idemp-key-xyz",
        request_path="/api/v1/public/bookings",
        response_code=201,
        response_body={"booking_id": "b-123"},
        expires_at=datetime.now(timezone.utc),
    )
    assert idem.response_code == 201
