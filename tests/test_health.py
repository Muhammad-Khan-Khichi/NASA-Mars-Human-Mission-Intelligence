"""Tests for the health-check endpoint."""

from fastapi.testclient import TestClient


def test_health_returns_expected_status(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "environment": "development",
        "version": "0.1.0",
    }
