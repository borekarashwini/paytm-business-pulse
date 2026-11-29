"""Shared pytest fixtures for isolated SQLAlchemy database and FastAPI testing."""

from __future__ import annotations

from collections.abc import Generator
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.exceptions import DatabaseUnavailableError
from app.db.base import Base
from app.db.seed import seed_demo_data
from app.db.session import get_db
from app.main import create_app
import app.models  # noqa: F401 - register all 11 ORM models


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide a fresh isolated SQLAlchemy database with all 11 tables and seeded Kirana data."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    testing_session_local = sessionmaker(
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        bind=engine,
    )

    session = testing_session_local()
    try:
        default_merchant_id = uuid.UUID(get_settings().default_merchant_id)
        seed_demo_data(session=session, merchant_id=default_merchant_id, reset=False)
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to the isolated SQLAlchemy session fixture."""
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def unavailable_db_client() -> Generator[TestClient, None, None]:
    """FastAPI TestClient simulating an unconfigured or unreachable Supabase database."""
    app = create_app()

    def failing_get_db() -> Generator[Session, None, None]:
        raise DatabaseUnavailableError("Simulated missing DATABASE_URL for test.")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = failing_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
