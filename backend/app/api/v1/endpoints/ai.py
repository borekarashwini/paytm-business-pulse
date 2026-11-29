"""Version 1 API endpoints for the backend-only Google Gemini Language Layer.

STRICT BOUNDARY:
- Gemini is called ONLY inside the Python FastAPI backend (never from React Native).
- GEMINI_API_KEY is read ONLY from backend environment variables and never exposed.
- Every endpoint feeds strictly verified Python/Pandas/SQL metrics to Gemini, validates
  outputs via Pydantic v2 + safety guardrails, and degrades cleanly to deterministic
  bilingual (English / Hindi) fallbacks on timeout or upstream error.
"""

from __future__ import annotations

from typing import Optional
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.ai import (
    BusinessInsightRequest,
    BusinessInsightResponse,
    GapQuestionsAIResponse,
    GapQuestionsRequest,
    RecommendationSummaryAIResponse,
    RecommendationSummaryRequest,
    ReorderDraftAIResponse,
    ReorderDraftRequest,
    WhatWorkedAIResponse,
    WhatWorkedExplanationRequest,
)
from app.services.gemini_service import GeminiGatewayProtocol, GeminiLanguageService

router = APIRouter(prefix="/ai", tags=["Gemini AI Language Layer"])


def _resolve_merchant_id(merchant_id: Optional[uuid.UUID]) -> uuid.UUID:
    return merchant_id or uuid.UUID(get_settings().default_merchant_id)


def get_gemini_gateway() -> Optional[GeminiGatewayProtocol]:
    """Dependency hook allowing pytest to inject mocked Gemini gateways without network calls.

    Returns None in production so GeminiLanguageService uses OfficialGeminiGateway
    when GEMINI_API_KEY is configured, or deterministic fallback otherwise.
    """
    return None


@router.post(
    "/insights",
    response_model=BusinessInsightResponse,
    summary="Generate merchant-friendly business insight explanation from verified Money Map & statistics",
)
def post_business_insight(
    payload: BusinessInsightRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    gateway: Optional[GeminiGatewayProtocol] = Depends(get_gemini_gateway),
) -> BusinessInsightResponse:
    """Explain verified deterministic business metrics in English or Hindi."""
    service = GeminiLanguageService(db, gateway=gateway)
    return service.generate_business_insight(
        merchant_id=_resolve_merchant_id(merchant_id),
        language=payload.language,
        window_days=payload.window_days,
        focus=payload.focus,
    )


@router.post(
    "/gap-questions",
    response_model=GapQuestionsAIResponse,
    summary="Generate merchant-friendly Smart Gap-Filling questions from Python-detected gaps",
)
def post_gap_questions(
    payload: GapQuestionsRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    gateway: Optional[GeminiGatewayProtocol] = Depends(get_gemini_gateway),
) -> GapQuestionsAIResponse:
    """Rewrite open Python-detected DataGaps into clear English/Hindi merchant questions."""
    service = GeminiLanguageService(db, gateway=gateway)
    return service.generate_gap_questions(
        merchant_id=_resolve_merchant_id(merchant_id),
        language=payload.language,
        window_days=payload.window_days,
    )


@router.post(
    "/reorder-draft",
    response_model=ReorderDraftAIResponse,
    summary="Generate a supplier reorder draft message (language draft only; never approves orders)",
)
def post_reorder_draft(
    payload: ReorderDraftRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    gateway: Optional[GeminiGatewayProtocol] = Depends(get_gemini_gateway),
) -> ReorderDraftAIResponse:
    """Draft a supplier reorder message from deterministic inventory math (explicit approval required)."""
    service = GeminiLanguageService(db, gateway=gateway)
    return service.generate_supplier_reorder_draft(
        merchant_id=_resolve_merchant_id(merchant_id),
        inventory_item_id=payload.inventory_item_id,
        language=payload.language,
    )


@router.post(
    "/what-worked-explanation",
    response_model=WhatWorkedAIResponse,
    summary="Explain verified peer-controlled Difference-in-Differences ('What Worked?') outcomes",
)
def post_what_worked_explanation(
    payload: WhatWorkedExplanationRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    gateway: Optional[GeminiGatewayProtocol] = Depends(get_gemini_gateway),
) -> WhatWorkedAIResponse:
    """Explain verified DiD results while blocking unverified causal or significance claims."""
    service = GeminiLanguageService(db, gateway=gateway)
    return service.generate_what_worked_explanation(
        merchant_id=_resolve_merchant_id(merchant_id),
        language=payload.language,
        action_date=payload.action_date,
        baseline_days=payload.baseline_days,
        post_days=payload.post_days,
    )


@router.post(
    "/recommendation-summary",
    response_model=RecommendationSummaryAIResponse,
    summary="Generate a merchant-friendly executive summary and structured recommendation cards",
)
def post_recommendation_summary(
    payload: RecommendationSummaryRequest,
    merchant_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    gateway: Optional[GeminiGatewayProtocol] = Depends(get_gemini_gateway),
) -> RecommendationSummaryAIResponse:
    """Summarize verified Money Map, gap, low-stock, and What Worked? findings."""
    service = GeminiLanguageService(db, gateway=gateway)
    return service.generate_recommendation_summary(
        merchant_id=_resolve_merchant_id(merchant_id),
        language=payload.language,
        window_days=payload.window_days,
    )
