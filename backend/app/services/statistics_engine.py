"""Deterministic Statistical Analysis & Peer-Controlled Causal Inference Engine.

Uses Python, Pandas, and exact Decimal arithmetic (zero Gemini calculations).

Implements:
1. Weekday-based historical baselines (median, mean, MAD per day of week)
2. Rolling averages (7-day daily and 4-week weekly)
3. Robust anomaly detection using Median and Median Absolute Deviation (MAD)
4. Supplier spending trends (OLS slope in ₹ per ₹100 per week & distributor concentration)
5. Weekly collections and expense comparisons
6. Privacy-preserving aggregated peer-group comparison (min 30 consented similar peers)
7. Difference-in-Differences (DiD) outcome measurement ("What Worked?")
8. 95% confidence ranges, Student-t critical values, and sample-size checks
9. Planted-effect validation tests
10. Placebo validation tests
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Optional
import uuid

import pandas as pd
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.entities import Merchant, PeerCohortMetric, Transaction
from app.repositories.statistics_repository import StatisticsRepository
from app.schemas.statistics import (
    AnomalyItem,
    ConfidenceIntervalRange,
    INSUFFICIENT_EVIDENCE_MESSAGE,
    PeerComparisonMethodology,
    PlaceboValidationResult,
    PlantedEffectValidationResult,
    RollingAveragePoint,
    SampleSizeAssessment,
    StatisticalAnalysisResponse,
    StatisticalValidationSuiteResponse,
    SupplierConcentrationItem,
    SupplierSpendingTrendSummary,
    WeekdayBaselineItem,
    WeeklyComparisonRow,
    WhatWorkedDiDResponse,
)
from app.services.money_map_engine import (
    HUNDRED,
    TWO_PLACES,
    ZERO,
    _compute_bucket_totals,
    build_transactions_dataframe,
    compute_unexplained_gaps_and_coverage,
    q2,
)

WEEKDAY_NAMES: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

MIN_ELIGIBLE_PEERS = 30
MIN_PERIOD_DAYS = 7
MAD_CONSISTENCY_CONSTANT = Decimal("0.6745")
MAD_MODERATE_THRESHOLD = Decimal("3.50")
MAD_HIGH_THRESHOLD = Decimal("5.00")

# Exact two-sided 95% Student-t critical values (alpha = 0.05) for df = 1..30+
_T_CRITICAL_95: dict[int, float] = {
    1: 12.706,
    2: 4.303,
    3: 3.182,
    4: 2.776,
    5: 2.571,
    6: 2.447,
    7: 2.365,
    8: 2.306,
    9: 2.262,
    10: 2.228,
    11: 2.201,
    12: 2.179,
    13: 2.160,
    14: 2.145,
    15: 2.131,
    16: 2.120,
    17: 2.110,
    18: 2.101,
    19: 2.093,
    20: 2.086,
    21: 2.080,
    22: 2.074,
    23: 2.069,
    24: 2.064,
    25: 2.060,
    26: 2.056,
    27: 2.052,
    28: 2.048,
    29: 2.045,
    30: 2.042,
}


def get_t_critical_95(df: int) -> float:
    """Return two-sided 95% Student-t critical value without external SciPy dependency."""
    if df <= 0:
        return 2.042
    if df in _T_CRITICAL_95:
        return _T_CRITICAL_95[df]
    if df < 40:
        return 2.030
    if df < 60:
        return 2.009
    if df < 120:
        return 1.984
    return 1.960


def _decimal_median(values: list[Decimal]) -> Decimal:
    """Exact Decimal median."""
    if not values:
        return ZERO
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return q2(ordered[mid])
    return q2((ordered[mid - 1] + ordered[mid]) / Decimal("2"))


def _decimal_mad(values: list[Decimal], median_val: Optional[Decimal] = None) -> Decimal:
    """Exact Median Absolute Deviation: median(|x_i - median(x)|)."""
    if not values:
        return ZERO
    med = median_val if median_val is not None else _decimal_median(values)
    abs_devs = [abs(v - med) for v in values]
    return _decimal_median(abs_devs)


def _decimal_mean(values: list[Decimal]) -> Decimal:
    """Exact Decimal arithmetic mean."""
    if not values:
        return ZERO
    total = sum(values, ZERO)
    return q2(total / Decimal(len(values)))


def _build_daily_frame(non_transfer_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate non-transfer transactions into a clean daily Pandas DataFrame."""
    columns = [
        "tx_date",
        "weekday_index",
        "weekday_name",
        "collections_inr",
        "supplier_spend_inr",
        "operating_expenses_inr",
        "net_cash_movement_inr",
    ]
    if non_transfer_df.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, object]] = []
    for day_val, grp in non_transfer_df.groupby("tx_date", sort=True):
        totals = _compute_bucket_totals(grp)
        wd = day_val.weekday()
        rows.append(
            {
                "tx_date": day_val,
                "weekday_index": wd,
                "weekday_name": WEEKDAY_NAMES[wd],
                "collections_inr": totals["total_collections_inr"],
                "supplier_spend_inr": totals["supplier_expenditure_inr"],
                "operating_expenses_inr": totals["operating_expenses_inr"],
                "net_cash_movement_inr": totals["net_cash_movement_inr"],
            }
        )
    return pd.DataFrame(rows, columns=columns).sort_values("tx_date").reset_index(drop=True)


