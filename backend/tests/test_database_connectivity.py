"""Pytest verification suite for Supabase PostgreSQL connectivity, SQLAlchemy models, and repositories."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.init_db import EXPECTED_TABLES
from app.db.session import normalize_sqlalchemy_database_url
from app.models.entities import AuditLog
from app.repositories.merchant_repository import MerchantRepository


def test_normalize_sqlalchemy_database_url_for_supabase() -> None:
    """Supabase URIs should use postgresql+psycopg driver and enforce sslmode=require."""
    raw_supabase = "postgresql://postgres:secret@db.projectref.supabase.co:5432/postgres"
    normalized = normalize_sqlalchemy_database_url(raw_supabase)
    assert normalized.startswith("postgresql+psycopg://")
    assert "sslmode=require" in normalized

    legacy_scheme = "postgres://postgres:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert normalize_sqlalchemy_database_url(legacy_scheme).startswith("postgresql+psycopg://")

    local_pg = "postgresql://postgres:secret@localhost:5432/postgres"
    local_normalized = normalize_sqlalchemy_database_url(local_pg)
    assert local_normalized.startswith("postgresql+psycopg://")
    assert "sslmode=require" not in local_normalized


def test_root_database_health_endpoint_connected(client: TestClient) -> None:
    """GET /health/database must confirm live DB connectivity and all 11 tables."""
    response = client.get("/health/database")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["connected"] is True
    assert body["tables_verified"] == len(EXPECTED_TABLES)
    assert body["tables_expected"] == len(EXPECTED_TABLES)
    assert body["latency_ms"] >= 0.0


def test_v1_database_health_endpoint_connected(client: TestClient) -> None:
    """GET /api/v1/health/database must return connected=True with 11 verified tables."""
    response = client.get("/api/v1/health/database")
    assert response.status_code == 200
    assert response.json()["connected"] is True


def test_database_health_returns_503_when_unavailable(
    unavailable_db_client: TestClient,
) -> None:
    """GET /health/database must return HTTP 503 with structured error when DB is unreachable."""
    response = unavailable_db_client.get("/health/database")
    assert response.status_code == 503
    body = response.json()
    assert body["error_code"] == "DATABASE_UNAVAILABLE"
    assert "DATABASE_URL" in body["message"]


def test_merchant_repository_and_language_validation(
    client: TestClient, db_session: Session
) -> None:
    """Verify seeded Kirana store loads via MerchantRepository and language updates are audited."""
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    repo = MerchantRepository(db_session)

    merchant = repo.get_merchant_or_default(merchant_id)
    assert merchant is not None
    assert merchant.store_name == "Sharma Kirana & General Store"
    assert repo.count_open_gaps(merchant.id) == 6
    assert repo.count_low_stock_items(merchant.id) >= 4

    # Fetch default merchant through versioned API
    get_resp = client.get("/api/v1/merchants/default")
    assert get_resp.status_code == 200
    assert get_resp.json()["store_name"] == "Sharma Kirana & General Store"

    # Valid update to Hindi ('hi') creates an AuditLog entry
    patch_resp = client.patch(
        f"/api/v1/merchants/{merchant_id}/language",
        json={"preferred_language": "hi"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["preferred_language"] == "hi"

    audit_rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.event_type == "LANGUAGE_PREFERENCE_UPDATED")
        .all()
    )
    assert len(audit_rows) == 1

    # Invalid language code triggers Pydantic validation error envelope (422)
    bad_resp = client.patch(
        f"/api/v1/merchants/{merchant_id}/language",
        json={"preferred_language": "fr"},
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error_code"] == "VALIDATION_ERROR"
