"""SQLAlchemy 2.0 Declarative Base for all Paytm Business Pulse ORM models."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared base class for all PostgreSQL ORM models."""
