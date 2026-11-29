"""Pydantic v2 schemas for the Merchant Dashboard and Transaction Detail endpoints."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
import uuid

from pydantic import BaseModel, Field

from app.schemas.action_agent import ActionDraftResponse, AuditLogItem
from app.schemas.money_map import TransactionResponse
from app.schemas.statistics import SupplierSpendingTrendSummary, WeeklyComparisonRow

HealthGrade = Literal["EXCELLENT", "GOOD", "FAIR", "NEEDS_ATTENTION"]
HealthRuleStatus = Literal["STRONG", "MODERATE", "ATTENTION"]


class HealthScoreComponent(BaseModel):
    """One documented deterministic rule contributing to the Business Health Score."""

    rule_code: str
    rule_name: str
    score: int = Field(ge=0)
    max_score: int = Field(gt=0)
    status: HealthRuleStatus
    actual_metric: str
    formula_summary: str


class BusinessHealthScore(BaseModel):
    """Deterministic 0-100 Business Health Score computed strictly in Python (zero AI math)."""

    score: int = Field(ge=0, le=100)
    max_score: Literal[100] = 100
    grade: HealthGrade
    methodology_summary: str
    components: list[HealthScoreComponent]


class TodayCollectionsSummary(BaseModel):
    """Latest operating day's verified collections (never assumes missing cash is ₹0)."""

    reference_date: date
    total_collections_inr: Decimal
    paytm_upi_inr: Decimal
    other_upi_inr: Decimal
    cash_inr: Optional[Decimal] = None
    cash_entry_missing: bool = False
    transaction_count: int


class DashboardResponse(BaseModel):
    """Complete deterministic Merchant Dashboard payload — every number calculated by FastAPI."""

    merchant_id: uuid.UUID
    store_name: str
    owner_name: str
    category: str
    city: str
    preferred_language: Literal["en", "hi"]
    computed_at_utc: datetime
    window_days: int

    # Explicit seeded demo transparency flag
    is_seeded_demo_data: bool
    demo_data_label: Optional[str] = None

    # Core headline KPIs (100% deterministic Python/Decimal)
    today_collections: TodayCollectionsSummary
    total_collections_inr: Decimal
    total_expenses_inr: Decimal
    supplier_expenditure_inr: Decimal
    operating_expenses_inr: Decimal
    uncategorized_outflows_inr: Decimal
    net_cash_movement_inr: Decimal
    paytm_upi_collections_inr: Decimal
    other_upi_collections_inr: Decimal
    cash_collections_inr: Decimal
    supplier_spend_per_100_inr: Optional[Decimal] = None
    supplier_expenditure_pct_of_collections: Optional[Decimal] = None
    wow_collections_pct_change: Optional[Decimal] = None
    wow_net_cash_pct_change: Optional[Decimal] = None

    # Data Coverage
    data_coverage_pct: Decimal
    cash_day_coverage_pct: Decimal
    missing_cash_days: int
    open_gaps_count: int

    # Documented Deterministic Business Health Score
    business_health: BusinessHealthScore

    # Charts & Trends
    weekly_collections: list[WeeklyComparisonRow]
    supplier_trend: SupplierSpendingTrendSummary

    # Pending Action Agent Approval & Recent Activity
    pending_reorders_count: int
    pending_reorder: Optional[ActionDraftResponse] = None
    recent_transactions: list[TransactionResponse]
    recent_audit_events: list[AuditLogItem]
