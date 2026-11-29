"""Deterministic Money Map Financial Intelligence & Smart Gap-Filling Engine.

Uses Python, Pandas, and exact Decimal arithmetic (zero floating-point drift,
zero Gemini involvement in any financial calculation).

Core Accounting Rules Enforced:
1. Never assume missing cash is zero (missing days remain None / flagged as gaps).
2. Never treat a missing or incomplete expense as confirmed income.
3. Prevent duplicate transactions (idempotent external_ref + Pandas deduplication).
4. Never double-count collections and internal bank transfers.
5. Explicitly distinguish confirmed actual records from merchant estimates.
6. Handle customer refunds/reversals and supplier/expense reversals accurately.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Iterable, Optional
import uuid

import pandas as pd
from sqlalchemy.orm import Session

from app.core.exceptions import AppException, NotFoundError, ValidationFailedError
from app.models.entities import DataGap, Merchant, Transaction
from app.repositories.money_map_repository import MoneyMapRepository
from app.schemas.common import ErrorDetail
from app.schemas.money_map import (
    ActualVsEstimateBreakdown,
    DataCoverageMetrics,
    GapListResponse,
    GapQuestionItem,
    GapResolutionResponse,
    GapResponseRequest,
    MoneyMapResponse,
    PeriodFinancialSummary,
    RefundsAndReversalsBreakdown,
    SourceConfidenceBucket,
    TransactionCreateRequest,
    TransactionResponse,
    UnexplainedCashGapItem,
    UnexplainedCashGapSummary,
    WeekOverWeekComparison,
    WeekOverWeekMetric,
)

ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")
TWO_PLACES = Decimal("0.01")

OPERATING_EXPENSE_CATEGORIES = frozenset({"RENT", "UTILITY", "STAFF", "OPERATING_EXPENSE"})
ACTUAL_SOURCES = frozenset({"PAYTM_SETTLEMENT", "BANK_FEED", "MERCHANT_ACTUAL"})


def q2(value: Decimal | int | str) -> Decimal:
    """Quantize any numeric value to exact 2-decimal-place INR using ROUND_HALF_UP."""
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def decimal_sum(series: Iterable[Decimal]) -> Decimal:
    """Exact Decimal summation without float conversion."""
    total = ZERO
    for item in series:
        total += item if isinstance(item, Decimal) else Decimal(str(item))
    return q2(total)


def normalize_channel(channel: str) -> str:
    """Map legacy generic 'UPI' channel to 'OTHER_UPI' while keeping explicit channels."""
    upper = (channel or "").upper()
    if upper == "UPI":
        return "OTHER_UPI"
    return upper


def _is_internal_transfer(row: dict[str, Any]) -> bool:
    """Identify internal settlement/bank transfers that must never be double-counted."""
    return (
        row["entry_type"] == "INTERNAL_TRANSFER"
        or row["category"] == "INTERNAL_TRANSFER"
        or row["source_classification"] == "INTERNAL_TRANSFER"
    )


def build_transactions_dataframe(
    transactions: list[Transaction],
) -> tuple[pd.DataFrame, int]:
    """Convert SQLAlchemy Transaction entities into a deduplicated Pandas DataFrame.

    Returns (dataframe, duplicates_prevented_count). All monetary values stay as
    Python Decimal objects (never float64).
    """
    columns = [
        "id",
        "external_ref",
        "occurred_at",
        "tx_date",
        "direction",
        "entry_type",
        "channel",
        "category",
        "amount_inr",
        "counterparty",
        "notes",
        "is_verified",
        "source",
        "source_classification",
        "confidence_level",
        "is_internal_transfer",
    ]
    if not transactions:
        return pd.DataFrame(columns=columns), 0

    rows: list[dict[str, Any]] = []
    for tx in transactions:
        occurred = tx.occurred_at
        if occurred.tzinfo is None:
            occurred = occurred.replace(tzinfo=timezone.utc)
        else:
            occurred = occurred.astimezone(timezone.utc)

        row_dict: dict[str, Any] = {
            "id": str(tx.id),
            "external_ref": tx.external_ref,
            "occurred_at": occurred,
            "tx_date": occurred.date(),
            "direction": tx.direction,
            "entry_type": tx.entry_type,
            "channel": normalize_channel(tx.channel),
            "category": tx.category,
            "amount_inr": q2(tx.amount_inr),
            "counterparty": (tx.counterparty or "").strip(),
            "notes": (tx.notes or "").strip(),
            "is_verified": bool(tx.is_verified),
            "source": tx.source,
            "source_classification": tx.source_classification,
            "confidence_level": tx.confidence_level,
        }
        row_dict["is_internal_transfer"] = _is_internal_transfer(row_dict)
        rows.append(row_dict)

    df = pd.DataFrame(rows, columns=columns)
    initial_count = len(df)

    # Deduplicate by transaction ID first
    df = df.drop_duplicates(subset=["id"], keep="first")

    # Deduplicate non-null external_ref entries so duplicate feeds never inflate totals
    has_ref = df["external_ref"].notna() & (df["external_ref"].astype(str).str.strip() != "")
    df_with_ref = df[has_ref].drop_duplicates(subset=["external_ref"], keep="first")
    df_without_ref = df[~has_ref]
    df = pd.concat([df_with_ref, df_without_ref], ignore_index=True)
    df = df.sort_values(by=["occurred_at", "id"], ascending=[True, True]).reset_index(drop=True)

    duplicates_prevented = initial_count - len(df)
    return df, duplicates_prevented


def _compute_bucket_totals(df: pd.DataFrame) -> dict[str, Decimal | int]:
    """Compute deterministic collection, expense, refund, and net movement totals on a slice.

    Expects `df` to contain ONLY non-internal-transfer rows.
    """
    paytm_upi = ZERO
    other_upi = ZERO
    cash_coll = ZERO
    supplier_exp = ZERO
    operating_exp = ZERO
    uncat_outflow = ZERO

    cust_refunds = ZERO
    sup_reversals = ZERO
    opex_reversals = ZERO
    refund_rev_count = 0

    for row in df.to_dict(orient="records"):
        amount: Decimal = row["amount_inr"]
        entry_type: str = row["entry_type"]
        direction: str = row["direction"]
        channel: str = row["channel"]
        category: str = row["category"]

        # 1. Customer Collections
        if entry_type == "COLLECTION" and direction == "INFLOW" and category == "SALES":
            if channel == "PAYTM_UPI":
                paytm_upi += amount
            elif channel == "OTHER_UPI":
                other_upi += amount
            elif channel == "CASH":
                cash_coll += amount
            continue

        # 2. Customer Refunds & Reversals -> reduce matching collection channel
        if entry_type in {"REFUND", "REVERSAL"} and category == "SALES":
            cust_refunds += amount
            refund_rev_count += 1
            if channel == "PAYTM_UPI":
                paytm_upi -= amount
            elif channel == "OTHER_UPI":
                other_upi -= amount
            elif channel == "CASH":
                cash_coll -= amount
            continue

        # 3. Supplier Reversals / Credit Notes -> reduce supplier expenditure (never sales)
        if entry_type in {"REFUND", "REVERSAL"} and category == "SUPPLIER_PAYOUT":
            sup_reversals += amount
            refund_rev_count += 1
            supplier_exp -= amount
            continue

        # 4. Operating Expense Reversals -> reduce operating expenses
        if entry_type in {"REFUND", "REVERSAL"} and category in OPERATING_EXPENSE_CATEGORIES:
            opex_reversals += amount
            refund_rev_count += 1
            operating_exp -= amount
            continue

        # 5. Expenses & Uncategorized Outflows (never treated as income)
        if entry_type == "EXPENSE" and direction == "OUTFLOW":
            if category == "SUPPLIER_PAYOUT":
                supplier_exp += amount
            elif category in OPERATING_EXPENSE_CATEGORIES:
                operating_exp += amount
            elif category == "UNCAT":
                uncat_outflow += amount

    paytm_upi = q2(paytm_upi)
    other_upi = q2(other_upi)
    cash_coll = q2(cash_coll)
    total_collections = q2(paytm_upi + other_upi + cash_coll)

    supplier_exp = q2(supplier_exp)
    operating_exp = q2(operating_exp)
    uncat_outflow = q2(uncat_outflow)
    total_outflows = q2(supplier_exp + operating_exp + uncat_outflow)
    net_movement = q2(total_collections - total_outflows)

    return {
        "total_collections_inr": total_collections,
        "paytm_upi_collections_inr": paytm_upi,
        "other_upi_collections_inr": other_upi,
        "cash_collections_inr": cash_coll,
        "supplier_expenditure_inr": supplier_exp,
        "operating_expenses_inr": operating_exp,
        "uncategorized_outflows_inr": uncat_outflow,
        "net_cash_movement_inr": net_movement,
        "customer_refunds_reversals_inr": q2(cust_refunds),
        "supplier_refunds_reversals_inr": q2(sup_reversals),
        "operating_expense_reversals_inr": q2(opex_reversals),
        "refund_reversal_count": refund_rev_count,
    }


def _has_cash_collection_on_day(day_df: pd.DataFrame) -> bool:
    """Return True if at least one CASH collection record exists on this operating day."""
    if day_df.empty:
        return False
    mask = (
        (day_df["entry_type"] == "COLLECTION")
        & (day_df["direction"] == "INFLOW")
        & (day_df["channel"] == "CASH")
    )
    return bool(mask.any())


def _has_upi_collection_on_day(day_df: pd.DataFrame) -> bool:
    """Return True if Paytm UPI or Other UPI sales were collected on this day."""
    if day_df.empty:
        return False
    mask = (
        (day_df["entry_type"] == "COLLECTION")
        & (day_df["direction"] == "INFLOW")
        & (day_df["channel"].isin(["PAYTM_UPI", "OTHER_UPI"]))
    )
    return bool(mask.any())


def _estimate_typical_daily_cash(non_transfer_df: pd.DataFrame) -> Decimal:
    """Compute a deterministic typical daily cash estimate from confirmed cash days only."""
    if non_transfer_df.empty:
        return Decimal("2500.00")

    confirmed_cash = non_transfer_df[
        (non_transfer_df["entry_type"] == "COLLECTION")
        & (non_transfer_df["channel"] == "CASH")
        & (non_transfer_df["confidence_level"] == "CONFIRMED")
    ]
    if confirmed_cash.empty:
        return Decimal("2500.00")

    daily_totals = [
        decimal_sum(group["amount_inr"])
        for _, group in confirmed_cash.groupby("tx_date")
    ]
    if not daily_totals:
        return Decimal("2500.00")

    avg = decimal_sum(daily_totals) / Decimal(len(daily_totals))
    return q2(avg)


def _compute_wow_metric(current_val: Decimal, previous_val: Decimal) -> WeekOverWeekMetric:
    """Calculate exact Decimal delta and percentage change without division-by-zero."""
    delta = q2(current_val - previous_val)
    if previous_val == ZERO:
        pct_change = None
    else:
        pct_change = q2((delta / abs(previous_val)) * HUNDRED)
    return WeekOverWeekMetric(
        current_7d_inr=q2(current_val),
        previous_7d_inr=q2(previous_val),
        delta_inr=delta,
        pct_change=pct_change,
    )


def _build_period_summaries(
    non_transfer_df: pd.DataFrame,
) -> tuple[
    list[PeriodFinancialSummary],
    list[PeriodFinancialSummary],
    list[PeriodFinancialSummary],
]:
    """Compute daily, weekly, and monthly summaries using Pandas grouping + Decimal math."""
    if non_transfer_df.empty:
        return [], [], []

    work_df = non_transfer_df.copy()
    work_df["week_start"] = work_df["tx_date"].apply(lambda d: d - timedelta(days=d.weekday()))
    work_df["month_key"] = work_df["tx_date"].apply(lambda d: f"{d.year:04d}-{d.month:02d}")

    # 1. Daily summaries (missing cash stays None on UPI-active days!)
    daily_summaries: list[PeriodFinancialSummary] = []
    for day_val, grp in work_df.groupby("tx_date", sort=True):
        totals = _compute_bucket_totals(grp)
        has_cash = _has_cash_collection_on_day(grp)
        has_upi = _has_upi_collection_on_day(grp)
        cash_missing = has_upi and not has_cash

        daily_summaries.append(
            PeriodFinancialSummary(
                period_label=day_val.isoformat(),
                period_start=day_val,
                period_end=day_val,
                total_collections_inr=totals["total_collections_inr"],
                paytm_upi_collections_inr=totals["paytm_upi_collections_inr"],
                other_upi_collections_inr=totals["other_upi_collections_inr"],
                cash_collections_inr=None if cash_missing else totals["cash_collections_inr"],
                cash_entry_missing=cash_missing,
                cash_missing_days_count=1 if cash_missing else 0,
                supplier_expenditure_inr=totals["supplier_expenditure_inr"],
                operating_expenses_inr=totals["operating_expenses_inr"],
                uncategorized_outflows_inr=totals["uncategorized_outflows_inr"],
                net_cash_movement_inr=totals["net_cash_movement_inr"],
                transaction_count=len(grp),
            )
        )

    # 2. Weekly summaries (Monday to Sunday)
    weekly_summaries: list[PeriodFinancialSummary] = []
    for week_start, grp in work_df.groupby("week_start", sort=True):
        totals = _compute_bucket_totals(grp)
        week_end = week_start + timedelta(days=6)
        missing_days = sum(
            1
            for _, dgrp in grp.groupby("tx_date")
            if _has_upi_collection_on_day(dgrp) and not _has_cash_collection_on_day(dgrp)
        )
        all_days_missing_cash = missing_days > 0 and totals["cash_collections_inr"] == ZERO
        weekly_summaries.append(
            PeriodFinancialSummary(
                period_label=f"Week of {week_start.isoformat()}",
                period_start=week_start,
                period_end=week_end,
                total_collections_inr=totals["total_collections_inr"],
                paytm_upi_collections_inr=totals["paytm_upi_collections_inr"],
                other_upi_collections_inr=totals["other_upi_collections_inr"],
                cash_collections_inr=None if all_days_missing_cash else totals["cash_collections_inr"],
                cash_entry_missing=missing_days > 0,
                cash_missing_days_count=missing_days,
                supplier_expenditure_inr=totals["supplier_expenditure_inr"],
                operating_expenses_inr=totals["operating_expenses_inr"],
                uncategorized_outflows_inr=totals["uncategorized_outflows_inr"],
                net_cash_movement_inr=totals["net_cash_movement_inr"],
                transaction_count=len(grp),
            )
        )

    # 3. Monthly summaries (YYYY-MM)
    monthly_summaries: list[PeriodFinancialSummary] = []
    for month_key, grp in work_df.groupby("month_key", sort=True):
        totals = _compute_bucket_totals(grp)
        dates_in_month = sorted(grp["tx_date"].unique())
        missing_days = sum(
            1
            for _, dgrp in grp.groupby("tx_date")
            if _has_upi_collection_on_day(dgrp) and not _has_cash_collection_on_day(dgrp)
        )
        all_days_missing_cash = missing_days > 0 and totals["cash_collections_inr"] == ZERO
        monthly_summaries.append(
            PeriodFinancialSummary(
                period_label=str(month_key),
                period_start=dates_in_month[0],
                period_end=dates_in_month[-1],
                total_collections_inr=totals["total_collections_inr"],
                paytm_upi_collections_inr=totals["paytm_upi_collections_inr"],
                other_upi_collections_inr=totals["other_upi_collections_inr"],
                cash_collections_inr=None if all_days_missing_cash else totals["cash_collections_inr"],
                cash_entry_missing=missing_days > 0,
                cash_missing_days_count=missing_days,
                supplier_expenditure_inr=totals["supplier_expenditure_inr"],
                operating_expenses_inr=totals["operating_expenses_inr"],
                uncategorized_outflows_inr=totals["uncategorized_outflows_inr"],
                net_cash_movement_inr=totals["net_cash_movement_inr"],
                transaction_count=len(grp),
            )
        )

    return daily_summaries, weekly_summaries, monthly_summaries


def _compute_actual_vs_estimate(non_transfer_df: pd.DataFrame) -> ActualVsEstimateBreakdown:
    """Explicitly separate confirmed actual records from merchant estimates & incomplete entries."""
    confirmed_coll = ZERO
    estimate_coll = ZERO
    confirmed_exp = ZERO
    estimate_or_inc_exp = ZERO
    actual_count = 0
    estimate_count = 0
    incomplete_or_unverified_count = 0

    for row in non_transfer_df.to_dict(orient="records"):
        src = row["source_classification"]
        conf = row["confidence_level"]
        entry_type = row["entry_type"]
        category = row["category"]
        amount: Decimal = row["amount_inr"]

        is_actual = src in ACTUAL_SOURCES and conf == "CONFIRMED"
        is_estimate = src == "MERCHANT_ESTIMATE" or conf == "ESTIMATED"

        if is_actual:
            actual_count += 1
        elif is_estimate:
            estimate_count += 1
        else:
            incomplete_or_unverified_count += 1

        if entry_type == "COLLECTION" and category == "SALES":
            if is_actual:
                confirmed_coll += amount
            else:
                estimate_coll += amount
        elif entry_type in {"REFUND", "REVERSAL"} and category == "SALES":
            if is_actual:
                confirmed_coll -= amount
            else:
                estimate_coll -= amount
        elif entry_type == "EXPENSE" and category != "REORDER_RESERVE":
            if is_actual and category != "UNCAT":
                confirmed_exp += amount
            else:
                estimate_or_inc_exp += amount
        elif entry_type in {"REFUND", "REVERSAL"} and (
            category == "SUPPLIER_PAYOUT" or category in OPERATING_EXPENSE_CATEGORIES
        ):
            if is_actual:
                confirmed_exp -= amount
            else:
                estimate_or_inc_exp -= amount

    return ActualVsEstimateBreakdown(
        confirmed_actual_collections_inr=q2(confirmed_coll),
        merchant_estimate_collections_inr=q2(estimate_coll),
        confirmed_actual_expenses_inr=q2(confirmed_exp),
        merchant_estimate_or_incomplete_expenses_inr=q2(estimate_or_inc_exp),
        actual_records_count=actual_count,
        merchant_estimate_records_count=estimate_count,
        incomplete_or_unverified_records_count=incomplete_or_unverified_count,
    )


def _compute_source_confidence_buckets(
    non_transfer_df: pd.DataFrame,
) -> list[SourceConfidenceBucket]:
    """Group non-transfer records by explicit source_classification and confidence_level."""
    if non_transfer_df.empty:
        return []

    buckets: list[SourceConfidenceBucket] = []
    for (src, conf), grp in non_transfer_df.groupby(
        ["source_classification", "confidence_level"], sort=True
    ):
        buckets.append(
            SourceConfidenceBucket(
                source_classification=str(src),
                confidence_level=str(conf),
                record_count=len(grp),
                total_amount_inr=decimal_sum(grp["amount_inr"]),
            )
        )
    return buckets


def compute_unexplained_gaps_and_coverage(
    non_transfer_df: pd.DataFrame,
    open_gaps_count: int = 0,
    resolved_gaps_count: int = 0,
) -> tuple[UnexplainedCashGapSummary, DataCoverageMetrics]:
    """Detect missing cash days, incomplete expenses, and uncategorized records deterministically."""
    if non_transfer_df.empty:
        empty_gaps = UnexplainedCashGapSummary(
            missing_cash_days_count=0,
            estimated_unreported_cash_inr=ZERO,
            incomplete_expense_count=0,
            incomplete_expense_inr=ZERO,
            uncategorized_outflow_count=0,
            uncategorized_outflow_inr=ZERO,
            missing_cash_days=[],
        )
        empty_cov = DataCoverageMetrics(
            total_operating_days=0,
            days_with_cash_logged=0,
            missing_cash_days=0,
            cash_day_coverage_pct=HUNDRED,
            total_non_transfer_transactions=0,
            categorized_transactions=0,
            uncategorized_transactions=0,
            categorized_coverage_pct=HUNDRED,
            total_expense_records=0,
            complete_expense_records=0,
            incomplete_expense_records=0,
            expense_completeness_pct=HUNDRED,
            overall_data_coverage_pct=HUNDRED,
            open_gaps_count=open_gaps_count,
            resolved_gaps_count=resolved_gaps_count,
        )
        return empty_gaps, empty_cov

    typical_cash = _estimate_typical_daily_cash(non_transfer_df)
    missing_cash_items: list[UnexplainedCashGapItem] = []
    operating_days = 0
    days_with_cash = 0

    for day_val, grp in non_transfer_df.groupby("tx_date", sort=True):
        has_upi = _has_upi_collection_on_day(grp)
        has_cash = _has_cash_collection_on_day(grp)
        if has_upi or has_cash:
            operating_days += 1
        if has_cash:
            days_with_cash += 1
        elif has_upi:
            upi_total = decimal_sum(
                grp[
                    (grp["entry_type"] == "COLLECTION")
                    & (grp["channel"].isin(["PAYTM_UPI", "OTHER_UPI"]))
                ]["amount_inr"]
            )
            missing_cash_items.append(
                UnexplainedCashGapItem(
                    missing_date=day_val,
                    upi_collections_on_day_inr=upi_total,
                    estimated_typical_cash_inr=typical_cash,
                    explanation=(
                        f"UPI collections of ₹{upi_total:,.2f} recorded on {day_val.isoformat()}, "
                        f"but no cash drawer close was logged. Cash is NOT assumed ₹0.00."
                    ),
                )
            )

    missing_cash_count = len(missing_cash_items)
    est_unreported_cash = q2(typical_cash * Decimal(missing_cash_count))

    # Incomplete expenses (missing counterparty/verification or confidence == INCOMPLETE)
    expenses_df = non_transfer_df[
        (non_transfer_df["entry_type"] == "EXPENSE")
        & (non_transfer_df["category"] != "REORDER_RESERVE")
    ]
    incomplete_exp_df = expenses_df[
        (expenses_df["category"] != "UNCAT")
        & (
            (expenses_df["confidence_level"] == "INCOMPLETE")
            | (expenses_df["counterparty"].astype(str).str.strip() == "")
        )
    ]
    uncat_df = non_transfer_df[non_transfer_df["category"] == "UNCAT"]

    total_tx = len(non_transfer_df)
    uncat_count = len(uncat_df)
    categorized_count = total_tx - uncat_count

    total_expenses = len(expenses_df)
    incomplete_exp_count = len(incomplete_exp_df)
    complete_expenses = max(total_expenses - incomplete_exp_count, 0)

    cash_cov_pct = (
        q2((Decimal(days_with_cash) / Decimal(operating_days)) * HUNDRED)
        if operating_days > 0
        else HUNDRED
    )
    cat_cov_pct = (
        q2((Decimal(categorized_count) / Decimal(total_tx)) * HUNDRED)
        if total_tx > 0
        else HUNDRED
    )
    exp_cov_pct = (
        q2((Decimal(complete_expenses) / Decimal(total_expenses)) * HUNDRED)
        if total_expenses > 0
        else HUNDRED
    )

    # Weighted deterministic coverage: 45% cash-day completeness, 30% categorization, 25% expense completeness
    overall_cov = q2(
        (cash_cov_pct * Decimal("0.45"))
        + (cat_cov_pct * Decimal("0.30"))
        + (exp_cov_pct * Decimal("0.25"))
    )

    gap_summary = UnexplainedCashGapSummary(
        missing_cash_days_count=missing_cash_count,
        estimated_unreported_cash_inr=est_unreported_cash,
        incomplete_expense_count=incomplete_exp_count,
        incomplete_expense_inr=decimal_sum(incomplete_exp_df["amount_inr"])
        if not incomplete_exp_df.empty
        else ZERO,
        uncategorized_outflow_count=uncat_count,
        uncategorized_outflow_inr=decimal_sum(uncat_df["amount_inr"])
        if not uncat_df.empty
        else ZERO,
        missing_cash_days=missing_cash_items,
    )

    coverage = DataCoverageMetrics(
        total_operating_days=operating_days,
        days_with_cash_logged=days_with_cash,
        missing_cash_days=missing_cash_count,
        cash_day_coverage_pct=cash_cov_pct,
        total_non_transfer_transactions=total_tx,
        categorized_transactions=categorized_count,
        uncategorized_transactions=uncat_count,
        categorized_coverage_pct=cat_cov_pct,
        total_expense_records=total_expenses,
        complete_expense_records=complete_expenses,
        incomplete_expense_records=incomplete_exp_count,
        expense_completeness_pct=exp_cov_pct,
        overall_data_coverage_pct=overall_cov,
        open_gaps_count=open_gaps_count,
        resolved_gaps_count=resolved_gaps_count,
    )
    return gap_summary, coverage


def compute_money_map_from_transactions(
    *,
    merchant: Merchant,
    transactions: list[Transaction],
    window_days: int = 30,
    anchor_date: Optional[date] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    open_gaps_count: int = 0,
    resolved_gaps_count: int = 0,
) -> MoneyMapResponse:
    """Pure deterministic Money Map calculation from Transaction records (ideal for unit tests)."""
    full_df, duplicates_prevented = build_transactions_dataframe(transactions)

    if (start_date is None) != (end_date is None):
        raise ValidationFailedError(
            "Both start_date and end_date must be provided together for a custom date range.",
            details=[
                ErrorDetail(
                    field="start_date",
                    reason="Provide both start_date and end_date (YYYY-MM-DD).",
                )
            ],
        )

    if start_date is not None and end_date is not None:
        if start_date > end_date:
            raise ValidationFailedError(
                "start_date must be on or before end_date.",
                details=[
                    ErrorDetail(
                        field="start_date",
                        reason="start_date cannot be after end_date.",
                    )
                ],
            )
        span_days = (end_date - start_date).days + 1
        if span_days > 365:
            raise ValidationFailedError(
                "Custom date range cannot exceed 365 days.",
                details=[
                    ErrorDetail(
                        field="end_date",
                        reason="Maximum supported custom range is 365 days.",
                    )
                ],
            )
        window_start = start_date
        window_end = end_date
        anchor_date = end_date
        effective_window_days = span_days
    else:
        if anchor_date is None:
            if not full_df.empty:
                anchor_date = max(full_df["tx_date"])
            else:
                anchor_date = datetime.now(timezone.utc).date()

        window_start = anchor_date - timedelta(days=window_days - 1)
        window_end = anchor_date
        effective_window_days = window_days

    # Slice to requested reporting window
    if not full_df.empty:
        window_df = full_df[
            (full_df["tx_date"] >= window_start) & (full_df["tx_date"] <= window_end)
        ].copy()
    else:
        window_df = full_df.copy()

    # Separate internal transfers (excluded from collections & net cash movement!)
    transfers_df = window_df[window_df["is_internal_transfer"]] if not window_df.empty else window_df
    non_transfer_df = (
        window_df[~window_df["is_internal_transfer"]].copy()
        if not window_df.empty
        else window_df.copy()
    )

    excluded_transfers_inr = (
        decimal_sum(transfers_df["amount_inr"]) if not transfers_df.empty else ZERO
    )
    excluded_transfers_count = len(transfers_df)

    # Core totals
    totals = _compute_bucket_totals(non_transfer_df)
    total_collections: Decimal = totals["total_collections_inr"]
    supplier_exp: Decimal = totals["supplier_expenditure_inr"]

    if total_collections > ZERO:
        supplier_pct = q2((supplier_exp / total_collections) * HUNDRED)
        supplier_per_100 = supplier_pct
        paytm_share_pct = q2((totals["paytm_upi_collections_inr"] / total_collections) * HUNDRED)
        other_upi_share_pct = q2((totals["other_upi_collections_inr"] / total_collections) * HUNDRED)
        cash_share_pct = q2((totals["cash_collections_inr"] / total_collections) * HUNDRED)
    else:
        supplier_pct = None
        supplier_per_100 = None
        paytm_share_pct = None
        other_upi_share_pct = None
        cash_share_pct = None

    is_seeded_demo = any(tx.source == "SEEDED" for tx in transactions)

    # Week-over-week (current 7d vs previous 7d using full non-transfer history so 7d window still has prior week!)
    all_non_transfer_df = (
        full_df[~full_df["is_internal_transfer"]].copy()
        if not full_df.empty
        else full_df.copy()
    )
    curr_w_end = anchor_date
    curr_w_start = anchor_date - timedelta(days=6)
    prev_w_end = curr_w_start - timedelta(days=1)
    prev_w_start = prev_w_end - timedelta(days=6)

    curr_w_df = (
        all_non_transfer_df[
            (all_non_transfer_df["tx_date"] >= curr_w_start)
            & (all_non_transfer_df["tx_date"] <= curr_w_end)
        ]
        if not all_non_transfer_df.empty
        else all_non_transfer_df
    )
    prev_w_df = (
        all_non_transfer_df[
            (all_non_transfer_df["tx_date"] >= prev_w_start)
            & (all_non_transfer_df["tx_date"] <= prev_w_end)
        ]
        if not all_non_transfer_df.empty
        else all_non_transfer_df
    )
    curr_totals = _compute_bucket_totals(curr_w_df)
    prev_totals = _compute_bucket_totals(prev_w_df)

    wow = WeekOverWeekComparison(
        current_week_start=curr_w_start,
        current_week_end=curr_w_end,
        previous_week_start=prev_w_start,
        previous_week_end=prev_w_end,
        total_collections=_compute_wow_metric(
            curr_totals["total_collections_inr"], prev_totals["total_collections_inr"]
        ),
        paytm_upi_collections=_compute_wow_metric(
            curr_totals["paytm_upi_collections_inr"], prev_totals["paytm_upi_collections_inr"]
        ),
        other_upi_collections=_compute_wow_metric(
            curr_totals["other_upi_collections_inr"], prev_totals["other_upi_collections_inr"]
        ),
        cash_collections=_compute_wow_metric(
            curr_totals["cash_collections_inr"], prev_totals["cash_collections_inr"]
        ),
        supplier_expenditure=_compute_wow_metric(
            curr_totals["supplier_expenditure_inr"], prev_totals["supplier_expenditure_inr"]
        ),
        operating_expenses=_compute_wow_metric(
            curr_totals["operating_expenses_inr"], prev_totals["operating_expenses_inr"]
        ),
        net_cash_movement=_compute_wow_metric(
            curr_totals["net_cash_movement_inr"], prev_totals["net_cash_movement_inr"]
        ),
    )

    daily, weekly, monthly = _build_period_summaries(non_transfer_df)
    actual_vs_est = _compute_actual_vs_estimate(non_transfer_df)
    src_conf_buckets = _compute_source_confidence_buckets(non_transfer_df)
    unexplained_gaps, coverage = compute_unexplained_gaps_and_coverage(
        non_transfer_df,
        open_gaps_count=open_gaps_count,
        resolved_gaps_count=resolved_gaps_count,
    )

    return MoneyMapResponse(
        merchant_id=merchant.id,
        store_name=merchant.store_name,
        window_days=effective_window_days,
        window_start=window_start,
        window_end=window_end,
        computed_at_utc=datetime.now(timezone.utc),
        is_seeded_demo_data=is_seeded_demo,
        demo_data_label="Illustrative demo data" if is_seeded_demo else None,
        total_collections_inr=total_collections,
        paytm_upi_collections_inr=totals["paytm_upi_collections_inr"],
        other_upi_collections_inr=totals["other_upi_collections_inr"],
        cash_collections_inr=totals["cash_collections_inr"],
        paytm_upi_share_pct=paytm_share_pct,
        other_upi_share_pct=other_upi_share_pct,
        cash_share_pct=cash_share_pct,
        supplier_expenditure_inr=supplier_exp,
        operating_expenses_inr=totals["operating_expenses_inr"],
        uncategorized_outflows_inr=totals["uncategorized_outflows_inr"],
        net_cash_movement_inr=totals["net_cash_movement_inr"],
        supplier_expenditure_pct_of_collections=supplier_pct,
        supplier_spend_per_100_inr=supplier_per_100,
        excluded_internal_transfers_inr=excluded_transfers_inr,
        excluded_internal_transfers_count=excluded_transfers_count,
        duplicates_prevented_count=duplicates_prevented,
        refunds_and_reversals=RefundsAndReversalsBreakdown(
            customer_refunds_reversals_inr=totals["customer_refunds_reversals_inr"],
            supplier_refunds_reversals_inr=totals["supplier_refunds_reversals_inr"],
            operating_expense_reversals_inr=totals["operating_expense_reversals_inr"],
            refund_reversal_count=int(totals["refund_reversal_count"]),
        ),
        actual_vs_estimate=actual_vs_est,
        source_confidence_breakdown=src_conf_buckets,
        week_over_week=wow,
        daily_summaries=daily,
        weekly_summaries=weekly,
        monthly_summaries=monthly,
        unexplained_cash_gaps=unexplained_gaps,
        data_coverage=coverage,
    )


def _options_for_gap(gap_type: str) -> list[str]:
    """Return structured, plain-English action options for a merchant gap question."""
    if gap_type == "MISSING_CASH_CLOSE":
        return [
            "Confirm exact cash register count (CONFIRMED)",
            "Record approximate cash estimate (ESTIMATED)",
            "Dismiss (store closed / cash not collected)",
        ]
    if gap_type == "INCOMPLETE_EXPENSE":
        return [
            "Complete vendor name & expense category (CONFIRMED)",
            "Dismiss after review",
        ]
    return [
        "Tag as Supplier Payout (SUPPLIER_PAYOUT)",
        "Tag as Operating Expense (OPERATING_EXPENSE / RENT / UTILITY / STAFF)",
        "Dismiss after review",
    ]


class MoneyMapService:
    """Database-backed orchestrator for Money Map and Smart Gap-Filling."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = MoneyMapRepository(db)

    def _require_merchant(self, merchant_id: uuid.UUID) -> Merchant:
        merchant = self.repo.get_merchant(merchant_id)
        if merchant is None:
            raise NotFoundError(
                "Merchant profile not found. Run `python -m app.db.seed` to initialize demo data."
            )
        return merchant

    def sync_detected_gaps(self, merchant: Merchant, window_days: int = 30) -> list[DataGap]:
        """Idempotently detect missing cash entries, incomplete expenses, and uncategorized txns."""
        transactions = self.repo.list_transactions(merchant.id)
        full_df, _ = build_transactions_dataframe(transactions)
        if full_df.empty:
            return self.repo.list_gaps(merchant.id)

        anchor_date = max(full_df["tx_date"])
        window_start = anchor_date - timedelta(days=window_days - 1)
        non_transfer_df = full_df[
            (~full_df["is_internal_transfer"]) & (full_df["tx_date"] >= window_start)
        ]

        unexplained, _ = compute_unexplained_gaps_and_coverage(non_transfer_df)
        created_any = False

        # 1. Missing Cash Close Gaps
        for item in unexplained.missing_cash_days:
            existing = self.repo.find_existing_gap(
                merchant.id, "MISSING_CASH_CLOSE", item.missing_date
            )
            if existing is None:
                self.repo.create_gap(
                    DataGap(
                        merchant_id=merchant.id,
                        gap_type="MISSING_CASH_CLOSE",
                        reference_date=item.missing_date,
                        transaction_id=None,
                        suggested_direction="INFLOW",
                        suggested_channel="CASH",
                        suggested_category="SALES",
                        suggested_amount_inr=item.estimated_typical_cash_inr,
                        prompt_summary=item.explanation,
                        question_text=(
                            f"How much cash did you collect on {item.missing_date.isoformat()}? "
                            f"(UPI sales were ₹{item.upi_collections_on_day_inr:,.0f}; missing cash is never assumed ₹0.)"
                        ),
                        source_classification="MERCHANT_ESTIMATE",
                        confidence_level="UNVERIFIED",
                        status="OPEN",
                    )
                )
                created_any = True

        # 2. Incomplete Expense Gaps
        for tx in transactions:
            if (
                tx.entry_type == "EXPENSE"
                and tx.category != "UNCAT"
                and tx.category != "REORDER_RESERVE"
                and (tx.confidence_level == "INCOMPLETE" or not (tx.counterparty or "").strip())
            ):
                existing = self.repo.find_existing_gap(
                    merchant.id, "INCOMPLETE_EXPENSE", tx.occurred_at.date(), transaction_id=tx.id
                )
                if existing is None:
                    self.repo.create_gap(
                        DataGap(
                            merchant_id=merchant.id,
                            gap_type="INCOMPLETE_EXPENSE",
                            reference_date=tx.occurred_at.date(),
                            transaction_id=tx.id,
                            suggested_direction="OUTFLOW",
                            suggested_channel=normalize_channel(tx.channel),
                            suggested_category=tx.category,
                            suggested_amount_inr=q2(tx.amount_inr),
                            prompt_summary=(
                                f"Expense of ₹{q2(tx.amount_inr):,.2f} on {tx.occurred_at.date().isoformat()} "
                                "is missing vendor details."
                            ),
                            question_text=(
                                f"Who received the ₹{q2(tx.amount_inr):,.0f} expense on "
                                f"{tx.occurred_at.date().isoformat()}, and which category fits best?"
                            ),
                            source_classification=tx.source_classification,
                            confidence_level="INCOMPLETE",
                            status="OPEN",
                        )
                    )
                    created_any = True

            # 3. Uncategorized Transactions
            if tx.category == "UNCAT":
                existing = self.repo.find_existing_gap(
                    merchant.id, "UNCATEGORIZED_TXN", tx.occurred_at.date(), transaction_id=tx.id
                )
                if existing is None:
                    vendor = tx.counterparty or "an unknown payee"
                    self.repo.create_gap(
                        DataGap(
                            merchant_id=merchant.id,
                            gap_type="UNCATEGORIZED_TXN",
                            reference_date=tx.occurred_at.date(),
                            transaction_id=tx.id,
                            suggested_direction=tx.direction,
                            suggested_channel=normalize_channel(tx.channel),
                            suggested_category="SUPPLIER_PAYOUT",
                            suggested_amount_inr=q2(tx.amount_inr),
                            prompt_summary=(
                                f"Transaction of ₹{q2(tx.amount_inr):,.2f} with {vendor} has no category."
                            ),
                            question_text=(
                                f"How should we categorize ₹{q2(tx.amount_inr):,.0f} paid to {vendor} "
                                f"on {tx.occurred_at.date().isoformat()}?"
                            ),
                            source_classification=tx.source_classification,
                            confidence_level="UNVERIFIED",
                            status="OPEN",
                        )
                    )
                    created_any = True

        if created_any:
            self.db.commit()

        return self.repo.list_gaps(merchant.id)

    def get_money_map(
        self,
        merchant_id: uuid.UUID,
        window_days: int = 30,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> MoneyMapResponse:
        """Compute full Money Map report from Supabase PostgreSQL via Pandas + Decimal."""
        merchant = self._require_merchant(merchant_id)
        all_gaps = self.sync_detected_gaps(merchant, window_days=window_days)
        open_count = sum(1 for g in all_gaps if g.status == "OPEN")
        resolved_count = sum(1 for g in all_gaps if g.status == "RESOLVED")

        transactions = self.repo.list_transactions(merchant.id)
        return compute_money_map_from_transactions(
            merchant=merchant,
            transactions=transactions,
            window_days=window_days,
            start_date=start_date,
            end_date=end_date,
            open_gaps_count=open_count,
            resolved_gaps_count=resolved_count,
        )

    def _serialize_gap(self, g: DataGap) -> GapQuestionItem:
        return GapQuestionItem(
            id=g.id,
            gap_type=g.gap_type,
            reference_date=g.reference_date,
            transaction_id=g.transaction_id,
            suggested_direction=g.suggested_direction,
            suggested_channel=g.suggested_channel,
            suggested_category=g.suggested_category,
            suggested_amount_inr=q2(g.suggested_amount_inr),
            prompt_summary=g.prompt_summary,
            question_text=g.question_text or g.prompt_summary,
            suggested_options=_options_for_gap(g.gap_type),
            source_classification=g.source_classification,
            confidence_level=g.confidence_level,
            status=g.status,
            resolved_at=g.resolved_at,
            merchant_response=g.merchant_response_json,
        )

    def list_gaps(
        self, merchant_id: uuid.UUID, status_filter: str = "OPEN", window_days: int = 30
    ) -> GapListResponse:
        """Return Smart Gap-Filling questions plus live data coverage metrics."""
        merchant = self._require_merchant(merchant_id)
        all_gaps = self.sync_detected_gaps(merchant, window_days=window_days)

        open_count = sum(1 for g in all_gaps if g.status == "OPEN")
        resolved_count = sum(1 for g in all_gaps if g.status == "RESOLVED")
        dismissed_count = sum(1 for g in all_gaps if g.status == "DISMISSED")

        filtered = [
            g for g in all_gaps if status_filter == "ALL" or g.status == status_filter
        ]
        gap_items = [self._serialize_gap(g) for g in filtered]

        money_map = self.get_money_map(merchant.id, window_days=window_days)
        unexplained = money_map.unexplained_cash_gaps
        return GapListResponse(
            merchant_id=merchant.id,
            open_count=open_count,
            resolved_count=resolved_count,
            dismissed_count=dismissed_count,
            estimated_unreported_cash_inr=unexplained.estimated_unreported_cash_inr,
            missing_cash_days_count=unexplained.missing_cash_days_count,
            incomplete_expense_count=unexplained.incomplete_expense_count,
            incomplete_expense_inr=unexplained.incomplete_expense_inr,
            uncategorized_outflow_count=unexplained.uncategorized_outflow_count,
            uncategorized_outflow_inr=unexplained.uncategorized_outflow_inr,
            actual_vs_estimate=money_map.actual_vs_estimate,
            gaps=gap_items,
            data_coverage=money_map.data_coverage,
        )

    def respond_to_gap(
        self,
        merchant_id: uuid.UUID,
        gap_id: uuid.UUID,
        payload: GapResponseRequest,
        window_days: int = 30,
    ) -> GapResolutionResponse:
        """Record a merchant's Smart Gap-Filling answer, prevent duplicates, and recalculate coverage."""
        merchant = self._require_merchant(merchant_id)
        gap = self.repo.get_gap_by_id(merchant.id, gap_id)
        if gap is None:
            raise NotFoundError(f"Data gap {gap_id} was not found.")
        if gap.status != "OPEN":
            raise ValidationFailedError(
                f"Data gap {gap_id} is already '{gap.status}' and cannot be answered again."
            )

        before_map = self.get_money_map(merchant.id, window_days=window_days)
        before_state = {
            "gap_status": gap.status,
            "overall_data_coverage_pct": str(before_map.data_coverage.overall_data_coverage_pct),
        }

        affected_tx: Optional[Transaction] = None
        now_utc = datetime.now(timezone.utc)

        if payload.action == "DISMISS":
            gap.status = "DISMISSED"
            gap.resolved_at = now_utc
            gap.merchant_response_json = {
                "action": "DISMISS",
                "notes": payload.notes,
                "recorded_at_utc": now_utc.isoformat(),
            }
        elif gap.gap_type == "MISSING_CASH_CLOSE":
            if payload.action not in {"CONFIRM_ACTUAL", "RECORD_ESTIMATE"}:
                raise ValidationFailedError(
                    "Missing cash entries require action CONFIRM_ACTUAL, RECORD_ESTIMATE, or DISMISS.",
                    details=[ErrorDetail(field="action", reason="Unsupported action for missing cash gap.")],
                )
            amount = q2(payload.amount_inr or gap.suggested_amount_inr)
            ext_ref = f"GAP-CASH-{gap.reference_date.isoformat()}"
            if self.repo.get_transaction_by_external_ref(merchant.id, ext_ref) is not None:
                raise AppException(
                    message=f"A cash close entry for {gap.reference_date.isoformat()} already exists.",
                    error_code="DUPLICATE_TRANSACTION",
                    status_code=409,
                )

            is_actual = payload.action == "CONFIRM_ACTUAL"
            occurred_dt = datetime.combine(gap.reference_date, time(20, 0), tzinfo=timezone.utc)
            affected_tx = self.repo.create_transaction(
                Transaction(
                    merchant_id=merchant.id,
                    external_ref=ext_ref,
                    occurred_at=occurred_dt,
                    direction="INFLOW",
                    entry_type="COLLECTION",
                    channel="CASH",
                    category="SALES",
                    amount_inr=amount,
                    counterparty="Cash Register Daily Close",
                    notes=payload.notes
                    or (
                        "Merchant confirmed actual cash register count"
                        if is_actual
                        else "Merchant recorded cash estimate via Smart Gap-Filling"
                    ),
                    is_verified=is_actual,
                    source="GAP_FILLED",
                    source_classification="MERCHANT_ACTUAL" if is_actual else "MERCHANT_ESTIMATE",
                    confidence_level="CONFIRMED" if is_actual else "ESTIMATED",
                )
            )
            gap.transaction_id = affected_tx.id
            gap.source_classification = affected_tx.source_classification
            gap.confidence_level = affected_tx.confidence_level
            gap.status = "RESOLVED"
            gap.resolved_at = now_utc
            gap.merchant_response_json = {
                "action": payload.action,
                "amount_inr": str(amount),
                "source_classification": affected_tx.source_classification,
                "confidence_level": affected_tx.confidence_level,
                "notes": payload.notes,
            }
        else:
            # INCOMPLETE_EXPENSE or UNCATEGORIZED_TXN -> updates existing outflow transaction
            # Rule: Never turn an incomplete/missing expense into confirmed income!
            if gap.transaction_id is None:
                raise ValidationFailedError("Gap is not linked to an existing transaction.")
            tx = self.repo.get_transaction_by_id(merchant.id, gap.transaction_id)
            if tx is None:
                raise NotFoundError("Linked transaction could not be found.")

            chosen_category = payload.category or gap.suggested_category
            if tx.direction == "OUTFLOW" and chosen_category == "SALES":
                raise ValidationFailedError(
                    "An outflow/expense record cannot be classified as confirmed SALES income.",
                    details=[
                        ErrorDetail(
                            field="category",
                            reason="Outflow expenses must be categorized as an expense or supplier payout.",
                        )
                    ],
                )

            if gap.gap_type == "INCOMPLETE_EXPENSE" and not (
                payload.counterparty or tx.counterparty
            ):
                raise ValidationFailedError(
                    "Completing an incomplete expense requires a vendor/counterparty name.",
                    details=[ErrorDetail(field="counterparty", reason="Counterparty is required.")],
                )

            tx.category = chosen_category
            if payload.counterparty:
                tx.counterparty = payload.counterparty
            if payload.notes:
                tx.notes = payload.notes
            if payload.amount_inr is not None:
                tx.amount_inr = q2(payload.amount_inr)

            is_estimate = payload.action == "RECORD_ESTIMATE"
            tx.is_verified = not is_estimate
            tx.source_classification = (
                "MERCHANT_ESTIMATE" if is_estimate else "MERCHANT_ACTUAL"
            )
            tx.confidence_level = "ESTIMATED" if is_estimate else "CONFIRMED"
            affected_tx = tx

            gap.source_classification = tx.source_classification
            gap.confidence_level = tx.confidence_level
            gap.status = "RESOLVED"
            gap.resolved_at = now_utc
            gap.merchant_response_json = {
                "action": payload.action,
                "category": tx.category,
                "counterparty": tx.counterparty,
                "amount_inr": str(tx.amount_inr),
                "confidence_level": tx.confidence_level,
                "notes": payload.notes,
            }

        self.db.flush()
        after_map = self.get_money_map(merchant.id, window_days=window_days)

        audit = self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="SMART_GAP_RESOLVED" if gap.status == "RESOLVED" else "SMART_GAP_DISMISSED",
            entity_type="data_gap",
            entity_id=gap.id,
            before_state=before_state,
            after_state={
                "gap_status": gap.status,
                "action": payload.action,
                "overall_data_coverage_pct": str(after_map.data_coverage.overall_data_coverage_pct),
            },
            summary=(
                f"Merchant answered {gap.gap_type} ({payload.action}); "
                f"data coverage updated from {before_map.data_coverage.overall_data_coverage_pct}% "
                f"to {after_map.data_coverage.overall_data_coverage_pct}%."
            ),
        )
        self.db.commit()

        gap_item = self._serialize_gap(gap)

        return GapResolutionResponse(
            gap=gap_item,
            affected_transaction=(
                TransactionResponse.model_validate(affected_tx)
                if affected_tx is not None
                else None
            ),
            data_coverage_before=before_map.data_coverage,
            data_coverage_after=after_map.data_coverage,
            updated_net_cash_movement_inr=after_map.net_cash_movement_inr,
            updated_total_collections_inr=after_map.total_collections_inr,
            updated_supplier_expenditure_inr=after_map.supplier_expenditure_inr,
            updated_operating_expenses_inr=after_map.operating_expenses_inr,
            updated_supplier_spend_per_100_inr=after_map.supplier_spend_per_100_inr,
            audit_log_id=audit.id,
        )

    def edit_gap_response(
        self,
        merchant_id: uuid.UUID,
        gap_id: uuid.UUID,
        payload: GapResponseRequest,
        window_days: int = 30,
    ) -> GapResolutionResponse:
        """Edit a previously confirmed/estimated/dismissed Smart Gap-Filling response with full audit trail."""
        merchant = self._require_merchant(merchant_id)
        gap = self.repo.get_gap_by_id(merchant.id, gap_id)
        if gap is None:
            raise NotFoundError(f"Data gap {gap_id} was not found.")
        if gap.status == "OPEN":
            # Delegate cleanly if the merchant calls edit on a still-open gap
            return self.respond_to_gap(
                merchant_id=merchant.id,
                gap_id=gap_id,
                payload=payload,
                window_days=window_days,
            )

        before_map = self.get_money_map(merchant.id, window_days=window_days)
        before_state = {
            "gap_status": gap.status,
            "previous_response": gap.merchant_response_json,
            "overall_data_coverage_pct": str(before_map.data_coverage.overall_data_coverage_pct),
        }

        affected_tx: Optional[Transaction] = None
        now_utc = datetime.now(timezone.utc)

        if payload.action == "DISMISS":
            gap.status = "DISMISSED"
            gap.resolved_at = now_utc
            gap.merchant_response_json = {
                "action": "DISMISS",
                "notes": payload.notes,
                "edited_at_utc": now_utc.isoformat(),
            }
        elif gap.gap_type == "MISSING_CASH_CLOSE":
            if payload.action not in {"CONFIRM_ACTUAL", "RECORD_ESTIMATE"}:
                raise ValidationFailedError(
                    "Missing cash entries require action CONFIRM_ACTUAL, RECORD_ESTIMATE, or DISMISS.",
                    details=[ErrorDetail(field="action", reason="Unsupported action for missing cash gap.")],
                )
            amount = q2(payload.amount_inr or gap.suggested_amount_inr)
            is_actual = payload.action == "CONFIRM_ACTUAL"
            ext_ref = f"GAP-CASH-{gap.reference_date.isoformat()}"

            existing_tx: Optional[Transaction] = None
            if gap.transaction_id is not None:
                existing_tx = self.repo.get_transaction_by_id(merchant.id, gap.transaction_id)
            if existing_tx is None:
                existing_tx = self.repo.get_transaction_by_external_ref(merchant.id, ext_ref)

            if existing_tx is not None:
                existing_tx.amount_inr = amount
                existing_tx.is_verified = is_actual
                existing_tx.source_classification = (
                    "MERCHANT_ACTUAL" if is_actual else "MERCHANT_ESTIMATE"
                )
                existing_tx.confidence_level = "CONFIRMED" if is_actual else "ESTIMATED"
                if payload.notes:
                    existing_tx.notes = payload.notes
                affected_tx = existing_tx
            else:
                occurred_dt = datetime.combine(gap.reference_date, time(20, 0), tzinfo=timezone.utc)
                affected_tx = self.repo.create_transaction(
                    Transaction(
                        merchant_id=merchant.id,
                        external_ref=ext_ref,
                        occurred_at=occurred_dt,
                        direction="INFLOW",
                        entry_type="COLLECTION",
                        channel="CASH",
                        category="SALES",
                        amount_inr=amount,
                        counterparty="Cash Register Daily Close",
                        notes=payload.notes
                        or (
                            "Merchant confirmed actual cash register count (edited)"
                            if is_actual
                            else "Merchant updated cash estimate via Smart Gap-Filling"
                        ),
                        is_verified=is_actual,
                        source="GAP_FILLED",
                        source_classification="MERCHANT_ACTUAL" if is_actual else "MERCHANT_ESTIMATE",
                        confidence_level="CONFIRMED" if is_actual else "ESTIMATED",
                    )
                )
            gap.transaction_id = affected_tx.id
            gap.source_classification = affected_tx.source_classification
            gap.confidence_level = affected_tx.confidence_level
            gap.status = "RESOLVED"
            gap.resolved_at = now_utc
            gap.merchant_response_json = {
                "action": payload.action,
                "amount_inr": str(amount),
                "source_classification": affected_tx.source_classification,
                "confidence_level": affected_tx.confidence_level,
                "notes": payload.notes,
                "edited_at_utc": now_utc.isoformat(),
            }
        else:
            if gap.transaction_id is None:
                raise ValidationFailedError("Gap is not linked to an existing transaction.")
            tx = self.repo.get_transaction_by_id(merchant.id, gap.transaction_id)
            if tx is None:
                raise NotFoundError("Linked transaction could not be found.")

            chosen_category = payload.category or tx.category or gap.suggested_category
            if tx.direction == "OUTFLOW" and chosen_category == "SALES":
                raise ValidationFailedError(
                    "An outflow/expense record cannot be classified as confirmed SALES income.",
                    details=[
                        ErrorDetail(
                            field="category",
                            reason="Outflow expenses must be categorized as an expense or supplier payout.",
                        )
                    ],
                )
            if gap.gap_type == "INCOMPLETE_EXPENSE" and not (
                payload.counterparty or tx.counterparty
            ):
                raise ValidationFailedError(
                    "Completing an incomplete expense requires a vendor/counterparty name.",
                    details=[ErrorDetail(field="counterparty", reason="Counterparty is required.")],
                )

            tx.category = chosen_category
            if payload.counterparty:
                tx.counterparty = payload.counterparty
            if payload.notes:
                tx.notes = payload.notes
            if payload.amount_inr is not None:
                tx.amount_inr = q2(payload.amount_inr)

            is_estimate = payload.action == "RECORD_ESTIMATE"
            tx.is_verified = not is_estimate
            tx.source_classification = (
                "MERCHANT_ESTIMATE" if is_estimate else "MERCHANT_ACTUAL"
            )
            tx.confidence_level = "ESTIMATED" if is_estimate else "CONFIRMED"
            affected_tx = tx

            gap.source_classification = tx.source_classification
            gap.confidence_level = tx.confidence_level
            gap.status = "RESOLVED"
            gap.resolved_at = now_utc
            gap.merchant_response_json = {
                "action": payload.action,
                "category": tx.category,
                "counterparty": tx.counterparty,
                "amount_inr": str(tx.amount_inr),
                "confidence_level": tx.confidence_level,
                "notes": payload.notes,
                "edited_at_utc": now_utc.isoformat(),
            }

        self.db.flush()
        after_map = self.get_money_map(merchant.id, window_days=window_days)

        audit = self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="SMART_GAP_EDITED",
            entity_type="data_gap",
            entity_id=gap.id,
            before_state=before_state,
            after_state={
                "gap_status": gap.status,
                "action": payload.action,
                "updated_response": gap.merchant_response_json,
                "overall_data_coverage_pct": str(after_map.data_coverage.overall_data_coverage_pct),
            },
            summary=(
                f"Merchant edited response for {gap.gap_type} ({payload.action}); "
                f"data coverage updated from {before_map.data_coverage.overall_data_coverage_pct}% "
                f"to {after_map.data_coverage.overall_data_coverage_pct}%."
            ),
        )
        self.db.commit()

        return GapResolutionResponse(
            gap=self._serialize_gap(gap),
            affected_transaction=(
                TransactionResponse.model_validate(affected_tx)
                if affected_tx is not None
                else None
            ),
            data_coverage_before=before_map.data_coverage,
            data_coverage_after=after_map.data_coverage,
            updated_net_cash_movement_inr=after_map.net_cash_movement_inr,
            updated_total_collections_inr=after_map.total_collections_inr,
            updated_supplier_expenditure_inr=after_map.supplier_expenditure_inr,
            updated_operating_expenses_inr=after_map.operating_expenses_inr,
            updated_supplier_spend_per_100_inr=after_map.supplier_spend_per_100_inr,
            audit_log_id=audit.id,
        )

    def record_transaction(
        self, merchant_id: uuid.UUID, payload: TransactionCreateRequest
    ) -> TransactionResponse:
        """Insert a validated transaction while strictly blocking duplicates by external_ref."""
        merchant = self._require_merchant(merchant_id)
        existing = self.repo.get_transaction_by_external_ref(merchant.id, payload.external_ref)
        if existing is not None:
            raise AppException(
                message=f"Duplicate transaction rejected: external_ref '{payload.external_ref}' already exists.",
                error_code="DUPLICATE_TRANSACTION",
                status_code=409,
            )

        if payload.entry_type == "EXPENSE" and payload.direction != "OUTFLOW":
            raise ValidationFailedError(
                "Expense entries must have direction 'OUTFLOW'.",
                details=[ErrorDetail(field="direction", reason="Expenses cannot be recorded as INFLOW.")],
            )
        if payload.entry_type == "COLLECTION" and payload.direction != "INFLOW":
            raise ValidationFailedError(
                "Collection entries must have direction 'INFLOW'.",
                details=[ErrorDetail(field="direction", reason="Collections must be INFLOW.")],
            )

        tx = self.repo.create_transaction(
            Transaction(
                merchant_id=merchant.id,
                external_ref=payload.external_ref,
                occurred_at=payload.occurred_at,
                direction=payload.direction,
                entry_type=payload.entry_type,
                channel=payload.channel,
                category=payload.category,
                amount_inr=q2(payload.amount_inr),
                counterparty=payload.counterparty,
                notes=payload.notes,
                is_verified=payload.confidence_level == "CONFIRMED",
                source="GAP_FILLED" if payload.source_classification.startswith("MERCHANT_") else "SEEDED",
                source_classification=payload.source_classification,
                confidence_level=payload.confidence_level,
            )
        )
        self.repo.append_audit_log(
            merchant_id=merchant.id,
            actor="MERCHANT",
            event_type="TRANSACTION_RECORDED",
            entity_type="transaction",
            entity_id=tx.id,
            after_state={
                "external_ref": tx.external_ref,
                "amount_inr": str(tx.amount_inr),
                "entry_type": tx.entry_type,
                "channel": tx.channel,
                "category": tx.category,
                "source_classification": tx.source_classification,
                "confidence_level": tx.confidence_level,
            },
            summary=f"Recorded {tx.entry_type} of ₹{tx.amount_inr:,.2f} via {tx.channel} ({tx.confidence_level}).",
        )
        self.db.commit()
        self.db.refresh(tx)
        return TransactionResponse.model_validate(tx)