def compute_weekday_baselines(daily_df: pd.DataFrame) -> list[WeekdayBaselineItem]:
    """Compute weekday-based historical baselines (median, mean, MAD) for Mon..Sun."""
    if daily_df.empty:
        return []

    items: list[WeekdayBaselineItem] = []
    for wd_idx, grp in daily_df.groupby("weekday_index", sort=True):
        coll_vals = list(grp["collections_inr"])
        sup_vals = list(grp["supplier_spend_inr"])
        opex_vals = list(grp["operating_expenses_inr"])
        med_coll = _decimal_median(coll_vals)
        items.append(
            WeekdayBaselineItem(
                weekday_index=int(wd_idx),
                weekday_name=WEEKDAY_NAMES[int(wd_idx)],
                observation_days=len(grp),
                median_collections_inr=med_coll,
                mean_collections_inr=_decimal_mean(coll_vals),
                mad_collections_inr=_decimal_mad(coll_vals, med_coll),
                median_supplier_spend_inr=_decimal_median(sup_vals),
                mean_operating_expenses_inr=_decimal_mean(opex_vals),
            )
        )
    return items


def compute_daily_rolling_averages(daily_df: pd.DataFrame) -> list[RollingAveragePoint]:
    """Compute 7-day rolling averages via Pandas (min_periods=3) quantized to exact Decimal."""
    if daily_df.empty:
        return []

    work = daily_df.copy()
    work["coll_f"] = work["collections_inr"].apply(float)
    work["sup_f"] = work["supplier_spend_inr"].apply(float)
    work["net_f"] = work["net_cash_movement_inr"].apply(float)

    work["roll_7d_coll"] = work["coll_f"].rolling(window=7, min_periods=3).mean()
    work["roll_7d_sup"] = work["sup_f"].rolling(window=7, min_periods=3).mean()
    work["roll_7d_net"] = work["net_f"].rolling(window=7, min_periods=3).mean()

    points: list[RollingAveragePoint] = []
    for row in work.to_dict(orient="records"):
        points.append(
            RollingAveragePoint(
                tx_date=row["tx_date"],
                daily_collections_inr=row["collections_inr"],
                rolling_7d_collections_inr=(
                    None if pd.isna(row["roll_7d_coll"]) else q2(row["roll_7d_coll"])
                ),
                daily_supplier_spend_inr=row["supplier_spend_inr"],
                rolling_7d_supplier_spend_inr=(
                    None if pd.isna(row["roll_7d_sup"]) else q2(row["roll_7d_sup"])
                ),
                daily_operating_expenses_inr=row["operating_expenses_inr"],
                rolling_7d_net_cash_movement_inr=(
                    None if pd.isna(row["roll_7d_net"]) else q2(row["roll_7d_net"])
                ),
            )
        )
    return points


def detect_mad_anomalies(
    daily_df: pd.DataFrame,
    z_threshold: Decimal = MAD_MODERATE_THRESHOLD,
) -> list[AnomalyItem]:
    """Robust anomaly detection using Median and Median Absolute Deviation (modified Z-score).

    Uses weekday-specific baseline whenever >= 4 historical observations exist for that
    weekday; otherwise falls back to the full series median and MAD. Safely guards MAD == 0.
    """
    if daily_df.empty or len(daily_df) < 4:
        return []

    anomalies: list[AnomalyItem] = []

    # 1. Daily Collections Anomalies (weekday-aware)
    all_coll = list(daily_df["collections_inr"])
    overall_coll_med = _decimal_median(all_coll)
    overall_coll_mad = _decimal_mad(all_coll, overall_coll_med)

    weekday_groups: dict[int, list[Decimal]] = {
        int(wd): list(grp["collections_inr"])
        for wd, grp in daily_df.groupby("weekday_index")
    }

    for row in daily_df.to_dict(orient="records"):
        observed: Decimal = row["collections_inr"]
        wd_idx = int(row["weekday_index"])
        wd_vals = weekday_groups.get(wd_idx, [])

        if len(wd_vals) >= 4:
            med = _decimal_median(wd_vals)
            mad = _decimal_mad(wd_vals, med)
            scope: str = "WEEKDAY_BASELINE"
        else:
            med = overall_coll_med
            mad = overall_coll_mad
            scope = "OVERALL_SERIES"

        # Fallback to overall MAD if weekday MAD is identically 0
        if mad == ZERO:
            mad = overall_coll_mad
            scope = "OVERALL_SERIES"

        if mad > ZERO:
            mod_z = q2((MAD_CONSISTENCY_CONSTANT * (observed - med)) / mad)
            if abs(mod_z) >= z_threshold:
                direction = "SPIKE" if mod_z > ZERO else "DROP"
                severity = "HIGH" if abs(mod_z) >= MAD_HIGH_THRESHOLD else "MODERATE"
                anomalies.append(
                    AnomalyItem(
                        tx_date=row["tx_date"],
                        weekday_name=str(row["weekday_name"]),
                        metric_name="DAILY_COLLECTIONS",
                        direction=direction,
                        severity=severity,
                        observed_inr=observed,
                        baseline_median_inr=med,
                        baseline_mad_inr=mad,
                        modified_z_score=mod_z,
                        baseline_scope=scope,  # type: ignore[arg-type]
                        explanation=(
                            f"Collections of ₹{observed:,.2f} on {row['weekday_name']} ({row['tx_date']}) "
                            f"deviated significantly from baseline median ₹{med:,.2f} "
                            f"(MAD ₹{mad:,.2f}, modified Z={mod_z})."
                        ),
                    )
                )

    # 2. Non-zero Supplier Payout Day Anomalies (overall active payout days)
    sup_days = daily_df[daily_df["supplier_spend_inr"] > ZERO]
    if len(sup_days) >= 4:
        sup_vals = list(sup_days["supplier_spend_inr"])
        sup_med = _decimal_median(sup_vals)
        sup_mad = _decimal_mad(sup_vals, sup_med)
        if sup_mad > ZERO:
            for row in sup_days.to_dict(orient="records"):
                observed = row["supplier_spend_inr"]
                mod_z = q2((MAD_CONSISTENCY_CONSTANT * (observed - sup_med)) / sup_mad)
                if abs(mod_z) >= z_threshold:
                    direction = "SPIKE" if mod_z > ZERO else "DROP"
                    severity = "HIGH" if abs(mod_z) >= MAD_HIGH_THRESHOLD else "MODERATE"
                    anomalies.append(
                        AnomalyItem(
                            tx_date=row["tx_date"],
                            weekday_name=str(row["weekday_name"]),
                            metric_name="DAILY_SUPPLIER_SPEND",
                            direction=direction,
                            severity=severity,
                            observed_inr=observed,
                            baseline_median_inr=sup_med,
                            baseline_mad_inr=sup_mad,
                            modified_z_score=mod_z,
                            baseline_scope="OVERALL_SERIES",
                            explanation=(
                                f"Supplier spend of ₹{observed:,.2f} on {row['tx_date']} "
                                f"was an unusual {direction.lower()} vs median payout ₹{sup_med:,.2f} "
                                f"(MAD ₹{sup_mad:,.2f}, modified Z={mod_z})."
                            ),
                        )
                    )

    anomalies.sort(key=lambda item: item.tx_date, reverse=True)
    return anomalies


