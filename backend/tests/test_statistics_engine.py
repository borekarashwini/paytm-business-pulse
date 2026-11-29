"""Comprehensive pytest suite for Statistical Analysis & Peer-Controlled 'What Worked?'.

Covers:
1. Weekday-based historical baselines (median, mean, MAD)
2. 7-day daily and 4-week weekly rolling averages
3. Robust Median + MAD anomaly detection (spike, drop, zero-MAD safety)
4. Supplier spending trend slope & weekly comparisons
5. Peer-group privacy & eligibility rules:
   - Minimum 30 eligible peers strictly enforced
   - Non-consented peers strictly excluded
   - Mismatched business characteristics strictly excluded
   - Zero individual peer hashes/transactions leaked in responses
   - Comparison periods & methodology recorded
6. Difference-in-Differences outcome measurement ("What Worked?")
7. Planted-effect tests (known -₹6.00/₹100 and -₹8.50/₹100 efficiency gains)
8. Placebo tests (zero-effect control, fake historical action date, & adverse-direction guard)
9. API endpoints: /api/v1/analytics/overview, /what-worked, /validation-checks
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import uuid

from fastapi.testclient import TestClient

from app.models.entities import Merchant, PeerCohortMetric, Transaction
from app.schemas.statistics import INSUFFICIENT_EVIDENCE_MESSAGE
from app.services.statistics_engine import (
    compute_statistical_analysis_from_transactions,
    compute_what_worked_did,
    run_placebo_test,
    run_planted_effect_test,
)


def _make_merchant(
    *,
    category: str = "kirana_grocery",
    city: str = "Bengaluru",
    revenue_band: str = "MID_VOLUME",
) -> Merchant:
    return Merchant(
        id=uuid.uuid4(),
        store_name="Stats Test Kirana",
        owner_name="Rajesh",
        category=category,
        city=city,
        revenue_band=revenue_band,
        preferred_language="en",
        min_cash_buffer_inr=Decimal("15000.00"),
        max_single_order_inr=Decimal("25000.00"),
        peer_sharing_opt_in=True,
    )


def _make_daily_pair(
    merchant_id: uuid.UUID,
    tx_date: date,
    collections: Decimal,
    supplier_spend: Decimal,
    opex: Decimal = Decimal("0.00"),
    tag: str = "",
) -> list[Transaction]:
    dt = datetime(tx_date.year, tx_date.month, tx_date.day, 14, 0, tzinfo=timezone.utc)
    rows = [
        Transaction(
            id=uuid.uuid4(),
            merchant_id=merchant_id,
            external_ref=f"S-{tx_date.isoformat()}-{tag}",
            occurred_at=dt,
            direction="INFLOW",
            entry_type="COLLECTION",
            channel="PAYTM_UPI",
            category="SALES",
            amount_inr=collections,
            counterparty="Paytm QR",
            notes="",
            is_verified=True,
            source="SEEDED",
            source_classification="PAYTM_SETTLEMENT",
            confidence_level="CONFIRMED",
        )
    ]
    if supplier_spend > Decimal("0.00"):
        rows.append(
            Transaction(
                id=uuid.uuid4(),
                merchant_id=merchant_id,
                external_ref=f"P-{tx_date.isoformat()}-{tag}",
                occurred_at=dt,
                direction="OUTFLOW",
                entry_type="EXPENSE",
                channel="PAYTM_UPI",
                category="SUPPLIER_PAYOUT",
                amount_inr=supplier_spend,
                counterparty="Annapurna Staples",
                notes="",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            )
        )
    if opex > Decimal("0.00"):
        rows.append(
            Transaction(
                id=uuid.uuid4(),
                merchant_id=merchant_id,
                external_ref=f"O-{tx_date.isoformat()}-{tag}",
                occurred_at=dt,
                direction="OUTFLOW",
                entry_type="EXPENSE",
                channel="PAYTM_UPI",
                category="UTILITY",
                amount_inr=opex,
                counterparty="BESCOM",
                notes="",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            )
        )
    return rows


def _make_peer_cohort(
    count: int,
    *,
    base_start: date,
    base_end: date,
    post_start: date,
    post_end: date,
    mean_drift: Decimal = Decimal("0.50"),
    opt_in: bool = True,
    category: str = "kirana_grocery",
    city: str = "Bengaluru",
    revenue_band: str = "MID_VOLUME",
    prefix: str = "PEER",
) -> list[PeerCohortMetric]:
    offsets = [Decimal("-1.40"), Decimal("-0.70"), Decimal("0.00"), Decimal("0.70"), Decimal("1.40")]
    peers: list[PeerCohortMetric] = []
    for idx in range(count):
        base_val = Decimal("48.00") + Decimal((idx % 5) * 0.60)
        post_val = base_val + mean_drift + offsets[idx % len(offsets)]
        peers.append(
            PeerCohortMetric(
                id=uuid.uuid4(),
                peer_hash=f"{prefix}-{idx:03d}",
                category=category,
                city=city,
                revenue_band=revenue_band,
                peer_sharing_opt_in=opt_in,
                baseline_start=base_start,
                baseline_end=base_end,
                post_start=post_start,
                post_end=post_end,
                baseline_supplier_per_100=base_val.quantize(Decimal("0.01")),
                post_supplier_per_100=post_val.quantize(Decimal("0.01")),
            )
        )
    return peers


def test_weekday_baselines_rolling_averages_and_mad_anomaly_detection() -> None:
    """Verify weekday medians/MAD, 7-day rolling averages, and robust MAD spike/drop detection."""
    merchant = _make_merchant()
    start = date(2026, 10, 5)  # Monday
    txs: list[Transaction] = []

    # 35 days (5 full weeks): weekdays ~₹8,000, weekends ~₹12,000, small natural jitter ±₹100
    spike_date = start + timedelta(days=28)  # 5th Monday -> huge festival spike ₹22,000
    drop_date = start + timedelta(days=30)  # 5th Wednesday -> severe drop ₹1,500

    for offset in range(35):
        d = start + timedelta(days=offset)
        is_weekend = d.weekday() in (5, 6)
        base_sales = Decimal("12000.00" if is_weekend else "8000.00") + Decimal(((offset % 3) - 1) * 120)
        if d == spike_date:
            base_sales = Decimal("22000.00")
        elif d == drop_date:
            base_sales = Decimal("1500.00")

        sup_spend = (base_sales * Decimal("0.45")).quantize(Decimal("0.01"))
        txs.extend(_make_daily_pair(merchant.id, d, base_sales, sup_spend, tag=str(offset)))

    result = compute_statistical_analysis_from_transactions(
        merchant=merchant,
        transactions=txs,
        window_days=35,
        anchor_date=start + timedelta(days=34),
    )

    # All 7 weekdays present with 5 observations each; weekend median > weekday median
    assert len(result.weekday_baselines) == 7
    mon = next(w for w in result.weekday_baselines if w.weekday_name == "Monday")
    sat = next(w for w in result.weekday_baselines if w.weekday_name == "Saturday")
    assert mon.observation_days == 5
    assert sat.median_collections_inr > mon.median_collections_inr

    # 7-day rolling average starts at day index 2 (min_periods=3)
    assert len(result.rolling_averages) == 35
    assert result.rolling_averages[0].rolling_7d_collections_inr is None
    assert result.rolling_averages[2].rolling_7d_collections_inr is not None

    # Robust MAD detects both the ₹22,000 spike and the ₹1,500 drop!
    coll_anomalies = [a for a in result.anomalies if a.metric_name == "DAILY_COLLECTIONS"]
    flagged_dates = {a.tx_date: a.direction for a in coll_anomalies}
    assert flagged_dates.get(spike_date) == "SPIKE"
    assert flagged_dates.get(drop_date) == "DROP"


def test_supplier_spending_trend_and_weekly_comparisons() -> None:
    """Verify declining supplier spend per ₹100 produces a negative OLS slope and DECREASING trend."""
    merchant = _make_merchant()
    start = date(2026, 10, 5)  # Monday
    txs: list[Transaction] = []

    # 4 full weeks: supplier ratio falls linearly 54%, 51%, 48%, 45% (slope = -3.00 / week)
    weekly_ratios = [Decimal("0.54"), Decimal("0.51"), Decimal("0.48"), Decimal("0.45")]
    for week_idx, ratio in enumerate(weekly_ratios):
        for day_in_week in range(7):
            d = start + timedelta(days=(week_idx * 7) + day_in_week)
            sales = Decimal("10000.00")
            sup = (sales * ratio).quantize(Decimal("0.01"))
            txs.extend(_make_daily_pair(merchant.id, d, sales, sup, opex=Decimal("500.00"), tag=f"w{week_idx}d{day_in_week}"))

    result = compute_statistical_analysis_from_transactions(
        merchant=merchant,
        transactions=txs,
        window_days=28,
        anchor_date=start + timedelta(days=27),
    )

    assert len(result.weekly_comparisons) == 4
    assert result.supplier_trends.weeks_analyzed == 4
    assert result.supplier_trends.earliest_week_supplier_per_100_inr == Decimal("54.00")
    assert result.supplier_trends.latest_week_supplier_per_100_inr == Decimal("45.00")
    assert result.supplier_trends.slope_per_week_inr_per_100 == Decimal("-3.00")
    assert result.supplier_trends.trend_direction == "DECREASING"
    assert len(result.supplier_trends.top_suppliers) == 1
    assert result.supplier_trends.top_suppliers[0].share_of_supplier_spend_pct == Decimal("100.00")


def test_planted_effect_scenario_detects_known_cost_reduction() -> None:
    """Planted-effect test: a true -₹6.00/₹100 improvement must be detected within its 95% CI."""
    planted = run_planted_effect_test(planted_effect_per_100=Decimal("-6.00"))
    assert planted.passed is True
    assert planted.causal_improvement_established is True
    assert planted.planted_effect_within_ci is True
    assert planted.estimated_did_effect_per_100 == Decimal("-6.00")
    assert planted.ci_upper_95 is not None and planted.ci_upper_95 < Decimal("0.00")

    # Also verify a larger planted effect (-₹8.50/₹100)
    planted_large = run_planted_effect_test(planted_effect_per_100=Decimal("-8.50"))
    assert planted_large.passed is True
    assert planted_large.estimated_did_effect_per_100 == Decimal("-8.50")


def test_placebo_zero_effect_refuses_to_claim_improvement() -> None:
    """Placebo test: zero true treatment effect MUST NOT claim causal improvement."""
    placebo = run_placebo_test()
    assert placebo.passed is True
    assert placebo.causal_improvement_established is False
    assert placebo.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE
    assert placebo.ci_lower_95 is not None and placebo.ci_upper_95 is not None
    assert placebo.ci_lower_95 <= Decimal("0.00") <= placebo.ci_upper_95


def test_placebo_fake_historical_action_date_on_flat_series() -> None:
    """Placebo test: splitting a steady pre-action period at an arbitrary fake action date shows no improvement."""
    merchant = _make_merchant()
    b_start = date(2026, 9, 1)
    b_end = date(2026, 9, 14)
    p_start = date(2026, 9, 15)  # Fake placebo action date
    p_end = date(2026, 9, 28)

    txs: list[Transaction] = []
    # Merchant experiences only small random noise around ₹48/₹100 in both windows
    for idx in range(28):
        d = b_start + timedelta(days=idx)
        sup_ratio = Decimal("0.480") + Decimal(((idx % 3) - 1) * 0.003)
        sales = Decimal("10000.00")
        txs.extend(_make_daily_pair(merchant.id, d, sales, (sales * sup_ratio).quantize(Decimal("0.01")), tag=f"pl{idx}"))

    peers = _make_peer_cohort(
        35, base_start=b_start, base_end=b_end, post_start=p_start, post_end=p_end, mean_drift=Decimal("0.00")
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

    assert res.causal_improvement_established is False
    assert res.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE
    assert res.sample_size.all_sample_checks_passed is True


def test_peer_rules_enforce_30_minimum_consent_similarity_and_privacy() -> None:
    """Verify <30 eligible peers, non-consented peers, and mismatched cohorts are properly gated."""
    merchant = _make_merchant()
    b_start, b_end = date(2026, 10, 1), date(2026, 10, 14)
    p_start, p_end = date(2026, 10, 15), date(2026, 10, 28)

    txs: list[Transaction] = []
    for idx in range(14):
        txs.extend(_make_daily_pair(merchant.id, b_start + timedelta(days=idx), Decimal("10000.00"), Decimal("5500.00"), tag=f"b{idx}"))
        txs.extend(_make_daily_pair(merchant.id, p_start + timedelta(days=idx), Decimal("10000.00"), Decimal("4500.00"), tag=f"p{idx}"))

    # Only 25 consented similar peers (< 30 required!) + 10 non-consented + 5 mismatched city
    peers = (
        _make_peer_cohort(25, base_start=b_start, base_end=b_end, post_start=p_start, post_end=p_end, opt_in=True, prefix="OK")
        + _make_peer_cohort(10, base_start=b_start, base_end=b_end, post_start=p_start, post_end=p_end, opt_in=False, prefix="NOCONSENT")
        + _make_peer_cohort(5, base_start=b_start, base_end=b_end, post_start=p_start, post_end=p_end, opt_in=True, city="Mumbai", prefix="MUMBAI")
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

    assert res.sample_size.eligible_peer_count == 25
    assert res.sample_size.peer_sample_sufficient is False
    assert res.methodology.excluded_non_consented_peers_count == 10
    assert res.methodology.excluded_mismatched_cohort_peers_count == 5
    assert res.methodology.individual_peer_transactions_exposed is False
    assert res.causal_improvement_established is False
    assert res.confidence_classification == "INSUFFICIENT"
    assert res.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE
    # Peer aggregates withheld below k=30 privacy threshold
    assert res.peer_group_change_per_100 is None

    # Verify zero individual peer hashes leak into serialized JSON
    raw_json = json.dumps(res.model_dump(mode="json"))
    assert "OK-000" not in raw_json
    assert "NOCONSENT" not in raw_json
    assert "MUMBAI" not in raw_json


def test_adverse_supplier_spend_increase_never_reports_improvement() -> None:
    """When merchant supplier spend per ₹100 increases vs peers, never report an improvement."""
    merchant = _make_merchant()
    b_start, b_end = date(2026, 10, 1), date(2026, 10, 14)
    p_start, p_end = date(2026, 10, 15), date(2026, 10, 28)

    txs: list[Transaction] = []
    for idx in range(14):
        txs.extend(_make_daily_pair(merchant.id, b_start + timedelta(days=idx), Decimal("10000.00"), Decimal("4500.00"), tag=f"ab{idx}"))
        # Post-action spend jumped UP to 55% (+₹10/₹100 worse)
        txs.extend(_make_daily_pair(merchant.id, p_start + timedelta(days=idx), Decimal("10000.00"), Decimal("5500.00"), tag=f"ap{idx}"))

    peers = _make_peer_cohort(35, base_start=b_start, base_end=b_end, post_start=p_start, post_end=p_end, mean_drift=Decimal("0.00"))
    res = compute_what_worked_did(
        merchant=merchant,
        transactions=txs,
        peer_metrics=peers,
        baseline_start=b_start,
        baseline_end=b_end,
        post_start=p_start,
        post_end=p_end,
    )

    assert res.estimated_did_effect_per_100 == Decimal("10.00")
    assert res.causal_improvement_established is False
    assert res.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE


def test_api_statistics_and_what_worked_endpoints(client: TestClient) -> None:
    """End-to-end API verification for /overview, /what-worked, and /validation-checks."""
    overview = client.get("/api/v1/analytics/overview?window_days=35")
    assert overview.status_code == 200
    ov_body = overview.json()
    assert ov_body["calculation_engine"] == "DETERMINISTIC_PYTHON_PANDAS_STATS"
    assert len(ov_body["weekday_baselines"]) == 7
    assert len(ov_body["rolling_averages"]) >= 30
    assert len(ov_body["weekly_comparisons"]) >= 4

    what_worked = client.get("/api/v1/analytics/what-worked?baseline_days=14&post_days=14")
    assert what_worked.status_code == 200
    ww_body = what_worked.json()
    assert ww_body["calculation_engine"] == "DETERMINISTIC_PYTHON_DID"
    # Seeded dataset has 34 eligible consented peers, 5 non-consented excluded, 3 mismatched excluded
    assert ww_body["sample_size"]["eligible_peer_count"] == 34
    assert ww_body["sample_size"]["peer_sample_sufficient"] is True
    assert ww_body["methodology"]["excluded_non_consented_peers_count"] == 5
    assert ww_body["methodology"]["excluded_mismatched_cohort_peers_count"] == 3
    assert ww_body["methodology"]["individual_peer_transactions_exposed"] is False
    assert "limitations" in ww_body and len(ww_body["limitations"]) >= 2
    assert ww_body["is_seeded_demo_data"] is True
    assert ww_body["demo_data_label"] and "Illustrative demo data" in ww_body["demo_data_label"]
    assert ww_body["plain_language_verdict"]
    assert ww_body["data_coverage"] is not None
    assert "overall_data_coverage_pct" in ww_body["data_coverage"]
    if not ww_body["causal_improvement_established"]:
        assert ww_body["verdict_message"] == INSUFFICIENT_EVIDENCE_MESSAGE
        assert len(ww_body["insufficiency_reasons"]) >= 1
    assert "PEER-BLR-KIR" not in json.dumps(ww_body)

    validation = client.get("/api/v1/analytics/validation-checks")
    assert validation.status_code == 200
    val_body = validation.json()
    assert val_body["all_checks_passed"] is True
    assert val_body["planted_effect_check"]["passed"] is True
    assert val_body["placebo_check"]["passed"] is True
    assert val_body["placebo_check"]["verdict_message"] == INSUFFICIENT_EVIDENCE_MESSAGE
