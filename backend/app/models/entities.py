"""SQLAlchemy 2.0 ORM entities for all 11 Paytm Business Pulse PostgreSQL tables."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

JSON_VARIANT = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Merchant(Base):
    """Neighborhood merchant profile, safety caps, language preference, and peer opt-in."""

    __tablename__ = "merchants"
    __table_args__ = (
        CheckConstraint("preferred_language IN ('en', 'hi')", name="ck_merchants_lang"),
        CheckConstraint("revenue_band IN ('SMALL', 'MID_VOLUME', 'LARGE')", name="ck_merchants_rev_band"),
        CheckConstraint("min_cash_buffer_inr >= 0", name="ck_merchants_min_buffer"),
        CheckConstraint("max_single_order_inr > 0", name="ck_merchants_max_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    store_name: Mapped[str] = mapped_column(Text, nullable=False)
    owner_name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False, default="kirana_grocery")
    city: Mapped[str] = mapped_column(Text, nullable=False, default="Bengaluru")
    revenue_band: Mapped[str] = mapped_column(Text, nullable=False, default="MID_VOLUME")
    preferred_language: Mapped[str] = mapped_column(Text, nullable=False, default="en")
    min_cash_buffer_inr: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("15000.00")
    )
    max_single_order_inr: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("25000.00")
    )
    peer_sharing_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )
    data_gaps: Mapped[list["DataGap"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )
    suppliers: Mapped[list["Supplier"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )
    inventory_items: Mapped[list["InventoryItem"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )
    reorder_proposals: Mapped[list["ReorderProposal"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )
    trust_ladder_state: Mapped[Optional["TrustLadderState"]] = relationship(
        back_populates="merchant", uselist=False, cascade="all, delete-orphan"
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="merchant", cascade="all, delete-orphan"
    )


class Transaction(Base):
    """Deterministic INR ledger entries with explicit source, confidence, and duplicate guard."""

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("merchant_id", "external_ref", name="uq_transactions_merchant_ext_ref"),
        CheckConstraint("direction IN ('INFLOW', 'OUTFLOW')", name="ck_tx_direction"),
        CheckConstraint(
            "entry_type IN ('COLLECTION', 'EXPENSE', 'REFUND', 'REVERSAL', 'INTERNAL_TRANSFER')",
            name="ck_tx_entry_type",
        ),
        CheckConstraint(
            "channel IN ('PAYTM_UPI', 'OTHER_UPI', 'CASH', 'BANK_TRANSFER', 'UPI')",
            name="ck_tx_channel",
        ),
        CheckConstraint(
            "category IN ('SALES', 'SUPPLIER_PAYOUT', 'RENT', 'UTILITY', 'STAFF', 'OPERATING_EXPENSE', 'INTERNAL_TRANSFER', 'UNCAT', 'REORDER_RESERVE')",
            name="ck_tx_category",
        ),
        CheckConstraint("amount_inr > 0", name="ck_tx_amount_positive"),
        CheckConstraint(
            "source IN ('SEEDED', 'GAP_FILLED', 'REORDER_RESERVE')", name="ck_tx_source"
        ),
        CheckConstraint(
            "source_classification IN ('PAYTM_SETTLEMENT', 'BANK_FEED', 'MERCHANT_ACTUAL', 'MERCHANT_ESTIMATE', 'INTERNAL_TRANSFER', 'REORDER_RESERVE')",
            name="ck_tx_source_classification",
        ),
        CheckConstraint(
            "confidence_level IN ('CONFIRMED', 'ESTIMATED', 'INCOMPLETE', 'UNVERIFIED')",
            name="ck_tx_confidence_level",
        ),
        Index("idx_transactions_merchant_occurred", "merchant_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    external_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    entry_type: Mapped[str] = mapped_column(Text, nullable=False, default="COLLECTION")
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    amount_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    counterparty: Mapped[str] = mapped_column(Text, nullable=False, default="")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="SEEDED")
    source_classification: Mapped[str] = mapped_column(
        Text, nullable=False, default="PAYTM_SETTLEMENT"
    )
    confidence_level: Mapped[str] = mapped_column(Text, nullable=False, default="CONFIRMED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="transactions")


class DataGap(Base):
    """Smart Gap-Filling queue for missing cash, incomplete expenses, or uncategorized txns."""

    __tablename__ = "data_gaps"
    __table_args__ = (
        CheckConstraint(
            "gap_type IN ('MISSING_CASH_CLOSE', 'INCOMPLETE_EXPENSE', 'UNCATEGORIZED_TXN', 'MISSING_COST_BASIS')",
            name="ck_gaps_type",
        ),
        CheckConstraint(
            "suggested_direction IN ('INFLOW', 'OUTFLOW')", name="ck_gaps_direction"
        ),
        CheckConstraint(
            "suggested_channel IN ('PAYTM_UPI', 'OTHER_UPI', 'CASH', 'BANK_TRANSFER', 'UPI')",
            name="ck_gaps_channel",
        ),
        CheckConstraint("suggested_amount_inr > 0", name="ck_gaps_amount_positive"),
        CheckConstraint("status IN ('OPEN', 'RESOLVED', 'DISMISSED')", name="ck_gaps_status"),
        Index("idx_data_gaps_merchant_status", "merchant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    gap_type: Mapped[str] = mapped_column(Text, nullable=False)
    reference_date: Mapped[date] = mapped_column(Date, nullable=False)
    transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    suggested_direction: Mapped[str] = mapped_column(Text, nullable=False, default="INFLOW")
    suggested_channel: Mapped[str] = mapped_column(Text, nullable=False, default="CASH")
    suggested_category: Mapped[str] = mapped_column(Text, nullable=False, default="SALES")
    suggested_amount_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    prompt_summary: Mapped[str] = mapped_column(Text, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_classification: Mapped[str] = mapped_column(
        Text, nullable=False, default="MERCHANT_ESTIMATE"
    )
    confidence_level: Mapped[str] = mapped_column(Text, nullable=False, default="UNVERIFIED")
    merchant_response_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON_VARIANT, nullable=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="OPEN")
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="data_gaps")


class Supplier(Base):
    """Wholesale distributors linked to merchant inventory SKUs."""

    __tablename__ = "suppliers"
    __table_args__ = (CheckConstraint("lead_time_days >= 1", name="ck_suppliers_lead_time"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    phone_masked: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payment_terms: Mapped[str] = mapped_column(Text, nullable=False, default="UPI on delivery")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="suppliers")
    inventory_items: Mapped[list["InventoryItem"]] = relationship(back_populates="supplier")


class InventoryItem(Base):
    """Kirana SKU catalog with stock levels, reorder points, and deterministic velocity."""

    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("merchant_id", "sku_code", name="uq_inventory_merchant_sku"),
        CheckConstraint("current_stock >= 0", name="ck_inventory_stock_nonneg"),
        CheckConstraint("reorder_point >= 0", name="ck_inventory_reorder_nonneg"),
        CheckConstraint("unit_cost_inr > 0", name="ck_inventory_unit_cost_pos"),
        CheckConstraint("selling_price_inr > 0", name="ck_inventory_sell_price_pos"),
        CheckConstraint("avg_daily_sales >= 0", name="ck_inventory_velocity_nonneg"),
        Index("idx_inventory_merchant", "merchant_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    sku_code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    unit_label: Mapped[str] = mapped_column(Text, nullable=False)
    current_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    unit_cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    selling_price_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    avg_daily_sales: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("1.00")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="inventory_items")
    supplier: Mapped["Supplier"] = relationship(back_populates="inventory_items")


class ReorderProposal(Base):
    """Safety-gated supplier reorder drafts requiring explicit merchant approval."""

    __tablename__ = "reorder_proposals"
    __table_args__ = (
        CheckConstraint("recommended_qty > 0", name="ck_reorder_rec_qty_pos"),
        CheckConstraint("approved_qty IS NULL OR approved_qty > 0", name="ck_reorder_app_qty_pos"),
        CheckConstraint("unit_cost_inr > 0", name="ck_reorder_unit_cost_pos"),
        CheckConstraint("total_cost_inr > 0", name="ck_reorder_total_cost_pos"),
        CheckConstraint(
            "status IN ('DRAFT', 'APPROVED', 'CANCELLED', 'EXECUTION_PENDING', 'SENT', 'FAILED', 'UNDO_REQUESTED', 'UNDONE')",
            name="ck_reorder_status",
        ),
        CheckConstraint("safety_status IN ('PASS', 'WARN', 'BLOCK')", name="ck_reorder_safety"),
        CheckConstraint("confidence_level IN ('HIGH', 'MEDIUM', 'LOW')", name="ck_reorder_confidence"),
        CheckConstraint("revision_number >= 1", name="ck_reorder_revision_pos"),
        Index("idx_reorders_merchant_status", "merchant_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False
    )
    product_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    recommended_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    unit_cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total_cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="DRAFT")
    safety_status: Mapped[str] = mapped_column(Text, nullable=False, default="PASS")
    reason_for_recommendation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    data_source: Mapped[str] = mapped_column(
        Text, nullable=False, default="INVENTORY_LEDGER_AND_MONEY_MAP"
    )
    confidence_level: Mapped[str] = mapped_column(Text, nullable=False, default="HIGH")
    confidence_score_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("100.00")
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    deterministic_reason_json: Mapped[dict[str, Any]] = mapped_column(
        JSON_VARIANT, nullable=False, default=dict
    )
    ai_explanation_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_explanation_hi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    merchant_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    approved_by: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    simulated_dispatch_ref: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    compensating_event_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    reserved_transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    undo_deadline_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="reorder_proposals")
    safety_checks: Mapped[list["SafetyGateCheck"]] = relationship(
        back_populates="proposal", cascade="all, delete-orphan"
    )


class SafetyGateCheck(Base):
    """Rule-by-rule deterministic safety evaluation linked to a reorder proposal."""

    __tablename__ = "safety_gate_checks"
    __table_args__ = (
        CheckConstraint(
            "rule_code IN ('SPENDING_LIMIT', 'CASH_BUFFER', 'POSITIVE_QUANTITY', 'PRICE_VALIDATION', 'SUPPLIER_ACTIVE', 'DUPLICATE_DRAFT', 'INVENTORY_DEMAND', 'DATA_RELIABILITY', 'EXPLICIT_APPROVAL')",
            name="ck_safety_rule_code",
        ),
        CheckConstraint("outcome IN ('PASS', 'WARN', 'BLOCK')", name="ck_safety_outcome"),
        Index("idx_safety_checks_proposal", "proposal_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reorder_proposals.id", ondelete="CASCADE"), nullable=False
    )
    rule_code: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    threshold_value: Mapped[str] = mapped_column(Text, nullable=False)
    actual_value: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    proposal: Mapped["ReorderProposal"] = relationship(back_populates="safety_checks")


class TrustLadderState(Base):
    """Merchant's progressive automation confidence level (approval always required)."""

    __tablename__ = "trust_ladder_states"
    __table_args__ = (
        CheckConstraint("current_level BETWEEN 0 AND 3", name="ck_trust_level_range"),
        CheckConstraint(
            "manual_override_level IS NULL OR manual_override_level BETWEEN 0 AND 3",
            name="ck_trust_override_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("merchants.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    current_level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    approved_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    edited_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    undone_orders_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gaps_resolved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    safety_blocks_respected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manual_override_level: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="trust_ladder_state")


class PeerPlaybook(Base):
    """Anonymized, k-aggregated Kirana retail strategies ('What Worked?')."""

    __tablename__ = "peer_playbooks"
    __table_args__ = (
        CheckConstraint(
            "category IN ('INVENTORY', 'CASHFLOW', 'PRICING', 'SUPPLIER')",
            name="ck_peer_category",
        ),
        CheckConstraint("sample_size >= 10", name="ck_peer_k_anonymity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cohort_label: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    title_en: Mapped[str] = mapped_column(Text, nullable=False)
    title_hi: Mapped[str] = mapped_column(Text, nullable=False)
    summary_en: Mapped[str] = mapped_column(Text, nullable=False)
    summary_hi: Mapped[str] = mapped_column(Text, nullable=False)
    measured_impact_metric: Mapped[str] = mapped_column(Text, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class MerchantPeerAction(Base):
    """Merchant's bookmarks and tried outcomes on anonymized peer playbooks."""

    __tablename__ = "merchant_peer_actions"
    __table_args__ = (
        UniqueConstraint("merchant_id", "playbook_id", name="uq_merchant_playbook"),
        CheckConstraint(
            "status IN ('BOOKMARKED', 'TRIED', 'DISMISSED')", name="ck_peer_action_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    playbook_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("peer_playbooks.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    outcome_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class PeerCohortMetric(Base):
    """Consent-controlled peer cohort inputs for Difference-in-Differences (never exposed individually)."""

    __tablename__ = "peer_cohort_metrics"
    __table_args__ = (
        CheckConstraint(
            "revenue_band IN ('SMALL', 'MID_VOLUME', 'LARGE')", name="ck_peer_cohort_rev_band"
        ),
        CheckConstraint(
            "baseline_supplier_per_100 >= 0", name="ck_peer_cohort_base_nonneg"
        ),
        CheckConstraint("post_supplier_per_100 >= 0", name="ck_peer_cohort_post_nonneg"),
        Index(
            "idx_peer_cohort_match",
            "category",
            "city",
            "revenue_band",
            "peer_sharing_opt_in",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    peer_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(Text, nullable=False)
    revenue_band: Mapped[str] = mapped_column(Text, nullable=False)
    peer_sharing_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    baseline_start: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_end: Mapped[date] = mapped_column(Date, nullable=False)
    post_start: Mapped[date] = mapped_column(Date, nullable=False)
    post_end: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_supplier_per_100: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    post_supplier_per_100: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AuditLog(Base):
    """Append-only chronological audit trail for every agent, gate, and merchant action."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "actor IN ('MERCHANT', 'AGENT', 'SAFETY_GATE', 'SYSTEM')", name="ck_audit_actor"
        ),
        Index("idx_audit_logs_merchant_created", "merchant_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    merchant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("merchants.id", ondelete="CASCADE"), nullable=False
    )
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    before_state_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON_VARIANT, nullable=True
    )
    after_state_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON_VARIANT, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    merchant: Mapped["Merchant"] = relationship(back_populates="audit_logs")
