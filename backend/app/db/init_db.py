"""Initialize Supabase PostgreSQL tables via SQLAlchemy metadata.

Run from the `backend/` directory:
    python -m app.db.init_db
"""

from __future__ import annotations

from sqlalchemy import inspect

from app.db.base import Base
from app.db.session import dispose_engine, get_engine
import app.models  # noqa: F401 - ensures all ORM models register on Base.metadata

EXPECTED_TABLES: tuple[str, ...] = (
    "merchants",
    "transactions",
    "data_gaps",
    "suppliers",
    "inventory_items",
    "reorder_proposals",
    "safety_gate_checks",
    "trust_ladder_states",
    "peer_playbooks",
    "merchant_peer_actions",
    "peer_cohort_metrics",
    "audit_logs",
)


def init_tables() -> list[str]:
    """Create all missing tables defined in SQLAlchemy Base.metadata."""
    engine = get_engine()
    if engine is None:
        raise RuntimeError(
            "DATABASE_URL is not configured. Copy backend/.env.example to backend/.env "
            "and paste your Supabase PostgreSQL URI."
        )

    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    return sorted(table for table in EXPECTED_TABLES if table in existing)


def main() -> None:
    """CLI entrypoint to create and verify all 11 PostgreSQL tables."""
    try:
        tables = init_tables()
        print(f"SQLAlchemy schema initialized. Verified {len(tables)}/{len(EXPECTED_TABLES)} tables:")
        for table in tables:
            print(f"  - {table}")
        missing = sorted(set(EXPECTED_TABLES) - set(tables))
        if missing:
            raise RuntimeError(f"Missing expected tables: {', '.join(missing)}")
    finally:
        dispose_engine()


if __name__ == "__main__":
    main()