def _compute_ols_slope(values: list[Decimal]) -> Optional[Decimal]:
    """Compute ordinary least squares linear slope per step (pure Python, exact math)."""
    n = len(values)
    if n < 2:
        return None
    xs = [float(i) for i in range(n)]
    ys = [float(v) for v in values]
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0.0:
        return ZERO
    numer = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return q2(numer / denom)


def compute_weekly_comparisons_and_supplier_trends(
    non_transfer_df: pd.DataFrame,
) -> tuple[list[WeeklyComparisonRow], SupplierSpendingTrendSummary]:
    """Build weekly collections/expense comparisons with 4-week rolling averages and supplier trend slope."""
    if non_transfer_df.empty:
        return [], SupplierSpendingTrendSummary(
            weeks_analyzed=0,
            trend_direction="INSUFFICIENT_DATA",
            top_suppliers=[],
        )

    work = non_transfer_df.copy()
    work["week_start"] = work["tx_date"].apply(lambda d: d - timedelta(days=d.weekday()))

    raw_weeks: list[dict[str, object]] = []
    for week_start, grp in work.groupby("week_start", sort=True):
        totals = _compute_bucket_totals(grp)
        coll = totals["total_collections_inr"]
        sup = totals["supplier_expenditure_inr"]
        opex = totals["operating_expenses_inr"]
        sup_per_100 = q2((sup / coll) * HUNDRED) if coll > ZERO else None
        raw_weeks.append(
            {
                "week_start": week_start,
                "week_end": week_start + timedelta(days=6),
                "total_collections_inr": coll,
                "supplier_expenditure_inr": sup,
                "operating_expenses_inr": opex,
                "net_cash_movement_inr": totals["net_cash_movement_inr"],
                "supplier_spend_per_100_inr": sup_per_100,
                "total_expenses_inr": q2(sup + opex),
            }
        )

    wdf = pd.DataFrame(raw_weeks)
    wdf["coll_f"] = wdf["total_collections_inr"].apply(float)
    wdf["sup100_f"] = wdf["supplier_spend_per_100_inr"].apply(
        lambda v: float(v) if v is not None else float("nan")
    )
    wdf["roll_4w_coll"] = wdf["coll_f"].rolling(window=4, min_periods=2).mean()
    wdf["roll_4w_sup100"] = wdf["sup100_f"].rolling(window=4, min_periods=2).mean()

    weekly_rows: list[WeeklyComparisonRow] = []
    prev_coll: Optional[Decimal] = None
    prev_exp: Optional[Decimal] = None

    for row in wdf.to_dict(orient="records"):
        curr_coll: Decimal = row["total_collections_inr"]
        curr_exp: Decimal = row["total_expenses_inr"]

        if prev_coll is not None:
            wow_coll_delta = q2(curr_coll - prev_coll)
            wow_coll_pct = (
                q2((wow_coll_delta / abs(prev_coll)) * HUNDRED) if prev_coll != ZERO else None
            )
        else:
            wow_coll_delta = None
            wow_coll_pct = None

        wow_exp_delta = q2(curr_exp - prev_exp) if prev_exp is not None else None

        weekly_rows.append(
            WeeklyComparisonRow(
                week_start=row["week_start"],
                week_end=row["week_end"],
                total_collections_inr=curr_coll,
                supplier_expenditure_inr=row["supplier_expenditure_inr"],
                operating_expenses_inr=row["operating_expenses_inr"],
                net_cash_movement_inr=row["net_cash_movement_inr"],
                supplier_spend_per_100_inr=row["supplier_spend_per_100_inr"],
                rolling_4w_collections_inr=(
                    None if pd.isna(row["roll_4w_coll"]) else q2(row["roll_4w_coll"])
                ),
                rolling_4w_supplier_per_100_inr=(
                    None if pd.isna(row["roll_4w_sup100"]) else q2(row["roll_4w_sup100"])
                ),
                wow_collections_delta_inr=wow_coll_delta,
                wow_collections_pct_change=wow_coll_pct,
                wow_expenses_delta_inr=wow_exp_delta,
            )
        )
        prev_coll = curr_coll
        prev_exp = curr_exp

    # Supplier spending trend slope across valid weeks
    valid_ratios = [
        r.supplier_spend_per_100_inr
        for r in weekly_rows
        if r.supplier_spend_per_100_inr is not None
    ]
    slope = _compute_ols_slope(valid_ratios)
    if slope is None:
        direction = "INSUFFICIENT_DATA"
    elif slope > Decimal("0.50"):
        direction = "INCREASING"
    elif slope < Decimal("-0.50"):
        direction = "DECREASING"
    else:
        direction = "STABLE"

    # Top supplier concentration breakdown
    sup_tx = non_transfer_df[
        (non_transfer_df["category"] == "SUPPLIER_PAYOUT")
        & (non_transfer_df["entry_type"] == "EXPENSE")
    ]
    top_suppliers: list[SupplierConcentrationItem] = []
    if not sup_tx.empty:
        total_sup = sum(list(sup_tx["amount_inr"]), ZERO)
        for sup_name, grp in sup_tx.groupby("counterparty"):
            spend = sum(list(grp["amount_inr"]), ZERO)
            share = q2((spend / total_sup) * HUNDRED) if total_sup > ZERO else ZERO
            top_suppliers.append(
                SupplierConcentrationItem(
                    supplier_name=str(sup_name) or "Unnamed Supplier",
                    total_spend_inr=q2(spend),
                    share_of_supplier_spend_pct=share,
                    payment_count=len(grp),
                )
            )
        top_suppliers.sort(key=lambda s: s.total_spend_inr, reverse=True)

    trend_summary = SupplierSpendingTrendSummary(
        weeks_analyzed=len(valid_ratios),
        latest_week_supplier_per_100_inr=valid_ratios[-1] if valid_ratios else None,
        earliest_week_supplier_per_100_inr=valid_ratios[0] if valid_ratios else None,
        slope_per_week_inr_per_100=slope,
        trend_direction=direction,  # type: ignore[arg-type]
        top_suppliers=top_suppliers[:5],
    )
    return weekly_rows, trend_summary


