"""Merchant repository for deterministic store, ledger, gap, and audit access."""

from __future__ import annotations

from typing import Optional
import uuid

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, DataGap, InventoryItem, Merchant, Transaction
from app.repositories.base import BaseRepository


class MerchantRepository(BaseRepository[Merchant]):
    """Encapsulates parameterized SQLAlchemy queries for merchant resources."""

    def __init__(self, db: Session) -> None:
        super().__init__(db=db, model=Merchant)

    def get_merchant_or_default(self, merchant_id: uuid.UUID) -> Optional[Merchant]:
        """Fetch a specific merchant by UUID, or fall back to the first seeded store."""
        merchant = self.get_by_id(merchant_id)
        if merchant is not None:
            return merchant
        stmt = select(Merchant).order_by(Merchant.created_at.asc()).limit(1)
        return self.db.scalar(stmt)

    def list_merchants(self, limit: int = 20) -> list[Merchant]:
        """List merchants ordered by creation time."""
        stmt = select(Merchant).order_by(Merchant.created_at.asc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def count_open_gaps(self, merchant_id: uuid.UUID) -> int:
        """Return deterministic count of OPEN Smart Gap-Filling items."""
        stmt = select(func.count(DataGap.id)).where(
            DataGap.merchant_id == merchant_id,
            DataGap.status == "OPEN",
        )
        return int(self.db.scalar(stmt) or 0)

    def count_low_stock_items(self, merchant_id: uuid.UUID) -> int:
        """Return deterministic count of SKUs at or below their reorder point."""
        stmt = select(func.count(InventoryItem.id)).where(
            InventoryItem.merchant_id == merchant_id,
            InventoryItem.current_stock <= InventoryItem.reorder_point,
        )
        return int(self.db.scalar(stmt) or 0)

    def list_transactions(self, merchant_id: uuid.UUID, limit: int = 500) -> list[Transaction]:
        """Return merchant transactions ordered from newest to oldest."""
        stmt = (
            select(Transaction)
            .where(Transaction.merchant_id == merchant_id)
            .order_by(desc(Transaction.occurred_at))
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def append_audit_log(
        self,
        *,
        merchant_id: uuid.UUID,
        actor: str,
        event_type: str,
        entity_type: str,
        summary: str,
        entity_id: Optional[uuid.UUID] = None,
        before_state: Optional[dict] = None,
        after_state: Optional[dict] = None,
    ) -> AuditLog:
        """Append an immutable audit log record within the current transaction."""
        log_entry = AuditLog(
            merchant_id=merchant_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            before_state_json=before_state,
            after_state_json=after_state,
            summary=summary,
        )
        self.db.add(log_entry)
        self.db.flush()
        return log_entry
