"""FastAPI application entrypoint for Paytm Business Pulse (Google Cloud Run ready)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import time
from typing import AsyncIterator
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.endpoints import health as health_endpoints
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.db.session import dispose_engine, get_engine


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize structured logging and SQLAlchemy engine on startup; dispose cleanly on shutdown."""
    settings = get_settings()
    logger = configure_logging(settings.log_level)
    logger.info(
        "Starting Paytm Business Pulse API",
        extra={
            "environment": settings.environment,
            "port": settings.port,
            "database_configured": settings.is_database_configured,
            "gemini_configured": settings.is_gemini_configured,
            "cors_origins_count": len(settings.cors_origin_list),
            "docs_enabled": settings.docs_enabled,
        },
    )

    if settings.is_production and "*" in settings.cors_origin_list:
        logger.warning("Wildcard CORS detected in production environment")

    try:
        engine = get_engine()
        if engine is not None:
            start = time.perf_counter()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.info(
                "Startup database connectivity verified",
                extra={"latency_ms": latency_ms, "dialect": engine.dialect.name},
            )
    except Exception as exc:
        logger.warning(
            "Startup database connectivity probe deferred",
            extra={"exception_type": exc.__class__.__name__},
        )

    yield

    logger.info("Received shutdown signal; disposing database connection pool")
    dispose_engine()
    logger.info("Shut down Paytm Business Pulse API cleanly")


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)
    request_logger = get_logger("paytm_business_pulse.http")

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Python FastAPI backend for Paytm Business Pulse: deterministic Pandas/SQL "
            "merchant analytics, Supabase PostgreSQL persistence via SQLAlchemy, "
            "Gemini EN/HI explanations (zero AI math), and safety-gated supplier actions."
        ),
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )

    # Production-hardened CORS configuration:
    # - Explicit methods & headers (never unrestricted '*')
    # - Wildcard origin blocked in production via settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "X-Request-ID",
            "X-Merchant-Id",
        ],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    @app.middleware("http")
    async def structured_request_logging(request: Request, call_next) -> Response:
        """Attach X-Request-ID and emit Cloud Logging-compatible structured JSON logs."""
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        trace_header = request.headers.get("X-Cloud-Trace-Context", "")
        trace_id = trace_header.split("/", 1)[0].strip() if trace_header else ""

        start = time.perf_counter()
        response = await call_next(request)
        duration_s = max(time.perf_counter() - start, 0.0)
        duration_ms = round(duration_s * 1000.0, 2)
        response.headers["X-Request-ID"] = request_id

        extra: dict[str, object] = {
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
            "httpRequest": {
                "requestMethod": request.method,
                "requestUrl": request.url.path,
                "status": response.status_code,
                "latency": f"{duration_s:.6f}s",
            },
        }
        if trace_id:
            extra["trace_id"] = trace_id

        request_logger.info("HTTP request completed", extra=extra)
        return response

    # Global validation and error handling
    register_exception_handlers(app)

    # Root health, readiness, & database probes (Google Cloud Run / uptime monitors)
    app.include_router(health_endpoints.router)

    # Versioned API routes (/api/v1/...)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