def compute_statistical_analysis_from_transactions(
    *,
    merchant: Merchant,
    transactions: list[Transaction],
    window_days: int = 35,
    anchor_date: Optional[date] = None,
) -> StatisticalAnalysisResponse:
    """Pure deterministic statistical overview (weekday baselines, rolling averages, MAD anomalies, trends)."""
    full_df, _ = build_transactions_dataframe(transactions)

    if anchor_date is None:
        anchor_date = max(full_df["tx_date"]) if not full_df.empty else datetime.now(timezone.utc).date()

    window_start = anchor_date - timedelta(days=window_days - 1)
    window_end = anchor_date

    if not full_df.empty:
        non_transfer_df = full_df[
            (~full_df["is_internal_transfer"])
            & (full_df["tx_date"] >= window_start)
            & (full_df["tx_date"] <= window_end)
        ].copy()
    else:
        non_transfer_df = full_df.copy()

    daily_df = _build_daily_frame(non_transfer_df)
    weekday_baselines = compute_weekday_baselines(daily_df)
    rolling_averages = compute_daily_rolling_averages(daily_df)
    anomalies = detect_mad_anomalies(daily_df)
    weekly_comparisons, supplier_trends = compute_weekly_comparisons_and_supplier_trends(
        non_transfer_df
    )

    return StatisticalAnalysisResponse(
        merchant_id=merchant.id,
        store_name=merchant.store_name,
        window_days=window_days,
        window_start=window_start,
        window_end=window_end,
        computed_at_utc=datetime.now(timezone.utc),
        weekday_baselines=weekday_baselines,
        rolling_averages=rolling_averages,
        anomalies=anomalies,
        supplier_trends=supplier_trends,
        weekly_comparisons=weekly_comparisons,
    )


