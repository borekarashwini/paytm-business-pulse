"""Backend-only Google Gemini Language Generation Service for Paytm Business Pulse.

Uses the official `google-genai` Python SDK (`from google import genai`) and the
active `gemini-4-hydrogen` model.

STRICT ARCHITECTURAL BOUNDARIES:
- Gemini is EXCLUSIVELY a language generation layer (English & Hindi).
- Gemini NEVER calculates money, profit/loss, forecasts, or statistics.
- Gemini NEVER invents missing transaction values, decides safety permissions,
  approves supplier orders, or modifies database records.
- Every prompt receives ONLY pre-verified, deterministic JSON from Python/Pandas/SQL.
- Every output is validated with Pydantic v2 and deterministic post-generation
  guardrails (causal honesty, verified figure binding, uncertainty disclosure),
  with timeouts and safe bilingual fallbacks on any error.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import math
import re
from typing import Any, Optional, Protocol, TypeVar
import uuid

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.models.entities import InventoryItem, Merchant, Supplier
from app.schemas.ai import (
    BusinessInsightResponse,
    DataCoverageStatusSummary,
    GapQuestionsAIResponse,
    GeminiGapQuestionsPayload,
    GeminiRecommendationPayload,
    GeminiRecommendationSummaryPayload,
    GeminiReorderDraftPayload,
    GeneratedGapQuestion,
    LanguageCode,
    RecommendationSummaryAIResponse,
    ReorderDraftAIResponse,
    StructuredRecommendation,
    VerifiedFigure,
    WhatWorkedAIResponse,
)
from app.schemas.money_map import DataCoverageMetrics, GapListResponse, MoneyMapResponse
from app.schemas.statistics import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    StatisticalAnalysisResponse,
    WhatWorkedDiDResponse,
)
from app.services.money_map_engine import MoneyMapService, q2
from app.services.statistics_engine import StatisticsService

logger = get_logger("paytm_business_pulse.gemini")

SchemaT = TypeVar("SchemaT", bound=BaseModel)

# Phrases that must NEVER appear when causal_improvement_established is False
PROHIBITED_CAUSAL_CLAIM_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bstatistically significant\b", re.IGNORECASE),
    re.compile(r"\bproven improvement\b", re.IGNORECASE),
    re.compile(r"\bdefinitely improved\b", re.IGNORECASE),
    re.compile(r"\bcausally proved\b", re.IGNORECASE),
    re.compile(r"\bconfirmed causal gain\b", re.IGNORECASE),
    re.compile(r"\bguaranteed savings\b", re.IGNORECASE),
)

# Phrases that must NEVER appear in reorder drafts (Gemini cannot approve orders)
PROHIBITED_APPROVAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\border has been approved\b", re.IGNORECASE),
    re.compile(r"\bautomatically approved\b", re.IGNORECASE),
    re.compile(r"\border already placed\b", re.IGNORECASE),
    re.compile(r"\bpayment sent to supplier\b", re.IGNORECASE),
)

SYSTEM_INSTRUCTION_BASE = """You are the language-only assistant for Paytm Business Pulse, helping Indian neighborhood Kirana merchants understand verified business analytics.

STRICT NON-NEGOTIABLE RULES:
1. You are a LANGUAGE LAYER ONLY. Never perform arithmetic, never estimate or invent rupee figures, never calculate profit/loss, and never change any number provided in VERIFIED_FACTS.
2. Only cite exact numbers that appear verbatim in VERIFIED_FACTS.
3. Never assume missing cash is ₹0. If data coverage is below 100% or data is missing, explicitly communicate uncertainty.
4. Never claim statistical significance or causal improvement unless VERIFIED_FACTS explicitly shows causal_improvement_established = true. If false, clearly state: "Not enough data to establish an improvement."
5. Never approve supplier orders, never claim an order was sent/approved, and never decide safety permissions. Always remind the merchant that explicit approval is required.
6. Return valid JSON strictly matching the requested schema. Keep prose clear, concise, practical, and easy for a busy shop owner to read."""


class GeminiGatewayProtocol(Protocol):
    """Protocol allowing clean mocking of Gemini SDK calls inside pytest."""

    def generate_structured_json(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[SchemaT],
        timeout_seconds: float,
    ) -> str:
        """Execute a Gemini call and return raw JSON text."""


class OfficialGeminiGateway:
    """Production gateway using the official google-genai Python SDK (backend-only)."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def generate_structured_json(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[SchemaT],
        timeout_seconds: float,
    ) -> str:
        timeout_ms = int(timeout_seconds * 1000)
        client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

        # Do NOT pass deprecated sampling parameters (temperature/top_p/top_k) to gemini-4-hydrogen
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
        )

        def _call_sdk() -> str:
            response = client.models.generate_content(
                model=model,
                contents=user_prompt,
                config=config,
            )
            return (response.text or "").strip()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_call_sdk)
            try:
                return future.result(timeout=timeout_seconds)
            except FutureTimeoutError as exc:
                raise TimeoutError(
                    f"Gemini API call exceeded {timeout_seconds}s timeout."
                ) from exc


def build_data_coverage_status(
    coverage: DataCoverageMetrics, language: LanguageCode = "en"
) -> DataCoverageStatusSummary:
    """Convert deterministic DataCoverageMetrics into an explicit coverage + uncertainty summary."""
    overall = coverage.overall_data_coverage_pct
    if coverage.total_operating_days == 0:
        status_label = "INSUFFICIENT_DATA"
        notice = (
            "No operating days are recorded in this window; insights cannot be confirmed yet."
            if language == "en"
            else "इस अवधि में कोई लेन-देन दर्ज नहीं है; अभी पक्के निष्कर्ष नहीं निकाले जा सकते।"
        )
    elif overall >= Decimal("99.50") and coverage.missing_cash_days == 0 and coverage.open_gaps_count == 0:
        status_label = "COMPLETE"
        notice = (
            "All operating days and expense categories are verified for this reporting window."
            if language == "en"
            else "इस अवधि के सभी कार्य दिवसों और खर्च श्रेणियों का डेटा सत्यापित है।"
        )
    else:
        status_label = "PARTIAL_WITH_GAPS"
        notice = (
            f"Data coverage is {overall}% ({coverage.missing_cash_days} missing cash day(s), "
            f"{coverage.open_gaps_count} open gap(s)). Missing cash is never assumed ₹0; "
            "actual net cash movement may change once open gaps are confirmed."
            if language == "en"
            else f"डेटा कवरेज {overall}% है ({coverage.missing_cash_days} दिन का कैश दर्ज नहीं है, "
            f"{coverage.open_gaps_count} खुले गैप हैं)। छूटे हुए कैश को कभी ₹0 नहीं माना जाता; "
            "गैप भरने के बाद कुल कैश मूवमेंट बदल सकता है।"
        )

    return DataCoverageStatusSummary(
        overall_data_coverage_pct=overall,
        cash_day_coverage_pct=coverage.cash_day_coverage_pct,
        missing_cash_days=coverage.missing_cash_days,
        open_gaps_count=coverage.open_gaps_count,
        status_label=status_label,  # type: ignore[arg-type]
        uncertainty_notice=notice,
    )


