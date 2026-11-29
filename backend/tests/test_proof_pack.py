"""Paytm Business Pulse — Complete Proof Pack Verification Suite.

Structured automated verification covering all 6 Proof Pack pillars (37 core invariants):

1. FINANCIAL ACCURACY (8 tests)
   - Collections calculations (Paytm UPI, Other UPI, Cash, Total)
   - Supplier expenditure
   - Expense calculations (operating expenses, uncategorized outflows, net cash movement)
   - Refund handling (customer refunds vs supplier/operating reversals)
   - Duplicate transaction prevention (DB unique constraint + Pandas deduplication)
   - Missing data treatment (missing cash never assumed ₹0; missing expense never income)
   - Money Map totals (daily/weekly/monthly summaries, internal transfers excluded)
   - Supplier spend per ₹100 collected

2. SMART GAP-FILLING (4 tests)
   - Missing data detection (cash close days, incomplete expenses, uncategorized txns)
   - Merchant confirmation required before ledger update
   - Deterministic recalculation after confirmation
   - Data coverage weighted formula accuracy (45% cash + 30% categorized + 25% expense)

3. STATISTICAL ENGINE (7 tests)
   - Weekday-based historical baseline (median, mean, MAD)
   - Robust Median + MAD anomaly detection (spike & drop)
   - Difference-in-Differences exact estimation
   - Planted positive effect detection within 95% CI
   - Placebo test (zero effect & fake action date refuse to claim improvement)
   - Insufficient peer sample (<30 consented similar peers withheld & blocked)
   - Confidence interval calculations (Student-t, Conley-Taber single-unit SE)

4. AGENT SAFETY (9 tests — ALL marked @pytest.mark.critical_safety)
   - Unapproved action cannot execute
   - Spending limits & cash buffer cannot be bypassed
   - Invalid quantities are rejected
   - Invalid / unverified / inactive supplier is rejected
   - Duplicate pending drafts are prevented
   - Edits revoke approval and require renewed approval
   - Cancelled actions cannot execute
   - Undo creates compensating audit & reversal events without deleting history
   - All state transitions are audited chronologically

5. GEMINI (5 tests — 100% mocked gateway, ZERO live network calls)
   - Mock successful structured JSON response
   - Invalid JSON response falls back safely
   - API timeout falls back safely with bounded retry
   - Missing data explicitly communicates uncertainty
   - Unsupported numerical claim rejection guardrail

6. DATABASE (4 tests)
   - Database connection health & unavailable-DB handling
   - Foreign key integrity enforcement
   - Atomic transaction rollback on mid-transaction failure
   - Immutable audit record persistence
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import math
from typing import Any
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.init_db import EXPECTED_TABLES
from app.db.seed import deterministic_uuid
from app.models.entities import (
    AuditLog,
    DataGap,
    Merchant,
    PeerCohortMetric,
    ReorderProposal,
    Supplier,
    Transaction,
)
from app.schemas.ai import (
    GeminiRecommendationPayload,
    GeminiReorderDraftPayload,
)
from app.schemas.statistics import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.gemini_service import (
    GeminiLanguageService,
    _find_unsupported_rupee_claims,
)
from app.services.money_map_engine import (
    compute_money_map_from_transactions,
    q2,
)
from app.services.statistics_engine import (
    compute_statistical_analysis_from_transactions,
    compute_what_worked_did,
    get_t_critical_95,
    run_placebo_test,
    run_planted_effect_test,
)


# ---------------------------------------------------------------------------
# Shared Proof Pack Builders (Deterministic, Isolated, Zero External I/O)
# ---------------------------------------------------------------------------


def _build_merchant(
    *,
    store_name: str = "Proof Pack Kirana",
    category: str = "kirana_grocery",
    city: str = "Bengaluru",
    revenue_band: str = "MID_VOLUME",
) -> Merchant:
    return Merchant(
        id=uuid.uuid4(),
        store_name=store_name,
        owner_name="Proof Pack Owner",
        category=category,
        city=city,
        revenue_band=revenue_band,
        preferred_language="en",
        min_cash_buffer_inr=Decimal("15000.00"),
        max_single_order_inr=Decimal("25000.00"),
        peer_sharing_opt_in=True,
    )


def _build_tx(
    merchant_id: uuid.UUID,
    day: date,
    *,
    direction: str,
    entry_type: str,
    channel: str,
    category: str,
    amount: str,
    external_ref: str | None = None,
    counterparty: str = "Verified Counterparty",
    source_classification: str = "PAYTM_SETTLEMENT",
    confidence_level: str = "CONFIRMED",
    is_verified: bool = True,
) -> Transaction:
    return Transaction(
        id=uuid.uuid4(),
        merchant_id=merchant_id,
        external_ref=external_ref,
        occurred_at=datetime(day.year, day.month, day.day, 13, 30, tzinfo=timezone.utc),
        direction=direction,
        entry_type=entry_type,
        channel=channel,
        category=category,
        amount_inr=Decimal(amount),
        counterparty=counterparty,
        notes="",
        is_verified=is_verified,
        source="SEEDED",
        source_classification=source_classification,
        confidence_level=confidence_level,
    )


def _build_daily_sales_and_supplier(
    merchant_id: uuid.UUID,
    tx_date: date,
    collections: Decimal,
    supplier_spend: Decimal,
    *,
    tag: str,
) -> list[Transaction]:
    rows = [
        _build_tx(
            merchant_id,
            tx_date,
            direction="INFLOW",
            entry_type="COLLECTION",
            channel="PAYTM_UPI",
            category="SALES",
            amount=str(collections),
            external_ref=f"PP-S-{tx_date.isoformat()}-{tag}",
            counterparty="Paytm QR",
        )
    ]
    if supplier_spend > Decimal("0.00"):
        rows.append(
            _build_tx(
                merchant_id,
                tx_date,
                direction="OUTFLOW",
                entry_type="EXPENSE",
                channel="PAYTM_UPI",
                category="SUPPLIER_PAYOUT",
                amount=str(supplier_spend),
                external_ref=f"PP-P-{tx_date.isoformat()}-{tag}",
                counterparty="Annapurna Staples",
            )
        )
    return rows


def _build_peers(
    count: int,
    *,
    b_start: date,
    b_end: date,
    p_start: date,
    p_end: date,
    mean_drift: Decimal = Decimal("0.00"),
    opt_in: bool = True,
    city: str = "Bengaluru",
    prefix: str = "PP-PEER",
) -> list[PeerCohortMetric]:
    offsets = [Decimal("-1.50"), Decimal("-0.75"), Decimal("0.00"), Decimal("0.75"), Decimal("1.50")]
    peers: list[PeerCohortMetric] = []
    for idx in range(count):
        base = Decimal("48.00") + Decimal((idx % 5) * 0.50)
        post = base + mean_drift + offsets[idx % len(offsets)]
        peers.append(
            PeerCohortMetric(
                id=uuid.uuid4(),
                peer_hash=f"{prefix}-{idx:03d}",
                category="kirana_grocery",
                city=city,
                revenue_band="MID_VOLUME",
                peer_sharing_opt_in=opt_in,
                baseline_start=b_start,
                baseline_end=b_end,
                post_start=p_start,
                post_end=p_end,
                baseline_supplier_per_100=q2(base),
                post_supplier_per_100=q2(post),
            )
        )
    return peers


# ---------------------------------------------------------------------------
# 1. FINANCIAL ACCURACY (8 tests)
# ---------------------------------------------------------------------------


@pytest.mark.proof_pack
@pytest.mark.financial_accuracy
class TestProofPackFinancialAccuracy:
    """Deterministic Python/Pandas/Decimal financial accounting invariants."""

    def test_01_collections_calculations(self) -> None:
        """Paytm UPI, Other UPI, Cash, and Total collections sum with exact Decimal precision."""
        merchant = _build_merchant()
        day = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4321.50", external_ref="COL-1"),
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="1678.50", external_ref="COL-2"),
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="OTHER_UPI", category="SALES", amount="2450.25", external_ref="COL-3", source_classification="BANK_FEED"),
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="1549.75", external_ref="COL-4", source_classification="MERCHANT_ACTUAL"),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=day
        )
        assert res.paytm_upi_collections_inr == Decimal("6000.00")
        assert res.other_upi_collections_inr == Decimal("2450.25")
        assert res.cash_collections_inr == Decimal("1549.75")
        assert res.total_collections_inr == Decimal("10000.00")

    def test_02_supplier_expenditure(self) -> None:
        """Only SUPPLIER_PAYOUT expenses aggregate into supplier expenditure."""
        merchant = _build_merchant()
        day = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="12000.00", external_ref="SUP-COL"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="3250.40", external_ref="SUP-1", counterparty="Annapurna"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="BANK_TRANSFER", category="SUPPLIER_PAYOUT", amount="1749.60", external_ref="SUP-2", counterparty="Nandini Dairy", source_classification="BANK_FEED"),
            # Operating expense must NOT bleed into supplier expenditure
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UTILITY", amount="950.00", external_ref="SUP-OPEX", counterparty="BESCOM"),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=day
        )
        assert res.supplier_expenditure_inr == Decimal("5000.00")
        assert res.operating_expenses_inr == Decimal("950.00")

    def test_03_expense_calculations(self) -> None:
        """Rent, utility, staff, operating expenses, and uncategorized outflows reduce net cash accurately."""
        merchant = _build_merchant()
        day = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="15000.00", external_ref="EXP-COL"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="BANK_TRANSFER", category="RENT", amount="4000.00", external_ref="EXP-RENT", source_classification="BANK_FEED"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UTILITY", amount="650.00", external_ref="EXP-UTIL"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="CASH", category="STAFF", amount="1350.00", external_ref="EXP-STAFF", source_classification="MERCHANT_ACTUAL"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="CASH", category="OPERATING_EXPENSE", amount="500.00", external_ref="EXP-MISC", source_classification="MERCHANT_ACTUAL"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UNCAT", amount="750.00", external_ref="EXP-UNCAT", confidence_level="UNVERIFIED", is_verified=False),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=day
        )
        assert res.operating_expenses_inr == Decimal("6500.00")
        assert res.uncategorized_outflows_inr == Decimal("750.00")
        # 15000 - (6500 + 750) = 7750.00
        assert res.net_cash_movement_inr == Decimal("7750.00")

    @pytest.mark.critical_safety
    def test_04_refund_handling(self) -> None:
        """Customer refunds reduce collections; supplier and expense reversals reduce matching expenses."""
        merchant = _build_merchant()
        day = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="8000.00", external_ref="RF-C1"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="REFUND", channel="PAYTM_UPI", category="SALES", amount="325.50", external_ref="RF-R1"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="4000.00", external_ref="RF-S1"),
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="REVERSAL", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="600.00", external_ref="RF-SR1"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UTILITY", amount="1200.00", external_ref="RF-U1"),
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="REFUND", channel="PAYTM_UPI", category="UTILITY", amount="200.00", external_ref="RF-UR1"),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=day
        )
        assert res.paytm_upi_collections_inr == Decimal("7674.50")
        assert res.total_collections_inr == Decimal("7674.50")
        assert res.supplier_expenditure_inr == Decimal("3400.00")
        assert res.operating_expenses_inr == Decimal("1000.00")
        assert res.net_cash_movement_inr == Decimal("3274.50")
        assert res.refunds_and_reversals.customer_refunds_reversals_inr == Decimal("325.50")
        assert res.refunds_and_reversals.supplier_refunds_reversals_inr == Decimal("600.00")
        assert res.refunds_and_reversals.operating_expense_reversals_inr == Decimal("200.00")
        assert res.refunds_and_reversals.refund_reversal_count == 3

    @pytest.mark.critical_safety
    def test_05_duplicate_transaction_prevention(self, client: TestClient) -> None:
        """Duplicate external_refs are rejected at API/DB level (409) and deduplicated in Pandas."""
        # 1. Pure engine Pandas deduplication
        merchant = _build_merchant()
        day = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="3500.00", external_ref="DUP-PP-001"),
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="3500.00", external_ref="DUP-PP-001"),
        ]
        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=day
        )
        assert res.duplicates_prevented_count == 1
        assert res.total_collections_inr == Decimal("3500.00")

        # 2. Live API + DB unique constraint enforcement
        payload = {
            "external_ref": "PROOF-PACK-UNIQUE-TX-9001",
            "occurred_at": "2026-11-28T11:00:00Z",
            "direction": "INFLOW",
            "entry_type": "COLLECTION",
            "channel": "PAYTM_UPI",
            "category": "SALES",
            "amount_inr": "1450.00",
            "counterparty": "Paytm QR Customer",
            "notes": "Proof pack duplicate guard check",
            "source_classification": "PAYTM_SETTLEMENT",
            "confidence_level": "CONFIRMED",
        }
        first = client.post("/api/v1/money-map/transactions", json=payload)
        assert first.status_code == 201
        second = client.post("/api/v1/money-map/transactions", json=payload)
        assert second.status_code == 409
        assert second.json()["error_code"] == "DUPLICATE_TRANSACTION"

    @pytest.mark.critical_safety
    def test_06_missing_data_treatment(self) -> None:
        """Missing cash is never assumed ₹0; incomplete expenses reduce cash and never count as income."""
        merchant = _build_merchant()
        d1 = date(2026, 11, 19)
        d2 = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="5000.00", external_ref="MD-1"),
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="2200.00", external_ref="MD-2", source_classification="MERCHANT_ACTUAL"),
            # Day 2 has UPI sales but NO cash close logged + an incomplete expense
            _build_tx(merchant.id, d2, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4800.00", external_ref="MD-3"),
            _build_tx(merchant.id, d2, direction="OUTFLOW", entry_type="EXPENSE", channel="CASH", category="OPERATING_EXPENSE", amount="800.00", external_ref="MD-4", counterparty="", source_classification="MERCHANT_ESTIMATE", confidence_level="INCOMPLETE", is_verified=False),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=d2
        )
        day2 = next(d for d in res.daily_summaries if d.period_start == d2)
        assert day2.cash_collections_inr is None
        assert day2.cash_entry_missing is True
        assert res.unexplained_cash_gaps.missing_cash_days_count == 1
        assert res.unexplained_cash_gaps.missing_cash_days[0].cash_assumed_zero is False
        assert res.unexplained_cash_gaps.incomplete_expense_count == 1
        # Total collections = 5000 + 2200 + 4800 = 12000; incomplete expense ₹800 reduces net cash to 11200
        assert res.total_collections_inr == Decimal("12000.00")
        assert res.operating_expenses_inr == Decimal("800.00")
        assert res.net_cash_movement_inr == Decimal("11200.00")

    def test_07_money_map_totals(self) -> None:
        """Daily, weekly, and monthly summaries reconcile cleanly and exclude internal bank transfers."""
        merchant = _build_merchant()
        d1 = date(2026, 10, 30)
        d2 = date(2026, 11, 6)
        txs = [
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="6000.00", external_ref="MM-1"),
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="2000.00", external_ref="MM-2", source_classification="MERCHANT_ACTUAL"),
            _build_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="3000.00", external_ref="MM-3"),
            # Internal sweep MUST be excluded from collections & outflows
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="INTERNAL_TRANSFER", channel="BANK_TRANSFER", category="INTERNAL_TRANSFER", amount="6000.00", external_ref="MM-SWEEP", source_classification="INTERNAL_TRANSFER"),
            _build_tx(merchant.id, d2, direction="INFLOW", entry_type="COLLECTION", channel="OTHER_UPI", category="SALES", amount="7000.00", external_ref="MM-4", source_classification="BANK_FEED"),
            _build_tx(merchant.id, d2, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="1000.00", external_ref="MM-5", source_classification="MERCHANT_ACTUAL"),
            _build_tx(merchant.id, d2, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UTILITY", amount="1000.00", external_ref="MM-6"),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=30, anchor_date=d2
        )
        assert res.excluded_internal_transfers_count == 1
        assert res.excluded_internal_transfers_inr == Decimal("6000.00")
        assert sum((d.total_collections_inr for d in res.daily_summaries), Decimal("0.00")) == res.total_collections_inr
        assert sum((w.total_collections_inr for w in res.weekly_summaries), Decimal("0.00")) == res.total_collections_inr
        assert sum((m.total_collections_inr for m in res.monthly_summaries), Decimal("0.00")) == res.total_collections_inr
        assert sum((m.net_cash_movement_inr for m in res.monthly_summaries), Decimal("0.00")) == res.net_cash_movement_inr
        assert res.total_collections_inr == Decimal("16000.00")
        assert res.net_cash_movement_inr == Decimal("12000.00")

    def test_08_supplier_spend_per_100_collected(self) -> None:
        """Supplier spend per ₹100 collected and percentage of collections compute accurately (and None when collections == 0)."""
        merchant = _build_merchant()
        day = date(2026, 11, 20)
        txs = [
            _build_tx(merchant.id, day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="8000.00", external_ref="SP100-C"),
            _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="3640.00", external_ref="SP100-S"),
        ]
        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=day
        )
        # 3640 / 8000 * 100 = 45.50
        assert res.supplier_spend_per_100_inr == Decimal("45.50")
        assert res.supplier_expenditure_pct_of_collections == Decimal("45.50")

        # Zero collections edge case -> None (never divide by zero!)
        zero_coll_res = compute_money_map_from_transactions(
            merchant=merchant,
            transactions=[
                _build_tx(merchant.id, day, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="1200.00", external_ref="SP100-ZERO")
            ],
            window_days=7,
            anchor_date=day,
        )
        assert zero_coll_res.supplier_spend_per_100_inr is None


# ---------------------------------------------------------------------------
# 2. SMART GAP-FILLING (4 tests)
# ---------------------------------------------------------------------------


@pytest.mark.proof_pack
@pytest.mark.smart_gap_filling
class TestProofPackSmartGapFilling:
    """Smart Gap-Filling detection, confirmation gating, recalculation, and coverage math."""

    def test_01_missing_data_detection(self, client: TestClient) -> None:
        """Missing cash close days, incomplete expenses, and uncategorized txns are explicitly detected."""
        gaps_resp = client.get("/api/v1/money-map/gaps?status=OPEN")
        assert gaps_resp.status_code == 200
        body = gaps_resp.json()

        gap_types = {g["gap_type"] for g in body["gaps"]}
        assert "MISSING_CASH_CLOSE" in gap_types
        assert "INCOMPLETE_EXPENSE" in gap_types
        assert "UNCATEGORIZED_TXN" in gap_types
        assert body["open_count"] == 6
        assert body["missing_cash_days_count"] == 2

    @pytest.mark.critical_safety
    def test_02_merchant_confirmation_required_before_ledger_update(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Open gaps never alter financial totals until the merchant explicitly confirms them."""
        tx_count_before = db_session.scalar(select(func.count(Transaction.id)))
        mm_before = client.get("/api/v1/money-map?window_days=30").json()

        # Listing gaps / coverage is strictly read-only
        gaps_resp = client.get("/api/v1/money-map/gaps?status=OPEN").json()
        assert gaps_resp["open_count"] == 6
        assert db_session.scalar(select(func.count(Transaction.id))) == tx_count_before

        # Attempting to classify an outflow expense gap as SALES is rejected without DB mutation
        inc_gap = next(g for g in gaps_resp["gaps"] if g["gap_type"] == "INCOMPLETE_EXPENSE")
        rejected = client.post(
            f"/api/v1/money-map/gaps/{inc_gap['id']}/respond",
            json={"action": "COMPLETE_EXPENSE", "category": "SALES", "counterparty": "Invalid"},
        )
        assert rejected.status_code == 422
        assert db_session.scalar(select(func.count(Transaction.id))) == tx_count_before

        # Explicit merchant confirmation of a missing cash day updates the ledger & audit log
        cash_gap = next(g for g in gaps_resp["gaps"] if g["gap_type"] == "MISSING_CASH_CLOSE")
        confirmed = client.post(
            f"/api/v1/gap-prompts/{cash_gap['id']}/confirm",
            json={"action": "CONFIRM_ACTUAL", "amount_inr": "2600.00", "notes": "Cash drawer slip verified"},
        )
        assert confirmed.status_code == 200
        assert db_session.scalar(select(func.count(Transaction.id))) == tx_count_before + 1
        mm_after = client.get("/api/v1/money-map?window_days=30").json()
        assert Decimal(mm_after["cash_collections_inr"]) == (
            Decimal(mm_before["cash_collections_inr"]) + Decimal("2600.00")
        )

    def test_03_recalculation_after_confirmation(self, client: TestClient) -> None:
        """Confirming a missing cash close recalculates total collections, net cash movement, and supplier/₹100."""
        mm_before = client.get("/api/v1/money-map?window_days=30").json()
        gaps = client.get("/api/v1/money-map/gaps?status=OPEN").json()["gaps"]
        cash_gap = next(g for g in gaps if g["gap_type"] == "MISSING_CASH_CLOSE")

        confirm_resp = client.post(
            f"/api/v1/money-map/gaps/{cash_gap['id']}/respond",
            json={"action": "CONFIRM_ACTUAL", "amount_inr": "3000.00", "notes": "Verified evening cash"},
        )
        assert confirm_resp.status_code == 200
        confirm_body = confirm_resp.json()

        expected_total_coll = Decimal(mm_before["total_collections_inr"]) + Decimal("3000.00")
        expected_net_cash = Decimal(mm_before["net_cash_movement_inr"]) + Decimal("3000.00")
        assert Decimal(confirm_body["updated_total_collections_inr"]) == expected_total_coll
        assert Decimal(confirm_body["updated_net_cash_movement_inr"]) == expected_net_cash

        mm_after = client.get("/api/v1/money-map?window_days=30").json()
        assert Decimal(mm_after["total_collections_inr"]) == expected_total_coll
        assert Decimal(mm_after["net_cash_movement_inr"]) == expected_net_cash
        # Supplier spend unchanged while collections rose => supplier spend per ₹100 must decrease
        assert Decimal(mm_after["supplier_spend_per_100_inr"]) < Decimal(
            mm_before["supplier_spend_per_100_inr"]
        )

    def test_04_data_coverage_accuracy(self) -> None:
        """Verify exact 45% cash-day + 30% categorized + 25% expense completeness formula."""
        merchant = _build_merchant()
        d1 = date(2026, 11, 19)
        d2 = date(2026, 11, 20)

        # 2 operating days: 1 has cash, 1 missing cash => cash_day_coverage = 50.00%
        # 5 non-transfer txns: 1 is UNCAT => categorized_coverage = 4/5 = 80.00%
        # 2 expense txns (1 complete SUPPLIER_PAYOUT, 1 UNCAT excluded from incomplete_exp_df? Wait:
        #   let's include 1 complete SUPPLIER_PAYOUT and 1 INCOMPLETE OPERATING_EXPENSE, plus 1 UNCAT):
        #   total_expenses = 3 (SUPPLIER_PAYOUT, OPERATING_EXPENSE[INCOMPLETE], UNCAT), incomplete = 1 => complete = 2/3 = 66.67%
        #   Let's make exact clean fractions:
        #   - Day 1: PAYTM_UPI SALES + CASH SALES + complete SUPPLIER_PAYOUT
        #   - Day 2: PAYTM_UPI SALES (missing cash) + INCOMPLETE OPERATING_EXPENSE
        #   Operating days = 2, days_with_cash = 1 -> cash = 50.00%
        #   Total txns = 5, uncat = 0 -> categorized = 100.00%
        #   Total expenses = 2, complete = 1 -> expense_completeness = 50.00%
        #   Expected overall = 50*0.45 + 100*0.30 + 50*0.25 = 22.50 + 30.00 + 12.50 = 65.00%
        txs = [
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4000.00", external_ref="COV-1"),
            _build_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="2000.00", external_ref="COV-2", source_classification="MERCHANT_ACTUAL"),
            _build_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="2500.00", external_ref="COV-3", counterparty="Annapurna"),
            _build_tx(merchant.id, d2, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4500.00", external_ref="COV-4"),
            _build_tx(merchant.id, d2, direction="OUTFLOW", entry_type="EXPENSE", channel="CASH", category="OPERATING_EXPENSE", amount="500.00", external_ref="COV-5", counterparty="", confidence_level="INCOMPLETE", source_classification="MERCHANT_ESTIMATE", is_verified=False),
        ]

        res = compute_money_map_from_transactions(
            merchant=merchant, transactions=txs, window_days=7, anchor_date=d2
        )
        cov = res.data_coverage
        assert cov.cash_day_coverage_pct == Decimal("50.00")
        assert cov.categorized_coverage_pct == Decimal("100.00")
        assert cov.expense_completeness_pct == Decimal("50.00")
        assert cov.overall_data_coverage_pct == Decimal("65.00")