def compute_what_worked_did(
    *,
    merchant: Merchant,
    transactions: list[Transaction],
    peer_metrics: list[PeerCohortMetric],
    baseline_start: date,
    baseline_end: date,
    post_start: date,
    post_end: date,
    excluded_non_consented_count: int = 0,
    excluded_mismatched_count: int = 0,
    open_gaps_count: int = 0,
    resolved_gaps_count: int = 0,
) -> WhatWorkedDiDResponse:
    """Pure deterministic Peer-Controlled Difference-in-Differences ('What Worked?').

    Enforces ALL privacy, consent, sample-size, and causal-evidence guardrails:
    - Excludes any peer without peer_sharing_opt_in == True or mismatched characteristics.
    - Requires >= 30 eligible consented peers AND >= 7 operating days in both baseline & post periods.
    - Uses single-treated-unit Conley-Taber / Student-t prediction SE: s_d * sqrt(1 + 1/N).
    - NEVER exposes individual peer merchant IDs or transactions.
    - NEVER claims causal improvement when evidence is insufficient; displays:
      "Not enough data to establish an improvement."
    """
    # Detect whether seeded illustrative demo data is being displayed
    is_seeded_demo = any(tx.source == "SEEDED" for tx in transactions)
    demo_label = (
        "Illustrative demo data — seeded Bengaluru Kirana store & synthetic consented peer cohort"
        if is_seeded_demo
        else None
    )

    # Defense-in-depth filtering in Python (in addition to SQL WHERE filter)
    eligible_peers: list[PeerCohortMetric] = []
    extra_non_consented = 0
    extra_mismatched = 0

    for peer in peer_metrics:
        matches_cohort = (
            peer.category == merchant.category
            and peer.city == merchant.city
            and peer.revenue_band == merchant.revenue_band
        )
        if not matches_cohort:
            extra_mismatched += 1
            continue
        if not peer.peer_sharing_opt_in:
            extra_non_consented += 1
            continue
        eligible_peers.append(peer)

    total_excluded_non_consented = excluded_non_consented_count + extra_non_consented
    total_excluded_mismatched = excluded_mismatched_count + extra_mismatched
    peer_count = len(eligible_peers)

    methodology = PeerComparisonMethodology(
        methodology_name="Peer-Controlled Difference-in-Differences (Conley-Taber Single-Unit SE)",
        outcome_metric="Supplier expenditure per ₹100 of net collections (INR)",
        baseline_start=baseline_start,
        baseline_end=baseline_end,
        post_start=post_start,
        post_end=post_end,
        matching_category=merchant.category,
        matching_city=merchant.city,
        matching_revenue_band=merchant.revenue_band,
        min_peers_required=MIN_ELIGIBLE_PEERS,
        min_period_days_required=MIN_PERIOD_DAYS,
        excluded_non_consented_peers_count=total_excluded_non_consented,
        excluded_mismatched_cohort_peers_count=total_excluded_mismatched,
    )

    # Compute merchant baseline, post, and combined comparison-period data coverage
    full_df, _ = build_transactions_dataframe(transactions)
    non_transfer_df = (
        full_df[~full_df["is_internal_transfer"]].copy() if not full_df.empty else full_df.copy()
    )

    if not non_transfer_df.empty:
        base_df = non_transfer_df[
            (non_transfer_df["tx_date"] >= baseline_start)
            & (non_transfer_df["tx_date"] <= baseline_end)
        ]
        post_df = non_transfer_df[
            (non_transfer_df["tx_date"] >= post_start)
            & (non_transfer_df["tx_date"] <= post_end)
        ]
        comparison_period_df = non_transfer_df[
            (non_transfer_df["tx_date"] >= baseline_start)
            & (non_transfer_df["tx_date"] <= post_end)
        ]
    else:
        base_df = non_transfer_df
        post_df = non_transfer_df
        comparison_period_df = non_transfer_df

    _, period_coverage = compute_unexplained_gaps_and_coverage(
        comparison_period_df,
        open_gaps_count=open_gaps_count,
        resolved_gaps_count=resolved_gaps_count,
    )

    base_days = int(base_df["tx_date"].nunique()) if not base_df.empty else 0
    post_days = int(post_df["tx_date"].nunique()) if not post_df.empty else 0

    base_totals = _compute_bucket_totals(base_df)
    post_totals = _compute_bucket_totals(post_df)

    merchant_base_per_100: Optional[Decimal] = (
        q2((base_totals["supplier_expenditure_inr"] / base_totals["total_collections_inr"]) * HUNDRED)
        if base_totals["total_collections_inr"] > ZERO
        else None
    )
    merchant_post_per_100: Optional[Decimal] = (
        q2((post_totals["supplier_expenditure_inr"] / post_totals["total_collections_inr"]) * HUNDRED)
        if post_totals["total_collections_inr"] > ZERO
        else None
    )
    merchant_change: Optional[Decimal] = (
        q2(merchant_post_per_100 - merchant_base_per_100)
        if merchant_base_per_100 is not None and merchant_post_per_100 is not None
        else None
    )

    # Sample-size gates
    peer_sample_ok = peer_count >= MIN_ELIGIBLE_PEERS
    merchant_period_ok = (
        base_days >= MIN_PERIOD_DAYS
        and post_days >= MIN_PERIOD_DAYS
        and merchant_base_per_100 is not None
        and merchant_post_per_100 is not None
    )
    all_sample_ok = peer_sample_ok and merchant_period_ok

    sample_assessment = SampleSizeAssessment(
        eligible_peer_count=peer_count,
        min_peers_required=MIN_ELIGIBLE_PEERS,
        peer_sample_sufficient=peer_sample_ok,
        merchant_baseline_days=base_days,
        merchant_post_days=post_days,
        min_period_days_required=MIN_PERIOD_DAYS,
        merchant_period_sufficient=merchant_period_ok,
        all_sample_checks_passed=all_sample_ok,
    )

    limitations: list[str] = [
        "Difference-in-Differences assumes parallel trends between your store and matched peers absent the action.",
        "Single-store outcome variance is benchmarked against cross-sectional peer dispersion; unmeasured local shocks (e.g., street closures or festivals) can affect short windows.",
    ]
    insufficiency_reasons: list[str] = []

    if period_coverage.missing_cash_days > 0:
        limitations.insert(
            0,
            f"Data coverage in this comparison window is {period_coverage.overall_data_coverage_pct}% ({period_coverage.missing_cash_days} day(s) without logged cash collections; missing cash is never assumed to be ₹0).",
        )

    if not peer_sample_ok:
        msg = (
            f"Only {peer_count} eligible consented similar merchants matched your cohort; "
            f"at least {MIN_ELIGIBLE_PEERS} peers are required to protect privacy and statistical validity."
        )
        limitations.insert(0, msg)
        insufficiency_reasons.append(msg)
    if not merchant_period_ok:
        msg = (
            f"Your store has {base_days} baseline days and {post_days} post-action days with recorded activity; "
            f"at least {MIN_PERIOD_DAYS} operating days with positive collections are required in each period."
        )
        limitations.insert(0, msg)
        insufficiency_reasons.append(msg)

    # Privacy-safe aggregated peer statistics ONLY when >= 30 eligible consented peers exist!
    # Never leak peer statistics when below k-anonymity threshold of 30 peers.
    if not peer_sample_ok:
        plain_verdict = (
            f"{INSUFFICIENT_EVIDENCE_MESSAGE} Only {peer_count} consented similar stores matched "
            f"your cohort (minimum {MIN_ELIGIBLE_PEERS} required before showing peer comparisons)."
        )
        return WhatWorkedDiDResponse(
            merchant_id=merchant.id,
            store_name=merchant.store_name,
            computed_at_utc=datetime.now(timezone.utc),
            is_seeded_demo_data=is_seeded_demo,
            demo_data_label=demo_label,
            merchant_baseline_supplier_per_100=merchant_base_per_100,
            merchant_post_supplier_per_100=merchant_post_per_100,
            merchant_change_per_100=merchant_change,
            peer_baseline_supplier_per_100=None,
            peer_post_supplier_per_100=None,
            peer_group_change_per_100=None,
            peer_change_std_dev=None,
            estimated_did_effect_per_100=None,
            confidence_interval=ConfidenceIntervalRange(),
            confidence_classification="INSUFFICIENT",
            causal_improvement_established=False,
            verdict_message=INSUFFICIENT_EVIDENCE_MESSAGE,
            plain_language_verdict=plain_verdict,
            insufficiency_reasons=insufficiency_reasons,
            data_coverage=period_coverage,
            sample_size=sample_assessment,
            methodology=methodology,
            limitations=limitations,
        )

    # Compute aggregated peer statistics using Pandas
    peer_df = pd.DataFrame(
        [
            {
                "base": float(p.baseline_supplier_per_100),
                "post": float(p.post_supplier_per_100),
                "diff": float(p.post_supplier_per_100 - p.baseline_supplier_per_100),
            }
            for p in eligible_peers
        ]
    )
    peer_base_mean = q2(peer_df["base"].mean())
    peer_post_mean = q2(peer_df["post"].mean())
    peer_mean_change = q2(peer_df["diff"].mean())
    peer_std_f = float(peer_df["diff"].std(ddof=1))
    peer_std = q2(peer_std_f)

    if not merchant_period_ok or merchant_change is None or peer_std_f <= 0.0:
        if peer_std_f <= 0.0:
            zero_var_msg = (
                "Peer group change variance is zero; a reliable 95% confidence interval cannot be estimated."
            )
            limitations.insert(0, zero_var_msg)
            insufficiency_reasons.append(zero_var_msg)
        plain_verdict = (
            f"{INSUFFICIENT_EVIDENCE_MESSAGE} Complete at least {MIN_PERIOD_DAYS} active days in both "
            "the before and after periods to compare your store against similar merchants."
        )
        return WhatWorkedDiDResponse(
            merchant_id=merchant.id,
            store_name=merchant.store_name,
            computed_at_utc=datetime.now(timezone.utc),
            is_seeded_demo_data=is_seeded_demo,
            demo_data_label=demo_label,
            merchant_baseline_supplier_per_100=merchant_base_per_100,
            merchant_post_supplier_per_100=merchant_post_per_100,
            merchant_change_per_100=merchant_change,
            peer_baseline_supplier_per_100=peer_base_mean,
            peer_post_supplier_per_100=peer_post_mean,
            peer_group_change_per_100=peer_mean_change,
            peer_change_std_dev=peer_std,
            estimated_did_effect_per_100=None,
            confidence_interval=ConfidenceIntervalRange(),
            confidence_classification="INSUFFICIENT",
            causal_improvement_established=False,
            verdict_message=INSUFFICIENT_EVIDENCE_MESSAGE,
            plain_language_verdict=plain_verdict,
            insufficiency_reasons=insufficiency_reasons,
            data_coverage=period_coverage,
            sample_size=sample_assessment,
            methodology=methodology,
            limitations=limitations,
        )

    # Exact Difference-in-Differences estimate & single-treated-unit 95% CI
    did_effect = q2(merchant_change - peer_mean_change)
    df_t = peer_count - 1
    t_crit_f = get_t_critical_95(df_t)
    se_f = peer_std_f * math.sqrt(1.0 + (1.0 / peer_count))
    margin_f = t_crit_f * se_f

    ci_lower = q2(float(did_effect) - margin_f)
    ci_upper = q2(float(did_effect) + margin_f)
    t_stat_f = float(did_effect) / se_f if se_f > 0 else 0.0

    ci_obj = ConfidenceIntervalRange(
        confidence_level_pct=Decimal("95.00"),
        lower_bound_per_100=ci_lower,
        upper_bound_per_100=ci_upper,
        standard_error=q2(se_f),
        t_critical=q2(t_crit_f),
        t_statistic=q2(t_stat_f),
    )

    # For supplier spend per ₹100 collected, a statistically supported improvement
    # requires the ENTIRE 95% confidence interval to be strictly negative (ci_upper < 0).
    if ci_upper < ZERO:
        causal_established = True
        if abs(t_stat_f) >= 2.58 and base_days >= 14 and post_days >= 14:
            confidence_class = "HIGH"
        else:
            confidence_class = "MODERATE"
        savings_abs = abs(did_effect)
        verdict = (
            f"Estimated supplier spend improved by ₹{savings_abs:.2f} per ₹100 collected "
            f"relative to {peer_count} matched peers (95% CI: ₹{ci_lower:.2f} to ₹{ci_upper:.2f})."
        )
        plain_verdict = (
            f"Yes — your store improved relative to {peer_count} similar neighborhood stores that did not take this action. "
            f"Your supplier spend moved from ₹{merchant_base_per_100:.2f} to ₹{merchant_post_per_100:.2f} per ₹100 collected "
            f"(₹{merchant_change:+.2f}), while similar stores moved from ₹{peer_base_mean:.2f} to ₹{peer_post_mean:.2f} "
            f"(₹{peer_mean_change:+.2f}), yielding an estimated net saving of ₹{savings_abs:.2f} per ₹100."
        )
    else:
        causal_established = False
        if did_effect < ZERO:
            confidence_class = "LOW"
            reason_msg = (
                f"Your supplier spend per ₹100 fell by ₹{abs(did_effect):.2f} more than similar stores, "
                f"but the 95% confidence interval (₹{ci_lower:+.2f} to ₹{ci_upper:+.2f}) still crosses ₹0.00, "
                "so the difference could be routine week-to-week variation."
            )
            limitations.insert(0, reason_msg)
            insufficiency_reasons.append(reason_msg)
        else:
            confidence_class = "INSUFFICIENT"
            reason_msg = (
                f"Your supplier spend per ₹100 changed by ₹{merchant_change:+.2f} compared to "
                f"₹{peer_mean_change:+.2f} among {peer_count} similar stores (net DiD: ₹{did_effect:+.2f}), "
                "so supplier cost efficiency did not improve relative to peers."
            )
            limitations.insert(0, reason_msg)
            insufficiency_reasons.append(reason_msg)
        if period_coverage.missing_cash_days > 0:
            insufficiency_reasons.append(
                f"Data coverage is {period_coverage.overall_data_coverage_pct}% with {period_coverage.missing_cash_days} unlogged cash day(s); confirming missing records improves precision."
            )
        verdict = INSUFFICIENT_EVIDENCE_MESSAGE
        plain_verdict = (
            f"{INSUFFICIENT_EVIDENCE_MESSAGE} Your store moved from ₹{merchant_base_per_100:.2f} to "
            f"₹{merchant_post_per_100:.2f} per ₹100 collected, while {peer_count} similar stores moved "
            f"from ₹{peer_base_mean:.2f} to ₹{peer_post_mean:.2f} (95% CI crosses ₹0.00)."
        )

    return WhatWorkedDiDResponse(
        merchant_id=merchant.id,
        store_name=merchant.store_name,
        computed_at_utc=datetime.now(timezone.utc),
        is_seeded_demo_data=is_seeded_demo,
        demo_data_label=demo_label,
        merchant_baseline_supplier_per_100=merchant_base_per_100,
        merchant_post_supplier_per_100=merchant_post_per_100,
        merchant_change_per_100=merchant_change,
        peer_baseline_supplier_per_100=peer_base_mean,
        peer_post_supplier_per_100=peer_post_mean,
        peer_group_change_per_100=peer_mean_change,
        peer_change_std_dev=peer_std,
        estimated_did_effect_per_100=did_effect,
        confidence_interval=ci_obj,
        confidence_classification=confidence_class,  # type: ignore[arg-type]
        causal_improvement_established=causal_established,
        verdict_message=verdict,
        plain_language_verdict=plain_verdict,
        insufficiency_reasons=insufficiency_reasons,
        data_coverage=period_coverage,
        sample_size=sample_assessment,
        methodology=methodology,
        limitations=limitations,
    )


