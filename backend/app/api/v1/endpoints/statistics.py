"""Version 1 API endpoints for Statistical Analysis and Peer-Controlled 'What Worked?'."""

from __future__ import annotations

from datetime import date
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.statistics import (
    StatisticalAnalysisResponse,
    StatisticalValidationSuiteResponse,
    WhatWorkedDiDResponse,
)
from app.services.statistics_engine import StatisticsService

router = APIRouter(prefix="/analytics", tags=["Statistical Analysis & What Worked?"])


def _resolve_merchant_id(merchant_id: Optional[uuid.UUID]) -> uuid.UUID:
    return merchant_id or uuid.UUID(get_settings().default_merchant_id)


@router.get(
    "/overview",
    response_model=StatisticalAnalysisResponse,
    summary="Compute weekday baselines, rolling averages, MAD anomalies, and supplier trends",
)
def get_statistical_overview(
    window_days: int = Query(
        default=35,
        ge=14,
        le=90,
        description="Number of historical days to analyze (14..90).",
    ),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> StatisticalAnalysisResponse:
    """Return deterministic Python/Pandas statistical baselines, anomalies, and weekly comparisons."""
    service = StatisticsService(db)
    return service.get_statistical_overview(
        merchant_id=_resolve_merchant_id(merchant_id),
        window_days=window_days,
    )


@router.get(
    "/what-worked",
    response_model=WhatWorkedDiDResponse,
    summary="Peer-controlled Difference-in-Differences outcome measurement ('What Worked?')",
)
def get_what_worked_did(
    action_date: Optional[date] = Query(
        default=None,
        description="Optional intervention/action start date (YYYY-MM-DD). Defaults to the most recent post_days window.",
    ),
    baseline_days: int = Query(
        default=14,
        ge=7,
        le=60,
        description="Baseline window length in days before action_date.",
    ),
    post_days: int = Query(
        default=14,
        ge=7,
        le=60,
        description="Post-action window length in days starting at action_date.",
    ),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> WhatWorkedDiDResponse:
    """Measure supplier spend per ₹100 change vs >=30 matched consented peers via DiD."""
    service = StatisticsService(db)
    return service.evaluate_what_worked(
        merchant_id=_resolve_merchant_id(merchant_id),
        action_date=action_date,
        baseline_days=baseline_days,
        post_days=post_days,
    )


@router.get(
    "/validation-checks",
    response_model=StatisticalValidationSuiteResponse,
    summary="Run deterministic planted-effect and placebo self-verification checks",
)
def get_validation_checks(
    db: Session = Depends(get_db),
) -> StatisticalValidationSuiteResponse:
    """Verify causal estimator accuracy on planted-effect and zero-effect placebo benchmarks."""
    service = StatisticsService(db)
    return service.run_validation_checks()
