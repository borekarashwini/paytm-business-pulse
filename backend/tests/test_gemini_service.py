"""Comprehensive pytest suite for the backend-only Gemini AI Language Service.

Uses strictly mocked Gemini gateways (no live network calls, no real API key required) to verify:
1. All 5 language capabilities (insights, gap questions, reorder draft, What Worked?, summaries).
2. Mandatory 6-field recommendation structure on every recommendation card.
3. Exact verified figures strictly sourced from Python/Pandas/SQL (zero AI arithmetic).
4. English and Hindi bilingual language output and fallback behavior.
5. Uncertainty communication whenever open data gaps or missing cash days exist.
6. Causal honesty guardrail blocking false significance claims when evidence is insufficient.
7. Approval authority guardrail blocking auto-approval language & preventing DB mutations.
8. Timeouts, malformed JSON, upstream errors, and unconfigured API keys degrading to safe fallbacks.
9. FastAPI /api/v1/ai/* endpoint contracts and secret hygiene (GEMINI_API_KEY never exposed).
"""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
import json
from typing import Any
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.ai import get_gemini_gateway
from app.core.config import Settings, get_settings
from app.db.seed import deterministic_uuid
from app.db.session import get_db
from app.main import create_app
from app.models.entities import DataGap, InventoryItem, PeerCohortMetric, Transaction
from app.schemas.ai import (
    GeminiGapQuestionsPayload,
    GeminiRecommendationPayload,
    GeminiRecommendationSummaryPayload,
    GeminiReorderDraftPayload,
    StructuredRecommendation,
)
from app.schemas.statistics import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.gemini_service import GeminiGatewayProtocol, GeminiLanguageService
from app.services.money_map_engine import MoneyMapService


# ---------------------------------------------------------------------------
# Mock Gemini Gateways implementing GeminiGatewayProtocol
# ---------------------------------------------------------------------------


