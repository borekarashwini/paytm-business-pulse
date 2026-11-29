"""Paytm Business Pulse Action Agent & Deterministic Rule-Based Safety Gate.

ARCHITECTURAL GUARANTEES:
1. All calculations (quantities, totals, cash buffer, confidence penalties) are 100%
   deterministic Python/Decimal/SQL logic — zero AI arithmetic or AI permissioning.
2. Enforces all 10 mandatory Safety Gate rules before approval and before execution.
3. Enforces a strict 8-state finite state machine:
   DRAFT, APPROVED, CANCELLED, EXECUTION_PENDING, SENT, FAILED, UNDO_REQUESTED, UNDONE.
4. No unapproved action can EVER execute or reach EXECUTION_PENDING / SENT.
5. Editing an APPROVED draft is never silent: it immediately revokes approval,
   transitions back to DRAFT, increments revision_number, and requires renewed approval.
6. Supplier execution is strictly a HACKATHON SIMULATION — no real supplier order or
   money movement is ever sent.
7. Undo creates compensating audit & reversal records and NEVER deletes historical audit logs.
8. Every state transition and blocked safety attempt appends an immutable AuditLog row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
from typing import Any, Optional
import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import (
    ApprovalRequiredError,
    ConflictError,
    NotFoundError,
    SafetyGateBlockedError,
    ValidationFailedError,
)
from app.core.logging import get_logger
from app.models.entities import (
    InventoryItem,
    Merchant,
    ReorderProposal,
    SafetyGateCheck,
    Supplier,
    Transaction,
)
from app.repositories.action_agent_repository import ActionAgentRepository
from app.schemas.action_agent import (
    SIMULATION_DISCLAIMER,
    ActionDraftListResponse,
    ActionDraftResponse,
    ActionStatus,
    ApproveDraftRequest,
    AuditHistoryResponse,
    AuditLogItem,
    CancelDraftRequest,
    CatalogSkuItem,
    ConfidenceLevel,
    CreateDraftRequest,
    EditDraftRequest,
    ReorderCatalogResponse,
    SafetyOutcome,
    SafetyRuleCheckResponse,
    SimulateSupplierRequestPayload,
    SupplierCatalogItem,
    UndoActionRequest,
)
from app.schemas.common import ErrorDetail
from app.schemas.money_map import MoneyMapResponse
from app.services.money_map_engine import MoneyMapService, q2

logger = get_logger("paytm_business_pulse.action_agent")

# Canonical 8 allowed states
ALLOWED_STATES: frozenset[str] = frozenset(
    {
        "DRAFT",
        "APPROVED",
        "CANCELLED",
        "EXECUTION_PENDING",
        "SENT",
        "FAILED",
        "UNDO_REQUESTED",
        "UNDONE",
    }
)

# Strict finite state machine transition table
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "DRAFT": frozenset({"DRAFT", "APPROVED", "CANCELLED"}),
    "APPROVED": frozenset({"DRAFT", "CANCELLED", "EXECUTION_PENDING"}),
    "EXECUTION_PENDING": frozenset({"SENT", "FAILED"}),
    "SENT": frozenset({"UNDO_REQUESTED"}),
    "FAILED": frozenset({"DRAFT", "CANCELLED"}),
    "UNDO_REQUESTED": frozenset({"UNDONE"}),
    "CANCELLED": frozenset(),
    "UNDONE": frozenset(),
}

# Price validation guardrails against catalog unit cost
PRICE_WARN_DEVIATION_PCT = Decimal("5.00")
PRICE_BLOCK_DEVIATION_PCT = Decimal("20.00")

# Inventory & demand horizon guardrails
TARGET_SAFETY_DAYS = 5
DEMAND_WARN_HORIZON_DAYS = 14
DEMAND_BLOCK_HORIZON_DAYS = 30

# Undo eligibility window after simulated dispatch
UNDO_WINDOW_MINUTES = 30


@dataclass(frozen=True)
class EvaluatedRule:
    """Internal result of one deterministic Safety Gate rule."""

    rule_code: str
    outcome: SafetyOutcome
    threshold_value: str
    actual_value: str
    explanation_text: str


@dataclass(frozen=True)
class SafetyEvaluationResult:
    """Aggregate result of evaluating all Safety Gate rules on a draft."""

    overall_status: SafetyOutcome
    checks: list[EvaluatedRule]
    confidence_level: ConfidenceLevel
    confidence_score_pct: Decimal
    confidence_notes: list[str]
    deterministic_metrics: dict[str, Any]

    @property
    def blocking_rules(self) -> list[EvaluatedRule]:
        return [c for c in self.checks if c.outcome == "BLOCK"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _snapshot_proposal(p: ReorderProposal) -> dict[str, Any]:
    """Serialize proposal fields into a JSON-safe snapshot for immutable audit logs."""
    return {
        "id": str(p.id),
        "merchant_id": str(p.merchant_id),
        "supplier_id": str(p.supplier_id),
        "inventory_item_id": str(p.inventory_item_id),
        "product": p.product_name,
        "quantity": p.recommended_qty,
        "approved_quantity": p.approved_qty,
        "unit_price_inr": str(p.unit_cost_inr),
        "total_estimated_cost_inr": str(p.total_cost_inr),
        "status": p.status,
        "safety_status": p.safety_status,
        "confidence": p.confidence_level,
        "confidence_score_pct": str(p.confidence_score_pct),
        "revision_number": p.revision_number,
        "approved_by": p.approved_by,
        "approved_at": p.approved_at.isoformat() if p.approved_at else None,
        "simulated_dispatch_ref": p.simulated_dispatch_ref,
        "compensating_event_id": str(p.compensating_event_id) if p.compensating_event_id else None,
    }


def _compute_confidence(
    *,
    money_map: MoneyMapResponse,
    item: InventoryItem,
) -> tuple[ConfidenceLevel, Decimal, list[str]]:
    """Rule 7: Deterministically lower recommendation confidence on incomplete/unreliable data."""
    score = Decimal("100.00")
    notes: list[str] = []

    coverage = money_map.data_coverage
    if coverage.total_operating_days == 0:
        score -= Decimal("45.00")
        notes.append("No verified operating days found in Money Map window.")
    elif coverage.overall_data_coverage_pct < Decimal("100.00"):
        gap_penalty = q2((Decimal("100.00") - coverage.overall_data_coverage_pct) * Decimal("0.80"))
        score -= gap_penalty
        notes.append(
            f"Data coverage is {coverage.overall_data_coverage_pct}% (penalized -{gap_penalty} pts)."
        )

    if coverage.missing_cash_days > 0:
        cash_penalty = Decimal(coverage.missing_cash_days) * Decimal("5.00")
        score -= cash_penalty
        notes.append(
            f"{coverage.missing_cash_days} missing cash close day(s) never assumed ₹0 (-{cash_penalty} pts)."
        )

    if coverage.open_gaps_count > 0:
        open_penalty = Decimal(coverage.open_gaps_count) * Decimal("3.00")
        score -= open_penalty
        notes.append(f"{coverage.open_gaps_count} open Smart Gap-Filling item(s) (-{open_penalty} pts).")

    if money_map.actual_vs_estimate.merchant_estimate_collections_inr > Decimal("0.00"):
        score -= Decimal("8.00")
        notes.append(
            f"Includes ₹{money_map.actual_vs_estimate.merchant_estimate_collections_inr:,.2f} "
            "in merchant-estimated cash rather than confirmed actuals (-8.00 pts)."
        )

    if item.avg_daily_sales <= Decimal("0.00"):
        score -= Decimal("25.00")
        notes.append("Historical daily sales velocity is zero/unverified (-25.00 pts).")

    clamped = max(Decimal("15.00"), min(Decimal("100.00"), q2(score)))
    if clamped >= Decimal("85.00"):
        level: ConfidenceLevel = "HIGH"
    elif clamped >= Decimal("60.00"):
        level = "MEDIUM"
    else:
        level = "LOW"

    if not notes:
        notes.append("All ledger days, cash closes, and SKU demand records are verified.")

    return level, clamped, notes


class RuleBasedSafetyGate:
    """Strict deterministic evaluator enforcing all 10 Action Agent safety rules."""

    def __init__(self, repo: ActionAgentRepository) -> None:
        self.repo = repo

    def evaluate(
        self,
        *,
        merchant: Merchant,
        supplier: Optional[Supplier],
        item: InventoryItem,
        quantity: int,
        unit_price_inr: Decimal,
        money_map: MoneyMapResponse,
        exclude_draft_id: Optional[uuid.UUID] = None,
        require_recorded_approval: bool = False,
        proposal: Optional[ReorderProposal] = None,
    ) -> SafetyEvaluationResult:
        checks: list[EvaluatedRule] = []
        total_cost = q2(Decimal(max(quantity, 0)) * unit_price_inr) if unit_price_inr > 0 else Decimal("0.00")

        # Rule 1a: Merchant-configured single-order spending limit
        if total_cost > merchant.max_single_order_inr:
            checks.append(
                EvaluatedRule(
                    rule_code="SPENDING_LIMIT",
                    outcome="BLOCK",
                    threshold_value=f"<= ₹{merchant.max_single_order_inr:,.2f}",
                    actual_value=f"₹{total_cost:,.2f}",
                    explanation_text=(
                        f"Estimated order total ₹{total_cost:,.2f} exceeds merchant single-order "
                        f"spending cap of ₹{merchant.max_single_order_inr:,.2f}."
                    ),
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="SPENDING_LIMIT",
                    outcome="PASS",
                    threshold_value=f"<= ₹{merchant.max_single_order_inr:,.2f}",
                    actual_value=f"₹{total_cost:,.2f}",
                    explanation_text=(
                        f"Order total ₹{total_cost:,.2f} is within merchant single-order spending cap "
                        f"of ₹{merchant.max_single_order_inr:,.2f}."
                    ),
                )
            )

        # Rule 1b: Merchant-configured minimum working-capital cash buffer
        available_cash = money_map.net_cash_movement_inr
        projected_cash = q2(available_cash - total_cost)
        if projected_cash < merchant.min_cash_buffer_inr:
            checks.append(
                EvaluatedRule(
                    rule_code="CASH_BUFFER",
                    outcome="BLOCK",
                    threshold_value=f"Projected cash >= ₹{merchant.min_cash_buffer_inr:,.2f}",
                    actual_value=f"₹{projected_cash:,.2f} (available ₹{available_cash:,.2f})",
                    explanation_text=(
                        f"Order would reduce projected working capital to ₹{projected_cash:,.2f}, "
                        f"breaching merchant's ₹{merchant.min_cash_buffer_inr:,.2f} minimum cash buffer."
                    ),
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="CASH_BUFFER",
                    outcome="PASS",
                    threshold_value=f"Projected cash >= ₹{merchant.min_cash_buffer_inr:,.2f}",
                    actual_value=f"₹{projected_cash:,.2f} (available ₹{available_cash:,.2f})",
                    explanation_text=(
                        f"Projected cash after order (₹{projected_cash:,.2f}) preserves merchant's "
                        f"₹{merchant.min_cash_buffer_inr:,.2f} safety buffer."
                    ),
                )
            )

        # Rule 2: Quantities must be positive
        if quantity <= 0:
            checks.append(
                EvaluatedRule(
                    rule_code="POSITIVE_QUANTITY",
                    outcome="BLOCK",
                    threshold_value="quantity > 0",
                    actual_value=str(quantity),
                    explanation_text="Order quantity must be a positive whole number.",
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="POSITIVE_QUANTITY",
                    outcome="PASS",
                    threshold_value="quantity > 0",
                    actual_value=f"{quantity} {item.unit_label}",
                    explanation_text=f"Order quantity ({quantity} {item.unit_label}) is positive.",
                )
            )

        # Rule 3: Prices must be validated against catalog cost & arithmetic invariant
        catalog_price = q2(item.unit_cost_inr)
        if unit_price_inr <= Decimal("0.00"):
            checks.append(
                EvaluatedRule(
                    rule_code="PRICE_VALIDATION",
                    outcome="BLOCK",
                    threshold_value=f"> ₹0.00 (catalog ₹{catalog_price:,.2f} ±{PRICE_BLOCK_DEVIATION_PCT}%)",
                    actual_value=f"₹{unit_price_inr:,.2f}",
                    explanation_text="Unit price must be strictly positive.",
                )
            )
        else:
            deviation_pct = q2(
                abs(unit_price_inr - catalog_price) / catalog_price * Decimal("100.00")
            )
            if deviation_pct > PRICE_BLOCK_DEVIATION_PCT:
                checks.append(
                    EvaluatedRule(
                        rule_code="PRICE_VALIDATION",
                        outcome="BLOCK",
                        threshold_value=f"Catalog ₹{catalog_price:,.2f} ±{PRICE_BLOCK_DEVIATION_PCT}%",
                        actual_value=f"₹{unit_price_inr:,.2f} ({deviation_pct}% deviation)",
                        explanation_text=(
                            f"Unit price ₹{unit_price_inr:,.2f} deviates by {deviation_pct}% from "
                            f"verified catalog cost ₹{catalog_price:,.2f} (exceeds {PRICE_BLOCK_DEVIATION_PCT}% cap)."
                        ),
                    )
                )
            elif deviation_pct > PRICE_WARN_DEVIATION_PCT:
                checks.append(
                    EvaluatedRule(
                        rule_code="PRICE_VALIDATION",
                        outcome="WARN",
                        threshold_value=f"Catalog ₹{catalog_price:,.2f} ±{PRICE_WARN_DEVIATION_PCT}%",
                        actual_value=f"₹{unit_price_inr:,.2f} ({deviation_pct}% deviation)",
                        explanation_text=(
                            f"Unit price ₹{unit_price_inr:,.2f} differs by {deviation_pct}% from "
                            f"catalog price ₹{catalog_price:,.2f}; verify invoice rate before approving."
                        ),
                    )
                )
            else:
                checks.append(
                    EvaluatedRule(
                        rule_code="PRICE_VALIDATION",
                        outcome="PASS",
                        threshold_value=f"Catalog ₹{catalog_price:,.2f} ±{PRICE_BLOCK_DEVIATION_PCT}%",
                        actual_value=f"₹{unit_price_inr:,.2f} ({deviation_pct}% deviation)",
                        explanation_text=(
                            f"Unit price ₹{unit_price_inr:,.2f} matches verified catalog cost "
                            f"(₹{catalog_price:,.2f}) and deterministic total ₹{total_cost:,.2f}."
                        ),
                    )
                )

        # Rule 4: Supplier must exist, belong to merchant, be active, and be verified
        if supplier is None:
            checks.append(
                EvaluatedRule(
                    rule_code="SUPPLIER_ACTIVE",
                    outcome="BLOCK",
                    threshold_value="Supplier exists, active=True, verified=True",
                    actual_value="Missing supplier",
                    explanation_text="Supplier does not exist for this merchant.",
                )
            )
        elif not supplier.is_active:
            checks.append(
                EvaluatedRule(
                    rule_code="SUPPLIER_ACTIVE",
                    outcome="BLOCK",
                    threshold_value="active=True, verified=True",
                    actual_value=f"{supplier.name} (active=False, verified={supplier.is_verified})",
                    explanation_text=f"Supplier '{supplier.name}' is inactive and blocked from receiving orders.",
                )
            )
        elif not supplier.is_verified:
            checks.append(
                EvaluatedRule(
                    rule_code="SUPPLIER_ACTIVE",
                    outcome="BLOCK",
                    threshold_value="active=True, verified=True",
                    actual_value=f"{supplier.name} (active=True, verified=False)",
                    explanation_text=(
                        f"Supplier '{supplier.name}' is unverified and blocked by Safety Gate."
                    ),
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="SUPPLIER_ACTIVE",
                    outcome="PASS",
                    threshold_value="active=True, verified=True",
                    actual_value=f"{supplier.name} (active=True, verified=True)",
                    explanation_text=f"Supplier '{supplier.name}' is active and verified.",
                )
            )

        # Rule 5: Duplicate pending drafts must be prevented
        dup = (
            self.repo.find_duplicate_pending_draft(
                merchant_id=merchant.id,
                inventory_item_id=item.id,
                supplier_id=supplier.id,
                exclude_draft_id=exclude_draft_id,
            )
            if supplier is not None
            else None
        )
        if dup is not None:
            checks.append(
                EvaluatedRule(
                    rule_code="DUPLICATE_DRAFT",
                    outcome="BLOCK",
                    threshold_value="0 other pending drafts for same SKU & supplier",
                    actual_value=f"Existing {dup.status} draft {dup.id}",
                    explanation_text=(
                        f"Another active draft ({dup.id}, status {dup.status}) already exists for "
                        f"{item.name} with this supplier."
                    ),
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="DUPLICATE_DRAFT",
                    outcome="PASS",
                    threshold_value="0 other pending drafts for same SKU & supplier",
                    actual_value="0 duplicates",
                    explanation_text="No duplicate pending draft exists for this product and supplier.",
                )
            )

        # Rule 6: Inventory and historical demand must be considered
        daily_sales = item.avg_daily_sales if item.avg_daily_sales > Decimal("0") else Decimal("0.00")
        days_of_cover = (
            q2(Decimal(item.current_stock) / daily_sales)
            if daily_sales > Decimal("0")
            else Decimal("999.00")
        )
        lead_time = supplier.lead_time_days if supplier is not None else 2
        target_horizon_days = lead_time + TARGET_SAFETY_DAYS
        recommended_target_qty = (
            max(1, math.ceil(float(daily_sales * Decimal(target_horizon_days))) - item.current_stock)
            if daily_sales > Decimal("0")
            else max(1, item.reorder_point - item.current_stock)
        )
        max_block_qty = (
            max(1, math.ceil(float(daily_sales * Decimal(DEMAND_BLOCK_HORIZON_DAYS))))
            if daily_sales > Decimal("0")
            else max(10, item.reorder_point * 3)
        )
        max_warn_qty = (
            max(1, math.ceil(float(daily_sales * Decimal(DEMAND_WARN_HORIZON_DAYS))))
            if daily_sales > Decimal("0")
            else max(5, item.reorder_point * 2)
        )
        if quantity > max_block_qty:
            checks.append(
                EvaluatedRule(
                    rule_code="INVENTORY_DEMAND",
                    outcome="BLOCK",
                    threshold_value=f"<= {max_block_qty} {item.unit_label} ({DEMAND_BLOCK_HORIZON_DAYS}d demand)",
                    actual_value=f"{quantity} {item.unit_label} (stock={item.current_stock}, avg_daily={daily_sales})",
                    explanation_text=(
                        f"Requested quantity ({quantity} {item.unit_label}) exceeds {DEMAND_BLOCK_HORIZON_DAYS} "
                        f"days of historical demand ({max_block_qty} {item.unit_label}); blocked to prevent over-stocking."
                    ),
                )
            )
        elif quantity > max_warn_qty or item.current_stock > item.reorder_point:
            checks.append(
                EvaluatedRule(
                    rule_code="INVENTORY_DEMAND",
                    outcome="WARN",
                    threshold_value=(
                        f"Stock <= reorder point ({item.reorder_point}) & qty <= {max_warn_qty} ({DEMAND_WARN_HORIZON_DAYS}d demand)"
                    ),
                    actual_value=f"qty={quantity}, stock={item.current_stock}, days_cover={days_of_cover}",
                    explanation_text=(
                        f"Current stock is {item.current_stock} {item.unit_label} (reorder point {item.reorder_point}, "
                        f"{days_of_cover} days cover). Deterministic target is {recommended_target_qty} {item.unit_label}."
                    ),
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="INVENTORY_DEMAND",
                    outcome="PASS",
                    threshold_value=f"<= {max_block_qty} {item.unit_label} ({DEMAND_BLOCK_HORIZON_DAYS}d demand)",
                    actual_value=f"qty={quantity}, stock={item.current_stock}, avg_daily={daily_sales}, days_cover={days_of_cover}",
                    explanation_text=(
                        f"Stock ({item.current_stock} {item.unit_label}, {days_of_cover} days cover) is at/below "
                        f"reorder point ({item.reorder_point}); quantity {quantity} aligns with historical demand."
                    ),
                )
            )

        # Rule 7: Incomplete or unreliable data lowers recommendation confidence
        confidence_level, confidence_score, confidence_notes = _compute_confidence(
            money_map=money_map, item=item
        )
        checks.append(
            EvaluatedRule(
                rule_code="DATA_RELIABILITY",
                outcome="PASS" if confidence_level == "HIGH" else "WARN",
                threshold_value="Data coverage >= 95% & 0 open gaps (HIGH confidence)",
                actual_value=(
                    f"{confidence_level} ({confidence_score}%, coverage="
                    f"{money_map.data_coverage.overall_data_coverage_pct}%, "
                    f"open_gaps={money_map.data_coverage.open_gaps_count})"
                ),
                explanation_text=" ".join(confidence_notes),
            )
        )

        # Rules 8 & 9: Explicit merchant approval recorded before execution
        if require_recorded_approval:
            approval_valid = bool(
                proposal is not None
                and proposal.status == "APPROVED"
                and proposal.approved_at is not None
                and bool((proposal.approved_by or "").strip())
                and proposal.approved_qty == proposal.recommended_qty
            )
            checks.append(
                EvaluatedRule(
                    rule_code="EXPLICIT_APPROVAL",
                    outcome="PASS" if approval_valid else "BLOCK",
                    threshold_value="status=APPROVED with recorded approved_by, approved_at, matching qty",
                    actual_value=(
                        f"status={proposal.status if proposal else 'NONE'}, "
                        f"approved_by={proposal.approved_by if proposal else None}"
                    ),
                    explanation_text=(
                        f"Explicit merchant approval recorded by {proposal.approved_by}."
                        if approval_valid and proposal is not None
                        else "Explicit merchant approval has NOT been recorded for the current draft revision."
                    ),
                )
            )
        else:
            checks.append(
                EvaluatedRule(
                    rule_code="EXPLICIT_APPROVAL",
                    outcome="WARN",
                    threshold_value="Explicit merchant approval required prior to execution",
                    actual_value=f"status={proposal.status if proposal else 'DRAFT'}",
                    explanation_text=(
                        "Draft cannot execute until explicit merchant approval is recorded."
                    ),
                )
            )

        if any(c.outcome == "BLOCK" for c in checks):
            overall: SafetyOutcome = "BLOCK"
        elif any(c.outcome == "WARN" for c in checks):
            overall = "WARN"
        else:
            overall = "PASS"

        spending_limit_usage_pct = (
            q2((total_cost / merchant.max_single_order_inr) * Decimal("100.00"))
            if merchant.max_single_order_inr > Decimal("0.00")
            else Decimal("100.00")
        )
        metrics = {
            "current_stock": item.current_stock,
            "reorder_point": item.reorder_point,
            "avg_daily_sales": str(daily_sales),
            "days_of_cover": str(days_of_cover),
            "supplier_lead_time_days": lead_time,
            "deterministic_suggested_qty": recommended_target_qty,
            "catalog_unit_cost_inr": str(catalog_price),
            "available_net_cash_inr": str(available_cash),
            "projected_cash_after_order_inr": str(projected_cash),
            "merchant_max_single_order_inr": str(merchant.max_single_order_inr),
            "merchant_min_cash_buffer_inr": str(merchant.min_cash_buffer_inr),
            "spending_limit_usage_pct": str(spending_limit_usage_pct),
            "within_spending_limit": total_cost <= merchant.max_single_order_inr,
            "data_coverage_pct": str(money_map.data_coverage.overall_data_coverage_pct),
            "missing_cash_days": money_map.data_coverage.missing_cash_days,
            "open_gaps_count": money_map.data_coverage.open_gaps_count,
            "confidence_notes": confidence_notes,
        }

        return SafetyEvaluationResult(
            overall_status=overall,
            checks=checks,
            confidence_level=confidence_level,
            confidence_score_pct=confidence_score,
            confidence_notes=confidence_notes,
            deterministic_metrics=metrics,
        )


class ActionAgentService:
    """Stateful Action Agent service managing drafts, approvals, simulated dispatch, undo, and audit trail."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ActionAgentRepository(db)
        self.money_map_service = MoneyMapService(db)
        self.safety_gate = RuleBasedSafetyGate(self.repo)

    def _assert_transition_allowed(self, current_status: str, target_status: str) -> None:
        allowed = ALLOWED_TRANSITIONS.get(current_status, frozenset())
        if target_status not in allowed:
            raise ConflictError(
                message=(
                    f"State transition '{current_status}' -> '{target_status}' is not permitted."
                ),
                error_code="INVALID_STATE_TRANSITION",
            )

    def _persist_safety_checks(
        self, proposal_id: uuid.UUID, eval_result: SafetyEvaluationResult
    ) -> list[SafetyGateCheck]:
        now = _utcnow()
        models = [
            SafetyGateCheck(
                proposal_id=proposal_id,
                rule_code=c.rule_code,
                outcome=c.outcome,
                threshold_value=c.threshold_value,
                actual_value=c.actual_value,
                explanation_text=c.explanation_text,
                checked_at=now,
            )
            for c in eval_result.checks
        ]
        self.repo.replace_safety_checks(proposal_id, models)
        return models

    def _build_response(
        self,
        proposal: ReorderProposal,
        supplier: Supplier,
        item: InventoryItem,
        checks: Optional[list[SafetyGateCheck]] = None,
    ) -> ActionDraftResponse:
        check_rows = checks if checks is not None else list(proposal.safety_checks)
        check_models = [
            SafetyRuleCheckResponse(
                rule_code=c.rule_code,
                outcome=c.outcome,  # type: ignore[arg-type]
                threshold_value=c.threshold_value,
                actual_value=c.actual_value,
                explanation_text=c.explanation_text,
                checked_at=_ensure_utc(c.checked_at),
            )
            for c in check_rows
        ]
        return ActionDraftResponse(
            id=proposal.id,
            merchant_id=proposal.merchant_id,
            supplier_id=proposal.supplier_id,
            supplier_name=supplier.name,
            supplier_is_active=supplier.is_active,
            supplier_is_verified=supplier.is_verified,
            inventory_item_id=proposal.inventory_item_id,
            product=proposal.product_name or item.name,
            sku_code=item.sku_code,
            unit_label=item.unit_label,
            quantity=proposal.recommended_qty,
            approved_quantity=proposal.approved_qty,
            unit_price_inr=q2(proposal.unit_cost_inr),
            total_estimated_cost_inr=q2(proposal.total_cost_inr),
            reason_for_recommendation=proposal.reason_for_recommendation,
            data_source=proposal.data_source,
            confidence=proposal.confidence_level,  # type: ignore[arg-type]
            confidence_score_pct=q2(proposal.confidence_score_pct),
            created_at=_ensure_utc(proposal.created_at),
            updated_at=_ensure_utc(proposal.updated_at),
            status=proposal.status,  # type: ignore[arg-type]
            safety_status=proposal.safety_status,  # type: ignore[arg-type]
            safety_checks=check_models,
            revision_number=proposal.revision_number,
            approved_by=proposal.approved_by,
            approved_at=_ensure_utc(proposal.approved_at) if proposal.approved_at else None,
            requires_explicit_approval=proposal.status != "APPROVED",
            simulated_dispatch_ref=proposal.simulated_dispatch_ref,
            simulation_disclaimer=SIMULATION_DISCLAIMER,
            sent_at=_ensure_utc(proposal.sent_at) if proposal.sent_at else None,
            cancelled_at=_ensure_utc(proposal.cancelled_at) if proposal.cancelled_at else None,
            undo_deadline_at=(
                _ensure_utc(proposal.undo_deadline_at) if proposal.undo_deadline_at else None
            ),
            undone_at=_ensure_utc(proposal.undone_at) if proposal.undone_at else None,
            compensating_event_id=proposal.compensating_event_id,
            merchant_notes=proposal.merchant_notes,
            deterministic_metrics=proposal.deterministic_reason_json or {},
        )

    def _load_bundle(
        self, merchant_id: uuid.UUID, draft_id: uuid.UUID
    ) -> tuple[Merchant, ReorderProposal, Supplier, InventoryItem]:
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(f"Merchant {merchant_id} was not found.")
        proposal = self.repo.get_proposal(merchant_id, draft_id)
        if proposal is None:
            raise NotFoundError(f"Action draft {draft_id} was not found for this merchant.")
        supplier = self.repo.get_supplier(merchant_id, proposal.supplier_id)
        if supplier is None:
            raise NotFoundError(f"Supplier {proposal.supplier_id} was not found.")
        item = self.repo.get_inventory_item(merchant_id, proposal.inventory_item_id)
        if item is None:
            raise NotFoundError(f"Inventory item {proposal.inventory_item_id} was not found.")
        return merchant, proposal, supplier, item

    # -----------------------------------------------------------------------
    # 1. Create Draft
    # -----------------------------------------------------------------------

    def create_draft(
        self, merchant_id: uuid.UUID, payload: CreateDraftRequest
    ) -> ActionDraftResponse:
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(f"Merchant {merchant_id} was not found.")

        item = self.repo.get_inventory_item(merchant_id, payload.inventory_item_id)
        if item is None:
            raise NotFoundError(
                f"Inventory item {payload.inventory_item_id} was not found for this merchant."
            )

        target_supplier_id = payload.supplier_id or item.supplier_id
        supplier = self.repo.get_supplier(merchant_id, target_supplier_id)
        if supplier is None:
            raise NotFoundError(
                f"Supplier {target_supplier_id} does not exist for this merchant."
            )

        # Rule 5: Prevent duplicate pending drafts BEFORE creation
        existing_dup = self.repo.find_duplicate_pending_draft(
            merchant_id=merchant.id,
            inventory_item_id=item.id,
            supplier_id=supplier.id,
        )
        if existing_dup is not None:
            self.repo.append_audit_log(
                merchant_id=merchant.id,
                actor="SAFETY_GATE",
                event_type="DUPLICATE_DRAFT_BLOCKED",
                entity_type="REORDER_PROPOSAL",
                entity_id=existing_dup.id,
                before_state=_snapshot_proposal(existing_dup),
                after_state=None,
                summary=(
                    f"Blocked duplicate pending draft creation for {item.name} with "
                    f"{supplier.name}; active draft {existing_dup.id} ({existing_dup.status}) already exists."
                ),
            )
            self.db.commit()
            raise ConflictError(
                message=(
                    f"A pending draft ({existing_dup.id}, status {existing_dup.status}) already "
                    f"exists for {item.name} with supplier {supplier.name}. Edit or cancel it instead."
                ),
                error_code="DUPLICATE_PENDING_DRAFT",
            )

        # Deterministic quantity calculation from inventory & historical demand
        daily_sales = item.avg_daily_sales if item.avg_daily_sales > Decimal("0") else Decimal("1.00")
        target_days = Decimal(supplier.lead_time_days + TARGET_SAFETY_DAYS)
        deterministic_qty = max(
            1, math.ceil(float(daily_sales * target_days)) - item.current_stock
        )
        quantity = payload.quantity if payload.quantity is not None else deterministic_qty
        unit_price = q2(
            payload.unit_price_inr if payload.unit_price_inr is not None else item.unit_cost_inr
        )
        total_cost = q2(Decimal(quantity) * unit_price)

        money_map = self.money_map_service.get_money_map(merchant.id, window_days=30)
        eval_result = self.safety_gate.evaluate(
            merchant=merchant,
            supplier=supplier,
            item=item,
            quantity=quantity,
            unit_price_inr=unit_price,
            money_map=money_map,
            require_recorded_approval=False,
        )

        days_cover = eval_result.deterministic_metrics["days_of_cover"]
        reason = (
            f"Current stock of {item.name} is {item.current_stock} {item.unit_label} "
            f"(reorder point {item.reorder_point}, ~{days_cover} days of cover at "
            f"{daily_sales}/day historical demand with {supplier.lead_time_days}-day lead time). "
            f"Drafting {quantity} {item.unit_label} at ₹{unit_price:,.2f} (total ₹{total_cost:,.2f})."
        )

        proposal = ReorderProposal(
            merchant_id=merchant.id,
            supplier_id=supplier.id,
            inventory_item_id=item.id,
            product_name=item.name,
            recommended_qty=quantity,
            approved_qty=None,
            unit_cost_inr=unit_price,
            total_cost_inr=total_cost,
            status="DRAFT",
            safety_status=eval_result.overall_status,
            reason_for_recommendation=reason,
            data_source="INVENTORY_LEDGER_AND_MONEY_MAP",
            confidence_level=eval_result.confidence_level,
            confidence_score_pct=eval_result.confidence_score_pct,
            revision_number=1,
            deterministic_reason_json=eval_result.deterministic_metrics,
            merchant_notes=payload.merchant_notes.strip(),
        )
        self.db.add(proposal)
        self.db.flush()

        checks = self._persist_safety_checks(proposal.id, eval_result)
        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="AGENT",
            event_type="ACTION_DRAFT_CREATED",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=None,
            after_state=_snapshot_proposal(proposal),
            summary=(
                f"Created DRAFT reorder for {quantity} {item.unit_label} of {item.name} "
                f"(₹{total_cost:,.2f}, safety={eval_result.overall_status}, "
                f"confidence={eval_result.confidence_level})."
            ),
        )
        self.db.commit()
        self.db.refresh(proposal)

        return self._build_response(proposal, supplier, item, checks)

    # -----------------------------------------------------------------------
    # 2. Retrieve Draft / List Drafts
    # -----------------------------------------------------------------------

    def get_draft(self, merchant_id: uuid.UUID, draft_id: uuid.UUID) -> ActionDraftResponse:
        _, proposal, supplier, item = self._load_bundle(merchant_id, draft_id)
        return self._build_response(proposal, supplier, item)

    def list_drafts(
        self, merchant_id: uuid.UUID, status_filter: Optional[ActionStatus] = None
    ) -> ActionDraftListResponse:
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(f"Merchant {merchant_id} was not found.")
        proposals = self.repo.list_proposals(merchant_id, status_filter=status_filter)
        responses: list[ActionDraftResponse] = []
        for p in proposals:
            supplier = self.repo.get_supplier(merchant_id, p.supplier_id)
            item = self.repo.get_inventory_item(merchant_id, p.inventory_item_id)
            if supplier is not None and item is not None:
                responses.append(self._build_response(p, supplier, item))
        return ActionDraftListResponse(
            merchant_id=merchant.id,
            total_count=len(responses),
            drafts=responses,
        )

    # -----------------------------------------------------------------------
    # 3. Edit Draft (Editing an APPROVED draft revokes approval & requires re-approval)
    # -----------------------------------------------------------------------

    def edit_draft(
        self,
        merchant_id: uuid.UUID,
        draft_id: uuid.UUID,
        payload: EditDraftRequest,
    ) -> ActionDraftResponse:
        merchant, proposal, supplier, item = self._load_bundle(merchant_id, draft_id)

        if proposal.status not in {"DRAFT", "APPROVED", "FAILED"}:
            raise ConflictError(
                message=(
                    f"Draft in state '{proposal.status}' cannot be edited. "
                    "Only DRAFT, APPROVED (revoking approval), or FAILED drafts may be edited."
                ),
                error_code="INVALID_STATE_TRANSITION",
            )

        self._assert_transition_allowed(proposal.status, "DRAFT")
        before = _snapshot_proposal(proposal)
        was_approved = proposal.status == "APPROVED"

        new_qty = payload.quantity if payload.quantity is not None else proposal.recommended_qty
        new_price = q2(
            payload.unit_price_inr if payload.unit_price_inr is not None else proposal.unit_cost_inr
        )
        new_total = q2(Decimal(new_qty) * new_price)

        proposal.recommended_qty = new_qty
        proposal.unit_cost_inr = new_price
        proposal.total_cost_inr = new_total
        if payload.merchant_notes is not None:
            proposal.merchant_notes = payload.merchant_notes.strip()

        # CRITICAL INVARIANT: An approved action can NEVER be silently modified.
        # Editing revokes approval and transitions back to DRAFT for renewed approval.
        proposal.status = "DRAFT"
        proposal.approved_by = None
        proposal.approved_at = None
        proposal.approved_qty = None
        proposal.revision_number += 1

        money_map = self.money_map_service.get_money_map(merchant.id, window_days=30)
        eval_result = self.safety_gate.evaluate(
            merchant=merchant,
            supplier=supplier,
            item=item,
            quantity=new_qty,
            unit_price_inr=new_price,
            money_map=money_map,
            exclude_draft_id=proposal.id,
            require_recorded_approval=False,
            proposal=proposal,
        )
        proposal.safety_status = eval_result.overall_status
        proposal.confidence_level = eval_result.confidence_level
        proposal.confidence_score_pct = eval_result.confidence_score_pct
        proposal.deterministic_reason_json = eval_result.deterministic_metrics
        proposal.updated_at = _utcnow()

        checks = self._persist_safety_checks(proposal.id, eval_result)
        event_type = (
            "ACTION_EDITED_APPROVAL_REVOKED" if was_approved else "ACTION_DRAFT_EDITED"
        )
        reason_suffix = f" Reason: {payload.edit_reason.strip()}" if payload.edit_reason.strip() else ""
        summary = (
            f"Edited previously APPROVED draft (rev {proposal.revision_number}) by {payload.edited_by}; "
            f"approval REVOKED and status reset to DRAFT (renewed approval required). "
            f"New qty={new_qty}, unit_price=₹{new_price:,.2f}, total=₹{new_total:,.2f}.{reason_suffix}"
            if was_approved
            else f"Edited draft (rev {proposal.revision_number}) by {payload.edited_by}: "
            f"qty={new_qty}, unit_price=₹{new_price:,.2f}, total=₹{new_total:,.2f}.{reason_suffix}"
        )
        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type=event_type,
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before,
            after_state=_snapshot_proposal(proposal),
            summary=summary,
        )
        self.db.commit()
        self.db.refresh(proposal)
        return self._build_response(proposal, supplier, item, checks)

    # -----------------------------------------------------------------------
    # 4. Approve Draft (Records Explicit Approval after Safety Gate Pass)
    # -----------------------------------------------------------------------

    def approve_draft(
        self,
        merchant_id: uuid.UUID,
        draft_id: uuid.UUID,
        payload: ApproveDraftRequest,
    ) -> ActionDraftResponse:
        merchant, proposal, supplier, item = self._load_bundle(merchant_id, draft_id)

        if not payload.explicit_confirmation:
            raise ValidationFailedError(
                message="explicit_confirmation must be True to record explicit merchant approval."
            )

        self._assert_transition_allowed(proposal.status, "APPROVED")

        money_map = self.money_map_service.get_money_map(merchant.id, window_days=30)
        eval_result = self.safety_gate.evaluate(
            merchant=merchant,
            supplier=supplier,
            item=item,
            quantity=proposal.recommended_qty,
            unit_price_inr=q2(proposal.unit_cost_inr),
            money_map=money_map,
            exclude_draft_id=proposal.id,
            require_recorded_approval=False,
            proposal=proposal,
        )
        checks = self._persist_safety_checks(proposal.id, eval_result)
        proposal.safety_status = eval_result.overall_status
        proposal.confidence_level = eval_result.confidence_level
        proposal.confidence_score_pct = eval_result.confidence_score_pct
        proposal.deterministic_reason_json = eval_result.deterministic_metrics

        if eval_result.blocking_rules:
            details = [
                ErrorDetail(field=r.rule_code, reason=r.explanation_text)
                for r in eval_result.blocking_rules
            ]
            self.repo.append_audit_log(
                merchant_id=merchant.id,
                actor="SAFETY_GATE",
                event_type="APPROVAL_BLOCKED_BY_SAFETY_GATE",
                entity_type="REORDER_PROPOSAL",
                entity_id=proposal.id,
                before_state=_snapshot_proposal(proposal),
                after_state=_snapshot_proposal(proposal),
                summary=(
                    f"Blocked approval by {payload.approved_by}; failing safety rules: "
                    + ", ".join(r.rule_code for r in eval_result.blocking_rules)
                ),
            )
            trust = self.repo.get_trust_ladder(merchant.id)
            if trust is not None:
                trust.safety_blocks_respected += 1
            self.db.commit()
            raise SafetyGateBlockedError(
                message="Draft cannot be approved because one or more Safety Gate rules failed.",
                details=details,
            )

        before = _snapshot_proposal(proposal)
        now = _utcnow()
        proposal.status = "APPROVED"
        proposal.approved_by = payload.approved_by.strip()
        proposal.approved_at = now
        proposal.approved_qty = proposal.recommended_qty
        if payload.approval_note.strip():
            proposal.merchant_notes = payload.approval_note.strip()
        proposal.updated_at = now

        # Re-evaluate with approval recorded so stored safety checks reflect PASS on EXPLICIT_APPROVAL
        approved_eval = self.safety_gate.evaluate(
            merchant=merchant,
            supplier=supplier,
            item=item,
            quantity=proposal.recommended_qty,
            unit_price_inr=q2(proposal.unit_cost_inr),
            money_map=money_map,
            exclude_draft_id=proposal.id,
            require_recorded_approval=True,
            proposal=proposal,
        )
        proposal.safety_status = approved_eval.overall_status
        checks = self._persist_safety_checks(proposal.id, approved_eval)

        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="ACTION_APPROVED",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before,
            after_state=_snapshot_proposal(proposal),
            summary=(
                f"Merchant '{proposal.approved_by}' explicitly APPROVED rev {proposal.revision_number} "
                f"for {proposal.approved_qty} {item.unit_label} of {item.name} "
                f"(₹{proposal.total_cost_inr:,.2f})."
            ),
        )
        trust = self.repo.get_trust_ladder(merchant.id)
        if trust is not None:
            trust.approved_orders_count += 1
        self.db.commit()
        self.db.refresh(proposal)
        return self._build_response(proposal, supplier, item, checks)

    # -----------------------------------------------------------------------
    # 5. Cancel Draft
    # -----------------------------------------------------------------------

    def cancel_draft(
        self,
        merchant_id: uuid.UUID,
        draft_id: uuid.UUID,
        payload: CancelDraftRequest,
    ) -> ActionDraftResponse:
        merchant, proposal, supplier, item = self._load_bundle(merchant_id, draft_id)
        self._assert_transition_allowed(proposal.status, "CANCELLED")

        before = _snapshot_proposal(proposal)
        now = _utcnow()
        proposal.status = "CANCELLED"
        proposal.cancelled_at = now
        proposal.updated_at = now

        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="ACTION_CANCELLED",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before,
            after_state=_snapshot_proposal(proposal),
            summary=f"Cancelled by {payload.cancelled_by}. Reason: {payload.reason.strip()}",
        )
        self.db.commit()
        self.db.refresh(proposal)
        return self._build_response(proposal, supplier, item)

    # -----------------------------------------------------------------------
    # 6. Simulate Supplier Request (STRICTLY REQUIRES RECORDED APPROVAL)
    # -----------------------------------------------------------------------

    def simulate_supplier_request(
        self,
        merchant_id: uuid.UUID,
        draft_id: uuid.UUID,
        payload: SimulateSupplierRequestPayload,
    ) -> ActionDraftResponse:
        merchant, proposal, supplier, item = self._load_bundle(merchant_id, draft_id)

        # Already dispatched guard
        if proposal.status in {"SENT", "EXECUTION_PENDING", "UNDO_REQUESTED"}:
            raise ConflictError(
                message=f"Draft is already in state '{proposal.status}' and cannot be sent again.",
                error_code="ALREADY_EXECUTED",
            )

        # RULES 8 & 9: NO UNAPPROVED ACTION MAY EVER EXECUTE OR REACH SENT
        has_recorded_approval = (
            proposal.status == "APPROVED"
            and proposal.approved_at is not None
            and bool((proposal.approved_by or "").strip())
            and proposal.approved_qty == proposal.recommended_qty
        )
        if not has_recorded_approval:
            self.repo.append_audit_log(
                merchant_id=merchant.id,
                actor="SAFETY_GATE",
                event_type="EXECUTION_BLOCKED_UNAPPROVED",
                entity_type="REORDER_PROPOSAL",
                entity_id=proposal.id,
                before_state=_snapshot_proposal(proposal),
                after_state=_snapshot_proposal(proposal),
                summary=(
                    f"Blocked simulated supplier request by {payload.requested_by}: "
                    f"draft status is '{proposal.status}' without valid recorded merchant approval."
                ),
            )
            self.db.commit()
            raise ApprovalRequiredError(
                message=(
                    f"Action draft is in status '{proposal.status}' and lacks recorded explicit "
                    "merchant approval. Unapproved actions can never be sent."
                ),
                details=[
                    ErrorDetail(
                        field="EXPLICIT_APPROVAL",
                        reason="Record explicit merchant approval before attempting simulated dispatch.",
                    )
                ],
            )

        # Re-run full Safety Gate right before execution (defense-in-depth against post-approval drift)
        money_map = self.money_map_service.get_money_map(merchant.id, window_days=30)
        eval_result = self.safety_gate.evaluate(
            merchant=merchant,
            supplier=supplier,
            item=item,
            quantity=proposal.recommended_qty,
            unit_price_inr=q2(proposal.unit_cost_inr),
            money_map=money_map,
            exclude_draft_id=proposal.id,
            require_recorded_approval=True,
            proposal=proposal,
        )
        checks = self._persist_safety_checks(proposal.id, eval_result)
        proposal.safety_status = eval_result.overall_status

        if eval_result.blocking_rules:
            details = [
                ErrorDetail(field=r.rule_code, reason=r.explanation_text)
                for r in eval_result.blocking_rules
            ]
            self.repo.append_audit_log(
                merchant_id=merchant.id,
                actor="SAFETY_GATE",
                event_type="EXECUTION_BLOCKED_BY_SAFETY_GATE",
                entity_type="REORDER_PROPOSAL",
                entity_id=proposal.id,
                before_state=_snapshot_proposal(proposal),
                after_state=_snapshot_proposal(proposal),
                summary=(
                    "Blocked execution right before simulated dispatch; failing rules: "
                    + ", ".join(r.rule_code for r in eval_result.blocking_rules)
                ),
            )
            self.db.commit()
            raise SafetyGateBlockedError(
                message="Pre-execution Safety Gate check failed; simulated request aborted.",
                details=details,
            )

        # Transition 1: APPROVED -> EXECUTION_PENDING (with immutable audit record)
        self._assert_transition_allowed(proposal.status, "EXECUTION_PENDING")
        before_exec = _snapshot_proposal(proposal)
        proposal.status = "EXECUTION_PENDING"
        proposal.updated_at = _utcnow()
        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="AGENT",
            event_type="EXECUTION_PENDING_RECORDED",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before_exec,
            after_state=_snapshot_proposal(proposal),
            summary=(
                f"Entered EXECUTION_PENDING for simulated supplier request via {payload.channel} "
                f"(approved by {proposal.approved_by})."
            ),
        )

        # Simulated failure branch (for testing FAILED state recovery)
        if payload.simulate_failure:
            self._assert_transition_allowed(proposal.status, "FAILED")
            before_fail = _snapshot_proposal(proposal)
            proposal.status = "FAILED"
            proposal.updated_at = _utcnow()
            self.repo.append_audit_log(
                merchant_id=merchant.id,
                actor="SYSTEM",
                event_type="SIMULATED_REQUEST_FAILED",
                entity_type="REORDER_PROPOSAL",
                entity_id=proposal.id,
                before_state=before_fail,
                after_state=_snapshot_proposal(proposal),
                summary=(
                    f"SIMULATED FAILURE via {payload.channel}: No real supplier request was sent. "
                    "Draft may be edited or cancelled."
                ),
            )
            self.db.commit()
            self.db.refresh(proposal)
            return self._build_response(proposal, supplier, item, checks)

        # Transition 2: EXECUTION_PENDING -> SENT (Hackathon Simulation ONLY)
        self._assert_transition_allowed(proposal.status, "SENT")
        before_sent = _snapshot_proposal(proposal)
        now = _utcnow()
        sim_ref = f"SIM-REQ-{str(proposal.id).split('-')[0].upper()}-R{proposal.revision_number}"

        # Create a simulated ledger reserve entry (reversible via compensating transaction on Undo)
        reserve_tx = Transaction(
            merchant_id=merchant.id,
            external_ref=f"SIM-RESERVE-{proposal.id}-R{proposal.revision_number}",
            occurred_at=now,
            direction="OUTFLOW",
            entry_type="EXPENSE",
            channel="BANK_TRANSFER",
            category="REORDER_RESERVE",
            amount_inr=q2(proposal.total_cost_inr),
            counterparty=supplier.name,
            notes=(
                f"SIMULATED supplier reorder reserve ({sim_ref}) for {proposal.approved_qty} "
                f"{item.unit_label} of {item.name}. {SIMULATION_DISCLAIMER}"
            ),
            is_verified=True,
            source="REORDER_RESERVE",
            source_classification="REORDER_RESERVE",
            confidence_level="CONFIRMED",
        )
        self.db.add(reserve_tx)
        self.db.flush()

        proposal.status = "SENT"
        proposal.simulated_dispatch_ref = sim_ref
        proposal.reserved_transaction_id = reserve_tx.id
        proposal.sent_at = now
        proposal.undo_deadline_at = now + timedelta(minutes=UNDO_WINDOW_MINUTES)
        proposal.updated_at = now

        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="AGENT",
            event_type="SIMULATED_REQUEST_SENT",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before_sent,
            after_state=_snapshot_proposal(proposal),
            summary=(
                f"SIMULATED supplier request recorded ({sim_ref}) via {payload.channel} for "
                f"{proposal.approved_qty} {item.unit_label} of {item.name} "
                f"(₹{proposal.total_cost_inr:,.2f}). {SIMULATION_DISCLAIMER}"
            ),
        )
        self.db.commit()
        self.db.refresh(proposal)
        return self._build_response(proposal, supplier, item, checks)

    # -----------------------------------------------------------------------
    # 7. Undo Eligible Action (Compensating Event — NEVER Deletes Audit History)
    # -----------------------------------------------------------------------

    def undo_action(
        self,
        merchant_id: uuid.UUID,
        draft_id: uuid.UUID,
        payload: UndoActionRequest,
    ) -> ActionDraftResponse:
        merchant, proposal, supplier, item = self._load_bundle(merchant_id, draft_id)

        if proposal.status != "SENT":
            raise ConflictError(
                message=(
                    f"Only eligible SENT simulated actions can be undone; current status is '{proposal.status}'."
                ),
                error_code="UNDO_NOT_ELIGIBLE",
            )

        now = _utcnow()
        if proposal.undo_deadline_at is not None and now > _ensure_utc(proposal.undo_deadline_at):
            self.repo.append_audit_log(
                merchant_id=merchant.id,
                actor="SAFETY_GATE",
                event_type="UNDO_REJECTED_WINDOW_EXPIRED",
                entity_type="REORDER_PROPOSAL",
                entity_id=proposal.id,
                before_state=_snapshot_proposal(proposal),
                after_state=_snapshot_proposal(proposal),
                summary=(
                    f"Rejected undo request by {payload.requested_by}: undo window expired at "
                    f"{_ensure_utc(proposal.undo_deadline_at).isoformat()}."
                ),
            )
            self.db.commit()
            raise ConflictError(
                message="Undo window has expired for this action.",
                error_code="UNDO_WINDOW_EXPIRED",
            )

        # Transition 1: SENT -> UNDO_REQUESTED
        self._assert_transition_allowed(proposal.status, "UNDO_REQUESTED")
        before_undo_req = _snapshot_proposal(proposal)
        proposal.status = "UNDO_REQUESTED"
        proposal.updated_at = now
        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="UNDO_REQUESTED",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before_undo_req,
            after_state=_snapshot_proposal(proposal),
            summary=(
                f"Undo requested by {payload.requested_by} for simulated ref "
                f"{proposal.simulated_dispatch_ref}. Reason: {payload.reason.strip()}"
            ),
        )

        # Compensating ledger reversal (preserves original reserve tx untouched)
        compensating_tx_id: Optional[uuid.UUID] = None
        if proposal.reserved_transaction_id is not None:
            comp_tx = Transaction(
                merchant_id=merchant.id,
                external_ref=f"SIM-UNDO-COMP-{proposal.id}-R{proposal.revision_number}",
                occurred_at=now,
                direction="INFLOW",
                entry_type="REVERSAL",
                channel="BANK_TRANSFER",
                category="REORDER_RESERVE",
                amount_inr=q2(proposal.total_cost_inr),
                counterparty=supplier.name,
                notes=(
                    f"COMPENSATING UNDO REVERSAL for simulated dispatch {proposal.simulated_dispatch_ref}. "
                    f"Reason: {payload.reason.strip()}"
                ),
                is_verified=True,
                source="REORDER_RESERVE",
                source_classification="REORDER_RESERVE",
                confidence_level="CONFIRMED",
            )
            self.db.add(comp_tx)
            self.db.flush()
            compensating_tx_id = comp_tx.id

        # Transition 2: UNDO_REQUESTED -> UNDONE + compensating AuditLog event (NEVER deletes history)
        self._assert_transition_allowed(proposal.status, "UNDONE")
        before_undone = _snapshot_proposal(proposal)
        proposal.status = "UNDONE"
        proposal.undone_at = now
        proposal.updated_at = now

        after_undone = _snapshot_proposal(proposal)
        after_undone["compensating_transaction_id"] = (
            str(compensating_tx_id) if compensating_tx_id else None
        )
        after_undone["undo_reason"] = payload.reason.strip()

        compensating_audit = self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="COMPENSATING_UNDO_COMPLETED",
            entity_type="REORDER_PROPOSAL",
            entity_id=proposal.id,
            before_state=before_undone,
            after_state=after_undone,
            summary=(
                f"Compensating undo completed for {proposal.simulated_dispatch_ref} "
                f"(historical audit records preserved intact). Reason: {payload.reason.strip()}"
            ),
        )
        proposal.compensating_event_id = compensating_audit.id

        trust = self.repo.get_trust_ladder(merchant.id)
        if trust is not None:
            trust.undone_orders_count += 1

        self.db.commit()
        self.db.refresh(proposal)
        return self._build_response(proposal, supplier, item)

    # -----------------------------------------------------------------------
    # 8. Retrieve Immutable Audit History
    # -----------------------------------------------------------------------

    def get_audit_history(
        self,
        *,
        merchant_id: uuid.UUID,
        draft_id: Optional[uuid.UUID] = None,
        limit: int = 100,
    ) -> AuditHistoryResponse:
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(f"Merchant {merchant_id} was not found.")
        if draft_id is not None:
            proposal = self.repo.get_proposal(merchant_id, draft_id)
            if proposal is None:
                raise NotFoundError(f"Action draft {draft_id} was not found for this merchant.")

        rows = self.repo.list_audit_logs(
            merchant_id=merchant.id, draft_id=draft_id, limit=limit
        )
        return AuditHistoryResponse(
            merchant_id=merchant.id,
            draft_id=draft_id,
            total_events=len(rows),
            events=[
                AuditLogItem(
                    id=row.id,
                    merchant_id=row.merchant_id,
                    actor=row.actor,
                    event_type=row.event_type,
                    entity_type=row.entity_type,
                    entity_id=row.entity_id,
                    before_state_json=row.before_state_json,
                    after_state_json=row.after_state_json,
                    summary=row.summary,
                    created_at=_ensure_utc(row.created_at),
                )
                for row in rows
            ],
        )

    # -----------------------------------------------------------------------
    # 9. Retrieve Live Supplier & Product Catalog (Zero Client-Side Math)
    # -----------------------------------------------------------------------

    def get_reorder_catalog(self, merchant_id: uuid.UUID) -> ReorderCatalogResponse:
        """Return merchant suppliers, inventory SKUs, deterministic reorder quantities, and spending limits."""
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(f"Merchant {merchant_id} was not found.")

        money_map = self.money_map_service.get_money_map(merchant.id, window_days=30)
        suppliers = self.repo.list_suppliers(merchant.id)
        supplier_by_id = {s.id: s for s in suppliers}
        items = self.repo.list_inventory_items(merchant.id)
        active_proposals = self.repo.list_proposals(merchant.id)

        pending_by_sku: dict[uuid.UUID, ReorderProposal] = {}
        for prop in active_proposals:
            if prop.status in ("DRAFT", "APPROVED", "EXECUTION_PENDING") and prop.inventory_item_id not in pending_by_sku:
                pending_by_sku[prop.inventory_item_id] = prop

        sku_count_by_supplier: dict[uuid.UUID, int] = {s.id: 0 for s in suppliers}
        low_count_by_supplier: dict[uuid.UUID, int] = {s.id: 0 for s in suppliers}
        catalog_items: list[CatalogSkuItem] = []

        max_order = q2(merchant.max_single_order_inr)

        for item in items:
            supplier = supplier_by_id.get(item.supplier_id)
            if supplier is None:
                continue

            is_low = item.current_stock <= item.reorder_point
            sku_count_by_supplier[supplier.id] = sku_count_by_supplier.get(supplier.id, 0) + 1
            if is_low:
                low_count_by_supplier[supplier.id] = low_count_by_supplier.get(supplier.id, 0) + 1

            daily_sales = q2(item.avg_daily_sales)
            lead_time = max(int(supplier.lead_time_days), 1)
            target_units = math.ceil(float(daily_sales) * (lead_time + TARGET_SAFETY_DAYS))
            suggested_qty = max(1, target_units - int(item.current_stock))
            unit_cost = q2(item.unit_cost_inr)
            suggested_total = q2(Decimal(suggested_qty) * unit_cost)
            limit_usage_pct = (
                q2((suggested_total / max_order) * Decimal("100.00"))
                if max_order > Decimal("0.00")
                else Decimal("100.00")
            )
            days_left = (
                q2(Decimal(item.current_stock) / daily_sales)
                if daily_sales > Decimal("0.00")
                else Decimal("99.00")
            )

            if is_low:
                reason = (
                    f"Stock ({item.current_stock} {item.unit_label}) is at/below reorder point "
                    f"({item.reorder_point}); ~{days_left} days left at {daily_sales}/day sales "
                    f"vs {lead_time}-day supplier lead time."
                )
            else:
                reason = (
                    f"Healthy stock ({item.current_stock} {item.unit_label}, ~{days_left} days cover). "
                    f"Suggested replenishment covers {lead_time + TARGET_SAFETY_DAYS} days of demand."
                )

            pending = pending_by_sku.get(item.id)
            catalog_items.append(
                CatalogSkuItem(
                    inventory_item_id=item.id,
                    sku_code=item.sku_code,
                    name=item.name,
                    unit_label=item.unit_label,
                    supplier_id=supplier.id,
                    supplier_name=supplier.name,
                    supplier_is_active=bool(supplier.is_active),
                    supplier_is_verified=bool(supplier.is_verified),
                    supplier_lead_time_days=lead_time,
                    current_stock=int(item.current_stock),
                    reorder_point=int(item.reorder_point),
                    is_low_stock=is_low,
                    avg_daily_sales=daily_sales,
                    unit_cost_inr=unit_cost,
                    suggested_quantity=suggested_qty,
                    suggested_order_total_inr=suggested_total,
                    spending_limit_usage_pct=limit_usage_pct,
                    within_spending_limit=suggested_total <= max_order,
                    recommendation_reason=reason,
                    has_active_pending_draft=pending is not None,
                    active_draft_id=pending.id if pending is not None else None,
                    active_draft_status=pending.status if pending is not None else None,
                )
            )

        supplier_items = [
            SupplierCatalogItem(
                id=s.id,
                name=s.name,
                phone=s.phone_masked,
                is_active=bool(s.is_active),
                is_verified=bool(s.is_verified),
                lead_time_days=max(int(s.lead_time_days), 1),
                sku_count=sku_count_by_supplier.get(s.id, 0),
                low_stock_count=low_count_by_supplier.get(s.id, 0),
            )
            for s in suppliers
        ]

        return ReorderCatalogResponse(
            merchant_id=merchant.id,
            store_name=merchant.store_name,
            max_single_order_inr=max_order,
            min_cash_buffer_inr=q2(merchant.min_cash_buffer_inr),
            available_net_cash_inr=q2(money_map.net_cash_movement_inr),
            data_coverage_pct=q2(money_map.data_coverage.overall_data_coverage_pct),
            suppliers=supplier_items,
            items=catalog_items,
        )