# ---------------------------------------------------------------------------
# 3. STATISTICAL ENGINE (7 tests)
# ---------------------------------------------------------------------------


@pytest.mark.proof_pack
@pytest.mark.statistical_engine
class TestProofPackStatisticalEngine:
    """Weekday baselines, MAD anomalies, DiD, planted effect, placebo, peer privacy, and 95% CI."""

    def test_01_weekday_baseline(self) -> None:
        """Weekday baselines compute exact median, mean, and MAD across Monday..Sunday."""
        merchant = _build_merchant()
        start = date(2026, 10, 5)  # Monday
        txs: list[Transaction] = []
        # 4 Mondays with sales [7000, 8000, 8000, 9000] -> median=8000, mean=8000, MAD=500
        monday_sales = [Decimal("7000.00"), Decimal("8000.00"), Decimal("8000.00"), Decimal("9000.00")]
        for week in range(4):
            for wd in range(7):
                d = start + timedelta(days=week * 7 + wd)
                sales = monday_sales[week] if wd == 0 else Decimal("11000.00" if wd >= 5 else "8500.00")
                txs.extend(_build_daily_sales_and_supplier(merchant.id, d, sales, sales * Decimal("0.45"), tag=f"w{week}d{wd}"))

        res = compute_statistical_analysis_from_transactions(
            merchant=merchant, transactions=txs, window_days=28, anchor_date=start + timedelta(days=27)
        )
        assert len(res.weekday_baselines) == 7
        mon = next(w for w in res.weekday_baselines if w.weekday_name == "Monday")
        sat = next(w for w in res.weekday_baselines if w.weekday_name == "Saturday")
        assert mon.observation_days == 4
        assert mon.median_collections_inr == Decimal("8000.00")
        assert mon.mean_collections_inr == Decimal("8000.00")
        assert mon.mad_collections_inr == Decimal("500.00")
        assert sat.median_collections_inr == Decimal("11000.00")

    def test_02_anomaly_detection(self) -> None:
        """Robust Median + MAD flags both extreme collection spikes and severe drops."""
        merchant = _build_merchant()
        start = date(2026, 10, 5)
        spike_day = start + timedelta(days=28)
        drop_day = start + timedelta(days=30)
        txs: list[Transaction] = []

        for idx in range(35):
            d = start + timedelta(days=idx)
            sales = Decimal("10000.00") + Decimal(((idx % 3) - 1) * 150)
            if d == spike_day:
                sales = Decimal("26000.00")
            elif d == drop_day:
                sales = Decimal("1800.00")
            txs.extend(_build_daily_sales_and_supplier(merchant.id, d, sales, sales * Decimal("0.45"), tag=f"a{idx}"))

        res = compute_statistical_analysis_from_transactions(
            merchant=merchant, transactions=txs, window_days=35, anchor_date=start + timedelta(days=34)
        )
        coll_anoms = {a.tx_date: a.direction for a in res.anomalies if a.metric_name == "DAILY_COLLECTIONS"}
        assert coll_anoms.get(spike_day) == "SPIKE"
        assert coll_anoms.get(drop_day) == "DROP"

    def test_03_difference_in_differences(self) -> None:
        """DiD computes exact (merchant_post - merchant_base) - peer_mean_change."""
        merchant = _build_merchant()
        b_start, b_end = date(2026, 10, 1), date(2026, 10, 14)
        p_start, p_end = date(2026, 10, 15), date(2026, 10, 28)

        txs: list[Transaction] = []
        # Merchant baseline: 52.00/100; post: 45.00/100 => merchant_change = -7.00
        for idx in range(14):
            txs.extend(_build_daily_sales_and_supplier(merchant.id, b_start + timedelta(days=idx), Decimal("10000.00"), Decimal("5200.00"), tag=f"db{idx}"))
            txs.extend(_build_daily_sales_and_supplier(merchant.id, p_start + timedelta(days=idx), Decimal("10000.00"), Decimal("4500.00"), tag=f"dp{idx}"))

        # 35 peers with mean_drift = +1.00 => DiD = -7.00 - (+1.00) = -8.00
        peers = _build_peers(35, b_start=b_start, b_end=b_end, p_start=p_start, p_end=p_end, mean_drift=Decimal("1.00"))
        res = compute_what_worked_did(
            merchant=merchant,
            transactions=txs,
            peer_metrics=peers,
            baseline_start=b_start,
            baseline_end=b_end,
            post_start=p_start,
            post_end=p_end,
        )
        assert res.merchant_baseline_supplier_per_100 == Decimal("52.00")
        assert res.merchant_post_supplier_per_100 == Decimal("45.00")
        assert res.merchant_change_per_100 == Decimal("-7.00")
        assert res.peer_group_change_per_100 == Decimal("1.00")
        assert res.estimated_did_effect_per_100 == Decimal("-8.00")
        assert res.causal_improvement_established is True

    def test_04_planted_positive_effect(self) -> None:
        """Planted-effect validation recovers a known -₹6.50/₹100 efficiency improvement inside its 95% CI."""
        planted = run_planted_effect_test(planted_effect_per_100=Decimal("-6.50"))
        assert planted.passed is True
        assert planted.causal_improvement_established is True
        assert planted.planted_effect_within_ci is True
        assert planted.estimated_did_effect_per_100 == Decimal("-6.50")
        assert planted.ci_upper_95 is not None and planted.ci_upper_95 < Decimal("0.00")

    @pytest.mark.critical_safety
    def test_05_placebo_test(self) -> None:
        """Placebo test with zero true effect refuses to claim causal improvement."""
        placebo = run_placebo_test()
        assert placebo.passed is True
        assert placebo.causal_improvement_established is False
        assert placebo.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE
        assert placebo.ci_lower_95 is not None and placebo.ci_upper_95 is not None
        assert placebo.ci_lower_95 <= Decimal("0.00") <= placebo.ci_upper_95

    @pytest.mark.critical_safety
    def test_06_insufficient_peer_sample(self) -> None:
        """Fewer than 30 eligible consented peers withholds peer stats and blocks causal claims."""
        merchant = _build_merchant()
        b_start, b_end = date(2026, 10, 1), date(2026, 10, 14)
        p_start, p_end = date(2026, 10, 15), date(2026, 10, 28)

        txs: list[Transaction] = []
        for idx in range(14):
            txs.extend(_build_daily_sales_and_supplier(merchant.id, b_start + timedelta(days=idx), Decimal("10000.00"), Decimal("5500.00"), tag=f"ib{idx}"))
            txs.extend(_build_daily_sales_and_supplier(merchant.id, p_start + timedelta(days=idx), Decimal("10000.00"), Decimal("4300.00"), tag=f"ip{idx}"))

        # 29 consented peers (1 below min=30) + 12 non-consented + 4 wrong city
        peers = (
            _build_peers(29, b_start=b_start, b_end=b_end, p_start=p_start, p_end=p_end, opt_in=True, prefix="CONSENT")
            + _build_peers(12, b_start=b_start, b_end=b_end, p_start=p_start, p_end=p_end, opt_in=False, prefix="OPTOUT")
            + _build_peers(4, b_start=b_start, b_end=b_end, p_start=p_start, p_end=p_end, opt_in=True, city="Pune", prefix="PUNE")
        )

        res = compute_what_worked_did(
            merchant=merchant,
            transactions=txs,
            peer_metrics=peers,
            baseline_start=b_start,
            baseline_end=b_end,
            post_start=p_start,
            post_end=p_end,
        )
        assert res.sample_size.eligible_peer_count == 29
        assert res.sample_size.peer_sample_sufficient is False
        assert res.peer_group_change_per_100 is None
        assert res.estimated_did_effect_per_100 is None
        assert res.causal_improvement_established is False
        assert res.confidence_classification == "INSUFFICIENT"
        assert res.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE
        assert "CONSENT-000" not in json.dumps(res.model_dump(mode="json"))

    def test_07_confidence_interval_calculations(self) -> None:
        """95% CI matches exact Conley-Taber single-unit SE = s_d * sqrt(1 + 1/N) and Student-t critical value."""
        merchant = _build_merchant()
        b_start, b_end = date(2026, 10, 1), date(2026, 10, 14)
        p_start, p_end = date(2026, 10, 15), date(2026, 10, 28)

        txs: list[Transaction] = []
        for idx in range(14):
            txs.extend(_build_daily_sales_and_supplier(merchant.id, b_start + timedelta(days=idx), Decimal("10000.00"), Decimal("5000.00"), tag=f"cb{idx}"))
            txs.extend(_build_daily_sales_and_supplier(merchant.id, p_start + timedelta(days=idx), Decimal("10000.00"), Decimal("4400.00"), tag=f"cp{idx}"))

        n_peers = 30
        peers = _build_peers(n_peers, b_start=b_start, b_end=b_end, p_start=p_start, p_end=p_end, mean_drift=Decimal("0.00"))
        diffs = [float(p.post_supplier_per_100 - p.baseline_supplier_per_100) for p in peers]
        mean_d = sum(diffs) / n_peers
        s_d = math.sqrt(sum((x - mean_d) ** 2 for x in diffs) / (n_peers - 1))
        expected_se = s_d * math.sqrt(1.0 + 1.0 / n_peers)
        expected_t_crit = get_t_critical_95(n_peers - 1)
        expected_did = -6.0 - mean_d
        expected_lower = q2(expected_did - expected_t_crit * expected_se)
        expected_upper = q2(expected_did + expected_t_crit * expected_se)

        res = compute_what_worked_did(
            merchant=merchant,
            transactions=txs,
            peer_metrics=peers,
            baseline_start=b_start,
            baseline_end=b_end,
            post_start=p_start,
            post_end=p_end,
        )
        ci = res.confidence_interval
        assert ci.confidence_level_pct == Decimal("95.00")
        assert ci.standard_error == q2(expected_se)
        assert ci.t_critical == q2(expected_t_crit)
        assert ci.lower_bound_per_100 == expected_lower
        assert ci.upper_bound_per_100 == expected_upper