class RecordingMockGateway:
    """Returns valid structured JSON matching the requested Pydantic response_schema."""

    def __init__(self, language: str = "en") -> None:
        self.language = language
        self.calls: list[dict[str, Any]] = []

    def generate_structured_json(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[Any],
        timeout_seconds: float,
    ) -> str:
        self.calls.append(
            {
                "model": model,
                "system_instruction": system_instruction,
                "user_prompt": user_prompt,
                "response_schema": response_schema.__name__,
                "timeout_seconds": timeout_seconds,
            }
        )

        if response_schema is GeminiRecommendationPayload:
            if self.language == "hi":
                return json.dumps(
                    {
                        "title": "दुकान के कैशफ़्लो और सप्लायर खर्च का सारांश",
                        "explanation": (
                            "सत्यापित आंकड़ों के अनुसार आपकी Paytm UPI और कुल कलेक्शन स्थिर हैं। "
                            "अधूरे कैश रिकॉर्ड पूरे होने के बाद अंतिम आंकड़े और स्पष्ट होंगे।"
                        ),
                        "recommendation": "अगले सप्लायर ऑर्डर से पहले लंबित डेटा गैप की पुष्टि करें।",
                        "potential_benefit": "सटीक वर्किंग-कैपिटल योजना बनाने में सहायता मिलती है।",
                        "additional_limitations": ["यह विश्लेषण केवल सत्यापित प्रविष्टियों पर आधारित है।"],
                    }
                )
            return json.dumps(
                {
                    "title": "Steady UPI Collections with Open Cash Gaps",
                    "explanation": (
                        "Verified collections from Paytm UPI and other channels remain steady, "
                        "while a few missing cash close days keep full net cash movement provisional."
                    ),
                    "recommendation": "Confirm the open cash and expense gaps before your next bulk restock.",
                    "potential_benefit": "Improves cash-buffer clarity and avoids accidental over-ordering.",
                    "additional_limitations": ["Reflects recorded ledger entries in the selected window only."],
                }
            )

        if response_schema is GeminiGapQuestionsPayload:
            # Parse gap IDs straight out of the VERIFIED_FACTS payload in user_prompt
            facts_marker = "VERIFIED_FACTS:\n"
            facts_json = user_prompt.split(facts_marker, 1)[1]
            facts = json.loads(facts_json)
            questions = [
                {
                    "gap_id": g["gap_id"],
                    "friendly_question": (
                        f"क्या आप {g['reference_date']} के रिकॉर्ड की पुष्टि कर सकते हैं?"
                        if self.language == "hi"
                        else f"Could you confirm the record for {g['reference_date']} ({g['gap_type']})?"
                    ),
                    "why_it_matters": (
                        "इससे आपका मनी मैप सटीक रहता है।"
                        if self.language == "hi"
                        else "Confirming keeps your Money Map accurate without assuming missing cash is ₹0."
                    ),
                }
                for g in facts["gaps"]
            ]
            return json.dumps(
                {
                    "intro_summary": (
                        f"{len(questions)} खुले गैप मिले हैं।"
                        if self.language == "hi"
                        else f"Please review {len(questions)} open record gap(s) to raise your data coverage."
                    ),
                    "questions": questions,
                }
            )

        if response_schema is GeminiReorderDraftPayload:
            facts_json = user_prompt.split("VERIFIED_FACTS:\n", 1)[1]
            facts = json.loads(facts_json)
            return json.dumps(
                {
                    "title": f"Draft Reorder for {facts['sku_name']}",
                    "explanation": (
                        f"Stock is down to {facts['current_stock']} {facts['unit_label']}. "
                        f"This is a draft awaiting your explicit approval."
                    ),
                    "recommendation": "Check the quantity and Safety Gate checks, then approve manually.",
                    "potential_benefit": "Helps prevent stockouts on an everyday Kirana staple.",
                    "supplier_message_draft": (
                        f"Namaste {facts['supplier_name']}, draft order from {facts['store_name']}: "
                        f"{facts['recommended_qty']} {facts['unit_label']} of {facts['sku_name']} "
                        f"(est. ₹{facts['total_cost_inr']}). Awaiting final confirmation."
                    ),
                    "additional_limitations": ["Final wholesale price depends on supplier confirmation."],
                }
            )

        if response_schema is GeminiRecommendationSummaryPayload:
            return json.dumps(
                {
                    "executive_summary": (
                        "Your verified sales remain active, with open cash gaps and low-stock items to review."
                    ),
                    "recommendations": [
                        {
                            "title": "Close Open Smart Gap-Filling Items",
                            "explanation": "Open gaps keep your data coverage below 100%, and missing cash is never assumed ₹0.",
                            "recommendation": "Confirm missing cash days and uncategorized expenses.",
                            "potential_benefit": "Gives a complete picture of store cash movement.",
                            "additional_limitations": ["Coverage updates only after merchant confirmation."],
                        },
                        {
                            "title": "Review Urgent Low-Stock Drafts",
                            "explanation": "Several Kirana staples are below their reorder point.",
                            "recommendation": "Inspect each draft proposal and explicitly approve before dispatch.",
                            "potential_benefit": "Avoids missed daily counter sales.",
                            "additional_limitations": ["All drafts remain subject to Safety Gate validation."],
                        },
                    ],
                }
            )

        raise AssertionError(f"Unexpected schema requested: {response_schema}")


class TimeoutMockGateway:
    """Simulates a Gemini SDK timeout."""

    def __init__(self) -> None:
        self.attempts = 0

    def generate_structured_json(self, **kwargs: Any) -> str:
        self.attempts += 1
        raise TimeoutError("Simulated Gemini timeout")


class MalformedJsonMockGateway:
    """Simulates corrupted or non-schema JSON returned by the model."""

    def generate_structured_json(self, **kwargs: Any) -> str:
        return '{"unexpected_key": "not matching pydantic schema"}'


