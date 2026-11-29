"""Pytest verification suite for service health, CORS, logging headers, and error envelopes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings


def test_root_health_endpoint_returns_ok(client: TestClient) -> None:
    """GET /health must return HTTP 200 with structured service metadata."""
    response = client.get("/health")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "Paytm Business Pulse API"
    assert body["api_v1_prefix"] == "/api/v1"
    assert body["gemini_model"] == "gemini-4-hydrogen"
    assert "server_time_utc" in body
    assert response.headers.get("X-Request-ID")


def test_versioned_v1_health_endpoint_matches_contract(client: TestClient) -> None:
    """GET /api/v1/health must return the same HealthResponse schema."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_cors_allows_expo_origin(client: TestClient) -> None:
    """CORS middleware should accept requests originating from Expo Go / mobile clients."""
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:8081",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert "access-control-allow-origin" in response.headers


def test_settings_never_hardcode_credentials() -> None:
    """Verify DATABASE_URL and GEMINI_API_KEY default to empty strings without .env."""
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == ""
    assert settings.gemini_api_key == ""
    assert settings.is_database_configured is False
    assert settings.is_gemini_configured is False


def test_unknown_route_returns_uniform_error_envelope(client: TestClient) -> None:
    """404 errors must follow the uniform ErrorResponse JSON structure."""
    response = client.get("/api/v1/nonexistent-endpoint")
    assert response.status_code == 404
    body = response.json()
    assert body["error_code"] == "HTTP_404"
    assert isinstance(body["message"], str)
    assert isinstance(body["details"], list)