def _generate_synthetic_validation_dataset(
    *,
    planted_effect_per_100: Decimal,
    peer_count: int = 35,
) -> tuple[Merchant, list[Transaction], list[PeerCohortMetric], date, date, date, date]:
    """Build a deterministic synthetic Kirana merchant + consented peer cohort for planted/placebo tests."""
    merchant = Merchant(
        id=uuid.uuid4(),
        store_name="Validation Harness Kirana",
        owner_name="Validation Runner",
        category="kirana_grocery",
        city="Bengaluru",
        revenue_band="MID_VOLUME",
        preferred_language="en",
        min_cash_buffer_inr=Decimal("15000.00"),
        max_single_order_inr=Decimal("25000.00"),
        peer_sharing_opt_in=True,
    )

    base_start = date(2026, 10, 1)
    base_end = date(2026, 10, 14)
    post_start = date(2026, 10, 15)
    post_end = date(2026, 10, 28)

    txs: list[Transaction] = []
    # 14 baseline days: ₹10,000 sales/day, ₹5,000 supplier spend/day => ₹50.00 per ₹100
    for day_idx in range(14):
        d = base_start + timedelta(days=day_idx)
        dt = datetime(d.year, d.month, d.day, 14, 0, tzinfo=timezone.utc)
        txs.append(
            Transaction(
                id=uuid.uuid4(),
                merchant_id=merchant.id,
                external_ref=f"VAL-B-S-{day_idx}",
                occurred_at=dt,
                direction="INFLOW",
                entry_type="COLLECTION",
                channel="PAYTM_UPI",
                category="SALES",
                amount_inr=Decimal("10000.00"),
                counterparty="Paytm QR",
                notes="",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            )
        )
        txs.append(
            Transaction(
                id=uuid.uuid4(),
                merchant_id=merchant.id,
                external_ref=f"VAL-B-P-{day_idx}",
                occurred_at=dt,
                direction="OUTFLOW",
                entry_type="EXPENSE",
                channel="PAYTM_UPI",
                category="SUPPLIER_PAYOUT",
                amount_inr=Decimal("5000.00"),
                counterparty="Wholesale Distributor",
                notes="",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            )
        )

    # 14 post days: shared peer macro drift (+₹0.50/₹100) + planted_effect_per_100
    # E.g. if planted_effect = -6.00 -> merchant post = 50.00 + 0.50 - 6.00 = 44.50 per ₹100
    post_ratio = Decimal("50.00") + Decimal("0.50") + planted_effect_per_100
    post_sup_daily = q2(Decimal("10000.00") * (post_ratio / HUNDRED))
    for day_idx in range(14):
        d = post_start + timedelta(days=day_idx)
        dt = datetime(d.year, d.month, d.day, 14, 0, tzinfo=timezone.utc)
        txs.append(
            Transaction(
                id=uuid.uuid4(),
                merchant_id=merchant.id,
                external_ref=f"VAL-P-S-{day_idx}",
                occurred_at=dt,
                direction="INFLOW",
                entry_type="COLLECTION",
                channel="PAYTM_UPI",
                category="SALES",
                amount_inr=Decimal("10000.00"),
                counterparty="Paytm QR",
                notes="",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            )
        )
        txs.append(
            Transaction(
                id=uuid.uuid4(),
                merchant_id=merchant.id,
                external_ref=f"VAL-P-P-{day_idx}",
                occurred_at=dt,
                direction="OUTFLOW",
                entry_type="EXPENSE",
                channel="PAYTM_UPI",
                category="SUPPLIER_PAYOUT",
                amount_inr=post_sup_daily,
                counterparty="Wholesale Distributor",
                notes="",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            )
        )

    # Consented peer cohort centered at +₹0.50/₹100 drift with realistic symmetric dispersion (SD ~ 0.90)
    offsets = [Decimal("-1.40"), Decimal("-0.70"), Decimal("0.00"), Decimal("0.70"), Decimal("1.40")]
    peers: list[PeerCohortMetric] = []
    for idx in range(peer_count):
        base_p = Decimal("48.00") + Decimal((idx % 5) * 0.80)
        drift_p = Decimal("0.50") + offsets[idx % len(offsets)]
        peers.append(
            PeerCohortMetric(
                id=uuid.uuid4(),
                peer_hash=f"VAL-PEER-{idx:03d}",
                category="kirana_grocery",
                city="Bengaluru",
                revenue_band="MID_VOLUME",
                peer_sharing_opt_in=True,
                baseline_start=base_start,
                baseline_end=base_end,
                post_start=post_start,
                post_end=post_end,
                baseline_supplier_per_100=q2(base_p),
                post_supplier_per_100=q2(base_p + drift_p),
            )
        )

    return merchant, txs, peers, base_start, base_end, post_start, post_end