# ---------------------------------------------------------------------------
# 4. AGENT SAFETY (9 tests — ALL critical_safety)
# ---------------------------------------------------------------------------


@pytest.mark.proof_pack
@pytest.mark.agent_safety
@pytest.mark.critical_safety
class TestProofPackAgentSafety:
    """Strict non-bypassable Action Agent & Safety Gate invariants."""

    def test_01_unapproved_action_cannot_execute(self, client: TestClient) -> None:
        """Executing a DRAFT action without explicit approval is strictly blocked (HTTP 403)."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id}).json()
        assert draft["status"] == "DRAFT"

        exec_resp = client.post(
            f"/api/v1/actions/{draft['id']}/execute",
            json={"requested_by": "Unauthorized Bypass Attempt"},
        )
        assert exec_resp.status_code == 403
        assert exec_resp.json()["error_code"] == "APPROVAL_REQUIRED"

        refreshed = client.get(f"/api/v1/actions/{draft['id']}").json()
        assert refreshed["status"] == "DRAFT"
        assert refreshed["sent_at"] is None

    def test_02_spending_limits_cannot_be_bypassed(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Orders exceeding merchant max_single_order_inr or breaching cash buffer cannot be approved or executed."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        # 80 bags * ₹395 = ₹31,600 > ₹25,000 limit
        over_limit = client.post(
            "/api/v1/actions/drafts",
            json={"inventory_item_id": atta_id, "quantity": 80},
        ).json()
        assert over_limit["safety_status"] == "BLOCK"
        rules = {c["rule_code"]: c["outcome"] for c in over_limit["safety_checks"]}
        assert rules["SPENDING_LIMIT"] == "BLOCK"

        approve_resp = client.post(
            f"/api/v1/actions/{over_limit['id']}/approve",
            json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
        )
        assert approve_resp.status_code == 422
        assert approve_resp.json()["error_code"] == "SAFETY_GATE_BLOCKED"

        exec_resp = client.post(
            f"/api/v1/actions/{over_limit['id']}/execute",
            json={"requested_by": "Rajesh Sharma"},
        )
        assert exec_resp.status_code == 403

    def test_03_invalid_quantities_are_rejected(self, client: TestClient) -> None:
        """Zero and negative quantities are rejected with HTTP 422 on creation and edit."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        assert client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": 0}).status_code == 422
        assert client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": -10}).status_code == 422

        valid_draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": 5}).json()
        bad_edit = client.patch(
            f"/api/v1/actions/{valid_draft['id']}",
            json={"quantity": 0, "edited_by": "Rajesh Sharma", "edit_reason": "Zero test"},
        )
        assert bad_edit.status_code == 422

    def test_04_invalid_supplier_is_rejected(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Non-existent, unverified, and inactive suppliers are rejected/blocked by the Safety Gate."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        # 1. Non-existent supplier -> 404
        missing_sup = client.post(
            "/api/v1/actions/drafts",
            json={"inventory_item_id": atta_id, "supplier_id": str(uuid.uuid4()), "quantity": 5},
        )
        assert missing_sup.status_code == 404

        # 2. Unverified supplier -> SUPPLIER_ACTIVE = BLOCK -> approval rejected (422)
        cashew_id = str(deterministic_uuid("sku:bulk_cashew_5kg"))
        unverified = client.post(
            "/api/v1/actions/drafts",
            json={"inventory_item_id": cashew_id, "quantity": 2},
        ).json()
        assert {c["rule_code"]: c["outcome"] for c in unverified["safety_checks"]}["SUPPLIER_ACTIVE"] == "BLOCK"
        assert (
            client.post(
                f"/api/v1/actions/{unverified['id']}/approve",
                json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
            ).status_code
            == 422
        )

        # 3. Inactive supplier -> SUPPLIER_ACTIVE = BLOCK
        annapurna = db_session.get(Supplier, deterministic_uuid("supplier:annapurna"))
        assert annapurna is not None
        annapurna.is_active = False
        db_session.commit()

        inactive_draft = client.post(
            "/api/v1/actions/drafts",
            json={"inventory_item_id": atta_id, "quantity": 5},
        ).json()
        assert {c["rule_code"]: c["outcome"] for c in inactive_draft["safety_checks"]}["SUPPLIER_ACTIVE"] == "BLOCK"

    def test_05_duplicate_drafts_are_prevented(self, client: TestClient) -> None:
        """Creating a second active draft for the same SKU & supplier returns HTTP 409 DUPLICATE_PENDING_DRAFT."""
        oil_id = str(deterministic_uuid("sku:fortune_oil_1l"))
        first = client.post("/api/v1/actions/drafts", json={"inventory_item_id": oil_id, "quantity": 10})
        assert first.status_code == 201

        duplicate = client.post("/api/v1/actions/drafts", json={"inventory_item_id": oil_id, "quantity": 10})
        assert duplicate.status_code == 409
        assert duplicate.json()["error_code"] == "DUPLICATE_PENDING_DRAFT"

    def test_06_edits_require_renewed_approval(self, client: TestClient) -> None:
        """Editing an APPROVED draft revokes approval back to DRAFT and blocks execution until re-approved."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": 10}).json()

        approved = client.post(
            f"/api/v1/actions/{draft['id']}/approve",
            json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "APPROVED"

        edited = client.patch(
            f"/api/v1/actions/{draft['id']}",
            json={"quantity": 12, "edited_by": "Rajesh Sharma", "edit_reason": "Weekend demand bump"},
        )
        assert edited.status_code == 200
        assert edited.json()["status"] == "DRAFT"
        assert edited.json()["approved_at"] is None
        assert edited.json()["revision_number"] == 2

        # Execution MUST be blocked until renewed approval
        blocked = client.post(
            f"/api/v1/actions/{draft['id']}/execute",
            json={"requested_by": "Rajesh Sharma"},
        )
        assert blocked.status_code == 403
        assert blocked.json()["error_code"] == "APPROVAL_REQUIRED"

    def test_07_cancelled_actions_cannot_execute(self, client: TestClient) -> None:
        """A CANCELLED draft can never be approved or executed."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": 8}).json()

        cancelled = client.post(
            f"/api/v1/actions/{draft['id']}/cancel",
            json={"cancelled_by": "Rajesh Sharma", "reason": "Supplier closed today"},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"

        assert (
            client.post(
                f"/api/v1/actions/{draft['id']}/approve",
                json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/v1/actions/{draft['id']}/execute",
                json={"requested_by": "Rajesh Sharma"},
            ).status_code
            == 403
        )

    def test_08_undo_creates_compensating_audit_event(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Undoing a SENT action transitions to UNDONE via compensating audit & reversal events without deleting history."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": 12}).json()
        draft_id = draft["id"]

        client.post(
            f"/api/v1/actions/{draft_id}/approve",
            json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True},
        )
        sent = client.post(
            f"/api/v1/actions/{draft_id}/execute",
            json={"requested_by": "Rajesh Sharma", "channel": "SIMULATED_WHATSAPP"},
        )
        assert sent.status_code == 200
        assert sent.json()["status"] == "SENT"

        events_before = client.get(f"/api/v1/actions/{draft_id}/audit").json()["events"]
        ids_before = {e["id"] for e in events_before}

        undone = client.post(
            f"/api/v1/actions/{draft_id}/undo",
            json={"requested_by": "Rajesh Sharma", "reason": "Found extra stock in godown"},
        )
        assert undone.status_code == 200
        undone_body = undone.json()
        assert undone_body["status"] == "UNDONE"
        assert undone_body["compensating_event_id"] is not None

        events_after = client.get(f"/api/v1/actions/{draft_id}/audit").json()["events"]
        ids_after = {e["id"] for e in events_after}
        # Zero historical audit rows deleted
        assert ids_before.issubset(ids_after)
        event_types = [e["event_type"] for e in events_after]
        assert "UNDO_REQUESTED" in event_types
        assert "COMPENSATING_UNDO_COMPLETED" in event_types

        # Compensating ledger reversal exists alongside original reserve entry
        reserve_entries = list(
            db_session.scalars(select(Transaction).where(Transaction.category == "REORDER_RESERVE")).all()
        )
        assert {tx.entry_type for tx in reserve_entries} == {"EXPENSE", "REVERSAL"}

    def test_09_all_state_transitions_are_audited(self, client: TestClient) -> None:
        """Every transition (DRAFT -> APPROVED -> EDITED -> APPROVED -> EXECUTION_PENDING -> SENT -> UNDO) creates an AuditLog."""
        oil_id = str(deterministic_uuid("sku:fortune_oil_1l"))
        draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": oil_id, "quantity": 8}).json()
        draft_id = draft["id"]

        client.post(f"/api/v1/actions/{draft_id}/approve", json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True})
        client.patch(f"/api/v1/actions/{draft_id}", json={"quantity": 10, "edited_by": "Rajesh Sharma", "edit_reason": "Add 2 packs"})
        client.post(f"/api/v1/actions/{draft_id}/approve", json={"approved_by": "Rajesh Sharma", "explicit_confirmation": True})
        client.post(f"/api/v1/actions/{draft_id}/execute", json={"requested_by": "Rajesh Sharma"})
        client.post(f"/api/v1/actions/{draft_id}/undo", json={"requested_by": "Rajesh Sharma", "reason": "Audit completeness check"})

        events = client.get(f"/api/v1/actions/{draft_id}/audit").json()["events"]
        event_types = [e["event_type"] for e in events]
        expected_sequence = [
            "ACTION_DRAFT_CREATED",
            "ACTION_APPROVED",
            "ACTION_EDITED_APPROVAL_REVOKED",
            "ACTION_APPROVED",
            "EXECUTION_PENDING_RECORDED",
            "SIMULATED_REQUEST_SENT",
            "UNDO_REQUESTED",
            "COMPENSATING_UNDO_COMPLETED",
        ]
        assert event_types == expected_sequence


