"""Comprehensive pytest suite for Money Map Financial Intelligence & Smart Gap-Filling.

Verifies every deterministic calculation and accounting guardrail:
- Total collections, Paytm UPI, Other UPI, Cash collections
- Supplier expenditure, Operating expenses, Net cash movement
- Supplier expenditure % of collections & spend per ₹100 of collections
- Daily, weekly, and monthly Pandas summaries
- Week-over-week changes
- Unexplained cash gaps (missing cash is NEVER assumed ₹0.00)
- Missing/incomplete expenses are NEVER treated as confirmed income
- Duplicate transaction prevention (DB unique external_ref + Pandas deduplication)
- Zero double-counting of internal bank settlement transfers
- Explicit distinction between confirmed actual records and merchant estimates
- Customer refunds/reversals and supplier/expense reversals
- Smart Gap-Filling merchant responses and live data coverage recalculation
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, Merchant, Transaction
from app.services.money_map_engine import compute_money_map_from_transactions


def _make_merchant() -> Merchant:
    return Merchant(
        id=uuid.uuid4(),
        store_name="Unit Test Kirana",
        owner_name="Test Owner",
        category="kirana_grocery",
        city="Bengaluru",
        preferred_language="en",
        min_cash_buffer_inr=Decimal("15000.00"),
        max_single_order_inr=Decimal("25000.00"),
        peer_sharing_opt_in=True,
    )


def _make_tx(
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
        occurred_at=datetime(day.year, day.month, day.day, 14, 0, tzinfo=timezone.utc),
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


def test_core_collections_expenses_ratios_and_net_movement() -> None:
    """Verify exact Decimal math for collections, expenses, ratios, spend per ₹100, and net movement."""
    merchant = _make_merchant()
    d1 = date(2026, 11, 20)

    txs = [
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="5000.00", external_ref="P1", source_classification="PAYTM_SETTLEMENT"),
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="OTHER_UPI", category="SALES", amount="3000.00", external_ref="O1", source_classification="BANK_FEED"),
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="2000.00", external_ref="C1", source_classification="MERCHANT_ACTUAL"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="4500.00", external_ref="S1", counterparty="Annapurna Staples"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="BANK_TRANSFER", category="RENT", amount="1500.00", external_ref="R1", counterparty="Landlord", source_classification="BANK_FEED"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UTILITY", amount="500.00", external_ref="U1", counterparty="BESCOM"),
    ]

    result = compute_money_map_from_transactions(
        merchant=merchant, transactions=txs, window_days=7, anchor_date=d1
    )

    assert result.paytm_upi_collections_inr == Decimal("5000.00")
    assert result.other_upi_collections_inr == Decimal("3000.00")
    assert result.cash_collections_inr == Decimal("2000.00")
    assert result.total_collections_inr == Decimal("10000.00")
    assert result.supplier_expenditure_inr == Decimal("4500.00")
    assert result.operating_expenses_inr == Decimal("2000.00")
    assert result.net_cash_movement_inr == Decimal("3500.00")
    # 4500 / 10000 * 100 = 45.00% and ₹45.00 per ₹100 collected
    assert result.supplier_expenditure_pct_of_collections == Decimal("45.00")
    assert result.supplier_spend_per_100_inr == Decimal("45.00")


def test_internal_transfers_excluded_and_duplicates_prevented() -> None:
    """Internal bank sweeps must never double-count sales; duplicate external_refs must be dropped."""
    merchant = _make_merchant()
    d1 = date(2026, 11, 20)

    txs = [
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4000.00", external_ref="DUP-KEY-1"),
        # Duplicate feed row with same external_ref -> must be deduplicated in Pandas!
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4000.00", external_ref="DUP-KEY-1"),
        # Internal sweep of the ₹4,000 from Paytm to HDFC Bank -> must NOT double-count collections!
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="INTERNAL_TRANSFER", channel="BANK_TRANSFER", category="INTERNAL_TRANSFER", amount="4000.00", external_ref="SWEEP-1", source_classification="INTERNAL_TRANSFER"),
    ]

    result = compute_money_map_from_transactions(
        merchant=merchant, transactions=txs, window_days=7, anchor_date=d1
    )

    assert result.duplicates_prevented_count == 1
    assert result.excluded_internal_transfers_count == 1
    assert result.excluded_internal_transfers_inr == Decimal("4000.00")
    assert result.paytm_upi_collections_inr == Decimal("4000.00")
    assert result.total_collections_inr == Decimal("4000.00")
    assert result.net_cash_movement_inr == Decimal("4000.00")


def test_refunds_and_reversals_reduce_matching_buckets_accurately() -> None:
    """Customer refunds reduce collections; supplier/opex reversals reduce respective expense buckets."""
    merchant = _make_merchant()
    d1 = date(2026, 11, 21)

    txs = [
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="6000.00", external_ref="C-P1"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="REFUND", channel="PAYTM_UPI", category="SALES", amount="450.50", external_ref="RF-P1"),
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="OTHER_UPI", category="SALES", amount="2000.00", external_ref="C-O1", source_classification="BANK_FEED"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="REVERSAL", channel="OTHER_UPI", category="SALES", amount="149.50", external_ref="RV-O1", source_classification="BANK_FEED"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="3000.00", external_ref="SUP-1"),
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="REVERSAL", channel="PAYTM_UPI", category="SUPPLIER_PAYOUT", amount="500.00", external_ref="SUP-REV-1"),
        _make_tx(merchant.id, d1, direction="OUTFLOW", entry_type="EXPENSE", channel="PAYTM_UPI", category="UTILITY", amount="1000.00", external_ref="OPEX-1"),
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="REFUND", channel="PAYTM_UPI", category="UTILITY", amount="100.00", external_ref="OPEX-REV-1"),
    ]

    result = compute_money_map_from_transactions(
        merchant=merchant, transactions=txs, window_days=7, anchor_date=d1
    )

    assert result.paytm_upi_collections_inr == Decimal("5549.50")
    assert result.other_upi_collections_inr == Decimal("1850.50")
    assert result.total_collections_inr == Decimal("7400.00")
    assert result.supplier_expenditure_inr == Decimal("2500.00")
    assert result.operating_expenses_inr == Decimal("900.00")
    assert result.net_cash_movement_inr == Decimal("4000.00")
    assert result.refunds_and_reversals.customer_refunds_reversals_inr == Decimal("600.00")
    assert result.refunds_and_reversals.supplier_refunds_reversals_inr == Decimal("500.00")
    assert result.refunds_and_reversals.operating_expense_reversals_inr == Decimal("100.00")
    assert result.refunds_and_reversals.refund_reversal_count == 4


def test_missing_cash_is_never_assumed_zero_and_actual_vs_estimate_separated() -> None:
    """Missing cash days stay None in daily summary, flagged as unexplained gaps, and estimates stay separate."""
    merchant = _make_merchant()
    d1 = date(2026, 11, 18)
    d2 = date(2026, 11, 19)  # Missing cash day!
    d3 = date(2026, 11, 20)  # Merchant estimate cash day!

    txs = [
        # Day 1: Paytm + Confirmed Cash actual
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4000.00", external_ref="D1-P"),
        _make_tx(merchant.id, d1, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="2000.00", external_ref="D1-C", source_classification="MERCHANT_ACTUAL", confidence_level="CONFIRMED"),
        # Day 2: Paytm only -> cash entry MISSING!
        _make_tx(merchant.id, d2, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="4500.00", external_ref="D2-P"),
        # Day 3: Paytm + Merchant Estimated Cash + Incomplete Expense
        _make_tx(merchant.id, d3, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="5000.00", external_ref="D3-P"),
        _make_tx(merchant.id, d3, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="1800.00", external_ref="D3-C", source_classification="MERCHANT_ESTIMATE", confidence_level="ESTIMATED", is_verified=False),
        _make_tx(merchant.id, d3, direction="OUTFLOW", entry_type="EXPENSE", channel="CASH", category="OPERATING_EXPENSE", amount="700.00", external_ref="D3-E", counterparty="", source_classification="MERCHANT_ESTIMATE", confidence_level="INCOMPLETE", is_verified=False),
    ]

    result = compute_money_map_from_transactions(
        merchant=merchant, transactions=txs, window_days=7, anchor_date=d3
    )

    # Day 2 cash MUST be None (not Decimal("0.00")) and cash_entry_missing=True
    day2_summary = next(d for d in result.daily_summaries if d.period_start == d2)
    assert day2_summary.cash_collections_inr is None
    assert day2_summary.cash_entry_missing is True

    # Unexplained gap detects Day 2 with cash_assumed_zero=False
    assert result.unexplained_cash_gaps.missing_cash_days_count == 1
    assert result.unexplained_cash_gaps.missing_cash_days[0].missing_date == d2
    assert result.unexplained_cash_gaps.missing_cash_days[0].cash_assumed_zero is False
    assert result.unexplained_cash_gaps.incomplete_expense_count == 1
    assert result.unexplained_cash_gaps.incomplete_expense_inr == Decimal("700.00")

    # Actual vs Estimate separation:
    # Actual collections = 4000 + 2000 + 4500 + 5000 = 15500; Estimate collections = 1800
    assert result.actual_vs_estimate.confirmed_actual_collections_inr == Decimal("15500.00")
    assert result.actual_vs_estimate.merchant_estimate_collections_inr == Decimal("1800.00")
    # Incomplete expense of ₹700 MUST still reduce net cash movement (never treated as income!)
    assert result.operating_expenses_inr == Decimal("700.00")
    assert result.net_cash_movement_inr == Decimal("16600.00")


def test_daily_weekly_monthly_summaries_and_week_over_week_changes() -> None:
    """Verify Pandas daily, weekly, monthly groupings and exact WoW absolute & % changes."""
    merchant = _make_merchant()
    # Prior week: Oct 29 -> ₹5,000 Paytm; Current week: Nov 5 -> ₹6,000 Paytm (+₹1,000, +20.00%)
    prev_day = date(2026, 10, 29)
    curr_day = date(2026, 11, 5)

    txs = [
        _make_tx(merchant.id, prev_day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="5000.00", external_ref="W1-P"),
        _make_tx(merchant.id, prev_day, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="1000.00", external_ref="W1-C", source_classification="MERCHANT_ACTUAL"),
        _make_tx(merchant.id, curr_day, direction="INFLOW", entry_type="COLLECTION", channel="PAYTM_UPI", category="SALES", amount="6000.00", external_ref="W2-P"),
        _make_tx(merchant.id, curr_day, direction="INFLOW", entry_type="COLLECTION", channel="CASH", category="SALES", amount="1500.00", external_ref="W2-C", source_classification="MERCHANT_ACTUAL"),
    ]

    result = compute_money_map_from_transactions(
        merchant=merchant, transactions=txs, window_days=30, anchor_date=curr_day
    )

    assert len(result.daily_summaries) == 2
    assert len(result.weekly_summaries) == 2
    assert len(result.monthly_summaries) == 2  # 2026-10 and 2026-11
    assert [m.period_label for m in result.monthly_summaries] == ["2026-10", "2026-11"]

    # WoW: Paytm 6000 vs 5000 => +1000 (+20.00%); Total 7500 vs 6000 => +1500 (+25.00%)
    assert result.week_over_week.paytm_upi_collections.current_7d_inr == Decimal("6000.00")
    assert result.week_over_week.paytm_upi_collections.previous_7d_inr == Decimal("5000.00")
    assert result.week_over_week.paytm_upi_collections.delta_inr == Decimal("1000.00")
    assert result.week_over_week.paytm_upi_collections.pct_change == Decimal("20.00")
    assert result.week_over_week.total_collections.pct_change == Decimal("25.00")


def test_api_money_map_and_smart_gap_filling_recalculates_coverage(
    client: TestClient, db_session: Session
) -> None:
    """End-to-end API test: Money Map -> list gaps -> answer cash, expense, and uncat gaps -> verify coverage increases."""
    mm_resp = client.get("/api/v1/money-map?window_days=30")
    assert mm_resp.status_code == 200
    mm_data = mm_resp.json()
    assert mm_data["calculation_engine"] == "DETERMINISTIC_PYTHON_PANDAS_DECIMAL"
    assert Decimal(mm_data["paytm_upi_collections_inr"]) > Decimal("0")
    assert Decimal(mm_data["other_upi_collections_inr"]) > Decimal("0")
    assert Decimal(mm_data["cash_collections_inr"]) > Decimal("0")
    assert Decimal(mm_data["excluded_internal_transfers_inr"]) > Decimal("0")
    assert mm_data["unexplained_cash_gaps"]["missing_cash_days_count"] == 2

    gaps_resp = client.get("/api/v1/money-map/gaps?status=OPEN")
    assert gaps_resp.status_code == 200
    gaps_body = gaps_resp.json()
    assert gaps_body["open_count"] == 6
    initial_coverage = Decimal(gaps_body["data_coverage"]["overall_data_coverage_pct"])

    # 1. Answer a MISSING_CASH_CLOSE gap with a merchant estimate
    cash_gap = next(g for g in gaps_body["gaps"] if g["gap_type"] == "MISSING_CASH_CLOSE")
    res1 = client.post(
        f"/api/v1/money-map/gaps/{cash_gap['id']}/respond",
        json={
            "action": "RECORD_ESTIMATE",
            "amount_inr": "2750.00",
            "notes": "Approximate evening cash drawer tally",
        },
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert body1["gap"]["status"] == "RESOLVED"
    assert body1["affected_transaction"]["source_classification"] == "MERCHANT_ESTIMATE"
    assert body1["affected_transaction"]["confidence_level"] == "ESTIMATED"
    cov_after_cash = Decimal(body1["data_coverage_after"]["overall_data_coverage_pct"])
    assert cov_after_cash > initial_coverage

    # 2. Attempt to classify an incomplete outflow expense as SALES -> must be REJECTED (422)
    inc_gap = next(g for g in gaps_body["gaps"] if g["gap_type"] == "INCOMPLETE_EXPENSE")
    bad_inc = client.post(
        f"/api/v1/money-map/gaps/{inc_gap['id']}/respond",
        json={
            "action": "COMPLETE_EXPENSE",
            "category": "SALES",
            "counterparty": "Packaging Supplier",
        },
    )
    assert bad_inc.status_code == 422
    assert bad_inc.json()["error_code"] == "BUSINESS_VALIDATION_ERROR"

    # 3. Properly complete the incomplete expense -> coverage rises again
    res2 = client.post(
        f"/api/v1/money-map/gaps/{inc_gap['id']}/respond",
        json={
            "action": "COMPLETE_EXPENSE",
            "category": "OPERATING_EXPENSE",
            "counterparty": "Balaji Packaging Bags",
            "notes": "Carry bags and billing rolls receipt verified",
        },
    )
    assert res2.status_code == 200
    cov_after_exp = Decimal(res2.json()["data_coverage_after"]["overall_data_coverage_pct"])
    assert cov_after_exp > cov_after_cash

    # 4. Categorize an UNCATEGORIZED_TXN -> coverage rises further and AuditLog records all 3
    uncat_gap = next(g for g in gaps_body["gaps"] if g["gap_type"] == "UNCATEGORIZED_TXN")
    res3 = client.post(
        f"/api/v1/money-map/gaps/{uncat_gap['id']}/respond",
        json={
            "action": "CATEGORIZE",
            "category": "SUPPLIER_PAYOUT",
            "notes": "Confirmed wholesale delivery transport fee",
        },
    )
    assert res3.status_code == 200
    cov_after_uncat = Decimal(res3.json()["data_coverage_after"]["overall_data_coverage_pct"])
    assert cov_after_uncat > cov_after_exp

    audit_count = (
        db_session.query(AuditLog)
        .filter(AuditLog.event_type == "SMART_GAP_RESOLVED")
        .count()
    )
    assert audit_count == 3


def test_api_duplicate_transaction_rejected_with_409(client: TestClient) -> None:
    """Submitting the same external_ref twice must return HTTP 409 DUPLICATE_TRANSACTION."""
    payload = {
        "external_ref": "UNIQUE-PAYTM-TXN-9991",
        "occurred_at": "2026-11-28T10:30:00Z",
        "direction": "INFLOW",
        "entry_type": "COLLECTION",
        "channel": "PAYTM_UPI",
        "category": "SALES",
        "amount_inr": "1250.00",
        "counterparty": "Paytm QR Customer",
        "notes": "Morning grocery bill",
        "source_classification": "PAYTM_SETTLEMENT",
        "confidence_level": "CONFIRMED",
    }
    first = client.post("/api/v1/money-map/transactions", json=payload)
    assert first.status_code == 201

    duplicate = client.post("/api/v1/money-map/transactions", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error_code"] == "DUPLICATE_TRANSACTION"


def test_api_money_map_custom_date_range_and_channel_shares(client: TestClient) -> None:
    """Custom start_date/end_date filters slice deterministically and expose Python channel shares."""
    full_resp = client.get("/api/v1/money-map?window_days=30")
    assert full_resp.status_code == 200
    full_data = full_resp.json()

    assert full_data["paytm_upi_share_pct"] is not None
    assert full_data["other_upi_share_pct"] is not None
    assert full_data["cash_share_pct"] is not None
    assert "45%" in full_data["data_coverage"]["formula_explanation"]

    start = full_data["window_start"]
    end = full_data["window_end"]
    custom_resp = client.get(f"/api/v1/money-map?start_date={start}&end_date={end}")
    assert custom_resp.status_code == 200
    custom_data = custom_resp.json()
    assert custom_data["window_start"] == start
    assert custom_data["window_end"] == end
    assert Decimal(custom_data["total_collections_inr"]) == Decimal(
        full_data["total_collections_inr"]
    )

    # Reject inverted range
    bad_range = client.get(f"/api/v1/money-map?start_date={end}&end_date={start}")
    if start != end:
        assert bad_range.status_code == 422

    # Reject half-specified range
    half_range = client.get(f"/api/v1/money-map?start_date={start}")
    assert half_range.status_code == 422


def test_api_edit_gap_response_updates_ledger_and_audit_trail(
    client: TestClient, db_session: Session
) -> None:
    """Merchant can edit a previously saved estimate into a confirmed actual with audit trail."""
    gaps_resp = client.get("/api/v1/money-map/gaps?status=OPEN")
    assert gaps_resp.status_code == 200
    gaps_body = gaps_resp.json()
    assert gaps_body["missing_cash_days_count"] >= 1
    assert gaps_body["actual_vs_estimate"] is not None

    cash_gap = next(g for g in gaps_body["gaps"] if g["gap_type"] == "MISSING_CASH_CLOSE")

    # Step 1: Save an estimate first
    first_res = client.post(
        f"/api/v1/money-map/gaps/{cash_gap['id']}/respond",
        json={
            "action": "RECORD_ESTIMATE",
            "amount_inr": "2400.00",
            "notes": "Initial rough estimate",
        },
    )
    assert first_res.status_code == 200
    assert first_res.json()["gap"]["confidence_level"] == "ESTIMATED"

    # Step 2: Edit response after checking cash register slip -> upgrade to CONFIRMED
    edit_res = client.patch(
        f"/api/v1/money-map/gaps/{cash_gap['id']}/response",
        json={
            "action": "CONFIRM_ACTUAL",
            "amount_inr": "2750.00",
            "notes": "Verified exact cash register count",
        },
    )
    assert edit_res.status_code == 200
    edit_body = edit_res.json()
    assert edit_body["gap"]["confidence_level"] == "CONFIRMED"
    assert edit_body["gap"]["merchant_response"]["amount_inr"] == "2750.00"
    assert Decimal(edit_body["updated_total_collections_inr"]) > Decimal(
        first_res.json()["updated_total_collections_inr"]
    )
    assert edit_body["updated_supplier_expenditure_inr"] is not None

    edited_audits = (
        db_session.query(AuditLog)
        .filter(AuditLog.event_type == "SMART_GAP_EDITED")
        .count()
    )
    assert edited_audits == 1

