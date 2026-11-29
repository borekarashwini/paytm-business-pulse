"""Version 1 API endpoints for the Paytm Business Pulse Action Agent & Safety Gate.

All supplier execution is strictly a hackathon simulation; no real order or payment is ever sent.
Every state transition and safety gate block creates an immutable AuditLog record.
"""

from __future__ import annotations

from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.action_agent import (
    ActionDraftListResponse,
    ActionDraftResponse,
    ActionStatus,
    ApproveDraftRequest,
    AuditHistoryResponse,
    CancelDraftRequest,
    CreateDraftRequest,
    EditDraftRequest,
    ReorderCatalogResponse,
    SimulateSupplierRequestPayload,
    UndoActionRequest,
)
from app.services.action_agent_service import ActionAgentService

router = APIRouter(prefix="/actions", tags=["Action Agent & Safety Gate"])


def _resolve_merchant_id(merchant_id: Optional[uuid.UUID]) -> uuid.UUID:
    return merchant_id or uuid.UUID(get_settings().default_merchant_id)


@router.get(
    "/catalog",
    response_model=ReorderCatalogResponse,
    summary="List merchant suppliers, inventory SKUs, deterministic suggested quantities, and spending limits",
)
def get_reorder_catalog(
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ReorderCatalogResponse:
    """Return live PostgreSQL suppliers, products, backend-computed order totals, and spending limits."""
    service = ActionAgentService(db)
    return service.get_reorder_catalog(_resolve_merchant_id(merchant_id))


@router.post(
    "/drafts",
    response_model=ActionDraftResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a safety-gated supplier reorder draft from verified inventory & Money Map data",
)
def create_action_draft(
    payload: CreateDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Create a DRAFT supplier reorder proposal evaluated by the deterministic rule-based Safety Gate."""
    service = ActionAgentService(db)
    return service.create_draft(_resolve_merchant_id(merchant_id), payload)


@router.get(
    "/drafts",
    response_model=ActionDraftListResponse,
    summary="List supplier reorder drafts for a merchant",
)
def list_action_drafts(
    status_filter: Optional[ActionStatus] = Query(
        default=None,
        alias="status",
        description="Optional filter by canonical Action Agent state.",
    ),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftListResponse:
    """Return all reorder drafts for the merchant, optionally filtered by state."""
    service = ActionAgentService(db)
    return service.list_drafts(_resolve_merchant_id(merchant_id), status_filter=status_filter)


@router.get(
    "/drafts/{draft_id}",
    response_model=ActionDraftResponse,
    summary="Retrieve a single supplier reorder draft with Safety Gate check results",
)
def get_action_draft(
    draft_id: uuid.UUID,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Retrieve a merchant-scoped reorder draft by ID."""
    service = ActionAgentService(db)
    return service.get_draft(_resolve_merchant_id(merchant_id), draft_id)


@router.patch(
    "/drafts/{draft_id}",
    response_model=ActionDraftResponse,
    summary="Edit a draft (editing an APPROVED draft revokes approval and requires renewed approval)",
)
def edit_action_draft(
    draft_id: uuid.UUID,
    payload: EditDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Update draft quantity, price, or notes; resets APPROVED drafts back to DRAFT."""
    service = ActionAgentService(db)
    return service.edit_draft(_resolve_merchant_id(merchant_id), draft_id, payload)


@router.post(
    "/drafts/{draft_id}/approve",
    response_model=ActionDraftResponse,
    summary="Explicitly approve a DRAFT after deterministic Safety Gate validation",
)
def approve_action_draft(
    draft_id: uuid.UUID,
    payload: ApproveDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Record explicit merchant approval and transition DRAFT -> APPROVED."""
    service = ActionAgentService(db)
    return service.approve_draft(_resolve_merchant_id(merchant_id), draft_id, payload)


@router.post(
    "/drafts/{draft_id}/cancel",
    response_model=ActionDraftResponse,
    summary="Cancel an unsent DRAFT, APPROVED, or FAILED action",
)
def cancel_action_draft(
    draft_id: uuid.UUID,
    payload: CancelDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Transition an eligible unsent action to CANCELLED with an audit record."""
    service = ActionAgentService(db)
    return service.cancel_draft(_resolve_merchant_id(merchant_id), draft_id, payload)


@router.post(
    "/drafts/{draft_id}/simulate-send",
    response_model=ActionDraftResponse,
    summary="Simulate sending an explicitly APPROVED supplier request (hackathon simulation only)",
)
def simulate_supplier_request(
    draft_id: uuid.UUID,
    payload: SimulateSupplierRequestPayload,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Execute simulated supplier dispatch (strictly blocks any unapproved draft)."""
    service = ActionAgentService(db)
    return service.simulate_supplier_request(_resolve_merchant_id(merchant_id), draft_id, payload)


@router.post(
    "/drafts/{draft_id}/undo",
    response_model=ActionDraftResponse,
    summary="Undo an eligible SENT simulated action via compensating event (preserves audit history)",
)
def undo_action_draft(
    draft_id: uuid.UUID,
    payload: UndoActionRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    """Transition SENT -> UNDO_REQUESTED -> UNDONE using an immutable compensating event."""
    service = ActionAgentService(db)
    return service.undo_action(_resolve_merchant_id(merchant_id), draft_id, payload)


@router.get(
    "/drafts/{draft_id}/audit-history",
    response_model=AuditHistoryResponse,
    summary="Retrieve chronological immutable audit history for a specific draft",
)
def get_draft_audit_history(
    draft_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> AuditHistoryResponse:
    """Return append-only audit records for one supplier reorder draft."""
    service = ActionAgentService(db)
    return service.get_audit_history(
        merchant_id=_resolve_merchant_id(merchant_id),
        draft_id=draft_id,
        limit=limit,
    )


@router.get(
    "/audit-history",
    response_model=AuditHistoryResponse,
    summary="Retrieve chronological immutable audit history for the merchant",
)
def get_merchant_audit_history(
    limit: int = Query(default=100, ge=1, le=500),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> AuditHistoryResponse:
    """Return append-only audit history across all merchant Action Agent events."""
    service = ActionAgentService(db)
    return service.get_audit_history(
        merchant_id=_resolve_merchant_id(merchant_id),
        draft_id=None,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# Mobile REST Route Aliases (thin delegates — identical ActionAgentService logic)
# Placed after static routes (/catalog, /drafts, /audit-history) to avoid path collisions.
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=ActionDraftListResponse,
    summary="List supplier reorder actions for a merchant",
)
def list_actions_alias(
    status_filter: Optional[ActionStatus] = Query(default=None, alias="status"),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftListResponse:
    return list_action_drafts(status_filter=status_filter, merchant_id=merchant_id, db=db)


@router.get(
    "/{draft_id}",
    response_model=ActionDraftResponse,
    summary="Retrieve a single supplier reorder action with Safety Gate results",
)
def get_action_alias(
    draft_id: uuid.UUID,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    return get_action_draft(draft_id=draft_id, merchant_id=merchant_id, db=db)


@router.patch(
    "/{draft_id}",
    response_model=ActionDraftResponse,
    summary="Edit a supplier reorder action (recalculates on backend and revokes prior approval)",
)
def edit_action_alias(
    draft_id: uuid.UUID,
    payload: EditDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    return edit_action_draft(draft_id=draft_id, payload=payload, merchant_id=merchant_id, db=db)


@router.post(
    "/{draft_id}/approve",
    response_model=ActionDraftResponse,
    summary="Explicitly approve a supplier reorder action after Safety Gate validation",
)
def approve_action_alias(
    draft_id: uuid.UUID,
    payload: ApproveDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    return approve_action_draft(draft_id=draft_id, payload=payload, merchant_id=merchant_id, db=db)


@router.post(
    "/{draft_id}/cancel",
    response_model=ActionDraftResponse,
    summary="Cancel an eligible unsent supplier reorder action",
)
def cancel_action_alias(
    draft_id: uuid.UUID,
    payload: CancelDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    return cancel_action_draft(draft_id=draft_id, payload=payload, merchant_id=merchant_id, db=db)


@router.post(
    "/{draft_id}/execute",
    response_model=ActionDraftResponse,
    summary="Execute simulated supplier dispatch for an explicitly APPROVED action",
)
def execute_action_alias(
    draft_id: uuid.UUID,
    payload: SimulateSupplierRequestPayload,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    return simulate_supplier_request(draft_id=draft_id, payload=payload, merchant_id=merchant_id, db=db)


@router.post(
    "/{draft_id}/undo",
    response_model=ActionDraftResponse,
    summary="Undo an eligible SENT simulated action via compensating audit event",
)
def undo_action_alias(
    draft_id: uuid.UUID,
    payload: UndoActionRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> ActionDraftResponse:
    return undo_action_draft(draft_id=draft_id, payload=payload, merchant_id=merchant_id, db=db)


@router.get(
    "/{draft_id}/audit",
    response_model=AuditHistoryResponse,
    summary="Retrieve chronological immutable audit trail for a specific action",
)
def get_action_audit_alias(
    draft_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> AuditHistoryResponse:
    return get_draft_audit_history(draft_id=draft_id, limit=limit, merchant_id=merchant_id, db=db)