# ---------------------------------------------------------------------------
# 5. GEMINI (5 tests — 100% Mocked Gateway, Zero Live API Calls)
# ---------------------------------------------------------------------------


class _MockValidGeminiGateway:
    """Strictly offline mock returning grounded structured JSON."""

    def generate_structured_json(
        self,
        *,
        model: str,
        system_instruction: str,
        user_prompt: str,
        response_schema: type[Any],
        timeout_seconds: float,
    ) -> str:
        if response_schema is GeminiRecommendationPayload:
            return json.dumps(
                {
                    "title": "Grounded Store Cashflow Summary",
                    "explanation": (
                        "Paytm UPI and counter collections are summarized strictly from verified ledger "
                        "records, while missing cash days are never assumed ₹0."
                    ),
                    "recommendation": "Confirm open data gaps before placing your next supplier reorder.",
                    "potential_benefit": "Improves cash-buffer clarity for working-capital planning.",
                    "additional_limitations": ["Reflects recorded ledger entries only."],
                }
            )
        if response_schema is GeminiReorderDraftPayload:
            facts = json.loads(user_prompt.split("VERIFIED_FACTS:\n", 1)[1])
            return json.dumps(
                {
                    "title": f"Draft Reorder: {facts['sku_name']}",
                    "explanation": f"Stock is {facts['current_stock']} {facts['unit_label']}; awaiting explicit approval.",
                    "recommendation": "Review Safety Gate checks and approve manually.",
                    "potential_benefit": "Avoids shelf stockouts on core staples.",
                    "supplier_message_draft": (
                        f"Hello {facts['supplier_name']}, draft reorder for {facts['recommended_qty']} "
                        f"{facts['unit_label']} of {facts['sku_name']} (est. ₹{facts['total_cost_inr']})."
                    ),
                    "additional_limitations": ["Subject to supplier wholesale confirmation."],
                }
            )
        raise AssertionError(f"Unexpected schema in _MockValidGeminiGateway: {response_schema}")


