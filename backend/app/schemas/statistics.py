"""Pydantic v2 schemas for deterministic statistical analysis and peer-controlled 'What Worked?'."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
import uuid

from pydantic import BaseModel, Field

from app.schemas.money_map import DataCoverageMetrics

INSUFFICIENT_EVIDENCE_MESSAGE = "Not enough data to establish an improvement."


class WeekdayBaselineItem(BaseModel):
    """Historical weekday baseline computed via Pandas and exact Decimal medians/means."""

    weekday_index: int = Field(ge=0, le=6, description="0=Monday .. 6=Sunday")
    weekday_name: str
    observation_days: int
    median_collections_inr: Decimal
    mean_collections_inr: Decimal
    mad_collections_inr: Decimal
    median_supplier_spend_inr: Decimal
    mean_operating_expenses_inr: Decimal


class RollingAveragePoint(BaseModel):
    """Daily rolling average series point (7-day window)."""

    tx_date: date
    daily_collections_inr: Decimal
    rolling_7d_collections_inr: Optional[Decimal] = None
    daily_supplier_spend_inr: Decimal
    rolling_7d_supplier_spend_inr: Optional[Decimal] = None
    daily_operating_expenses_inr: Decimal
    rolling_7d_net_cash_movement_inr: Optional[Decimal] = None


class AnomalyItem(BaseModel):
    """Robust anomaly flagged using Median and Median Absolute Deviation (MAD)."""

    tx_date: date
    weekday_name: str
    metric_name: Literal["DAILY_COLLECTIONS", "DAILY_SUPPLIER_SPEND"]
    direction: Literal["SPIKE", "DROP"]
    severity: Literal["MODERATE", "HIGH"]
    observed_inr: Decimal
    baseline_median_inr: Decimal
    baseline_mad_inr: Decimal
    modified_z_score: Decimal
    baseline_scope: Literal["WEEKDAY_BASELINE", "OVERALL_SERIES"]
    explanation: str


class WeeklyComparisonRow(BaseModel):
    """Weekly collections, expenses, supplier efficiency, and 4-week rolling averages."""

    week_start: date
    week_end: date
    total_collections_inr: Decimal
    supplier_expenditure_inr: Decimal
    operating_expenses_inr: Decimal
    net_cash_movement_inr: Decimal
    supplier_spend_per_100_inr: Optional[Decimal] = None
    rolling_4w_collections_inr: Optional[Decimal] = None
    rolling_4w_supplier_per_100_inr: Optional[Decimal] = None
    wow_collections_delta_inr: Optional[Decimal] = None
    wow_collections_pct_change: Optional[Decimal] = None
    wow_expenses_delta_inr: Optional[Decimal] = None


class SupplierConcentrationItem(BaseModel):
    """Share of total supplier expenditure by verified distributor."""

    supplier_name: str
    total_spend_inr: Decimal
    share_of_supplier_spend_pct: Decimal
    payment_count: int


class SupplierSpendingTrendSummary(BaseModel):
    """Deterministic trend analysis for supplier spending per ₹100 collected."""

    weeks_analyzed: int
    latest_week_supplier_per_100_inr: Optional[Decimal] = None
    earliest_week_supplier_per_100_inr: Optional[Decimal] = None
    slope_per_week_inr_per_100: Optional[Decimal] = None
    trend_direction: Literal["INCREASING", "DECREASING", "STABLE", "INSUFFICIENT_DATA"]
    top_suppliers: list[SupplierConcentrationItem] = Field(default_factory=list)


class StatisticalAnalysisResponse(BaseModel):
    """Complete deterministic statistical overview (zero Gemini calculations)."""

    merchant_id: uuid.UUID
    store_name: str
    window_days: int
    window_start: date
    window_end: date
    computed_at_utc: datetime
    calculation_engine: Literal["DETERMINISTIC_PYTHON_PANDAS_STATS"] = (
        "DETERMINISTIC_PYTHON_PANDAS_STATS"
    )
    weekday_baselines: list[WeekdayBaselineItem]
    rolling_averages: list[RollingAveragePoint]
    anomalies: list[AnomalyItem]
    supplier_trends: SupplierSpendingTrendSummary
    weekly_comparisons: list[WeeklyComparisonRow]


class PeerComparisonMethodology(BaseModel):
    """Recorded comparison periods, eligibility criteria, and privacy guarantees."""

    methodology_name: str
    outcome_metric: str
    baseline_start: date
    baseline_end: date
    post_start: date
    post_end: date
    matching_category: str
    matching_city: str
    matching_revenue_band: str
    min_peers_required: int = 30
    min_period_days_required: int = 7
    consent_required: Literal[True] = True
    individual_peer_transactions_exposed: Literal[False] = False
    excluded_non_consented_peers_count: int
    excluded_mismatched_cohort_peers_count: int


class ConfidenceIntervalRange(BaseModel):
    """95% confidence interval and standard error for the DiD effect estimate."""

    confidence_level_pct: Decimal = Decimal("95.00")
    lower_bound_per_100: Optional[Decimal] = None
    upper_bound_per_100: Optional[Decimal] = None
    standard_error: Optional[Decimal] = None
    t_critical: Optional[Decimal] = None
    t_statistic: Optional[Decimal] = None


class SampleSizeAssessment(BaseModel):
    """Explicit sample-size gating for both peer cohort and merchant periods."""

    eligible_peer_count: int
    min_peers_required: int = 30
    peer_sample_sufficient: bool
    merchant_baseline_days: int
    merchant_post_days: int
    min_period_days_required: int = 7
    merchant_period_sufficient: bool
    all_sample_checks_passed: bool


class WhatWorkedDiDResponse(BaseModel):
    """Peer-controlled Difference-in-Differences outcome measurement ('What Worked?')."""

    merchant_id: uuid.UUID
    store_name: str
    computed_at_utc: datetime
    calculation_engine: Literal["DETERMINISTIC_PYTHON_DID"] = "DETERMINISTIC_PYTHON_DID"
    is_seeded_demo_data: bool = False
    demo_data_label: Optional[str] = None

    # Required What Worked? figures
    merchant_baseline_supplier_per_100: Optional[Decimal] = None
    merchant_post_supplier_per_100: Optional[Decimal] = None
    merchant_change_per_100: Optional[Decimal] = None

    peer_baseline_supplier_per_100: Optional[Decimal] = None
    peer_post_supplier_per_100: Optional[Decimal] = None
    peer_group_change_per_100: Optional[Decimal] = None
    peer_change_std_dev: Optional[Decimal] = None

    # Negative DiD = merchant reduced supplier spend per ₹100 relative to peers (savings)
    estimated_did_effect_per_100: Optional[Decimal] = None
    confidence_interval: ConfidenceIntervalRange
    confidence_classification: Literal["HIGH", "MODERATE", "LOW", "INSUFFICIENT"]
    causal_improvement_established: bool
    verdict_message: str
    plain_language_verdict: str
    insufficiency_reasons: list[str] = Field(default_factory=list)

    data_coverage: Optional[DataCoverageMetrics] = None
    sample_size: SampleSizeAssessment
    methodology: PeerComparisonMethodology
    limitations: list[str] = Field(default_factory=list)


class PlantedEffectValidationResult(BaseModel):
    """Outcome of a deterministic planted-effect verification test."""

    scenario_name: str
    planted_effect_per_100: Decimal
    estimated_did_effect_per_100: Optional[Decimal]
    ci_lower_95: Optional[Decimal]
    ci_upper_95: Optional[Decimal]
    planted_effect_within_ci: bool
    causal_improvement_established: bool
    passed: bool


class PlaceboValidationResult(BaseModel):
    """Outcome of a deterministic placebo (zero-effect) verification test."""

    scenario_name: str
    true_effect_per_100: Decimal = Decimal("0.00")
    estimated_did_effect_per_100: Optional[Decimal]
    ci_lower_95: Optional[Decimal]
    ci_upper_95: Optional[Decimal]
    causal_improvement_established: bool
    verdict_message: str
    passed: bool


class StatisticalValidationSuiteResponse(BaseModel):
    """Live Proof Pack self-verification running planted-effect and placebo checks."""

    executed_at_utc: datetime
    planted_effect_check: PlantedEffectValidationResult
    placebo_check: PlaceboValidationResult
    all_checks_passed: bool
