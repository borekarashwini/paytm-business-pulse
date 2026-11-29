"""SQLAlchemy repository for statistical analysis and consent-filtered peer cohorts."""

from __future__ import annotations

from typing import Optional
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import DataGap, Merchant, PeerCohortMetric, Transaction


class StatisticsRepository:
    """Parameterized SQL queries enforcing strict peer consent and business-similarity matching."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_merchant(self, merchant_id: uuid.UUID) -> Optional[Merchant]:
        """Fetch target merchant or fall back to first seeded demo store."""
        merchant = self.db.get(Merchant, merchant_id)
        if merchant is not None:
            return merchant
        stmt = select(Merchant).order_by(Merchant.created_at.asc()).limit(1)
        return self.db.scalar(stmt)

    def list_merchant_transactions(self, merchant_id: uuid.UUID) -> list[Transaction]:
        """Fetch all chronological transactions for a merchant."""
        stmt = (
            select(Transaction)
            .where(Transaction.merchant_id == merchant_id)
            .order_by(Transaction.occurred_at.asc(), Transaction.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def count_merchant_gaps(self, merchant_id: uuid.UUID) -> tuple[int, int]:
        """Return (open_gaps_count, resolved_gaps_count) for a merchant using parameterized SQL."""
        open_count = int(
            self.db.scalar(
                select(func.count(DataGap.id)).where(
                    DataGap.merchant_id == merchant_id,
                    DataGap.status == "OPEN",
                )
            )
            or 0
        )
        resolved_count = int(
            self.db.scalar(
                select(func.count(DataGap.id)).where(
                    DataGap.merchant_id == merchant_id,
                    DataGap.status == "RESOLVED",
                )
            )
            or 0
        )
        return open_count, resolved_count

    def fetch_eligible_peer_cohort_metrics(
        self,
        *,
        category: str,
        city: str,
        revenue_band: str,
    ) -> tuple[list[PeerCohortMetric], int, int]:
        """Fetch ONLY consented peers matching business characteristics.

        Returns:
            (eligible_peers, excluded_non_consented_count, excluded_mismatched_cohort_count)

        Individual peer records are NEVER returned to HTTP clients — only aggregated
        statistics computed in Python/Pandas are exposed.
        """
        # Strictly require peer_sharing_opt_in == True AND matching business attributes in SQL
        eligible_stmt = select(PeerCohortMetric).where(
            PeerCohortMetric.category == category,
            PeerCohortMetric.city == city,
            PeerCohortMetric.revenue_band == revenue_band,
            PeerCohortMetric.peer_sharing_opt_in.is_(True),
        )
        eligible_peers = list(self.db.scalars(eligible_stmt).all())

        # Count matching-cohort peers excluded due to lack of consent (aggregate count only)
        non_consented_stmt = select(func.count(PeerCohortMetric.id)).where(
            PeerCohortMetric.category == category,
            PeerCohortMetric.city == city,
            PeerCohortMetric.revenue_band == revenue_band,
            PeerCohortMetric.peer_sharing_opt_in.is_(False),
        )
        excluded_non_consented = int(self.db.scalar(non_consented_stmt) or 0)

        # Count total peers excluded due to mismatched business characteristics
        total_peers_count = int(
            self.db.scalar(select(func.count(PeerCohortMetric.id))) or 0
        )
        excluded_mismatched = max(
            total_peers_count - len(eligible_peers) - excluded_non_consented, 0
        )

        return eligible_peers, excluded_non_consented, excluded_mismatched
