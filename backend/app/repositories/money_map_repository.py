"""SQLAlchemy repository for Money Map transactions, Smart Gap-Filling, and audit trails."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional
import uuid

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, DataGap, Merchant, Transaction


class MoneyMapRepository:
    """Encapsulates parameterized SQLAlchemy access for Money Map & Smart Gap-Filling."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_merchant(self, merchant_id: uuid.UUID) -> Optional[Merchant]:
        """Fetch merchant by ID or fall back to first seeded store if default requested."""
        merchant = self.db.get(Merchant, merchant_id)
        if merchant is not None:
            return merchant
        stmt = select(Merchant).order_by(Merchant.created_at.asc()).limit(1)
        return self.db.scalar(stmt)

    def list_transactions(
        self,
        merchant_id: uuid.UUID,
        start_dt: Optional[datetime] = None,
        end_dt: Optional[datetime] = None,
    ) -> list[Transaction]:
        """Fetch merchant transactions ordered chronologically for Pandas processing."""
        stmt = select(Transaction).where(Transaction.merchant_id == merchant_id)
        if start_dt is not None:
            stmt = stmt.where(Transaction.occurred_at >= start_dt)
        if end_dt is not None:
            stmt = stmt.where(Transaction.occurred_at <= end_dt)
        stmt = stmt.order_by(Transaction.occurred_at.asc(), Transaction.id.asc())
        return list(self.db.scalars(stmt).all())

    def get_transaction_by_external_ref(
        self, merchant_id: uuid.UUID, external_ref: str
    ) -> Optional[Transaction]:
        """Check for an existing transaction with the same external_ref (duplicate guard)."""
        stmt = select(Transaction).where(
            Transaction.merchant_id == merchant_id,
            Transaction.external_ref == external_ref,
        )
        return self.db.scalar(stmt)

    def get_transaction_by_id(
        self, merchant_id: uuid.UUID, transaction_id: uuid.UUID
    ) -> Optional[Transaction]:
        """Fetch a single merchant transaction by UUID."""
        stmt = select(Transaction).where(
            Transaction.merchant_id == merchant_id,
            Transaction.id == transaction_id,
        )
        return self.db.scalar(stmt)

    def create_transaction(self, tx: Transaction) -> Transaction:
        """Stage and flush a validated Transaction row."""
        self.db.add(tx)
        self.db.flush()
        return tx

    def list_gaps(
        self, merchant_id: uuid.UUID, status_filter: Optional[str] = None
    ) -> list[DataGap]:
        """List Smart Gap-Filling items ordered by reference_date descending."""
        stmt = select(DataGap).where(DataGap.merchant_id == merchant_id)
        if status_filter and status_filter != "ALL":
            stmt = stmt.where(DataGap.status == status_filter)
        stmt = stmt.order_by(desc(DataGap.reference_date), desc(DataGap.created_at))
        return list(self.db.scalars(stmt).all())

    def get_gap_by_id(self, merchant_id: uuid.UUID, gap_id: uuid.UUID) -> Optional[DataGap]:
        """Fetch a single DataGap scoped to the merchant."""
        stmt = select(DataGap).where(
            DataGap.merchant_id == merchant_id,
            DataGap.id == gap_id,
        )
        return self.db.scalar(stmt)

    def find_existing_gap(
        self,
        merchant_id: uuid.UUID,
        gap_type: str,
        reference_date: date,
        transaction_id: Optional[uuid.UUID] = None,
    ) -> Optional[DataGap]:
        """Find an existing gap to keep gap detection strictly idempotent."""
        stmt = select(DataGap).where(
            DataGap.merchant_id == merchant_id,
            DataGap.gap_type == gap_type,
        )
        if transaction_id is not None:
            stmt = stmt.where(DataGap.transaction_id == transaction_id)
        else:
            stmt = stmt.where(DataGap.reference_date == reference_date)
        return self.db.scalar(stmt)

    def create_gap(self, gap: DataGap) -> DataGap:
        """Persist a newly detected Smart Gap-Filling item."""
        self.db.add(gap)
        self.db.flush()
        return gap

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
        """Append an immutable audit trail entry within the active SQLAlchemy session."""
        entry = AuditLog(
            merchant_id=merchant_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            before_state_json=before_state,
            after_state_json=after_state,
            summary=summary,
            created_at=datetime.now(timezone.utc),
        )
        self.db.add(entry)
        self.db.flush()
        return entry
