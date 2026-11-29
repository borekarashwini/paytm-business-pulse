"""Pydantic v2 request and response schemas for the Paytm Business Pulse Action Agent."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
import uuid

from pydantic import BaseModel, Field

ActionStatus = Literal[
    "DRAFT",
    "APPROVED",
    "CANCELLED",
    "EXECUTION_PENDING",
    "SENT",
    "FAILED",
    "UNDO_REQUESTED",
    "UNDONE",
]

SafetyOutcome = Literal["PASS", "WARN", "BLOCK"]
ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW"]

SIMULATION_DISCLAIMER = (
    "HACKATHON SIMULATION ONLY: No real supplier order, message, or bank/UPI payment was transmitted."
)


class SafetyRuleCheckResponse(BaseModel):
    """Single deterministic rule check produced by the rule-based Safety Gate."""

    rule_code: str
    outcome: SafetyOutcome
    threshold_value: str
    actual_value: str
    explanation_text: str
    checked_at: datetime


class ActionDraftResponse(BaseModel):
    """Complete supplier reorder draft contract with all mandatory fields and safety audit metadata."""

    id: uuid.UUID
    merchant_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str
    supplier_is_active: bool
    supplier_is_verified: bool
    inventory_item_id: uuid.UUID
    product: str
    sku_code: str
    unit_label: str
    quantity: int
    approved_quantity: Optional[int] = None
    unit_price_inr: Decimal
    total_estimated_cost_inr: Decimal
    reason_for_recommendation: str
    data_source: str
    confidence: ConfidenceLevel
    confidence_score_pct: Decimal
    created_at: datetime
    updated_at: datetime
    status: ActionStatus
    safety_status: SafetyOutcome
    safety_checks: list[SafetyRuleCheckResponse]
    revision_number: int
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    requires_explicit_approval: bool
    is_simulated: Literal[True] = True
    integration_mode: Literal["HACKATHON_SIMULATION"] = "HACKATHON_SIMULATION"
    simulated_dispatch_ref: Optional[str] = None
    simulation_disclaimer: str = SIMULATION_DISCLAIMER
    sent_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    undo_deadline_at: Optional[datetime] = None
    undone_at: Optional[datetime] = None
    compensating_event_id: Optional[uuid.UUID] = None
    merchant_notes: str = ""
    deterministic_metrics: dict[str, Any] = Field(default_factory=dict)


class ActionDraftListResponse(BaseModel):
    """Paginated/filtered list of supplier reorder drafts for a merchant."""

    merchant_id: uuid.UUID
    total_count: int
    drafts: list[ActionDraftResponse]


class CreateDraftRequest(BaseModel):
    """Request payload for creating a deterministic supplier reorder draft."""

    inventory_item_id: uuid.UUID
    supplier_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Optional override supplier UUID; defaults to the SKU's linked supplier.",
    )
    quantity: Optional[int] = Field(
        default=None,
        gt=0,
        le=10000,
        description="Optional positive integer quantity; defaults to deterministic demand calculation.",
    )
    unit_price_inr: Optional[Decimal] = Field(
        default=None,
        gt=Decimal("0"),
        decimal_places=2,
        description="Optional unit price override (validated against catalog price by Safety Gate).",
    )
    merchant_notes: str = Field(default="", max_length=500)


class EditDraftRequest(BaseModel):
    """Request payload to edit a draft. Editing an APPROVED draft revokes approval automatically."""

    quantity: Optional[int] = Field(default=None, gt=0, le=10000)
    unit_price_inr: Optional[Decimal] = Field(
        default=None,
        gt=Decimal("0"),
        decimal_places=2,
    )
    merchant_notes: Optional[str] = Field(default=None, max_length=500)
    edited_by: str = Field(default="Rajesh Sharma (Merchant)", min_length=2, max_length=120)
    edit_reason: str = Field(default="", max_length=300)


class ApproveDraftRequest(BaseModel):
    """Explicit merchant approval payload required before any supplier execution attempt."""

    approved_by: str = Field(min_length=2, max_length=120)
    explicit_confirmation: bool = Field(
        description="Must be True to confirm explicit human merchant approval."
    )
    approval_note: str = Field(default="", max_length=300)


class CancelDraftRequest(BaseModel):
    """Payload for cancelling an unsent draft or approved proposal."""

    cancelled_by: str = Field(default="Rajesh Sharma (Merchant)", min_length=2, max_length=120)
    reason: str = Field(min_length=2, max_length=300)


class SimulateSupplierRequestPayload(BaseModel):
    """Payload for simulating supplier order transmission (strictly requires APPROVED status)."""

    requested_by: str = Field(default="Rajesh Sharma (Merchant)", min_length=2, max_length=120)
    channel: Literal["SIMULATED_WHATSAPP", "SIMULATED_SMS", "SIMULATED_PORTAL"] = "SIMULATED_WHATSAPP"
    simulate_failure: bool = Field(
        default=False,
        description="Testing/demo flag to simulate a transient supplier gateway failure (transitions to FAILED).",
    )


class UndoActionRequest(BaseModel):
    """Payload to undo an eligible SENT simulated action via compensating event."""

    requested_by: str = Field(default="Rajesh Sharma (Merchant)", min_length=2, max_length=120)
    reason: str = Field(min_length=2, max_length=300)


class AuditLogItem(BaseModel):
    """Immutable chronological audit record for every Action Agent state transition."""

    id: uuid.UUID
    merchant_id: uuid.UUID
    actor: str
    event_type: str
    entity_type: str
    entity_id: Optional[uuid.UUID] = None
    before_state_json: Optional[dict[str, Any]] = None
    after_state_json: Optional[dict[str, Any]] = None
    summary: str
    created_at: datetime


class AuditHistoryResponse(BaseModel):
    """Chronological immutable audit history response."""

    merchant_id: uuid.UUID
    draft_id: Optional[uuid.UUID] = None
    total_events: int
    events: list[AuditLogItem]


class SupplierCatalogItem(BaseModel):
    """Merchant-scoped supplier entry for Supplier Selection screen."""

    id: uuid.UUID
    name: str
    phone: str
    is_active: bool
    is_verified: bool
    lead_time_days: int
    sku_count: int
    low_stock_count: int


class CatalogSkuItem(BaseModel):
    """Deterministic low-stock/catalog SKU with backend-computed suggested quantity and spending limit usage."""

    inventory_item_id: uuid.UUID
    sku_code: str
    name: str
    unit_label: str
    supplier_id: uuid.UUID
    supplier_name: str
    supplier_is_active: bool
    supplier_is_verified: bool
    supplier_lead_time_days: int
    current_stock: int
    reorder_point: int
    is_low_stock: bool
    avg_daily_sales: Decimal
    unit_cost_inr: Decimal
    suggested_quantity: int
    suggested_order_total_inr: Decimal
    spending_limit_usage_pct: Decimal
    within_spending_limit: bool
    recommendation_reason: str
    has_active_pending_draft: bool
    active_draft_id: Optional[uuid.UUID] = None
    active_draft_status: Optional[ActionStatus] = None


class ReorderCatalogResponse(BaseModel):
    """Live PostgreSQL supplier & product catalog with merchant spending limits (zero client-side math)."""

    merchant_id: uuid.UUID
    store_name: str
    max_single_order_inr: Decimal
    min_cash_buffer_inr: Decimal
    available_net_cash_inr: Decimal
    data_coverage_pct: Decimal
    suppliers: list[SupplierCatalogItem]
    items: list[CatalogSkuItem]

