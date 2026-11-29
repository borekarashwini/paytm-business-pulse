"""SQLAlchemy Engine and Session management for Supabase PostgreSQL."""

from __future__ import annotations

from collections.abc import Generator
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.exceptions import DatabaseUnavailableError

_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None


def normalize_sqlalchemy_database_url(raw_url: str) -> str:
    """Convert a Supabase PostgreSQL URI into a psycopg v3 SQLAlchemy URL with TLS."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""

    if cleaned.startswith("sqlite://"):
        return cleaned

    if cleaned.startswith("postgres://"):
        cleaned = "postgresql+psycopg://" + cleaned[len("postgres://") :]
    elif cleaned.startswith("postgresql://"):
        cleaned = "postgresql+psycopg://" + cleaned[len("postgresql://") :]

    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))

    # Enforce TLS for Supabase remote instances; allow unencrypted local PostgreSQL.
    if host not in {"localhost", "127.0.0.1"} and "sslmode" not in query_params:
        query_params["sslmode"] = "require"

    return urlunparse(parsed._replace(query=urlencode(query_params)))


def get_engine() -> Optional[Engine]:
    """Lazily initialize and return the SQLAlchemy Engine when DATABASE_URL is configured."""
    global _engine, _session_factory

    settings = get_settings()
    if not settings.is_database_configured:
        return None

    if _engine is None:
        db_url = normalize_sqlalchemy_database_url(settings.database_url)
        connect_args: dict[str, object] = {}
        engine_kwargs: dict[str, object] = {"pool_pre_ping": True}

        if db_url.startswith("sqlite://"):
            connect_args["check_same_thread"] = False
        else:
            # Supabase Supavisor/PgBouncer friendly connection pool settings
            connect_args["prepare_threshold"] = None
            engine_kwargs.update(
                {
                    "pool_size": 5,
                    "max_overflow": 10,
                    "pool_recycle": 300,
                    "pool_timeout": 10,
                }
            )

        _engine = create_engine(db_url, connect_args=connect_args, **engine_kwargs)
        _session_factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            bind=_engine,
        )

    return _engine


def get_session_factory() -> Optional[sessionmaker[Session]]:
    """Return the SQLAlchemy sessionmaker bound to the active engine."""
    if get_engine() is None:
        return None
    return _session_factory


def dispose_engine() -> None:
    """Dispose the SQLAlchemy engine cleanly on shutdown or test teardown."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
        _engine = None
        _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    factory = get_session_factory()
    if factory is None:
        raise DatabaseUnavailableError(
            "DATABASE_URL is not configured. Copy backend/.env.example to backend/.env "
            "and paste your Supabase PostgreSQL URI."
        )

    db = factory()
    try:
        yield db
    finally:
        db.close()
