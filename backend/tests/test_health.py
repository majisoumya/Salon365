"""Unit Tests for Health and Readiness Check Endpoints."""

from fastapi.testclient import TestClient


def test_liveness_endpoint(client: TestClient):
    """Test /health returns 200 with status ok and correlation request id."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "timestamp" in data
    assert "version" in data
    assert "X-Request-ID" in response.headers


def test_readiness_endpoint(client: TestClient):
    """Test /ready returns 200 with checks dictionary."""
    response = client.get("/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert "checks" in data
    assert data["checks"]["api"] == "ok"


def test_api_v1_health_prefix(client: TestClient):
    """Test /api/v1/health is also routed properly."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
