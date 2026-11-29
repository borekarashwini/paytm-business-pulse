"""Pydantic v2 response schemas for service health and database connectivity."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response schema for GET /health and GET /api/v1/health."""

    status: str
    service: str
    version: str
    environment: str
    api_v1_prefix: str
    database_configured: bool
    gemini_configured: bool
    gemini_model: str
    server_time_utc: datetime


class DatabaseHealthResponse(BaseModel):
    """Response schema for GET /health/database and GET /api/v1/health/database."""

    status: str
    connected: bool
    database_dialect: str
    latency_ms: float
    tables_verified: int
    tables_expected: int
    detail: Optional[str] = None
    checked_at_utc: datetime
