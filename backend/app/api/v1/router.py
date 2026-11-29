"""Versioned /api/v1 router assembling all domain endpoints."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.v1.endpoints import actions, ai, dashboard, health, merchants, money_map, statistics
from app.db.session import get_db
from app.schemas.ai import BusinessInsightRequest, BusinessInsightResponse, LanguageCode
from app.schemas.money_map import GapListResponse, GapResolutionResponse, GapResponseRequest
from app.schemas.statistics import WhatWorkedDiDResponse
from app.services.gemini_service import GeminiGatewayProtocol

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(merchants.router)
api_v1_router.include_router(dashboard.router)
api_v1_router.include_router(money_map.router)
api_v1_router.include_router(statistics.router)
api_v1_router.include_router(ai.router)
api_v1_router.include_router(actions.router)


# ---------------------------------------------------------------------------
# Thin Mobile Integration Aliases (reuse exact existing handlers & services)
# ---------------------------------------------------------------------------


@api_v1_router.get(
    "/coverage",
    response_model=GapListResponse,
    tags=["Money Map"],
    summary="Retrieve live Data Coverage metrics and Smart Gap-Filling prompts",
)
def get_coverage_alias(
    status_filter: Literal["OPEN", "RESOLVED", "DISMISSED", "ALL"] = Query(
        default="OPEN",
        alias="status",
    ),
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> GapListResponse:
    return money_map.list_money_map_gaps(
        status_filter=status_filter,
        window_days=window_days,
        merchant_id=merchant_id,
        db=db,
    )


@api_v1_router.post(
    "/gap-prompts/{gap_id}/confirm",
    response_model=GapResolutionResponse,
    tags=["Money Map"],
    summary="Confirm or record merchant response for a Smart Gap-Filling prompt",
)
def confirm_gap_prompt_alias(
    gap_id: uuid.UUID,
    payload: GapResponseRequest,
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> GapResolutionResponse:
    return money_map.respond_to_money_map_gap(
        gap_id=gap_id,
        payload=payload,
        window_days=window_days,
        merchant_id=merchant_id,
        db=db,
    )


@api_v1_router.get(
    "/insights",
    response_model=BusinessInsightResponse,
    tags=["Gemini AI Language Layer"],
    summary="Retrieve verified business insight narrative in English or Hindi",
)
def get_insights_alias(
    language: LanguageCode = Query(default="en"),
    focus: Literal["OVERALL", "CASHFLOW", "SUPPLIER_SPEND", "DATA_GAPS"] = Query(default="OVERALL"),
    window_days: int = Query(default=30, ge=7, le=90),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    gateway: Optional[GeminiGatewayProtocol] = Depends(ai.get_gemini_gateway),
) -> BusinessInsightResponse:
    payload = BusinessInsightRequest(
        language=language,
        focus=focus,
        window_days=window_days,
    )
    return ai.post_business_insight(
        payload=payload,
        merchant_id=merchant_id,
        db=db,
        gateway=gateway,
    )


@api_v1_router.get(
    "/what-worked",
    response_model=WhatWorkedDiDResponse,
    tags=["Statistical Analysis & What Worked?"],
    summary="Peer-controlled Difference-in-Differences outcome measurement ('What Worked?')",
)
def get_what_worked_alias(
    action_date: Optional[date] = Query(default=None),
    baseline_days: int = Query(default=14, ge=7, le=60),
    post_days: int = Query(default=14, ge=7, le=60),
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
) -> WhatWorkedDiDResponse:
    return statistics.get_what_worked_did(
        action_date=action_date,
        baseline_days=baseline_days,
        post_days=post_days,
        merchant_id=merchant_id,
        db=db,
    )
