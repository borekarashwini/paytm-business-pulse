"""Version 1 API endpoints for the Merchant Dashboard and Transaction Details."""

from __future__ import annotations

from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.dashboard import DashboardResponse
from app.schemas.money_map import TransactionResponse
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["Merchant Dashboard"])


def _resolve_merchant_id(merchant_id: Optional[uuid.UUID]) -> uuid.UUID:
    return merchant_id or uuid.UUID(get_settings().default_merchant_id)


@router.get(
    "",
    response_model=DashboardResponse,
    summary="Fetch complete deterministic Merchant Dashboard payload",
)
def get_merchant_dashboard(
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    """Return all dashboard KPIs, documented Business Health Score, charts, pending reorder, and recent activity."""
    service = DashboardService(db)
    return service.get_dashboard(
        merchant_id=_resolve_merchant_id(merchant_id),
        window_days=window_days,
    )


@router.get(
    "/transactions/{transaction_id}",
    response_model=TransactionResponse,
    summary="Fetch full verified details for a single business transaction",
)
def get_transaction_detail(
    transaction_id: uuid.UUID,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    """Return a merchant-scoped transaction record with source and confidence classifications."""
    service = DashboardService(db)
    return service.get_transaction_detail(
        merchant_id=_resolve_merchant_id(merchant_id),
        transaction_id=transaction_id,
    )
