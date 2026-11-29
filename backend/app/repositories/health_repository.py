"""Repository for verifying live database connectivity and schema readiness."""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.db.init_db import EXPECTED_TABLES


class HealthRepository:
    """Executes lightweight, parameterized database health diagnostics."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def ping(self) -> dict[str, Any]:
        """Execute SELECT 1, measure round-trip latency, and verify expected tables."""
        start = time.perf_counter()
        result = self.db.execute(text("SELECT 1")).scalar_one()
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        bind = self.db.get_bind()
        dialect_name = bind.dialect.name if bind is not None else "unknown"
        existing_tables = set(inspect(bind).get_table_names()) if bind is not None else set()
        verified_tables = sorted(t for t in EXPECTED_TABLES if t in existing_tables)

        return {
            "connected": result == 1,
            "database_dialect": dialect_name,
            "latency_ms": latency_ms,
            "tables_verified": len(verified_tables),
            "tables_expected": len(EXPECTED_TABLES),
        }