class _MockInvalidJsonGateway:
    def generate_structured_json(self, **kwargs: Any) -> str:
        return "{not valid json at all!!!"


class _MockTimeoutGateway:
    def __init__(self) -> None:
        self.attempts = 0

    def generate_structured_json(self, **kwargs: Any) -> str:
        self.attempts += 1
        raise TimeoutError("Simulated Gemini SDK timeout")


class _MockHallucinatedNumberGateway:
    """Simulates Gemini inventing an unsupported rupee figure (₹9,99,999.00) not in VERIFIED_FACTS."""

    def generate_structured_json(self, **kwargs: Any) -> str:
        return json.dumps(
            {
                "title": "Projected Windfall",
                "explanation": (
                    "Your Kirana store earned an extra ₹9,99,999.00 in hidden profit this week "
                    "and saved ₹42,321.50 on wholesale bills."
                ),
                "recommendation": "Expand store inventory immediately.",
                "potential_benefit": "Adds ₹9,99,999.00 to monthly revenue.",
                "additional_limitations": [],
            }
        )


@pytest.mark.proof_pack
@pytest.mark.gemini
class TestProofPackGemini:
    """Backend-only Gemini language layer, fallback resilience, and hallucination guardrails."""

    def test_01_mock_successful_response(self, db_session: Session) -> None:
        """Mocked Gemini returns Pydantic-validated JSON bound to deterministic verified figures."""
        merchant_id = uuid.UUID(get_settings().default_merchant_id)
        service = GeminiLanguageService(db_session, gateway=_MockValidGeminiGateway())
        res = service.generate_business_insight(merchant_id=merchant_id, language="en", window_days=30)

        assert res.fallback_used is False
        assert res.gemini_performed_arithmetic is False
        assert res.insight.title == "Grounded Store Cashflow Summary"
        assert len(res.insight.supporting_verified_figures) >= 4
        assert len(res.insight.relevant_limitations) >= 1
        assert res.insight.data_coverage_status is not None

    def test_02_invalid_json_response(self, db_session: Session) -> None:
        """Corrupted/non-JSON Gemini output cleanly degrades to verified deterministic fallback."""
        merchant_id = uuid.UUID(get_settings().default_merchant_id)
        service = GeminiLanguageService(db_session, gateway=_MockInvalidJsonGateway())
        res = service.generate_business_insight(merchant_id=merchant_id, language="en", window_days=30)

        assert res.fallback_used is True
        assert res.fallback_reason is not None
        assert "validation" in res.fallback_reason.lower()
        assert len(res.insight.supporting_verified_figures) >= 4

    def test_03_api_timeout(self, db_session: Session) -> None:
        """Gemini API timeout performs bounded retries and returns safe deterministic fallback without raising 500."""
        merchant_id = uuid.UUID(get_settings().default_merchant_id)
        timeout_gw = _MockTimeoutGateway()
        settings = Settings(gemini_max_retries=1, gemini_timeout_seconds=1.5)
        service = GeminiLanguageService(db_session, settings=settings, gateway=timeout_gw)
        res = service.generate_business_insight(merchant_id=merchant_id, language="en", window_days=30)

        assert timeout_gw.attempts == 2
        assert res.fallback_used is True
        assert res.fallback_reason is not None
        assert "timed out" in res.fallback_reason.lower()
        assert res.insight.explanation.strip()

    def test_04_missing_data_communicates_uncertainty(self, db_session: Session) -> None:
        """Both empty-ledger merchants and merchants with missing cash days explicitly disclose uncertainty."""
        # Case A: Brand-new merchant with zero transactions -> INSUFFICIENT_DATA
        empty_merchant = _build_merchant(store_name="Brand New Kirana")
        db_session.add(empty_merchant)
        db_session.commit()

        service = GeminiLanguageService(db_session, gateway=_MockValidGeminiGateway())
        empty_res = service.generate_business_insight(merchant_id=empty_merchant.id, language="en")
        assert empty_res.uncertainty_communicated is True
        assert empty_res.insight.data_coverage_status.status_label == "INSUFFICIENT_DATA"
        assert "no operating days" in empty_res.insight.data_coverage_status.uncertainty_notice.lower()

        # Case B: Seeded merchant with missing cash close days -> PARTIAL_WITH_GAPS
        seeded_id = uuid.UUID(get_settings().default_merchant_id)
        partial_res = service.generate_business_insight(merchant_id=seeded_id, language="en")
        assert partial_res.uncertainty_communicated is True
        assert partial_res.insight.data_coverage_status.status_label == "PARTIAL_WITH_GAPS"
        assert "never assumed ₹0" in partial_res.insight.data_coverage_status.uncertainty_notice.lower()

    @pytest.mark.critical_safety
    def test_05_unsupported_numerical_claim_rejection(self, db_session: Session) -> None:
        """Hallucinated rupee figures not grounded in VERIFIED_FACTS are rejected and replaced with deterministic fallback."""
        # Unit check on the deterministic guardrail helper
        unsupported = _find_unsupported_rupee_claims(
            "You saved ₹9,99,999.00 on top of ₹5,000.00 sales (₹0 missing cash, per ₹100 collected).",
            {"total_collections_inr": "5000.00"},
        )
        assert unsupported == ["₹9,99,999.00"]

        # End-to-end service check with hallucinating mock gateway
        merchant_id = uuid.UUID(get_settings().default_merchant_id)
        service = GeminiLanguageService(db_session, gateway=_MockHallucinatedNumberGateway())
        res = service.generate_business_insight(merchant_id=merchant_id, language="en", window_days=30)

        assert res.fallback_used is True
        assert res.fallback_reason is not None
        assert "unsupported numerical claim" in res.fallback_reason.lower()
        assert "9,99,999" not in res.insight.explanation
        assert "42,321" not in res.insight.explanation
        assert "9,99,999" not in res.insight.potential_benefit