class UpstreamErrorMockGateway:
    """Simulates an HTTP 429/503 API error from Gemini."""

    def generate_structured_json(self, **kwargs: Any) -> str:
        raise RuntimeError("429 RESOURCE_EXHAUSTED: simulated quota error")


class HallucinatingCausalClaimGateway:
    """Simulates Gemini disobeying instructions and claiming statistical significance."""

    def generate_structured_json(self, **kwargs: Any) -> str:
        return json.dumps(
            {
                "title": "Proven Improvement in Store Margins",
                "explanation": (
                    "This action delivered a statistically significant proven improvement "
                    "with guaranteed savings for your store!"
                ),
                "recommendation": "Double down immediately.",
                "potential_benefit": "Guaranteed savings every month.",
                "additional_limitations": [],
            }
        )


class AutoApproveHallucinatingGateway:
    """Simulates Gemini falsely claiming a supplier order was automatically approved."""

    def generate_structured_json(self, **kwargs: Any) -> str:
        return json.dumps(
            {
                "title": "Order Placed Automatically",
                "explanation": "Your order has been approved and payment sent to supplier.",
                "recommendation": "Wait for delivery.",
                "potential_benefit": "Zero effort.",
                "supplier_message_draft": "Order already placed automatically.",
                "additional_limitations": [],
            }
        )


# ---------------------------------------------------------------------------
# Helpers & Fixtures
# ---------------------------------------------------------------------------


def _assert_mandatory_six_fields(card: StructuredRecommendation) -> None:
    """Verify every merchant recommendation enforces the 6 required sections."""
    assert card.explanation.strip()
    assert len(card.supporting_verified_figures) >= 1
    assert card.recommendation.strip()
    assert card.potential_benefit.strip()
    assert len(card.relevant_limitations) >= 1
    assert card.data_coverage_status is not None
    assert card.data_coverage_status.uncertainty_notice.strip()


def _make_client_with_gateway(
    db_session: Session, gateway: GeminiGatewayProtocol | None
) -> Generator[TestClient, None, None]:
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_gemini_gateway] = lambda: gateway
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 1. Business Insight Explanations (English + Hindi + Verified Figure Binding)
# ---------------------------------------------------------------------------


