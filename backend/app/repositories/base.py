"""Generic base repository providing common SQLAlchemy session operations."""

from __future__ import annotations

from typing import Generic, Optional, TypeVar
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Reusable base repository wrapping a scoped SQLAlchemy Session."""

    def __init__(self, db: Session, model: type[ModelT]) -> None:
        self.db = db
        self.model = model

    def get_by_id(self, record_id: uuid.UUID) -> Optional[ModelT]:
        """Fetch a single entity by its UUID primary key."""
        return self.db.get(self.model, record_id)

    def list_all(self, limit: int = 100, offset: int = 0) -> list[ModelT]:
        """List entities with safe pagination bounds."""
        stmt = select(self.model).limit(limit).offset(offset)
        return list(self.db.scalars(stmt).all())

    def add(self, instance: ModelT) -> ModelT:
        """Stage a new entity on the current session and flush."""
        self.db.add(instance)
        self.db.flush()
        return instance
