"""Pydantic v2 schemas for Money Map financial intelligence and Smart Gap-Filling."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

SourceClassification = Literal[
    "PAYTM_SETTLEMENT",
    "BANK_FEED",
    "MERCHANT_ACTUAL",
    "MERCHANT_ESTIMATE",
    "INTERNAL_TRANSFER",
    "REORDER_RESERVE",
]

ConfidenceLevel = Literal["CONFIRMED", "ESTIMATED", "INCOMPLETE", "UNVERIFIED"]

ChannelType = Literal["PAYTM_UPI", "OTHER_UPI", "CASH", "BANK_TRANSFER"]

EntryType = Literal["COLLECTION", "EXPENSE", "REFUND", "REVERSAL", "INTERNAL_TRANSFER"]

CategoryType = Literal[
    "SALES",
    "SUPPLIER_PAYOUT",
    "RENT",
    "UTILITY",
    "STAFF",
    "OPERATING_EXPENSE",
    "INTERNAL_TRANSFER",
    "UNCAT",
    "REORDER_RESERVE",
]

GapType = Literal[
    "MISSING_CASH_CLOSE",
    "INCOMPLETE_EXPENSE",
    "UNCATEGORIZED_TXN",
    "MISSING_COST_BASIS",
]


class SourceConfidenceBucket(BaseModel):
    """Explicit breakdown of monetary volume and record count by source and confidence."""

    source_classification: str
    confidence_level: str
    record_count: int
    total_amount_inr: Decimal


class ActualVsEstimateBreakdown(BaseModel):
    """Explicit separation between confirmed actual records and merchant estimates."""

    confirmed_actual_collections_inr: Decimal
    merchant_estimate_collections_inr: Decimal
    confirmed_actual_expenses_inr: Decimal
    merchant_estimate_or_incomplete_expenses_inr: Decimal
    actual_records_count: int
    merchant_estimate_records_count: int
    incomplete_or_unverified_records_count: int


class RefundsAndReversalsBreakdown(BaseModel):
    """Explicit accounting of refunds and reversals deducted from gross figures."""

    customer_refunds_reversals_inr: Decimal
    supplier_refunds_reversals_inr: Decimal
    operating_expense_reversals_inr: Decimal
    refund_reversal_count: int


class PeriodFinancialSummary(BaseModel):
    """Daily, weekly, or monthly deterministic summary row produced via Pandas + Decimal."""

    period_label: str
    period_start: date
    period_end: date
    total_collections_inr: Decimal
    paytm_upi_collections_inr: Decimal
    other_upi_collections_inr: Decimal
    # None when cash entry is missing on an active day (never falsely assumed ₹0.00)
    cash_collections_inr: Optional[Decimal] = None
    cash_entry_missing: bool = False
    cash_missing_days_count: int = 0
    supplier_expenditure_inr: Decimal
    operating_expenses_inr: Decimal
    uncategorized_outflows_inr: Decimal
    net_cash_movement_inr: Decimal
    transaction_count: int


class WeekOverWeekMetric(BaseModel):
    """Deterministic comparison of current 7 days vs prior 7 days."""

    current_7d_inr: Decimal
    previous_7d_inr: Decimal
    delta_inr: Decimal
    pct_change: Optional[Decimal] = None


class WeekOverWeekComparison(BaseModel):
    """Week-over-week movement across core Money Map KPIs."""

    current_week_start: date
    current_week_end: date
    previous_week_start: date
    previous_week_end: date
    total_collections: WeekOverWeekMetric
    paytm_upi_collections: WeekOverWeekMetric
    other_upi_collections: WeekOverWeekMetric
    cash_collections: WeekOverWeekMetric
    supplier_expenditure: WeekOverWeekMetric
    operating_expenses: WeekOverWeekMetric
    net_cash_movement: WeekOverWeekMetric


class UnexplainedCashGapItem(BaseModel):
    """Single day with active UPI sales where cash collection was never recorded."""

    missing_date: date
    upi_collections_on_day_inr: Decimal
    estimated_typical_cash_inr: Decimal
    cash_assumed_zero: Literal[False] = False
    source_classification: Literal["MERCHANT_ESTIMATE"] = "MERCHANT_ESTIMATE"
    confidence_level: Literal["UNVERIFIED"] = "UNVERIFIED"
    explanation: str


class UnexplainedCashGapSummary(BaseModel):
    """Summary of missing cash days and uncategorized/incomplete outflow gaps."""

    missing_cash_days_count: int
    estimated_unreported_cash_inr: Decimal
    incomplete_expense_count: int
    incomplete_expense_inr: Decimal
    uncategorized_outflow_count: int
    uncategorized_outflow_inr: Decimal
    missing_cash_days: list[UnexplainedCashGapItem] = Field(default_factory=list)


class DataCoverageMetrics(BaseModel):
    """Deterministic data quality and coverage score recalculated after gap responses."""

    total_operating_days: int
    days_with_cash_logged: int
    missing_cash_days: int
    cash_day_coverage_pct: Decimal
    total_non_transfer_transactions: int
    categorized_transactions: int
    uncategorized_transactions: int
    categorized_coverage_pct: Decimal
    total_expense_records: int
    complete_expense_records: int
    incomplete_expense_records: int
    expense_completeness_pct: Decimal
    overall_data_coverage_pct: Decimal
    open_gaps_count: int
    resolved_gaps_count: int
    cash_weight_pct: Decimal = Decimal("45.00")
    categorized_weight_pct: Decimal = Decimal("30.00")
    expense_weight_pct: Decimal = Decimal("25.00")
    formula_explanation: str = (
        "Overall Data Coverage = (45% × Cash-Day Coverage) + "
        "(30% × Categorized Transactions) + (25% × Expense Completeness). "
        "Missing cash days are never assumed ₹0.00."
    )


class MoneyMapResponse(BaseModel):
    """Complete deterministic Money Map financial intelligence payload."""

    merchant_id: uuid.UUID
    store_name: str
    window_days: int
    window_start: date
    window_end: date
    computed_at_utc: datetime
    calculation_engine: Literal["DETERMINISTIC_PYTHON_PANDAS_DECIMAL"] = (
        "DETERMINISTIC_PYTHON_PANDAS_DECIMAL"
    )
    is_seeded_demo_data: bool = False
    demo_data_label: Optional[str] = None

    # Core 12 Financial Intelligence Metrics
    total_collections_inr: Decimal
    paytm_upi_collections_inr: Decimal
    other_upi_collections_inr: Decimal
    cash_collections_inr: Decimal
    paytm_upi_share_pct: Optional[Decimal] = None
    other_upi_share_pct: Optional[Decimal] = None
    cash_share_pct: Optional[Decimal] = None
    supplier_expenditure_inr: Decimal
    operating_expenses_inr: Decimal
    uncategorized_outflows_inr: Decimal
    net_cash_movement_inr: Decimal
    supplier_expenditure_pct_of_collections: Optional[Decimal] = None
    supplier_spend_per_100_inr: Optional[Decimal] = None

    # Accounting Guardrails Transparency
    excluded_internal_transfers_inr: Decimal
    excluded_internal_transfers_count: int
    duplicates_prevented_count: int
    refunds_and_reversals: RefundsAndReversalsBreakdown
    actual_vs_estimate: ActualVsEstimateBreakdown
    source_confidence_breakdown: list[SourceConfidenceBucket]

    # Time-Series & WoW Analysis (Pandas)
    week_over_week: WeekOverWeekComparison
    daily_summaries: list[PeriodFinancialSummary]
    weekly_summaries: list[PeriodFinancialSummary]
    monthly_summaries: list[PeriodFinancialSummary]

    # Gaps & Data Coverage
    unexplained_cash_gaps: UnexplainedCashGapSummary
    data_coverage: DataCoverageMetrics


class GapQuestionItem(BaseModel):
    """Actionable Smart Gap-Filling question presented to the merchant."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    gap_type: str
    reference_date: date
    transaction_id: Optional[uuid.UUID] = None
    suggested_direction: str
    suggested_channel: str
    suggested_category: str
    suggested_amount_inr: Decimal
    prompt_summary: str
    question_text: str
    suggested_options: list[str] = Field(default_factory=list)
    source_classification: str
    confidence_level: str
    status: str
    resolved_at: Optional[datetime] = None
    merchant_response: Optional[dict] = None


