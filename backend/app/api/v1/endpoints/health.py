"""Health and Supabase PostgreSQL connectivity endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.init_db import EXPECTED_TABLES
from app.db.session import get_db
from app.repositories.health_repository import HealthRepository
from app.schemas.health import DatabaseHealthResponse, HealthResponse

logger = get_logger("paytm_business_pulse.health")
router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
)
def get_health() -> HealthResponse:
    """Return FastAPI service liveness and non-secret runtime configuration status."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        api_v1_prefix=settings.api_v1_prefix,
        database_configured=settings.is_database_configured,
        gemini_configured=settings.is_gemini_configured,
        gemini_model=settings.gemini_model,
        server_time_utc=datetime.now(timezone.utc),
    )


@router.get(
    "/health/database",
    response_model=DatabaseHealthResponse,
    summary="Supabase PostgreSQL connectivity check",
)
def get_database_health(
    response: Response,
    db: Session = Depends(get_db),
) -> DatabaseHealthResponse:
    """Run a live parameterized SELECT 1 via SQLAlchemy and verify schema readiness."""
    repo = HealthRepository(db)
    try:
        probe = repo.ping()
        return DatabaseHealthResponse(
            status="ok" if probe["connected"] else "degraded",
            connected=bool(probe["connected"]),
            database_dialect=str(probe["database_dialect"]),
            latency_ms=float(probe["latency_ms"]),
            tables_verified=int(probe["tables_verified"]),
            tables_expected=int(probe["tables_expected"]),
            detail=(
                "Connected to database."
                if probe["tables_verified"] == probe["tables_expected"]
                else f"Connected, but run `python -m app.db.seed` to initialize all {len(EXPECTED_TABLES)} tables."
            ),
            checked_at_utc=datetime.now(timezone.utc),
        )
    except SQLAlchemyError as exc:
        logger.error(
            "Database health probe failed",
            extra={"exception_type": exc.__class__.__name__},
        )
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return DatabaseHealthResponse(
            status="unavailable",
            connected=False,
            database_dialect="unknown",
            latency_ms=0.0,
            tables_verified=0,
            tables_expected=len(EXPECTED_TABLES),
            detail=f"Database connectivity check failed ({exc.__class__.__name__}).",
            checked_at_utc=datetime.now(timezone.utc),
        )


@router.get(
    "/health/ready",
    response_model=DatabaseHealthResponse,
    summary="Cloud Run readiness probe (verifies database connectivity & schema)",
)
def get_readiness_health(
    response: Response,
    db: Session = Depends(get_db),
) -> DatabaseHealthResponse:
    """Readiness probe alias for Google Cloud Run startup/readiness checks."""
    return get_database_health(response=response, db=db)
