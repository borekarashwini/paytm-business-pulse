"""Deterministic Merchant Dashboard Aggregation & Business Health Score Engine.

All figures, totals, ratios, and the 0-100 Business Health Score are computed strictly
in Python/Decimal/SQL from verified backend records (zero AI arithmetic).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.entities import Merchant, Transaction
from app.schemas.dashboard import (
    BusinessHealthScore,
    DashboardResponse,
    HealthGrade,
    HealthRuleStatus,
    HealthScoreComponent,
    TodayCollectionsSummary,
)
from app.schemas.money_map import MoneyMapResponse, TransactionResponse
from app.schemas.statistics import StatisticalAnalysisResponse
from app.services.action_agent_service import ActionAgentService
from app.services.money_map_engine import MoneyMapService, q2
from app.services.statistics_engine import StatisticsService

ZERO = Decimal("0.00")
DEMO_DATA_BADGE_LABEL = "Illustrative demo data"


def _round_int(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_business_health_score(
    *,
    merchant: Merchant,
    money_map: MoneyMapResponse,
    stats: StatisticalAnalysisResponse,
) -> BusinessHealthScore:
    """Compute a documented, 100% deterministic 0-100 Business Health Score across 4 rules.

    Documented Weights:
    1. CASHFLOW_CUSHION (30 pts): Net cash movement vs merchant minimum cash buffer.
    2. SUPPLIER_EFFICIENCY (30 pts): Supplier spend per ₹100 collected (Kirana benchmark <= ₹65).
    3. DATA_COVERAGE (20 pts): Verified ledger & cash day coverage percentage.
    4. MOMENTUM_STABILITY (20 pts): Week-over-week collections growth & anomaly stability.
    """
    components: list[HealthScoreComponent] = []

    # Rule 1: Cashflow Cushion (0..30 pts)
    net_cash = money_map.net_cash_movement_inr
    min_buf = merchant.min_cash_buffer_inr
    if net_cash <= ZERO:
        cash_score = 4
        cash_status: HealthRuleStatus = "ATTENTION"
    elif min_buf <= ZERO or net_cash >= min_buf * Decimal("2.0"):
        cash_score = 30
        cash_status = "STRONG"
    elif net_cash >= min_buf:
        ratio = (net_cash - min_buf) / min_buf
        cash_score = min(30, 22 + _round_int(ratio * Decimal("8")))
        cash_status = "STRONG" if cash_score >= 25 else "MODERATE"
    else:
        ratio = net_cash / min_buf
        cash_score = max(6, _round_int(ratio * Decimal("20")))
        cash_status = "ATTENTION"

    components.append(
        HealthScoreComponent(
            rule_code="CASHFLOW_CUSHION",
            rule_name="Cashflow Cushion",
            score=cash_score,
            max_score=30,
            status=cash_status,
            actual_metric=f"₹{net_cash:,.2f} vs ₹{min_buf:,.2f} buffer",
            formula_summary="30 pts when 30d net cash >= 2x min buffer; scaled linearly down to 4 pts if <= ₹0.",
        )
    )

    # Rule 2: Supplier Spend Efficiency (0..30 pts)
    sup_100 = money_map.supplier_spend_per_100_inr
    if sup_100 is None:
        sup_score = 10
        sup_status: HealthRuleStatus = "ATTENTION"
        sup_actual = "Unavailable (no collections)"
    elif sup_100 <= Decimal("65.00"):
        sup_score = 30
        sup_status = "STRONG"
        sup_actual = f"₹{sup_100:.2f} / ₹100 collected"
    elif sup_100 <= Decimal("80.00"):
        # Linear drop from 30 at ₹65 down to 15 at ₹80
        excess = sup_100 - Decimal("65.00")
        sup_score = max(15, 30 - _round_int(excess))
        sup_status = "MODERATE"
        sup_actual = f"₹{sup_100:.2f} / ₹100 collected"
    else:
        excess = sup_100 - Decimal("80.00")
        sup_score = max(5, 15 - _round_int(excess * Decimal("0.5")))
        sup_status = "ATTENTION"
        sup_actual = f"₹{sup_100:.2f} / ₹100 collected"

    components.append(
        HealthScoreComponent(
            rule_code="SUPPLIER_EFFICIENCY",
            rule_name="Supplier Spend Efficiency",
            score=sup_score,
            max_score=30,
            status=sup_status,
            actual_metric=sup_actual,
            formula_summary="30 pts when supplier spend <= ₹65 per ₹100 collected; -1 pt per ₹1 above ₹65.",
        )
    )

    # Rule 3: Data Coverage & Record Completeness (0..20 pts)
    cov_pct = money_map.data_coverage.overall_data_coverage_pct
    cov_score = max(0, min(20, _round_int(cov_pct * Decimal("0.20"))))
    cov_status: HealthRuleStatus = (
        "STRONG" if cov_pct >= Decimal("90.00") else "MODERATE" if cov_pct >= Decimal("70.00") else "ATTENTION"
    )
    components.append(
        HealthScoreComponent(
            rule_code="DATA_COVERAGE",
            rule_name="Data Coverage",
            score=cov_score,
            max_score=20,
            status=cov_status,
            actual_metric=f"{cov_pct}% ({money_map.data_coverage.open_gaps_count} open gaps)",
            formula_summary="Direct 20% weight on verified Money Map coverage (cash days, categories & expenses).",
        )
    )

    # Rule 4: Sales Momentum & Stability (0..20 pts)
    wow_pct = money_map.week_over_week.total_collections.pct_change
    drop_anomalies = sum(
        1 for a in stats.anomalies if a.metric_name == "DAILY_COLLECTIONS" and a.direction == "DROP"
    )
    if wow_pct is None:
        mom_score = 12
        mom_actual = "WoW unavailable"
    elif wow_pct >= Decimal("5.00"):
        mom_score = 20
        mom_actual = f"+{wow_pct}% WoW collections"
    elif wow_pct >= ZERO:
        mom_score = 16
        mom_actual = f"+{wow_pct}% WoW collections"
    elif wow_pct >= Decimal("-5.00"):
        mom_score = 12
        mom_actual = f"{wow_pct}% WoW collections"
    else:
        mom_score = 7
        mom_actual = f"{wow_pct}% WoW collections"

    mom_score = max(0, mom_score - (drop_anomalies * 3))
    mom_status: HealthRuleStatus = (
        "STRONG" if mom_score >= 16 else "MODERATE" if mom_score >= 11 else "ATTENTION"
    )
    components.append(
        HealthScoreComponent(
            rule_code="MOMENTUM_STABILITY",
            rule_name="Sales Momentum & Stability",
            score=mom_score,
            max_score=20,
            status=mom_status,
            actual_metric=f"{mom_actual} • {drop_anomalies} drop alert(s)",
            formula_summary="Up to 20 pts for positive WoW collections growth, minus 3 pts per MAD drop anomaly.",
        )
    )

    total_score = max(0, min(100, sum(c.score for c in components)))
    if total_score >= 85:
        grade: HealthGrade = "EXCELLENT"
    elif total_score >= 70:
        grade = "GOOD"
    elif total_score >= 55:
        grade = "FAIR"
    else:
        grade = "NEEDS_ATTENTION"

    return BusinessHealthScore(
        score=total_score,
        grade=grade,
        methodology_summary=(
            "Deterministic 4-pillar score: Cashflow Cushion (30) + Supplier Efficiency (30) "
            "+ Data Coverage (20) + Sales Momentum & Stability (20)."
        ),
        components=components,
    )


class DashboardService:
    """Assembles the complete Merchant Dashboard strictly from deterministic backend services."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.money_map_service = MoneyMapService(db)
        self.statistics_service = StatisticsService(db)
        self.action_service = ActionAgentService(db)

    def get_dashboard(
        self, *, merchant_id: uuid.UUID, window_days: int = 30
    ) -> DashboardResponse:
        merchant = self.db.get(Merchant, merchant_id)
        if merchant is None:
            raise NotFoundError(f"Merchant {merchant_id} was not found.")

        mm = self.money_map_service.get_money_map(merchant_id, window_days=window_days)
        stats = self.statistics_service.get_statistical_overview(
            merchant_id, window_days=max(window_days, 35)
        )
        drafts_res = self.action_service.list_drafts(merchant_id)
        audit_res = self.action_service.get_audit_history(merchant_id=merchant_id, limit=8)

        # Explicit seeded demo data check (SQLAlchemy parameterized count)
        seeded_count = self.db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.merchant_id == merchant_id,
                Transaction.source == "SEEDED",
            )
        )
        is_seeded_demo = bool(seeded_count and seeded_count > 0)

        # Today's (latest operating day) verified collections
        if mm.daily_summaries:
            latest_day = mm.daily_summaries[-1]
            today_summary = TodayCollectionsSummary(
                reference_date=latest_day.period_start,
                total_collections_inr=latest_day.total_collections_inr,
                paytm_upi_inr=latest_day.paytm_upi_collections_inr,
                other_upi_inr=latest_day.other_upi_collections_inr,
                cash_inr=latest_day.cash_collections_inr,
                cash_entry_missing=latest_day.cash_entry_missing,
                transaction_count=latest_day.transaction_count,
            )
        else:
            today_summary = TodayCollectionsSummary(
                reference_date=datetime.now(timezone.utc).date(),
                total_collections_inr=ZERO,
                paytm_upi_inr=ZERO,
                other_upi_inr=ZERO,
                cash_inr=None,
                cash_entry_missing=True,
                transaction_count=0,
            )

        # Deterministic Total Expenses = Supplier + Operating + Uncategorized Outflows
        total_expenses_inr = q2(
            mm.supplier_expenditure_inr
            + mm.operating_expenses_inr
            + mm.uncategorized_outflows_inr
        )

        health_score = compute_business_health_score(
            merchant=merchant,
            money_map=mm,
            stats=stats,
        )

        # Pending reorder approvals (DRAFT or APPROVED waiting for review/send)
        pending_list = [
            d for d in drafts_res.drafts if d.status in ("DRAFT", "APPROVED")
        ]
        pending_reorder = pending_list[0] if pending_list else None

        # Recent non-transfer business transactions for tap-through Transaction Details
        recent_tx_rows = list(
            self.db.scalars(
                select(Transaction)
                .where(
                    Transaction.merchant_id == merchant_id,
                    Transaction.entry_type != "INTERNAL_TRANSFER",
                )
                .order_by(Transaction.occurred_at.desc())
                .limit(10)
            ).all()
        )
        recent_transactions = [
            TransactionResponse.model_validate(tx) for tx in recent_tx_rows
        ]

        # Most recent audit events first
        recent_audit = list(reversed(audit_res.events[-5:]))

        return DashboardResponse(
            merchant_id=merchant.id,
            store_name=merchant.store_name,
            owner_name=merchant.owner_name,
            category=merchant.category,
            city=merchant.city,
            preferred_language=merchant.preferred_language,  # type: ignore[arg-type]
            computed_at_utc=datetime.now(timezone.utc),
            window_days=window_days,
            is_seeded_demo_data=is_seeded_demo,
            demo_data_label=DEMO_DATA_BADGE_LABEL if is_seeded_demo else None,
            today_collections=today_summary,
            total_collections_inr=mm.total_collections_inr,
            total_expenses_inr=total_expenses_inr,
            supplier_expenditure_inr=mm.supplier_expenditure_inr,
            operating_expenses_inr=mm.operating_expenses_inr,
            uncategorized_outflows_inr=mm.uncategorized_outflows_inr,
            net_cash_movement_inr=mm.net_cash_movement_inr,
            paytm_upi_collections_inr=mm.paytm_upi_collections_inr,
            other_upi_collections_inr=mm.other_upi_collections_inr,
            cash_collections_inr=mm.cash_collections_inr,
            supplier_spend_per_100_inr=mm.supplier_spend_per_100_inr,
            supplier_expenditure_pct_of_collections=mm.supplier_expenditure_pct_of_collections,
            wow_collections_pct_change=mm.week_over_week.total_collections.pct_change,
            wow_net_cash_pct_change=mm.week_over_week.net_cash_movement.pct_change,
            data_coverage_pct=mm.data_coverage.overall_data_coverage_pct,
            cash_day_coverage_pct=mm.data_coverage.cash_day_coverage_pct,
            missing_cash_days=mm.data_coverage.missing_cash_days,
            open_gaps_count=mm.data_coverage.open_gaps_count,
            business_health=health_score,
            weekly_collections=stats.weekly_comparisons,
            supplier_trend=stats.supplier_trends,
            pending_reorders_count=len(pending_list),
            pending_reorder=pending_reorder,
            recent_transactions=recent_transactions,
            recent_audit_events=recent_audit,
        )

    def get_transaction_detail(
        self, *, merchant_id: uuid.UUID, transaction_id: uuid.UUID
    ) -> TransactionResponse:
        """Retrieve a single merchant-scoped verified transaction record."""
        tx = self.db.scalar(
            select(Transaction).where(
                Transaction.id == transaction_id,
                Transaction.merchant_id == merchant_id,
            )
        )
        if tx is None:
            raise NotFoundError(
                f"Transaction {transaction_id} was not found for this merchant."
            )
        return TransactionResponse.model_validate(tx)