class GapListResponse(BaseModel):
    """Smart Gap-Filling queue with live deterministic data coverage metrics."""

    merchant_id: uuid.UUID
    open_count: int
    resolved_count: int
    dismissed_count: int
    estimated_unreported_cash_inr: Decimal
    missing_cash_days_count: int = 0
    incomplete_expense_count: int = 0
    incomplete_expense_inr: Decimal = Decimal("0.00")
    uncategorized_outflow_count: int = 0
    uncategorized_outflow_inr: Decimal = Decimal("0.00")
    actual_vs_estimate: Optional[ActualVsEstimateBreakdown] = None
    gaps: list[GapQuestionItem]
    data_coverage: DataCoverageMetrics


class GapResponseRequest(BaseModel):
    """Validated merchant answer to a Smart Gap-Filling question."""

    action: Literal["CONFIRM_ACTUAL", "RECORD_ESTIMATE", "CATEGORIZE", "COMPLETE_EXPENSE", "DISMISS"]
    amount_inr: Optional[Decimal] = Field(default=None, gt=Decimal("0.00"))
    category: Optional[CategoryType] = None
    counterparty: Optional[str] = Field(default=None, max_length=160)
    notes: str = Field(default="", max_length=400)

    @field_validator("counterparty", "notes", mode="before")
    @classmethod
    def strip_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip()


class TransactionResponse(BaseModel):
    """Serialized transaction record with explicit source and confidence classifications."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    merchant_id: uuid.UUID
    external_ref: Optional[str] = None
    occurred_at: datetime
    direction: str
    entry_type: str
    channel: str
    category: str
    amount_inr: Decimal
    counterparty: str
    notes: str
    is_verified: bool
    source: str
    source_classification: str
    confidence_level: str


class GapResolutionResponse(BaseModel):
    """Result after recording a merchant response and recalculating coverage."""

    gap: GapQuestionItem
    affected_transaction: Optional[TransactionResponse] = None
    data_coverage_before: DataCoverageMetrics
    data_coverage_after: DataCoverageMetrics
    updated_net_cash_movement_inr: Decimal
    updated_total_collections_inr: Decimal
    updated_supplier_expenditure_inr: Optional[Decimal] = None
    updated_operating_expenses_inr: Optional[Decimal] = None
    updated_supplier_spend_per_100_inr: Optional[Decimal] = None
    audit_log_id: uuid.UUID


class TransactionCreateRequest(BaseModel):
    """Duplicate-safe request schema for recording a single financial transaction."""

    external_ref: str = Field(
        min_length=3,
        max_length=120,
        description="Unique idempotency key preventing duplicate transaction entry.",
    )
    occurred_at: datetime
    direction: Literal["INFLOW", "OUTFLOW"]
    entry_type: EntryType
    channel: ChannelType
    category: CategoryType
    amount_inr: Decimal = Field(gt=Decimal("0.00"))
    counterparty: str = Field(default="", max_length=160)
    notes: str = Field(default="", max_length=400)
    source_classification: SourceClassification
    confidence_level: ConfidenceLevel = "CONFIRMED"