def run_planted_effect_test(
    planted_effect_per_100: Decimal = Decimal("-6.00"),
) -> PlantedEffectValidationResult:
    """Verify DiD accurately detects a known planted supplier-efficiency improvement."""
    merchant, txs, peers, b_start, b_end, p_start, p_end = _generate_synthetic_validation_dataset(
        planted_effect_per_100=planted_effect_per_100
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
    ci_low = res.confidence_interval.lower_bound_per_100
    ci_high = res.confidence_interval.upper_bound_per_100
    within_ci = (
        ci_low is not None
        and ci_high is not None
        and ci_low <= planted_effect_per_100 <= ci_high
    )
    passed = res.causal_improvement_established and within_ci
    return PlantedEffectValidationResult(
        scenario_name="Planted -₹6.00/₹100 Supplier Efficiency Gain",
        planted_effect_per_100=q2(planted_effect_per_100),
        estimated_did_effect_per_100=res.estimated_did_effect_per_100,
        ci_lower_95=ci_low,
        ci_upper_95=ci_high,
        planted_effect_within_ci=within_ci,
        causal_improvement_established=res.causal_improvement_established,
        passed=passed,
    )


def run_placebo_test() -> PlaceboValidationResult:
    """Verify DiD refuses to claim causal improvement when true treatment effect is ₹0.00."""
    merchant, txs, peers, b_start, b_end, p_start, p_end = _generate_synthetic_validation_dataset(
        planted_effect_per_100=ZERO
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
    passed = (
        res.causal_improvement_established is False
        and res.verdict_message == INSUFFICIENT_EVIDENCE_MESSAGE
    )
    return PlaceboValidationResult(
        scenario_name="Placebo Zero-Effect Control Check",
        true_effect_per_100=ZERO,
        estimated_did_effect_per_100=res.estimated_did_effect_per_100,
        ci_lower_95=res.confidence_interval.lower_bound_per_100,
        ci_upper_95=res.confidence_interval.upper_bound_per_100,
        causal_improvement_established=res.causal_improvement_established,
        verdict_message=res.verdict_message,
        passed=passed,
    )


class StatisticsService:
    """Database-backed orchestrator for Statistical Analysis and What Worked? DiD endpoints."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = StatisticsRepository(db)

    def _require_merchant(self, merchant_id: uuid.UUID) -> Merchant:
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(
                "Merchant profile not found. Run `python -m app.db.seed` first."
            )
        return merchant

    def get_statistical_overview(
        self, merchant_id: uuid.UUID, window_days: int = 35
    ) -> StatisticalAnalysisResponse:
        """Compute weekday baselines, rolling averages, MAD anomalies, and supplier trends."""
        merchant = self._require_merchant(merchant_id)
        txs = self.repo.list_merchant_transactions(merchant.id)
        return compute_statistical_analysis_from_transactions(
            merchant=merchant,
            transactions=txs,
            window_days=window_days,
        )

    def evaluate_what_worked(
        self,
        *,
        merchant_id: uuid.UUID,
        action_date: Optional[date] = None,
        baseline_days: int = 14,
        post_days: int = 14,
    ) -> WhatWorkedDiDResponse:
        """Run peer-controlled Difference-in-Differences over baseline vs post-action periods."""
        merchant = self._require_merchant(merchant_id)
        txs = self.repo.list_merchant_transactions(merchant.id)
        full_df, _ = build_transactions_dataframe(txs)

        latest_date = (
            max(full_df["tx_date"]) if not full_df.empty else datetime.now(timezone.utc).date()
        )
        if action_date is None:
            post_end = latest_date
            post_start = post_end - timedelta(days=post_days - 1)
            baseline_end = post_start - timedelta(days=1)
            baseline_start = baseline_end - timedelta(days=baseline_days - 1)
        else:
            post_start = action_date
            post_end = action_date + timedelta(days=post_days - 1)
            baseline_end = action_date - timedelta(days=1)
            baseline_start = baseline_end - timedelta(days=baseline_days - 1)

        eligible_peers, excluded_non_consented, excluded_mismatched = (
            self.repo.fetch_eligible_peer_cohort_metrics(
                category=merchant.category,
                city=merchant.city,
                revenue_band=merchant.revenue_band,
            )
        )
        open_gaps_count, resolved_gaps_count = self.repo.count_merchant_gaps(merchant.id)

        return compute_what_worked_did(
            merchant=merchant,
            transactions=txs,
            peer_metrics=eligible_peers,
            baseline_start=baseline_start,
            baseline_end=baseline_end,
            post_start=post_start,
            post_end=post_end,
            excluded_non_consented_count=excluded_non_consented,
            excluded_mismatched_count=excluded_mismatched,
            open_gaps_count=open_gaps_count,
            resolved_gaps_count=resolved_gaps_count,
        )

    def run_validation_checks(self) -> StatisticalValidationSuiteResponse:
        """Execute deterministic planted-effect and placebo checks for Proof Pack verification."""
        planted = run_planted_effect_test()
        placebo = run_placebo_test()
        return StatisticalValidationSuiteResponse(
            executed_at_utc=datetime.now(timezone.utc),
            planted_effect_check=planted,
            placebo_check=placebo,
            all_checks_passed=planted.passed and placebo.passed,
        )