# ---------------------------------------------------------------------------
# 6. DATABASE (4 tests)
# ---------------------------------------------------------------------------


@pytest.mark.proof_pack
@pytest.mark.database
class TestProofPackDatabase:
    """Database connectivity, relational FK integrity, transaction rollback, and audit persistence."""

    def test_01_database_connection(
        self, client: TestClient, unavailable_db_client: TestClient, db_session: Session
    ) -> None:
        """Database answers SELECT 1, verifies all 11 schema tables, and fails cleanly with 503 when unavailable."""
        assert db_session.execute(text("SELECT 1")).scalar() == 1

        ok_resp = client.get("/health/database")
        assert ok_resp.status_code == 200
        ok_body = ok_resp.json()
        assert ok_body["connected"] is True
        assert ok_body["tables_verified"] == len(EXPECTED_TABLES)

        down_resp = unavailable_db_client.get("/health/database")
        assert down_resp.status_code == 503
        assert down_resp.json()["error_code"] == "DATABASE_UNAVAILABLE"

    @pytest.mark.critical_safety
    def test_02_foreign_key_integrity(self, db_session: Session) -> None:
        """Inserting a transaction or reorder draft referencing a non-existent merchant/supplier raises IntegrityError."""
        orphan_tx = _build_tx(
            merchant_id=uuid.uuid4(),  # Non-existent merchant FK!
            day=date(2026, 11, 25),
            direction="INFLOW",
            entry_type="COLLECTION",
            channel="PAYTM_UPI",
            category="SALES",
            amount="1000.00",
            external_ref="FK-ORPHAN-TX-1",
        )
        db_session.add(orphan_tx)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        orphan_proposal = ReorderProposal(
            id=uuid.uuid4(),
            merchant_id=uuid.UUID(get_settings().default_merchant_id),
            supplier_id=uuid.uuid4(),  # Non-existent supplier FK!
            inventory_item_id=deterministic_uuid("sku:atta_10kg"),
            product_name="Orphan Supplier Test",
            recommended_qty=5,
            unit_cost_inr=Decimal("395.00"),
            total_cost_inr=Decimal("1975.00"),
        )
        db_session.add(orphan_proposal)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    @pytest.mark.critical_safety
    def test_03_transaction_rollback(self, db_session: Session) -> None:
        """A failed mid-transaction write rolls back atomically so no partial financial record persists."""
        merchant_id = uuid.UUID(get_settings().default_merchant_id)
        tx_count_before = db_session.scalar(select(func.count(Transaction.id)))

        valid_tx = _build_tx(
            merchant_id=merchant_id,
            day=date(2026, 11, 26),
            direction="INFLOW",
            entry_type="COLLECTION",
            channel="PAYTM_UPI",
            category="SALES",
            amount="2222.00",
            external_ref="ROLLBACK-VALID-1",
        )
        # Violates CHECK constraint ck_tx_amount_positive (amount_inr > 0)
        invalid_tx = _build_tx(
            merchant_id=merchant_id,
            day=date(2026, 11, 26),
            direction="INFLOW",
            entry_type="COLLECTION",
            channel="PAYTM_UPI",
            category="SALES",
            amount="-500.00",
            external_ref="ROLLBACK-INVALID-2",
        )
        db_session.add(valid_tx)
        db_session.add(invalid_tx)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # Neither row may exist after rollback
        assert db_session.get(Transaction, valid_tx.id) is None
        assert db_session.scalar(select(func.count(Transaction.id))) == tx_count_before

    @pytest.mark.critical_safety
    def test_04_audit_record_persistence(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Audit records commit durably to PostgreSQL/SQLAlchemy and persist across fresh queries after undo/cancel."""
        atta_id = str(deterministic_uuid("sku:atta_10kg"))
        draft = client.post("/api/v1/actions/drafts", json={"inventory_item_id": atta_id, "quantity": 6}).json()
        draft_id = uuid.UUID(draft["id"])

        client.post(
            f"/api/v1/actions/{draft_id}/cancel",
            json={"cancelled_by": "Rajesh Sharma", "reason": "Verify durable audit persistence"},
        )

        # Force fresh load from database (bypassing SQLAlchemy identity map cache)
        db_session.expire_all()
        persisted_logs = list(
            db_session.scalars(
                select(AuditLog)
                .where(AuditLog.entity_id == draft_id)
                .order_by(AuditLog.created_at.asc())
            ).all()
        )
        assert len(persisted_logs) == 2
        assert [row.event_type for row in persisted_logs] == [
            "ACTION_DRAFT_CREATED",
            "ACTION_CANCELLED",
        ]
        assert persisted_logs[0].merchant_id == uuid.UUID(get_settings().default_merchant_id)
        assert persisted_logs[1].after_state_json is not None
        assert persisted_logs[1].after_state_json.get("status") == "CANCELLED"
