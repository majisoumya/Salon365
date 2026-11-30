"""Unit and Integration Tests for Dashboard Operational Summary."""

import uuid
import pytest
from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.schemas.auth import RoleBranchAssignment, UserSummary
from app.main import app


@pytest.fixture
def org_id() -> uuid.UUID:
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


def test_dashboard_summary_requires_auth(client: TestClient):
    """Unauthenticated access to /api/v1/dashboard/summary must return 401."""
    res = client.get("/api/v1/dashboard/summary")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"