def test_business_insight_english_and_hindi_with_verified_figures(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    mm = MoneyMapService(db_session).get_money_map(merchant_id, window_days=30)

    # English
    en_gateway = RecordingMockGateway(language="en")
    en_service = GeminiLanguageService(db_session, gateway=en_gateway)
    en_res = en_service.generate_business_insight(
        merchant_id=merchant_id, language="en", window_days=30, focus="OVERALL"
    )

    assert en_res.fallback_used is False
    assert en_res.gemini_performed_arithmetic is False
    assert en_res.uncertainty_communicated is True
    assert en_res.model_used == get_settings().gemini_model
    _assert_mandatory_six_fields(en_res.insight)

    # Verify exact deterministic numbers from Python Money Map engine are bound untouched
    fig_map = {f.label: f.value for f in en_res.insight.supporting_verified_figures}
    assert fig_map["Total Net Collections"] == f"₹{mm.total_collections_inr:,.2f}"
    assert fig_map["Paytm UPI Collections"] == f"₹{mm.paytm_upi_collections_inr:,.2f}"
    assert fig_map["Net Cash Movement"] == f"₹{mm.net_cash_movement_inr:,.2f}"
    assert en_res.insight.data_coverage_status.status_label == "PARTIAL_WITH_GAPS"
    assert en_res.insight.data_coverage_status.missing_cash_days == mm.data_coverage.missing_cash_days
    assert "never assumed ₹0" in en_res.insight.data_coverage_status.uncertainty_notice.lower()

    # Verify prompt sent to Gemini included VERIFIED_FACTS and zero secret leakage
    assert len(en_gateway.calls) == 1
    assert "VERIFIED_FACTS" in en_gateway.calls[0]["user_prompt"]

    # Hindi
    hi_gateway = RecordingMockGateway(language="hi")
    hi_service = GeminiLanguageService(db_session, gateway=hi_gateway)
    hi_res = hi_service.generate_business_insight(
        merchant_id=merchant_id, language="hi", window_days=30, focus="CASHFLOW"
    )
    assert hi_res.language == "hi"
    assert hi_res.fallback_used is False
    assert "हिन्दी" in hi_gateway.calls[0]["system_instruction"] or "Hindi" in hi_gateway.calls[0]["system_instruction"]
    assert "डेटा कवरेज" in hi_res.insight.data_coverage_status.uncertainty_notice
    _assert_mandatory_six_fields(hi_res.insight)


# ---------------------------------------------------------------------------
# 2. Smart Gap-Filling Question Generation
# ---------------------------------------------------------------------------


def test_smart_gap_questions_grounded_in_python_detected_gaps(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    gateway = RecordingMockGateway(language="en")
    service = GeminiLanguageService(db_session, gateway=gateway)

    res = service.generate_gap_questions(merchant_id=merchant_id, language="en", window_days=30)

    assert res.fallback_used is False
    assert len(res.questions) == 6  # Seeded data has 6 open gaps (2 cash, 2 incomplete, 2 uncategorized)
    assert res.data_coverage_status.open_gaps_count == 6
    assert "never assumed ₹0" in res.uncertainty_notice.lower()

    # Every question must preserve the exact Python-verified gap_id and suggested amount
    db_gaps = {
        g.id: g
        for g in db_session.scalars(
            select(DataGap).where(DataGap.merchant_id == merchant_id, DataGap.status == "OPEN")
        ).all()
    }
    for q in res.questions:
        assert q.gap_id in db_gaps
        assert q.verified_suggested_amount_inr == db_gaps[q.gap_id].suggested_amount_inr
        assert q.friendly_question.strip()
        assert q.why_it_matters.strip()


# ---------------------------------------------------------------------------
# 3. Supplier Reorder Draft Generation & Approval Authority Guardrail
# ---------------------------------------------------------------------------


def test_reorder_draft_deterministic_math_and_no_db_mutation(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    atta_id = deterministic_uuid("sku:atta_10kg")
    unverified_cashew_id = deterministic_uuid("sku:bulk_cashew_5kg")

    tx_count_before = db_session.scalar(select(func.count(Transaction.id)))
    atta_stock_before = db_session.get(InventoryItem, atta_id).current_stock

    gateway = RecordingMockGateway(language="en")
    service = GeminiLanguageService(db_session, gateway=gateway)

    # Verified supplier SKU
    res = service.generate_supplier_reorder_draft(
        merchant_id=merchant_id, inventory_item_id=atta_id, language="en"
    )
    assert res.fallback_used is False
    assert res.requires_explicit_merchant_approval is True
    assert res.gemini_can_approve_orders is False
    assert res.supplier_is_verified is True
    assert res.deterministic_total_cost_inr == (
        Decimal(res.deterministic_recommended_qty) * res.unit_cost_inr
    ).quantize(Decimal("0.01"))
    assert res.sku_name in res.supplier_message_draft
    _assert_mandatory_six_fields(res.recommendation_card)

    # Unverified supplier SKU must explicitly warn in relevant_limitations
    res_unverified = service.generate_supplier_reorder_draft(
        merchant_id=merchant_id, inventory_item_id=unverified_cashew_id, language="en"
    )
    assert res_unverified.supplier_is_verified is False
    assert any("UNVERIFIED" in lim for lim in res_unverified.recommendation_card.relevant_limitations)

    # Confirm Gemini service made ZERO database mutations
    assert db_session.scalar(select(func.count(Transaction.id))) == tx_count_before
    assert db_session.get(InventoryItem, atta_id).current_stock == atta_stock_before


def test_reorder_draft_blocks_auto_approval_hallucination(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    atta_id = deterministic_uuid("sku:atta_10kg")

    service = GeminiLanguageService(db_session, gateway=AutoApproveHallucinatingGateway())
    res = service.generate_supplier_reorder_draft(
        merchant_id=merchant_id, inventory_item_id=atta_id, language="en"
    )

    assert res.fallback_used is True
    assert res.fallback_reason is not None
    assert "automatic order approval" in res.fallback_reason.lower()
    assert res.requires_explicit_merchant_approval is True
    assert res.gemini_can_approve_orders is False
    assert "draft reorder request" in res.supplier_message_draft.lower()
    _assert_mandatory_six_fields(res.recommendation_card)


# ---------------------------------------------------------------------------
# 4. "What Worked?" Explanations & Causal Honesty Guardrail
# ---------------------------------------------------------------------------


def test_what_worked_blocks_false_significance_when_evidence_insufficient(
    db_session: Session,
) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)

    # Reduce consented peers below 30 so Python DiD returns causal_improvement_established=False
    peers = list(db_session.scalars(select(PeerCohortMetric)).all())
    for peer in peers[10:]:
        peer.peer_sharing_opt_in = False
    db_session.commit()

    service = GeminiLanguageService(db_session, gateway=HallucinatingCausalClaimGateway())
    res = service.generate_what_worked_explanation(merchant_id=merchant_id, language="en")

    assert res.causal_improvement_established is False
    assert res.causal_guard_passed is False
    assert res.fallback_used is True
    assert INSUFFICIENT_EVIDENCE_MESSAGE in res.verified_verdict_message
    assert INSUFFICIENT_EVIDENCE_MESSAGE in res.explanation_card.explanation
    assert "statistically significant" not in res.explanation_card.explanation.lower()
    assert "proven improvement" not in res.explanation_card.explanation.lower()
    _assert_mandatory_six_fields(res.explanation_card)


def test_what_worked_appends_insufficient_evidence_notice_even_on_benign_gemini_text(
    db_session: Session,
) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)

    # Reduce consented peers below 30 so evidence is insufficient
    peers = list(db_session.scalars(select(PeerCohortMetric)).all())
    for peer in peers[10:]:
        peer.peer_sharing_opt_in = False
    db_session.commit()

    service = GeminiLanguageService(db_session, gateway=RecordingMockGateway(language="en"))
    res = service.generate_what_worked_explanation(merchant_id=merchant_id, language="en")

    assert res.causal_improvement_established is False
    assert res.causal_guard_passed is True
    assert res.fallback_used is False
    assert INSUFFICIENT_EVIDENCE_MESSAGE in res.explanation_card.explanation
    _assert_mandatory_six_fields(res.explanation_card)


# ---------------------------------------------------------------------------
# 5. Merchant-Friendly Recommendation Summaries
# ---------------------------------------------------------------------------


def test_recommendation_summary_returns_multiple_complete_cards(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    service = GeminiLanguageService(db_session, gateway=RecordingMockGateway(language="en"))

    res = service.generate_recommendation_summary(
        merchant_id=merchant_id, language="en", window_days=30
    )

    assert res.fallback_used is False
    assert res.gemini_performed_arithmetic is False
    assert res.executive_summary.strip()
    assert len(res.recommendations) >= 2
    for card in res.recommendations:
        _assert_mandatory_six_fields(card)


# ---------------------------------------------------------------------------
# 6. Timeout, Validation Error, Upstream Error, & Unconfigured Key Fallbacks
# ---------------------------------------------------------------------------


def test_timeout_retries_and_serves_safe_bilingual_fallback(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    timeout_gateway = TimeoutMockGateway()
    custom_settings = Settings(gemini_max_retries=1, gemini_timeout_seconds=2.5)
    service = GeminiLanguageService(
        db_session, settings=custom_settings, gateway=timeout_gateway
    )

    res = service.generate_business_insight(merchant_id=merchant_id, language="hi")

    assert timeout_gateway.attempts == 2  # 1 initial + 1 retry
    assert res.fallback_used is True
    assert res.fallback_reason is not None
    assert "timed out" in res.fallback_reason.lower()
    assert res.language == "hi"
    _assert_mandatory_six_fields(res.insight)


def test_malformed_json_and_upstream_error_degrade_safely(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)

    bad_json_service = GeminiLanguageService(db_session, gateway=MalformedJsonMockGateway())
    res1 = bad_json_service.generate_gap_questions(merchant_id=merchant_id, language="en")
    assert res1.fallback_used is True
    assert "validation" in (res1.fallback_reason or "").lower()
    assert len(res1.questions) == 6

    err_service = GeminiLanguageService(db_session, gateway=UpstreamErrorMockGateway())
    res2 = err_service.generate_recommendation_summary(merchant_id=merchant_id, language="en")
    assert res2.fallback_used is True
    assert "upstream error" in (res2.fallback_reason or "").lower()
    assert len(res2.recommendations) >= 2
    for card in res2.recommendations:
        _assert_mandatory_six_fields(card)


def test_missing_api_key_uses_fallback_without_network_or_leaks(db_session: Session) -> None:
    merchant_id = uuid.UUID(get_settings().default_merchant_id)
    no_key_settings = Settings(gemini_api_key="MY_GEMINI_API_KEY")
    service = GeminiLanguageService(db_session, settings=no_key_settings, gateway=None)

    res = service.generate_business_insight(merchant_id=merchant_id, language="en")

    assert res.fallback_used is True
    assert "not configured" in (res.fallback_reason or "").lower()
    serialized = res.model_dump_json()
    assert "MY_GEMINI_API_KEY" not in serialized
    _assert_mandatory_six_fields(res.insight)


# ---------------------------------------------------------------------------
# 7. FastAPI /api/v1/ai/* Endpoint Integration Tests (Mocked Gateway)
# ---------------------------------------------------------------------------


def test_all_five_ai_api_endpoints_end_to_end(db_session: Session) -> None:
    mock_gateway = RecordingMockGateway(language="en")
    atta_id = str(deterministic_uuid("sku:atta_10kg"))

    for client in _make_client_with_gateway(db_session, mock_gateway):
        # 1. Insights
        r1 = client.post(
            "/api/v1/ai/insights",
            json={"language": "en", "window_days": 30, "focus": "OVERALL"},
        )
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["fallback_used"] is False
        assert body1["gemini_performed_arithmetic"] is False
        assert len(body1["insight"]["supporting_verified_figures"]) >= 4

        # 2. Gap Questions
        r2 = client.post(
            "/api/v1/ai/gap-questions",
            json={"language": "en", "window_days": 30},
        )
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["fallback_used"] is False
        assert len(body2["questions"]) == 6

        # 3. Reorder Draft
        r3 = client.post(
            "/api/v1/ai/reorder-draft",
            json={"inventory_item_id": atta_id, "language": "en"},
        )
        assert r3.status_code == 200
        body3 = r3.json()
        assert body3["requires_explicit_merchant_approval"] is True
        assert body3["gemini_can_approve_orders"] is False
        assert body3["supplier_message_draft"]

        # 4. What Worked? Explanation
        r4 = client.post(
            "/api/v1/ai/what-worked-explanation",
            json={"language": "en", "baseline_days": 14, "post_days": 14},
        )
        assert r4.status_code == 200
        body4 = r4.json()
        assert "explanation_card" in body4
        assert len(body4["explanation_card"]["supporting_verified_figures"]) >= 4

        # 5. Recommendation Summary
        r5 = client.post(
            "/api/v1/ai/recommendation-summary",
            json={"language": "en", "window_days": 30},
        )
        assert r5.status_code == 200
        body5 = r5.json()
        assert body5["gemini_performed_arithmetic"] is False
        assert len(body5["recommendations"]) >= 2

        # Secret hygiene check across all 5 responses
        for resp in (r1, r2, r3, r4, r5):
            assert "GEMINI_API_KEY" not in resp.text
            assert "AIza" not in resp.text
