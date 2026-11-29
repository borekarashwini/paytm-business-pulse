"""Google Cloud Run deployment readiness, endpoint inventory, CORS, logging, and secret hygiene tests."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.core.logging import JsonLogFormatter
from app.main import app as production_asgi_app, create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"AQ\.[0-9A-Za-z._-]{20,}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
    re.compile(r"ghp_[0-9A-Za-z]{20,}"),
)


def test_asgi_entrypoint_and_all_required_api_endpoints_registered() -> None:
    """Verify app.main:app exposes all required health, Money Map, AI, What Worked?, and Action routes."""
    route_paths = {getattr(route, "path", "") for route in production_asgi_app.routes}

    required_routes = {
        "/health",
        "/health/database",
        "/health/ready",
        "/api/v1/health",
        "/api/v1/health/database",
        "/api/v1/health/ready",
        "/api/v1/dashboard",
        "/api/v1/money-map",
        "/api/v1/money-map/gaps",
        "/api/v1/money-map/transactions",
        "/api/v1/coverage",
        "/api/v1/gap-prompts/{gap_id}/confirm",
        "/api/v1/insights",
        "/api/v1/ai/insights",
        "/api/v1/ai/gap-questions",
        "/api/v1/ai/reorder-draft",
        "/api/v1/ai/what-worked-explanation",
        "/api/v1/ai/recommendation-summary",
        "/api/v1/analytics/overview",
        "/api/v1/analytics/what-worked",
        "/api/v1/analytics/validation-checks",
        "/api/v1/what-worked",
        "/api/v1/actions",
        "/api/v1/actions/catalog",
        "/api/v1/actions/drafts",
        "/api/v1/actions/{draft_id}",
        "/api/v1/actions/{draft_id}/approve",
        "/api/v1/actions/{draft_id}/cancel",
        "/api/v1/actions/{draft_id}/execute",
        "/api/v1/actions/{draft_id}/undo",
        "/api/v1/actions/{draft_id}/audit",
        "/api/v1/actions/audit-history",
        "/api/v1/merchants/default",
    }

    missing = required_routes - route_paths
    assert not missing, f"Missing required FastAPI endpoints: {sorted(missing)}"


def test_cloud_run_readiness_probe_healthy_and_503_when_db_down(
    client: TestClient,
    unavailable_db_client: TestClient,
) -> None:
    """GET /health/ready returns 200 when DB is connected and 503 when unreachable."""
    ok_resp = client.get("/health/ready")
    assert ok_resp.status_code == 200
    assert ok_resp.json()["connected"] is True

    down_resp = unavailable_db_client.get("/health/ready")
    assert down_resp.status_code == 503
    assert down_resp.json()["error_code"] == "DATABASE_UNAVAILABLE"


@pytest.mark.critical_safety
def test_production_cors_blocks_wildcard_and_allows_explicit_origins() -> None:
    """In ENVIRONMENT=production, wildcard '*' is stripped while explicit HTTPS origins work."""
    prod_wildcard = Settings(environment="production", cors_origins="*")
    assert prod_wildcard.cors_origin_list == []
    assert prod_wildcard.docs_enabled is False

    prod_explicit = Settings(
        environment="production",
        cors_origins="https://pulse.paytmbusiness.example/, *, https://ops.paytmbusiness.example",
    )
    assert prod_explicit.cors_origin_list == [
        "https://pulse.paytmbusiness.example",
        "https://ops.paytmbusiness.example",
    ]

    prod_app = create_app(settings_override=prod_explicit)
    with TestClient(prod_app) as prod_client:
        # Allowed origin receives Access-Control-Allow-Origin header
        ok_preflight = prod_client.options(
            "/health",
            headers={
                "Origin": "https://pulse.paytmbusiness.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert ok_preflight.headers.get("access-control-allow-origin") == "https://pulse.paytmbusiness.example"

        # Untrusted origin is rejected
        bad_preflight = prod_client.options(
            "/health",
            headers={
                "Origin": "https://evil.untrusted.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert bad_preflight.headers.get("access-control-allow-origin") is None

        # OpenAPI /docs disabled in production by default
        assert prod_client.get("/docs").status_code == 404


@pytest.mark.critical_safety
def test_structured_json_logging_redacts_secrets_and_db_passwords() -> None:
    """Cloud Logging JSON formatter redacts API keys, tokens, and PostgreSQL URI passwords."""
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="paytm_business_pulse.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Connecting to postgresql://postgres:SuperSecretPass99@db.proj.supabase.co:5432/postgres",
        args=(),
        exc_info=None,
    )
    record.gemini_api_key = "SECRET-KEY-VALUE"
    record.database_url = "postgresql://postgres:SuperSecretPass99@db.proj.supabase.co:5432/postgres"
    record.request_id = "req-123"

    rendered = formatter.format(record)
    parsed = json.loads(rendered)
    assert parsed["severity"] == "INFO"
    assert parsed["request_id"] == "req-123"
    assert parsed["gemini_api_key"] == "[REDACTED]"
    assert parsed["database_url"] == "[REDACTED]"
    assert "SuperSecretPass99" not in rendered
    assert "SECRET-KEY-VALUE" not in rendered


def test_dockerfile_and_requirements_meet_cloud_run_production_standards() -> None:
    """Verify Dockerfile uses Cloud Run PORT, Gunicorn + UvicornWorker, non-root user, and no Node/Firebase."""
    dockerfile_text = (BACKEND_DIR / "Dockerfile").read_text(encoding="utf-8")
    requirements_text = (BACKEND_DIR / "requirements.txt").read_text(encoding="utf-8")

    assert "PORT=8080" in dockerfile_text
    assert "${PORT:-8080}" in dockerfile_text
    assert "gunicorn" in dockerfile_text
    assert "uvicorn.workers.UvicornWorker" in dockerfile_text
    assert "USER appuser" in dockerfile_text
    assert "HEALTHCHECK" in dockerfile_text
    assert "node" not in dockerfile_text.lower()
    assert "firebase" not in dockerfile_text.lower()

    assert "fastapi" in requirements_text
    assert "uvicorn[standard]" in requirements_text
    assert "gunicorn" in requirements_text
    assert "firebase" not in requirements_text.lower()


@pytest.mark.critical_safety
def test_no_real_secrets_committed_in_env_examples() -> None:
    """Ensure no live API keys or tokens are committed in any .env.example template."""
    candidate_files = [
        REPO_ROOT / ".env.example",
        BACKEND_DIR / ".env.example",
        REPO_ROOT / "mobile" / ".env.example",
    ]
    for path in candidate_files:
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8")
        for pattern in _SECRET_PATTERNS:
            assert not pattern.search(content), f"Potential secret found in {path}"
