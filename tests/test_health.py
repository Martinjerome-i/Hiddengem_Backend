"""Tests for root, health, readiness, OpenAPI docs, and lifespan."""

from unittest.mock import patch

from fastapi.testclient import TestClient


def test_api_root_returns_metadata(client: TestClient) -> None:
    response = client.get("/api/v1/")
    assert response.status_code == 200
    data = response.json()
    assert data["service"] == "Hidden Gem Cafe API (Test)"
    assert data["version"] == "0.1.0"
    assert data["api_prefix"] == "/api/v1"
    assert data["status"] == "ok"
    assert "X-Request-ID" in response.headers


def test_health_endpoint_returns_healthy(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data == {
        "status": "healthy",
        "service": "Hidden Gem Cafe API (Test)",
        "version": "0.1.0",
    }
    assert "SECRET_KEY" not in response.text
    assert "DATABASE_URL" not in response.text


def test_readiness_endpoint_when_db_connected(client: TestClient) -> None:
    with patch("app.api.v1.health.check_db_connection", return_value=True):
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_readiness_endpoint_when_db_unavailable(client: TestClient) -> None:
    with patch("app.api.v1.health.check_db_connection", return_value=False):
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}


def test_openapi_and_docs_available(client: TestClient) -> None:
    openapi_resp = client.get("/openapi.json")
    docs_resp = client.get("/docs")
    assert openapi_resp.status_code == 200
    assert "/api/v1/health" in openapi_resp.json()["paths"]
    assert docs_resp.status_code == 200
