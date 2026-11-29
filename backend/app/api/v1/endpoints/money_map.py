"""Version 1 API endpoints for Money Map Financial Intelligence and Smart Gap-Filling."""

from __future__ import annotations

from datetime import date
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.money_map import (
    GapListResponse,
    GapResolutionResponse,
    GapResponseRequest,
    MoneyMapResponse,
    TransactionCreateRequest,
    TransactionResponse,
)
from app.services.money_map_engine import MoneyMapService

router = APIRouter(prefix="/money-map", tags=["Money Map"])


def _resolve_merchant_id(merchant_id: uuid.UUID | None) -> uuid.UUID:
    """Use supplied merchant_id or fall back to the configured demo Kirana store UUID."""
    return merchant_id or uuid.UUID(get_settings().default_merchant_id)


@router.get(
    "",
    response_model=MoneyMapResponse,
    summary="Compute deterministic Money Map financial summary",
)
def get_money_map(
    window_days: int = Query(
        default=30,
        ge=7,
        le=90,
        description="Reporting window in days (e.g., 7, 14, 30, 60, or 90).",
    ),
    start_date: date | None = Query(
        default=None,
        description="Optional custom start date (YYYY-MM-DD). Must be paired with end_date.",
    ),
    end_date: date | None = Query(
        default=None,
        description="Optional custom end date (YYYY-MM-DD). Must be paired with start_date.",
    ),
    merchant_id: uuid.UUID | None = Query(
        default=None,
        description="Optional merchant UUID; defaults to seeded Sharma Kirana store.",
    ),
    db: Session = Depends(get_db),
) -> MoneyMapResponse:
    """Return all 12 deterministic Money Map metrics, Pandas summaries, WoW changes, and coverage."""
    service = MoneyMapService(db)
    return service.get_money_map(
        merchant_id=_resolve_merchant_id(merchant_id),
        window_days=window_days,
        start_date=start_date,
        end_date=end_date,
    )


@router.get(
    "/gaps",
    response_model=GapListResponse,
    summary="List Smart Gap-Filling questions and live data coverage",
)
def list_money_map_gaps(
    status_filter: Literal["OPEN", "RESOLVED", "DISMISSED", "ALL"] = Query(
        default="OPEN",
        alias="status",
        description="Filter gaps by status (OPEN, RESOLVED, DISMISSED, or ALL).",
    ),
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
) -> GapListResponse:
    """Detect missing cash entries, incomplete expenses, and uncategorized transactions."""
    service = MoneyMapService(db)
    return service.list_gaps(
        merchant_id=_resolve_merchant_id(merchant_id),
        status_filter=status_filter,
        window_days=window_days,
    )


@router.post(
    "/gaps/{gap_id}/respond",
    response_model=GapResolutionResponse,
    summary="Record merchant response to a Smart Gap-Filling question",
)
def respond_to_money_map_gap(
    gap_id: uuid.UUID,
    payload: GapResponseRequest,
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
) -> GapResolutionResponse:
    """Save the merchant's confirmation/estimate, update ledger, log audit trail, and recalculate coverage."""
    service = MoneyMapService(db)
    return service.respond_to_gap(
        merchant_id=_resolve_merchant_id(merchant_id),
        gap_id=gap_id,
        payload=payload,
        window_days=window_days,
    )


@router.patch(
    "/gaps/{gap_id}/response",
    response_model=GapResolutionResponse,
    summary="Edit a previously confirmed or estimated Smart Gap-Filling response",
)
def edit_money_map_gap_response(
    gap_id: uuid.UUID,
    payload: GapResponseRequest,
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
) -> GapResolutionResponse:
    """Update a merchant's previously submitted gap answer, log an audit entry, and recalculate Money Map."""
    service = MoneyMapService(db)
    return service.edit_gap_response(
        merchant_id=_resolve_merchant_id(merchant_id),
        gap_id=gap_id,
        payload=payload,
        window_days=window_days,
    )


@router.post(
    "/transactions",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a duplicate-safe financial transaction",
)
def create_money_map_transaction(
    payload: TransactionCreateRequest,
    merchant_id: uuid.UUID | None = Query(default=None),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    """Persist a validated transaction with explicit source/confidence while rejecting duplicate external_refs."""
    service = MoneyMapService(db)
    return service.record_transaction(
        merchant_id=_resolve_merchant_id(merchant_id),
        payload=payload,
    )
