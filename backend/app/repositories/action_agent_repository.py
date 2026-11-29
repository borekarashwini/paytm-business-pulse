"""SQLAlchemy 2.0 repository for Action Agent proposals, Safety Gate checks, and append-only Audit Logs."""

from __future__ import annotations

from typing import Any, Optional
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models.entities import (
    AuditLog,
    InventoryItem,
    Merchant,
    ReorderProposal,
    SafetyGateCheck,
    Supplier,
    TrustLadderState,
)

ACTIVE_PENDING_STATUSES: tuple[str, ...] = ("DRAFT", "APPROVED", "EXECUTION_PENDING")


class ActionAgentRepository:
    """Merchant-scoped data access for reorder drafts, safety checks, and immutable audit logs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_merchant(self, merchant_id: uuid.UUID) -> Optional[Merchant]:
        return self.db.get(Merchant, merchant_id)

    def get_inventory_item(
        self, merchant_id: uuid.UUID, inventory_item_id: uuid.UUID
    ) -> Optional[InventoryItem]:
        stmt = select(InventoryItem).where(
            InventoryItem.id == inventory_item_id,
            InventoryItem.merchant_id == merchant_id,
        )
        return self.db.scalar(stmt)

    def get_supplier(
        self, merchant_id: uuid.UUID, supplier_id: uuid.UUID
    ) -> Optional[Supplier]:
        stmt = select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.merchant_id == merchant_id,
        )
        return self.db.scalar(stmt)

    def list_suppliers(self, merchant_id: uuid.UUID) -> list[Supplier]:
        """Return all suppliers belonging to the merchant, verified and active first."""
        stmt = (
            select(Supplier)
            .where(Supplier.merchant_id == merchant_id)
            .order_by(Supplier.is_active.desc(), Supplier.is_verified.desc(), Supplier.name.asc())
        )
        return list(self.db.scalars(stmt).all())

    def list_inventory_items(self, merchant_id: uuid.UUID) -> list[InventoryItem]:
        """Return all inventory SKUs belonging to the merchant."""
        stmt = (
            select(InventoryItem)
            .where(InventoryItem.merchant_id == merchant_id)
            .order_by(InventoryItem.current_stock.asc(), InventoryItem.name.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_proposal(
        self, merchant_id: uuid.UUID, draft_id: uuid.UUID
    ) -> Optional[ReorderProposal]:
        stmt = (
            select(ReorderProposal)
            .options(selectinload(ReorderProposal.safety_checks))
            .where(
                ReorderProposal.id == draft_id,
                ReorderProposal.merchant_id == merchant_id,
            )
        )
        return self.db.scalar(stmt)

    def list_proposals(
        self,
        merchant_id: uuid.UUID,
        status_filter: Optional[str] = None,
    ) -> list[ReorderProposal]:
        stmt = (
            select(ReorderProposal)
            .options(selectinload(ReorderProposal.safety_checks))
            .where(ReorderProposal.merchant_id == merchant_id)
        )
        if status_filter:
            stmt = stmt.where(ReorderProposal.status == status_filter)
        stmt = stmt.order_by(ReorderProposal.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def find_duplicate_pending_draft(
        self,
        *,
        merchant_id: uuid.UUID,
        inventory_item_id: uuid.UUID,
        supplier_id: uuid.UUID,
        exclude_draft_id: Optional[uuid.UUID] = None,
    ) -> Optional[ReorderProposal]:
        """Find any active DRAFT / APPROVED / EXECUTION_PENDING proposal for the same SKU & supplier."""
        stmt = select(ReorderProposal).where(
            ReorderProposal.merchant_id == merchant_id,
            ReorderProposal.inventory_item_id == inventory_item_id,
            ReorderProposal.supplier_id == supplier_id,
            ReorderProposal.status.in_(ACTIVE_PENDING_STATUSES),
        )
        if exclude_draft_id is not None:
            stmt = stmt.where(ReorderProposal.id != exclude_draft_id)
        return self.db.scalar(stmt.limit(1))

    def replace_safety_checks(
        self, proposal_id: uuid.UUID, checks: list[SafetyGateCheck]
    ) -> None:
        """Replace current safety gate check snapshot for a proposal after re-evaluation."""
        self.db.execute(
            delete(SafetyGateCheck).where(SafetyGateCheck.proposal_id == proposal_id)
        )
        for check in checks:
            self.db.add(check)

    def append_audit_log(
        self,
        *,
        merchant_id: uuid.UUID,
        actor: str,
        event_type: str,
        entity_type: str,
        entity_id: Optional[uuid.UUID],
        before_state: Optional[dict[str, Any]],
        after_state: Optional[dict[str, Any]],
        summary: str,
    ) -> AuditLog:
        """Append an immutable audit log record (audit logs are never deleted or mutated)."""
        entry = AuditLog(
            merchant_id=merchant_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            before_state_json=before_state,
            after_state_json=after_state,
            summary=summary,
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    def list_audit_logs(
        self,
        *,
        merchant_id: uuid.UUID,
        draft_id: Optional[uuid.UUID] = None,
        limit: int = 100,
    ) -> list[AuditLog]:
        """Retrieve immutable audit history in chronological order."""
        stmt = select(AuditLog).where(AuditLog.merchant_id == merchant_id)
        if draft_id is not None:
            stmt = stmt.where(
                AuditLog.entity_type == "REORDER_PROPOSAL",
                AuditLog.entity_id == draft_id,
            )
        stmt = stmt.order_by(AuditLog.created_at.asc(), AuditLog.id.asc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_trust_ladder(self, merchant_id: uuid.UUID) -> Optional[TrustLadderState]:
        stmt = select(TrustLadderState).where(TrustLadderState.merchant_id == merchant_id)
        return self.db.scalar(stmt)