def _language_directive(language: LanguageCode) -> str:
    if language == "hi":
        return (
            "Respond in clear, natural Hindi (Devanagari script) suitable for an Indian Kirana shop owner. "
            "Keep exact INR symbols (₹) and exact numeric figures unchanged."
        )
    return (
        "Respond in clear, plain English using Indian retail terms and exact INR (₹) figures."
    )


def _contains_prohibited_pattern(text: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(pattern.search(text) for pattern in patterns)


# Extracts INR monetary claims such as "₹9,99,999", "₹45.50", "Rs. 5000", "INR 1,200.00"
_RUPEE_CLAIM_PATTERN = re.compile(
    r"(?:₹|Rs\.?\s*|INR\s*)([+-]?\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)

# Reference denominators/guardrail figures explicitly permitted in explanations:
# - ₹0.00 (for "missing cash is never assumed ₹0" and 95% CI zero-crossing notes)
# - ₹100.00 (for the standard "per ₹100 collected" metric denominator)
_ALLOWED_REFERENCE_RUPEE_VALUES: frozenset[Decimal] = frozenset(
    {Decimal("0.00"), Decimal("100.00")}
)


def _collect_verified_numbers(obj: Any, acc: set[Decimal]) -> None:
    """Recursively collect every verified numeric value from VERIFIED_FACTS."""
    if obj is None or isinstance(obj, bool):
        return
    if isinstance(obj, (int, float, Decimal)):
        val = q2(Decimal(str(obj)))
        acc.add(val)
        acc.add(abs(val))
        return
    if isinstance(obj, str):
        cleaned = obj.strip().replace(",", "")
        if cleaned:
            try:
                val = q2(Decimal(cleaned))
                acc.add(val)
                acc.add(abs(val))
            except InvalidOperation:
                pass
        # Also pick up any verified rupee numbers embedded inside verified verdict strings
        for match in _RUPEE_CLAIM_PATTERN.finditer(obj):
            raw = match.group(1).replace(",", "")
            try:
                val = q2(Decimal(raw))
                acc.add(val)
                acc.add(abs(val))
            except InvalidOperation:
                pass
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_verified_numbers(v, acc)
        return
    if isinstance(obj, (list, tuple, set)):
        for item in obj:
            _collect_verified_numbers(item, acc)


def _find_unsupported_rupee_claims(
    text: str, verified_facts: dict[str, Any]
) -> list[str]:
    """Return any rupee monetary figures in Gemini prose not grounded in VERIFIED_FACTS.

    Protects merchants against AI-invented rupee totals, savings, or prices.
    """
    allowed: set[Decimal] = set(_ALLOWED_REFERENCE_RUPEE_VALUES)
    _collect_verified_numbers(verified_facts, allowed)

    unsupported: list[str] = []
    for match in _RUPEE_CLAIM_PATTERN.finditer(text):
        raw_token = match.group(0).strip()
        num_str = match.group(1).replace(",", "")
        try:
            claimed = q2(Decimal(num_str))
        except InvalidOperation:
            unsupported.append(raw_token)
            continue
        if claimed not in allowed and abs(claimed) not in allowed:
            unsupported.append(raw_token)
    return unsupported


def _dedupe_limitations(base: list[str], extra: list[str]) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for item in [*base, *extra]:
        cleaned = (item or "").strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            merged.append(cleaned)
    return merged


class GeminiLanguageService:
    """Orchestrates all 5 language-only Gemini capabilities with strict Pydantic validation & fallbacks."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Optional[Settings] = None,
        gateway: Optional[GeminiGatewayProtocol] = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.money_map_service = MoneyMapService(db)
        self.statistics_service = StatisticsService(db)
        self._gateway = gateway

    def _get_gateway(self) -> Optional[GeminiGatewayProtocol]:
        if self._gateway is not None:
            return self._gateway
        if not self.settings.is_gemini_configured:
            return None
        return OfficialGeminiGateway(api_key=self.settings.gemini_api_key)

    def _invoke_gemini_validated(
        self,
        *,
        user_prompt: str,
        response_schema: type[SchemaT],
        language: LanguageCode,
    ) -> tuple[Optional[SchemaT], Optional[str]]:
        """Call Gemini with timeout, bounded retry, and Pydantic validation.

        Returns (validated_model, fallback_reason). Never raises raw SDK errors.
        """
        gateway = self._get_gateway()
        if gateway is None:
            return None, "GEMINI_API_KEY is not configured; using deterministic language fallback."

        system_instruction = f"{SYSTEM_INSTRUCTION_BASE}\n\nLANGUAGE REQUIREMENT:\n{_language_directive(language)}"
        attempts = max(1, self.settings.gemini_max_retries + 1)
        last_error_reason = "Gemini call failed."

        for attempt in range(1, attempts + 1):
            try:
                raw_json = gateway.generate_structured_json(
                    model=self.settings.gemini_model,
                    system_instruction=system_instruction,
                    user_prompt=user_prompt,
                    response_schema=response_schema,
                    timeout_seconds=self.settings.gemini_timeout_seconds,
                )
                if not raw_json:
                    last_error_reason = "Gemini returned an empty response."
                    continue

                parsed = response_schema.model_validate_json(raw_json)
                return parsed, None
            except TimeoutError:
                last_error_reason = (
                    f"Gemini timed out after {self.settings.gemini_timeout_seconds}s; "
                    "served verified deterministic fallback."
                )
                logger.warning(
                    "Gemini request timed out",
                    extra={"attempt": attempt, "model": self.settings.gemini_model},
                )
            except (ValidationError, json.JSONDecodeError) as exc:
                last_error_reason = (
                    f"Gemini output failed Pydantic schema validation ({exc.__class__.__name__}); "
                    "served verified deterministic fallback."
                )
                logger.warning(
                    "Gemini schema validation failed",
                    extra={"attempt": attempt, "exception_type": exc.__class__.__name__},
                )
                break
            except Exception as exc:
                last_error_reason = (
                    f"Gemini upstream error ({exc.__class__.__name__}); "
                    "served verified deterministic fallback."
                )
                logger.error(
                    "Gemini upstream call failed",
                    extra={"attempt": attempt, "exception_type": exc.__class__.__name__},
                )

        return None, last_error_reason

    # -----------------------------------------------------------------------
    # Capability 1: Business Insight Explanations
    # -----------------------------------------------------------------------

    def generate_business_insight(
        self,
        *,
        merchant_id: uuid.UUID,
        language: LanguageCode = "en",
        window_days: int = 30,
        focus: str = "OVERALL",
    ) -> BusinessInsightResponse:
        """Explain deterministic Money Map + statistical findings without any AI arithmetic."""
        mm: MoneyMapResponse = self.money_map_service.get_money_map(merchant_id, window_days=window_days)
        stats: StatisticalAnalysisResponse = self.statistics_service.get_statistical_overview(
            merchant_id, window_days=max(window_days, 14)
        )
        coverage_status = build_data_coverage_status(mm.data_coverage, language=language)

        verified_figures = [
            VerifiedFigure(
                label="Total Net Collections",
                value=f"₹{mm.total_collections_inr:,.2f}",
                source_classification="MONEY_MAP_DETERMINISTIC",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Paytm UPI Collections",
                value=f"₹{mm.paytm_upi_collections_inr:,.2f}",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Supplier Spend per ₹100 Collected",
                value=(
                    f"₹{mm.supplier_spend_per_100_inr:,.2f}"
                    if mm.supplier_spend_per_100_inr is not None
                    else "Unavailable (no collections)"
                ),
                source_classification="MONEY_MAP_DETERMINISTIC",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Net Cash Movement",
                value=f"₹{mm.net_cash_movement_inr:,.2f}",
                source_classification="MONEY_MAP_DETERMINISTIC",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Data Coverage",
                value=f"{mm.data_coverage.overall_data_coverage_pct}%",
                source_classification="SMART_GAP_FILLING",
                confidence_level="CONFIRMED",
            ),
        ]

        base_limitations = [coverage_status.uncertainty_notice]
        if mm.actual_vs_estimate.merchant_estimate_collections_inr > Decimal("0.00"):
            base_limitations.append(
                f"Includes ₹{mm.actual_vs_estimate.merchant_estimate_collections_inr:,.2f} in merchant-estimated cash records (distinct from confirmed actuals)."
            )

        verified_facts = {
            "store_name": mm.store_name,
            "focus": focus,
            "window_days": window_days,
            "total_collections_inr": str(mm.total_collections_inr),
            "paytm_upi_collections_inr": str(mm.paytm_upi_collections_inr),
            "other_upi_collections_inr": str(mm.other_upi_collections_inr),
            "cash_collections_inr": str(mm.cash_collections_inr),
            "supplier_expenditure_inr": str(mm.supplier_expenditure_inr),
            "operating_expenses_inr": str(mm.operating_expenses_inr),
            "net_cash_movement_inr": str(mm.net_cash_movement_inr),
            "supplier_spend_per_100_inr": (
                str(mm.supplier_spend_per_100_inr)
                if mm.supplier_spend_per_100_inr is not None
                else None
            ),
            "wow_collections_pct_change": (
                str(mm.week_over_week.total_collections.pct_change)
                if mm.week_over_week.total_collections.pct_change is not None
                else None
            ),
            "supplier_trend_direction": stats.supplier_trends.trend_direction,
            "mad_anomalies_detected": len(stats.anomalies),
            "missing_cash_days": mm.data_coverage.missing_cash_days,
            "open_gaps_count": mm.data_coverage.open_gaps_count,
            "overall_data_coverage_pct": str(mm.data_coverage.overall_data_coverage_pct),
        }

        prompt = (
            "Generate a concise business insight explanation for the merchant based strictly on "
            f"VERIFIED_FACTS below.\n\nVERIFIED_FACTS:\n{json.dumps(verified_facts, indent=2)}"
        )

        parsed, fallback_reason = self._invoke_gemini_validated(
            user_prompt=prompt,
            response_schema=GeminiRecommendationPayload,
            language=language,
        )

        if parsed is not None:
            combined_insight_text = " ".join(
                [
                    parsed.title,
                    parsed.explanation,
                    parsed.recommendation,
                    parsed.potential_benefit,
                    *parsed.additional_limitations,
                ]
            )
            unsupported = _find_unsupported_rupee_claims(combined_insight_text, verified_facts)
            if unsupported:
                logger.warning(
                    "Rejected unsupported monetary claim in business insight",
                    extra={"unsupported_claims": unsupported},
                )
                parsed = None
                fallback_reason = (
                    f"Unsupported numerical claim guardrail rejected unverified monetary figure(s) "
                    f"({', '.join(unsupported)}); served verified deterministic fallback."
                )

        if parsed is not None:
            card = StructuredRecommendation(
                title=parsed.title,
                explanation=parsed.explanation,
                supporting_verified_figures=verified_figures,
                recommendation=parsed.recommendation,
                potential_benefit=parsed.potential_benefit,
                relevant_limitations=_dedupe_limitations(
                    base_limitations, parsed.additional_limitations
                ),
                data_coverage_status=coverage_status,
            )
            fallback_used = False
        else:
            fallback_used = True
            card = self._fallback_business_insight(
                mm=mm,
                stats=stats,
                verified_figures=verified_figures,
                base_limitations=base_limitations,
                coverage_status=coverage_status,
                language=language,
            )

        return BusinessInsightResponse(
            merchant_id=mm.merchant_id,
            language=language,
            focus=focus,
            generated_at_utc=datetime.now(timezone.utc),
            model_used=self.settings.gemini_model,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            uncertainty_communicated=bool(card.relevant_limitations),
            insight=card,
        )

    def _fallback_business_insight(
        self,
        *,
        mm: MoneyMapResponse,
        stats: StatisticalAnalysisResponse,
        verified_figures: list[VerifiedFigure],
        base_limitations: list[str],
        coverage_status: DataCoverageStatusSummary,
        language: LanguageCode,
    ) -> StructuredRecommendation:
        sup_100 = (
            f"₹{mm.supplier_spend_per_100_inr:,.2f}"
            if mm.supplier_spend_per_100_inr is not None
            else "unavailable"
        )
        if language == "hi":
            return StructuredRecommendation(
                title="दुकान की कैशफ़्लो और सप्लायर स्थिति",
                explanation=(
                    f"पिछले {mm.window_days} दिनों में कुल नेट कलेक्शन ₹{mm.total_collections_inr:,.2f} रहा, "
                    f"जिसमें Paytm UPI से ₹{mm.paytm_upi_collections_inr:,.2f} आए। हर ₹100 कलेक्शन पर "
                    f"सप्लायर खर्च {sup_100} और नेट कैश मूवमेंट ₹{mm.net_cash_movement_inr:,.2f} है।"
                ),
                recommendation=(
                    f"अभी {mm.data_coverage.open_gaps_count} खुले डेटा गैप पूरे करें ताकि आपकी मनी मैप रिपोर्ट 100% सटीक रहे।"
                ),
                potential_benefit="संपूर्ण कैश और खर्च रिकॉर्ड होने से सप्लायर ऑर्डर की सही योजना बनती है।",
                supporting_verified_figures=verified_figures,
                relevant_limitations=base_limitations,
                data_coverage_status=coverage_status,
            )
        return StructuredRecommendation(
            title="Verified Store Cashflow & Supplier Pulse",
            explanation=(
                f"Over the last {mm.window_days} days, total verified collections reached "
                f"₹{mm.total_collections_inr:,.2f} (Paytm UPI: ₹{mm.paytm_upi_collections_inr:,.2f}). "
                f"Supplier expenditure is {sup_100} per ₹100 collected, leaving a net cash movement "
                f"of ₹{mm.net_cash_movement_inr:,.2f} (trend: {stats.supplier_trends.trend_direction})."
            ),
            recommendation=(
                f"Confirm the {mm.data_coverage.open_gaps_count} open Smart Gap-Filling items before "
                "placing your next wholesale restock."
            ),
            potential_benefit="Complete cash and expense records prevent accidental working-capital shortfalls.",
            supporting_verified_figures=verified_figures,
            relevant_limitations=base_limitations,
            data_coverage_status=coverage_status,
        )

    # -----------------------------------------------------------------------
    # Capability 2: Smart Gap-Filling Question Generation
    # -----------------------------------------------------------------------

    def generate_gap_questions(
        self,
        *,
        merchant_id: uuid.UUID,
        language: LanguageCode = "en",
        window_days: int = 30,
    ) -> GapQuestionsAIResponse:
        """Turn Python-detected open DataGaps into clear merchant-friendly questions."""
        gap_list: GapListResponse = self.money_map_service.list_gaps(
            merchant_id, status_filter="OPEN", window_days=window_days
        )
        coverage_status = build_data_coverage_status(gap_list.data_coverage, language=language)

        if not gap_list.gaps:
            intro = (
                "Your records have no open data gaps in this window."
                if language == "en"
                else "इस अवधि में आपके रिकॉर्ड में कोई खुला डेटा गैप नहीं है।"
            )
            return GapQuestionsAIResponse(
                merchant_id=gap_list.merchant_id,
                language=language,
                generated_at_utc=datetime.now(timezone.utc),
                model_used=self.settings.gemini_model,
                fallback_used=False,
                intro_summary=intro,
                questions=[],
                data_coverage_status=coverage_status,
                uncertainty_notice=coverage_status.uncertainty_notice,
            )

        verified_facts = {
            "open_gaps_count": gap_list.open_count,
            "overall_data_coverage_pct": str(gap_list.data_coverage.overall_data_coverage_pct),
            "gaps": [
                {
                    "gap_id": str(g.id),
                    "gap_type": g.gap_type,
                    "reference_date": g.reference_date.isoformat(),
                    "suggested_amount_inr": str(g.suggested_amount_inr),
                    "suggested_category": g.suggested_category,
                    "prompt_summary": g.prompt_summary,
                }
                for g in gap_list.gaps
            ],
        }
        prompt = (
            "Rewrite each gap in VERIFIED_FACTS into a short, polite question for the merchant. "
            "Never assume missing cash is zero and never invent new rupee figures.\n\n"
            f"VERIFIED_FACTS:\n{json.dumps(verified_facts, indent=2)}"
        )

        parsed, fallback_reason = self._invoke_gemini_validated(
            user_prompt=prompt,
            response_schema=GeminiGapQuestionsPayload,
            language=language,
        )

        if parsed is not None:
            combined_gap_text = parsed.intro_summary + " " + " ".join(
                f"{q.friendly_question} {q.why_it_matters}" for q in parsed.questions
            )
            unsupported = _find_unsupported_rupee_claims(combined_gap_text, verified_facts)
            if unsupported:
                logger.warning(
                    "Rejected unsupported monetary claim in gap questions",
                    extra={"unsupported_claims": unsupported},
                )
                parsed = None
                fallback_reason = (
                    f"Unsupported numerical claim guardrail rejected unverified monetary figure(s) "
                    f"({', '.join(unsupported)}); served verified deterministic fallback."
                )

        draft_by_id = (
            {item.gap_id: item for item in parsed.questions} if parsed is not None else {}
        )
        questions: list[GeneratedGapQuestion] = []
        for gap in gap_list.gaps:
            draft = draft_by_id.get(str(gap.id))
            if draft is not None:
                friendly_q = draft.friendly_question
                why_text = draft.why_it_matters
            else:
                friendly_q = gap.question_text
                why_text = (
                    "Confirming this record improves your Money Map accuracy without assuming missing cash is ₹0."
                    if language == "en"
                    else "इस जानकारी की पुष्टि करने से आपकी मनी मैप रिपोर्ट सटीक बनती है।"
                )
            questions.append(
                GeneratedGapQuestion(
                    gap_id=gap.id,
                    gap_type=gap.gap_type,
                    reference_date=gap.reference_date,
                    verified_suggested_amount_inr=gap.suggested_amount_inr,
                    source_classification=gap.source_classification,
                    confidence_level=gap.confidence_level,
                    friendly_question=friendly_q,
                    why_it_matters=why_text,
                )
            )

        intro_summary = (
            parsed.intro_summary
            if parsed is not None
            else (
                f"We found {gap_list.open_count} open record gap(s) affecting your {gap_list.data_coverage.overall_data_coverage_pct}% data coverage."
                if language == "en"
                else f"आपके डेटा में {gap_list.open_count} खुले गैप मिले हैं (वर्तमान कवरेज {gap_list.data_coverage.overall_data_coverage_pct}%)।"
            )
        )

        return GapQuestionsAIResponse(
            merchant_id=gap_list.merchant_id,
            language=language,
            generated_at_utc=datetime.now(timezone.utc),
            model_used=self.settings.gemini_model,
            fallback_used=parsed is None,
            fallback_reason=fallback_reason,
            intro_summary=intro_summary,
            questions=questions,
            data_coverage_status=coverage_status,
            uncertainty_notice=coverage_status.uncertainty_notice,
        )

    # -----------------------------------------------------------------------
    # Capability 3: Supplier Reorder Draft Generation (NO Approval Authority)
    # -----------------------------------------------------------------------

    def generate_supplier_reorder_draft(
        self,
        *,
        merchant_id: uuid.UUID,
        inventory_item_id: Optional[uuid.UUID] = None,
        language: LanguageCode = "en",
    ) -> ReorderDraftAIResponse:
        """Draft supplier reorder text strictly from deterministic inventory math (never approves)."""
        mm = self.money_map_service.get_money_map(merchant_id, window_days=30)
        coverage_status = build_data_coverage_status(mm.data_coverage, language=language)

        merchant = self.db.get(Merchant, mm.merchant_id)
        if merchant is None:
            raise NotFoundError("Merchant not found.")

        if inventory_item_id is not None:
            item = self.db.scalar(
                select(InventoryItem).where(
                    InventoryItem.merchant_id == merchant.id,
                    InventoryItem.id == inventory_item_id,
                )
            )
        else:
            # Pick the most urgent low-stock SKU deterministically
            item = self.db.scalar(
                select(InventoryItem)
                .where(
                    InventoryItem.merchant_id == merchant.id,
                    InventoryItem.current_stock <= InventoryItem.reorder_point,
                )
                .order_by(InventoryItem.current_stock.asc())
                .limit(1)
            )

        if item is None:
            raise NotFoundError("No eligible inventory item found for reorder drafting.")

        supplier = self.db.get(Supplier, item.supplier_id)
        if supplier is None:
            raise NotFoundError("Supplier linked to inventory item was not found.")

        # 100% deterministic Python reorder math (target 5 days cover + supplier lead time)
        daily_sales = item.avg_daily_sales if item.avg_daily_sales > Decimal("0") else Decimal("1.00")
        days_of_cover = q2(Decimal(item.current_stock) / daily_sales)
        target_days = Decimal(supplier.lead_time_days + 5)
        target_units = math.ceil(float(daily_sales * target_days))
        recommended_qty = max(1, target_units - item.current_stock)
        total_cost_inr = q2(Decimal(recommended_qty) * item.unit_cost_inr)

        verified_figures = [
            VerifiedFigure(
                label="Current Stock",
                value=f"{item.current_stock} {item.unit_label}",
                source_classification="INVENTORY_LEDGER",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Days of Stock Cover",
                value=f"{days_of_cover} days",
                source_classification="DETERMINISTIC_PYTHON_ENGINE",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Deterministic Reorder Quantity",
                value=f"{recommended_qty} {item.unit_label}",
                source_classification="DETERMINISTIC_PYTHON_ENGINE",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Estimated Order Total",
                value=f"₹{total_cost_inr:,.2f} (@ ₹{item.unit_cost_inr:,.2f}/{item.unit_label})",
                source_classification="DETERMINISTIC_PYTHON_ENGINE",
                confidence_level="CONFIRMED",
            ),
        ]

        base_limitations = [
            "This is a DRAFT message only. Explicit merchant approval and Safety Gate verification are mandatory before contacting any supplier.",
            coverage_status.uncertainty_notice,
        ]
        if not supplier.is_verified:
            base_limitations.insert(
                0,
                f"WARNING: Supplier '{supplier.name}' is currently UNVERIFIED and will be blocked by the rule-based Safety Gate until verified.",
            )

        verified_facts = {
            "store_name": merchant.store_name,
            "sku_name": item.name,
            "unit_label": item.unit_label,
            "current_stock": item.current_stock,
            "reorder_point": item.reorder_point,
            "days_of_cover": str(days_of_cover),
            "recommended_qty": recommended_qty,
            "unit_cost_inr": str(item.unit_cost_inr),
            "total_cost_inr": str(total_cost_inr),
            "supplier_name": supplier.name,
            "supplier_is_verified": supplier.is_verified,
            "lead_time_days": supplier.lead_time_days,
            "requires_explicit_merchant_approval": True,
        }

        prompt = (
            "Draft a concise supplier reorder message and plain-language explanation strictly from "
            "VERIFIED_FACTS. You MUST state that this is a draft awaiting explicit merchant approval.\n\n"
            f"VERIFIED_FACTS:\n{json.dumps(verified_facts, indent=2)}"
        )

        parsed, fallback_reason = self._invoke_gemini_validated(
            user_prompt=prompt,
            response_schema=GeminiReorderDraftPayload,
            language=language,
        )

        # Post-generation approval authority & unsupported numerical claim guardrails
        if parsed is not None:
            combined_text = (
                f"{parsed.title} {parsed.explanation} {parsed.recommendation} "
                f"{parsed.potential_benefit} {parsed.supplier_message_draft} "
                + " ".join(parsed.additional_limitations)
            )
            if _contains_prohibited_pattern(combined_text, PROHIBITED_APPROVAL_PATTERNS):
                parsed = None
                fallback_reason = (
                    "Safety guard rejected Gemini text implying automatic order approval; "
                    "served safe deterministic draft."
                )
            else:
                unsupported = _find_unsupported_rupee_claims(combined_text, verified_facts)
                if unsupported:
                    logger.warning(
                        "Rejected unsupported monetary claim in reorder draft",
                        extra={"unsupported_claims": unsupported},
                    )
                    parsed = None
                    fallback_reason = (
                        f"Unsupported numerical claim guardrail rejected unverified monetary figure(s) "
                        f"({', '.join(unsupported)}); served verified deterministic fallback."
                    )

        if parsed is not None:
            supplier_msg = parsed.supplier_message_draft
            card = StructuredRecommendation(
                title=parsed.title,
                explanation=parsed.explanation,
                supporting_verified_figures=verified_figures,
                recommendation=parsed.recommendation,
                potential_benefit=parsed.potential_benefit,
                relevant_limitations=_dedupe_limitations(
                    base_limitations, parsed.additional_limitations
                ),
                data_coverage_status=coverage_status,
            )
            fallback_used = False
        else:
            fallback_used = True
            if language == "hi":
                supplier_msg = (
                    f"नमस्ते {supplier.name}, {merchant.store_name} की ओर से {item.name} "
                    f"के {recommended_qty} {item.unit_label} (अनुमानित राशि ₹{total_cost_inr:,.2f}) "
                    "के रीऑर्डर का ड्राफ्ट अनुरोध है। कृपया उपलब्धता की पुष्टि करें।"
                )
                card = StructuredRecommendation(
                    title=f"{item.name} रीऑर्डर ड्राफ्ट (स्वीकृति आवश्यक)",
                    explanation=(
                        f"{item.name} का वर्तमान स्टॉक {item.current_stock} {item.unit_label} है "
                        f"(लगभग {days_of_cover} दिन का कवर)। अगले स्टॉक चक्र के लिए {recommended_qty} "
                        f"{item.unit_label} (₹{total_cost_inr:,.2f}) का ड्राफ्ट तैयार किया गया है।"
                    ),
                    supporting_verified_figures=verified_figures,
                    recommendation="सप्लायर को भेजने से पहले मात्रा जांचें और स्वयं अनुमोदन (Approve) करें।",
                    potential_benefit="तेज़ी से बिकने वाले सामान को स्टॉकआउट से बचाता है।",
                    relevant_limitations=base_limitations,
                    data_coverage_status=coverage_status,
                )
            else:
                supplier_msg = (
                    f"Hello {supplier.name}, draft reorder request from {merchant.store_name}: "
                    f"{recommended_qty} {item.unit_label} of {item.name} "
                    f"(estimated ₹{total_cost_inr:,.2f} at ₹{item.unit_cost_inr:,.2f}/{item.unit_label}). "
                    "Please confirm stock availability and delivery slot."
                )
                card = StructuredRecommendation(
                    title=f"Reorder Draft: {item.name} (Approval Required)",
                    explanation=(
                        f"Current stock for {item.name} is {item.current_stock} {item.unit_label} "
                        f"({days_of_cover} days of cover vs {supplier.lead_time_days}-day supplier lead time). "
                        f"Deterministic planning suggests {recommended_qty} {item.unit_label} totaling ₹{total_cost_inr:,.2f}."
                    ),
                    supporting_verified_figures=verified_figures,
                    recommendation="Review quantity and Safety Gate checks, then explicitly Approve or Edit before sending.",
                    potential_benefit="Prevents lost daily counter sales while keeping order size aligned with verified sales velocity.",
                    relevant_limitations=base_limitations,
                    data_coverage_status=coverage_status,
                )

        return ReorderDraftAIResponse(
            merchant_id=merchant.id,
            inventory_item_id=item.id,
            sku_name=item.name,
            supplier_name=supplier.name,
            supplier_is_verified=supplier.is_verified,
            deterministic_recommended_qty=recommended_qty,
            unit_cost_inr=item.unit_cost_inr,
            deterministic_total_cost_inr=total_cost_inr,
            days_of_cover=days_of_cover,
            language=language,
            generated_at_utc=datetime.now(timezone.utc),
            model_used=self.settings.gemini_model,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            supplier_message_draft=supplier_msg,
            recommendation_card=card,
        )

    # -----------------------------------------------------------------------
    # Capability 4: "What Worked?" Result Explanations (Strict Causal Guard)
    # -----------------------------------------------------------------------

    def generate_what_worked_explanation(
        self,
        *,
        merchant_id: uuid.UUID,
        language: LanguageCode = "en",
        action_date: Optional[Any] = None,
        baseline_days: int = 14,
        post_days: int = 14,
    ) -> WhatWorkedAIResponse:
        """Explain verified Difference-in-Differences results without ever hallucinating causality."""
        did: WhatWorkedDiDResponse = self.statistics_service.evaluate_what_worked(
            merchant_id=merchant_id,
            action_date=action_date,
            baseline_days=baseline_days,
            post_days=post_days,
        )
        mm = self.money_map_service.get_money_map(merchant_id, window_days=30)
        coverage_status = build_data_coverage_status(mm.data_coverage, language=language)

        verified_figures = [
            VerifiedFigure(
                label="Merchant Baseline Supplier Spend / ₹100",
                value=(
                    f"₹{did.merchant_baseline_supplier_per_100:.2f}"
                    if did.merchant_baseline_supplier_per_100 is not None
                    else "Unavailable"
                ),
                source_classification="DETERMINISTIC_PYTHON_DID",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Merchant Post-Action Supplier Spend / ₹100",
                value=(
                    f"₹{did.merchant_post_supplier_per_100:.2f}"
                    if did.merchant_post_supplier_per_100 is not None
                    else "Unavailable"
                ),
                source_classification="DETERMINISTIC_PYTHON_DID",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Peer Group Change / ₹100",
                value=(
                    f"₹{did.peer_group_change_per_100:+.2f}"
                    if did.peer_group_change_per_100 is not None
                    else "Withheld (< 30 eligible peers)"
                ),
                source_classification="AGGREGATED_CONSENTED_PEERS",
                confidence_level=did.confidence_classification,
            ),
            VerifiedFigure(
                label="Estimated DiD Effect / ₹100",
                value=(
                    f"₹{did.estimated_did_effect_per_100:+.2f}"
                    if did.estimated_did_effect_per_100 is not None
                    else "Insufficient data"
                ),
                source_classification="DETERMINISTIC_PYTHON_DID",
                confidence_level=did.confidence_classification,
            ),
            VerifiedFigure(
                label="Eligible Consented Peer Sample Size",
                value=f"{did.sample_size.eligible_peer_count} peers (min {did.sample_size.min_peers_required})",
                source_classification="AGGREGATED_CONSENTED_PEERS",
                confidence_level="CONFIRMED",
            ),
        ]

        base_limitations = _dedupe_limitations(did.limitations, [coverage_status.uncertainty_notice])

        verified_facts = {
            "store_name": did.store_name,
            "merchant_baseline_supplier_per_100": (
                str(did.merchant_baseline_supplier_per_100)
                if did.merchant_baseline_supplier_per_100 is not None
                else None
            ),
            "merchant_post_supplier_per_100": (
                str(did.merchant_post_supplier_per_100)
                if did.merchant_post_supplier_per_100 is not None
                else None
            ),
            "peer_group_change_per_100": (
                str(did.peer_group_change_per_100)
                if did.peer_group_change_per_100 is not None
                else None
            ),
            "estimated_did_effect_per_100": (
                str(did.estimated_did_effect_per_100)
                if did.estimated_did_effect_per_100 is not None
                else None
            ),
            "confidence_interval_95": {
                "lower": (
                    str(did.confidence_interval.lower_bound_per_100)
                    if did.confidence_interval.lower_bound_per_100 is not None
                    else None
                ),
                "upper": (
                    str(did.confidence_interval.upper_bound_per_100)
                    if did.confidence_interval.upper_bound_per_100 is not None
                    else None
                ),
            },
            "confidence_classification": did.confidence_classification,
            "causal_improvement_established": did.causal_improvement_established,
            "verified_verdict_message": did.verdict_message,
            "eligible_peer_count": did.sample_size.eligible_peer_count,
            "limitations": base_limitations,
        }

        prompt = (
            "Explain the verified Difference-in-Differences outcome in VERIFIED_FACTS to the merchant. "
            "CRITICAL: If causal_improvement_established is false, you MUST NOT claim statistical "
            f"significance or a proven improvement, and you MUST clearly state '{INSUFFICIENT_EVIDENCE_MESSAGE}'.\n\n"
            f"VERIFIED_FACTS:\n{json.dumps(verified_facts, indent=2)}"
        )

        parsed, fallback_reason = self._invoke_gemini_validated(
            user_prompt=prompt,
            response_schema=GeminiRecommendationPayload,
            language=language,
        )

        causal_guard_passed = True
        if parsed is not None:
            combined = (
                f"{parsed.title} {parsed.explanation} {parsed.recommendation} "
                f"{parsed.potential_benefit} " + " ".join(parsed.additional_limitations)
            )
            if not did.causal_improvement_established and _contains_prohibited_pattern(
                combined, PROHIBITED_CAUSAL_CLAIM_PATTERNS
            ):
                causal_guard_passed = False
                parsed = None
                fallback_reason = (
                    "Causal honesty guardrail blocked unverified significance claim from Gemini; "
                    "served deterministic insufficient-evidence explanation."
                )
            else:
                unsupported = _find_unsupported_rupee_claims(combined, verified_facts)
                if unsupported:
                    logger.warning(
                        "Rejected unsupported monetary claim in What Worked explanation",
                        extra={"unsupported_claims": unsupported},
                    )
                    parsed = None
                    fallback_reason = (
                        f"Unsupported numerical claim guardrail rejected unverified monetary figure(s) "
                        f"({', '.join(unsupported)}); served verified deterministic fallback."
                    )

        if parsed is not None:
            explanation_text = parsed.explanation
            if not did.causal_improvement_established and INSUFFICIENT_EVIDENCE_MESSAGE.lower() not in explanation_text.lower():
                explanation_text = f"{INSUFFICIENT_EVIDENCE_MESSAGE} {explanation_text}"
            card = StructuredRecommendation(
                title=parsed.title,
                explanation=explanation_text,
                supporting_verified_figures=verified_figures,
                recommendation=parsed.recommendation,
                potential_benefit=parsed.potential_benefit,
                relevant_limitations=_dedupe_limitations(
                    base_limitations, parsed.additional_limitations
                ),
                data_coverage_status=coverage_status,
            )
            fallback_used = False
        else:
            fallback_used = True
            if did.causal_improvement_established:
                title = (
                    "Verified Peer-Controlled Improvement"
                    if language == "en"
                    else "पीयर-तुलना में सत्यापित सुधार"
                )
                explanation_text = did.verdict_message
                rec = (
                    "Maintain your current reorder cadence and monitor weekly supplier spend per ₹100."
                    if language == "en"
                    else "अपने वर्तमान रीऑर्डर तरीके को जारी रखें और साप्ताहिक सप्लायर खर्च पर नज़र रखें।"
                )
                benefit = (
                    "Sustains verified supplier cost efficiency relative to matched neighborhood stores."
                    if language == "en"
                    else "समान किराना दुकानों की तुलना में सप्लायर लागत की बचत बनाए रखने में मदद मिलती है।"
                )
            else:
                title = (
                    "Not Enough Data to Establish an Improvement"
                    if language == "en"
                    else "सुधार साबित करने के लिए पर्याप्त डेटा नहीं है"
                )
                explanation_text = (
                    f"{INSUFFICIENT_EVIDENCE_MESSAGE} Your baseline supplier spend was "
                    f"₹{did.merchant_baseline_supplier_per_100 or Decimal('0.00'):.2f} per ₹100 collected "
                    f"versus ₹{did.merchant_post_supplier_per_100 or Decimal('0.00'):.2f} post-action "
                    f"(confidence: {did.confidence_classification})."
                    if language == "en"
                    else f"{INSUFFICIENT_EVIDENCE_MESSAGE} (अभी पक्का सुधार साबित करने के लिए पर्याप्त प्रमाण नहीं हैं; "
                    f"विश्वास स्तर: {did.confidence_classification})।"
                )
                rec = (
                    "Continue logging daily cash and supplier bills for another 14 days before evaluating impact again."
                    if language == "en"
                    else "प्रभाव का सही आकलन करने के लिए अगले 14 दिनों तक रोज़ाना कैश और सप्लायर बिल दर्ज करते रहें।"
                )
                benefit = (
                    "Prevents making store decisions based on noisy short-term fluctuations."
                    if language == "en"
                    else "कम डेटा या सामान्य उतार-चढ़ाव के आधार पर गलत निर्णय लेने से बचाता है।"
                )
            card = StructuredRecommendation(
                title=title,
                explanation=explanation_text,
                supporting_verified_figures=verified_figures,
                recommendation=rec,
                potential_benefit=benefit,
                relevant_limitations=base_limitations,
                data_coverage_status=coverage_status,
            )

        return WhatWorkedAIResponse(
            merchant_id=did.merchant_id,
            language=language,
            generated_at_utc=datetime.now(timezone.utc),
            model_used=self.settings.gemini_model,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            causal_improvement_established=did.causal_improvement_established,
            confidence_classification=did.confidence_classification,
            verified_verdict_message=did.verdict_message,
            causal_guard_passed=causal_guard_passed,
            explanation_card=card,
        )

    # -----------------------------------------------------------------------
    # Capability 5: Merchant-Friendly Recommendation Summaries
    # -----------------------------------------------------------------------

    def generate_recommendation_summary(
        self,
        *,
        merchant_id: uuid.UUID,
        language: LanguageCode = "en",
        window_days: int = 30,
    ) -> RecommendationSummaryAIResponse:
        """Synthesize verified Money Map, Gap, Anomaly, and What Worked? facts into merchant recommendations."""
        mm = self.money_map_service.get_money_map(merchant_id, window_days=window_days)
        stats = self.statistics_service.get_statistical_overview(
            merchant_id, window_days=max(window_days, 14)
        )
        did = self.statistics_service.evaluate_what_worked(merchant_id=merchant_id)
        coverage_status = build_data_coverage_status(mm.data_coverage, language=language)

        low_stock_items = list(
            self.db.scalars(
                select(InventoryItem)
                .where(
                    InventoryItem.merchant_id == mm.merchant_id,
                    InventoryItem.current_stock <= InventoryItem.reorder_point,
                )
                .order_by(InventoryItem.current_stock.asc())
                .limit(5)
            ).all()
        )

        shared_figures = [
            VerifiedFigure(
                label="Total Net Collections",
                value=f"₹{mm.total_collections_inr:,.2f}",
                source_classification="MONEY_MAP_DETERMINISTIC",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Supplier Spend / ₹100",
                value=(
                    f"₹{mm.supplier_spend_per_100_inr:,.2f}"
                    if mm.supplier_spend_per_100_inr is not None
                    else "Unavailable"
                ),
                source_classification="MONEY_MAP_DETERMINISTIC",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Open Data Gaps",
                value=f"{mm.data_coverage.open_gaps_count} open ({mm.data_coverage.missing_cash_days} missing cash days)",
                source_classification="SMART_GAP_FILLING",
                confidence_level="CONFIRMED",
            ),
            VerifiedFigure(
                label="Low-Stock SKUs",
                value=f"{len(low_stock_items)} items at/below reorder point",
                source_classification="INVENTORY_LEDGER",
                confidence_level="CONFIRMED",
            ),
        ]

        base_limitations = _dedupe_limitations(
            [
                coverage_status.uncertainty_notice,
                "All supplier reorders remain draft proposals requiring explicit merchant approval.",
            ],
            did.limitations[:1],
        )

        verified_facts = {
            "store_name": mm.store_name,
            "window_days": window_days,
            "total_collections_inr": str(mm.total_collections_inr),
            "net_cash_movement_inr": str(mm.net_cash_movement_inr),
            "supplier_spend_per_100_inr": (
                str(mm.supplier_spend_per_100_inr)
                if mm.supplier_spend_per_100_inr is not None
                else None
            ),
            "open_gaps_count": mm.data_coverage.open_gaps_count,
            "missing_cash_days": mm.data_coverage.missing_cash_days,
            "overall_data_coverage_pct": str(mm.data_coverage.overall_data_coverage_pct),
            "low_stock_skus": [
                {"name": i.name, "current_stock": i.current_stock, "reorder_point": i.reorder_point}
                for i in low_stock_items
            ],
            "anomalies_count": len(stats.anomalies),
            "what_worked_causal_established": did.causal_improvement_established,
            "what_worked_verdict": did.verdict_message,
        }

        prompt = (
            "Create a concise executive summary and 2-3 practical recommendations strictly grounded "
            "in VERIFIED_FACTS. Do not invent numbers, do not claim causal improvement when "
            "what_worked_causal_established is false, and never claim orders are auto-approved.\n\n"
            f"VERIFIED_FACTS:\n{json.dumps(verified_facts, indent=2)}"
        )

        parsed, fallback_reason = self._invoke_gemini_validated(
            user_prompt=prompt,
            response_schema=GeminiRecommendationSummaryPayload,
            language=language,
        )

        if parsed is not None:
            all_text = parsed.executive_summary + " " + " ".join(
                f"{r.title} {r.explanation} {r.recommendation} {r.potential_benefit} "
                + " ".join(r.additional_limitations)
                for r in parsed.recommendations
            )
            if not did.causal_improvement_established and _contains_prohibited_pattern(
                all_text, PROHIBITED_CAUSAL_CLAIM_PATTERNS
            ):
                parsed = None
                fallback_reason = (
                    "Causal guardrail rejected unverified improvement claim in summary; "
                    "served deterministic recommendation summary."
                )
            else:
                unsupported = _find_unsupported_rupee_claims(all_text, verified_facts)
                if unsupported:
                    logger.warning(
                        "Rejected unsupported monetary claim in recommendation summary",
                        extra={"unsupported_claims": unsupported},
                    )
                    parsed = None
                    fallback_reason = (
                        f"Unsupported numerical claim guardrail rejected unverified monetary figure(s) "
                        f"({', '.join(unsupported)}); served verified deterministic fallback."
                    )

        if parsed is not None:
            executive_summary = parsed.executive_summary
            recs = [
                StructuredRecommendation(
                    title=item.title,
                    explanation=item.explanation,
                    supporting_verified_figures=shared_figures,
                    recommendation=item.recommendation,
                    potential_benefit=item.potential_benefit,
                    relevant_limitations=_dedupe_limitations(
                        base_limitations, item.additional_limitations
                    ),
                    data_coverage_status=coverage_status,
                )
                for item in parsed.recommendations
            ]
            fallback_used = False
        else:
            fallback_used = True
            if language == "hi":
                executive_summary = (
                    f"{mm.store_name}: पिछले {window_days} दिनों का कुल कलेक्शन "
                    f"₹{mm.total_collections_inr:,.2f} है और डेटा कवरेज "
                    f"{mm.data_coverage.overall_data_coverage_pct}% है।"
                )
                recs = [
                    StructuredRecommendation(
                        title="खुले कैश और खर्च गैप पूरे करें",
                        explanation=f"अभी {mm.data_coverage.open_gaps_count} खुले गैप ({mm.data_coverage.missing_cash_days} दिन का कैश) लंबित हैं।",
                        supporting_verified_figures=shared_figures,
                        recommendation="Smart Gap-Filling स्क्रीन में जाकर छूटे हुए कैश और खर्च की पुष्टि करें।",
                        potential_benefit="सटीक नेट कैशफ़्लो और सुरक्षित वर्किंग-कैपिटल प्लानिंग।",
                        relevant_limitations=base_limitations,
                        data_coverage_status=coverage_status,
                    ),
                    StructuredRecommendation(
                        title="कम स्टॉक वाले उत्पादों का रीऑर्डर जांचें",
                        explanation=f"{len(low_stock_items)} उत्पाद रीऑर्डर स्तर पर या उससे नीचे हैं।",
                        supporting_verified_figures=shared_figures,
                        recommendation="रीऑर्डर ड्राफ्ट की मात्रा और सेफ़्टी गेट जांच कर स्वयं अनुमोदन करें।",
                        potential_benefit="मुख्य किराना सामान की कमी से होने वाले बिक्री नुकसान से बचाव।",
                        relevant_limitations=base_limitations,
                        data_coverage_status=coverage_status,
                    ),
                ]
            else:
                executive_summary = (
                    f"{mm.store_name} recorded ₹{mm.total_collections_inr:,.2f} in verified net collections "
                    f"over the last {window_days} days with {mm.data_coverage.overall_data_coverage_pct}% data coverage."
                )
                recs = [
                    StructuredRecommendation(
                        title="Close Open Cash & Expense Gaps",
                        explanation=(
                            f"There are {mm.data_coverage.open_gaps_count} open gap(s), including "
                            f"{mm.data_coverage.missing_cash_days} missing cash close day(s) that are never assumed ₹0."
                        ),
                        supporting_verified_figures=shared_figures,
                        recommendation="Confirm or record estimates for open gaps in Smart Gap-Filling.",
                        potential_benefit="Raises Money Map accuracy and gives clearer working-capital visibility.",
                        relevant_limitations=base_limitations,
                        data_coverage_status=coverage_status,
                    ),
                    StructuredRecommendation(
                        title="Review Low-Stock Reorder Drafts",
                        explanation=(
                            f"{len(low_stock_items)} Kirana SKU(s) are currently at or below their reorder point."
                        ),
                        supporting_verified_figures=shared_figures,
                        recommendation="Inspect draft quantities and Safety Gate checks, then approve or edit manually.",
                        potential_benefit="Prevents daily counter stockouts on high-velocity staples.",
                        relevant_limitations=base_limitations,
                        data_coverage_status=coverage_status,
                    ),
                ]

        return RecommendationSummaryAIResponse(
            merchant_id=mm.merchant_id,
            language=language,
            generated_at_utc=datetime.now(timezone.utc),
            model_used=self.settings.gemini_model,
            fallback_used=fallback_used,
            fallback_reason=fallback_reason,
            executive_summary=executive_summary,
            recommendations=recs,
            data_coverage_status=coverage_status,
        )
