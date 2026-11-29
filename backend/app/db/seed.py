"""Idempotent SQLAlchemy seed script for Sharma Kirana & General Store.

Populates 35 days of realistic Money Map ledger records including:
- Paytm UPI collections (PAYTM_SETTLEMENT / CONFIRMED)
- Other UPI collections (BANK_FEED / CONFIRMED)
- Cash collections (MERCHANT_ACTUAL + 1 MERCHANT_ESTIMATE + 2 missing cash days)
- Customer refunds & reversals (reducing net collections accurately)
- Supplier payouts & 1 supplier reversal (credit note)
- Operating expenses (rent, electricity, staff, packaging/transport)
- Internal bank settlement transfers (explicitly excluded from double-counting)
- Incomplete expense records & uncategorized transactions for Smart Gap-Filling

Run from the `backend/` directory:
    python -m app.db.seed
    python -m app.db.seed --reset
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import uuid

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.init_db import init_tables
from app.db.session import dispose_engine, get_session_factory
from app.models.entities import (
    AuditLog,
    DataGap,
    InventoryItem,
    Merchant,
    PeerCohortMetric,
    PeerPlaybook,
    Supplier,
    Transaction,
    TrustLadderState,
)

SEED_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def deterministic_uuid(label: str) -> uuid.UUID:
    """Create a repeatable UUIDv5 so repeated runs remain idempotent."""
    return uuid.uuid5(SEED_NAMESPACE, f"paytm-business-pulse:{label}")


def _upsert_by_pk(session: Session, model_instance: object, pk_value: uuid.UUID) -> bool:
    """Insert model_instance only if its primary key does not already exist."""
    existing = session.get(type(model_instance), pk_value)
    if existing is not None:
        return False
    session.add(model_instance)
    return True


def seed_demo_data(session: Session, merchant_id: uuid.UUID, reset: bool = False) -> dict[str, int]:
    """Seed Sharma Kirana & General Store demo records into the given SQLAlchemy Session."""
    now_utc = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    today = now_utc.date()

    if reset:
        existing_merchant = session.get(Merchant, merchant_id)
        if existing_merchant is not None:
            session.delete(existing_merchant)
            session.flush()

    counts: dict[str, int] = {
        "merchants": 0,
        "suppliers": 0,
        "inventory_items": 0,
        "transactions": 0,
        "data_gaps": 0,
        "peer_playbooks": 0,
        "peer_cohort_metrics": 0,
    }

    # 1. Merchant profile
    if _upsert_by_pk(
        session,
        Merchant(
            id=merchant_id,
            store_name="Sharma Kirana & General Store",
            owner_name="Rajesh Sharma",
            category="kirana_grocery",
            city="Bengaluru",
            preferred_language="en",
            min_cash_buffer_inr=Decimal("15000.00"),
            max_single_order_inr=Decimal("25000.00"),
            peer_sharing_opt_in=True,
        ),
        merchant_id,
    ):
        counts["merchants"] += 1
    session.flush()

    # 2. Suppliers (4 verified + 1 unverified for Safety Gate demonstration)
    supplier_rows = [
        ("supplier:annapurna", "Annapurna Staples Distributors", "Grains, Atta & Pulses", 2, True, "+91 98450-XXX12", "UPI on delivery"),
        ("supplier:karnataka_dairy", "Karnataka Fresh Dairy Wholesale", "Milk & Dairy", 1, True, "+91 98451-XXX34", "Daily morning UPI"),
        ("supplier:deccan_fmcg", "Deccan FMCG Traders", "Packaged Foods & Home Care", 2, True, "+91 99001-XXX78", "3-day credit via UPI"),
        ("supplier:lakshmi_oils", "Sri Lakshmi Edible Oils & Spices", "Cooking Oils & Salt", 2, True, "+91 97402-XXX56", "UPI on delivery"),
        ("supplier:unverified_cash_broker", "QuickCash Unverified Wholesale", "Bulk Dry Goods", 3, False, "+91 90000-XXX99", "Advance cash only"),
    ]
    for label, name, category, lead_days, verified, phone, terms in supplier_rows:
        sup_id = deterministic_uuid(label)
        if _upsert_by_pk(
            session,
            Supplier(
                id=sup_id,
                merchant_id=merchant_id,
                name=name,
                category=category,
                lead_time_days=lead_days,
                is_verified=verified,
                phone_masked=phone,
                payment_terms=terms,
            ),
            sup_id,
        ):
            counts["suppliers"] += 1
    session.flush()

    # 3. Kirana SKUs (10 realistic items)
    sku_rows = [
        ("sku:atta_10kg", "supplier:annapurna", "KIR-ATTA-10K", "Aashirvaad Whole Wheat Atta 10kg", "10kg bag", 6, 15, Decimal("395.00"), Decimal("445.00"), Decimal("4.50")),
        ("sku:milk_500ml", "supplier:karnataka_dairy", "KIR-MILK-500", "Amul Taaza Toned Milk 500ml", "500ml pouch", 18, 45, Decimal("25.00"), Decimal("28.00"), Decimal("38.00")),
        ("sku:fortune_oil_1l", "supplier:lakshmi_oils", "KIR-OIL-1L", "Fortune Sunlite Refined Oil 1L", "1L pouch", 9, 20, Decimal("128.00"), Decimal("145.00"), Decimal("6.00")),
        ("sku:maggi_12pk", "supplier:deccan_fmcg", "KIR-MAGGI-12", "Maggi 2-Minute Noodles 12-Pack", "12-pack bundle", 5, 12, Decimal("146.00"), Decimal("168.00"), Decimal("3.20")),
        ("sku:surf_excel_1kg", "supplier:deccan_fmcg", "KIR-SURF-1K", "Surf Excel Quick Wash 1kg", "1kg pack", 14, 12, Decimal("198.00"), Decimal("225.00"), Decimal("2.50")),
        ("sku:tata_salt_1kg", "supplier:lakshmi_oils", "KIR-SALT-1K", "Tata Iodized Salt 1kg", "1kg pack", 28, 18, Decimal("23.50"), Decimal("28.00"), Decimal("5.50")),
        ("sku:parleg_gold", "supplier:deccan_fmcg", "KIR-PARLE-G", "Parle-G Gold Biscuits Carton", "24-pack box", 11, 10, Decimal("210.00"), Decimal("240.00"), Decimal("2.00")),
        ("sku:red_label_500g", "supplier:deccan_fmcg", "KIR-TEA-500", "Brooke Bond Red Label Tea 500g", "500g pack", 16, 10, Decimal("255.00"), Decimal("290.00"), Decimal("1.80")),
        ("sku:basmati_5kg", "supplier:annapurna", "KIR-RICE-5K", "India Gate Basmati Rice 5kg", "5kg bag", 15, 10, Decimal("510.00"), Decimal("575.00"), Decimal("2.20")),
        ("sku:bulk_cashew_5kg", "supplier:unverified_cash_broker", "KIR-CASHEW-5K", "Festive Bulk Cashew Tin 5kg", "5kg tin", 1, 5, Decimal("3600.00"), Decimal("4250.00"), Decimal("0.80")),
    ]
    for label, sup_label, sku, name, unit, stock, reorder_pt, unit_cost, sell_price, daily_sales in sku_rows:
        item_id = deterministic_uuid(label)
        if _upsert_by_pk(
            session,
            InventoryItem(
                id=item_id,
                merchant_id=merchant_id,
                supplier_id=deterministic_uuid(sup_label),
                sku_code=sku,
                name=name,
                unit_label=unit,
                current_stock=stock,
                reorder_point=reorder_pt,
                unit_cost_inr=unit_cost,
                selling_price_inr=sell_price,
                avg_daily_sales=daily_sales,
            ),
            item_id,
        ):
            counts["inventory_items"] += 1

    # 4. 35 Days of Deterministic Kirana Transactions
    uncategorized: list[tuple[uuid.UUID, date, Decimal, str]] = []
    incomplete_expenses: list[tuple[uuid.UUID, date, Decimal]] = []

    supplier_names = [
        "Annapurna Staples Distributors",
        "Karnataka Fresh Dairy Wholesale",
        "Deccan FMCG Traders",
        "Sri Lakshmi Edible Oils & Spices",
    ]

    for day_offset in range(34, -1, -1):
        tx_day_dt = now_utc - timedelta(days=day_offset)
        tx_date = tx_day_dt.date()
        is_weekend = tx_date.weekday() in (5, 6)
        # Recent 7 days show healthy upward momentum for clear WoW comparisons
        momentum_bonus = Decimal("420.00") if day_offset < 7 else Decimal("0.00")

        # 4a. Paytm UPI Collections (PAYTM_SETTLEMENT / CONFIRMED)
        paytm_upi_amt = (
            Decimal("5400.00" if is_weekend else "4150.00")
            + Decimal((day_offset % 5) * 160)
            + momentum_bonus
        )
        paytm_id = deterministic_uuid(f"tx:paytm_upi:{day_offset}")
        if _upsert_by_pk(
            session,
            Transaction(
                id=paytm_id,
                merchant_id=merchant_id,
                external_ref=f"PAYTM-QR-{tx_date.isoformat()}",
                occurred_at=tx_day_dt.replace(hour=13),
                direction="INFLOW",
                entry_type="COLLECTION",
                channel="PAYTM_UPI",
                category="SALES",
                amount_inr=paytm_upi_amt,
                counterparty="Paytm Business Soundbox QR",
                notes=f"Daily Paytm UPI customer collections ({tx_date.isoformat()})",
                is_verified=True,
                source="SEEDED",
                source_classification="PAYTM_SETTLEMENT",
                confidence_level="CONFIRMED",
            ),
            paytm_id,
        ):
            counts["transactions"] += 1

        # 4b. Other UPI Collections (PhonePe / GPay -> BANK_FEED / CONFIRMED)
        other_upi_amt = Decimal("2850.00" if is_weekend else "2100.00") + Decimal(
            (day_offset % 4) * 115
        )
        other_id = deterministic_uuid(f"tx:other_upi:{day_offset}")
        if _upsert_by_pk(
            session,
            Transaction(
                id=other_id,
                merchant_id=merchant_id,
                external_ref=f"BANK-UPI-OTHER-{tx_date.isoformat()}",
                occurred_at=tx_day_dt.replace(hour=15),
                direction="INFLOW",
                entry_type="COLLECTION",
                channel="OTHER_UPI",
                category="SALES",
                amount_inr=other_upi_amt,
                counterparty="Other UPI Apps (GPay / PhonePe)",
                notes=f"Non-Paytm UPI receipts settled to bank ({tx_date.isoformat()})",
                is_verified=True,
                source="SEEDED",
                source_classification="BANK_FEED",
                confidence_level="CONFIRMED",
            ),
            other_id,
        ):
            counts["transactions"] += 1

        # 4c. Internal Transfer (Paytm QR sweep to Bank) -> NEVER double-counted!
        if day_offset % 2 == 0:
            transfer_id = deterministic_uuid(f"tx:internal_transfer:{day_offset}")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=transfer_id,
                    merchant_id=merchant_id,
                    external_ref=f"PAYTM-SWEEP-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=22),
                    direction="INFLOW",
                    entry_type="INTERNAL_TRANSFER",
                    channel="BANK_TRANSFER",
                    category="INTERNAL_TRANSFER",
                    amount_inr=paytm_upi_amt,
                    counterparty="HDFC Current Account (Paytm Auto-Settlement)",
                    notes="Internal transfer from Paytm Merchant Wallet to HDFC Bank (excluded from sales total)",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="INTERNAL_TRANSFER",
                    confidence_level="CONFIRMED",
                ),
                transfer_id,
            ):
                counts["transactions"] += 1

        # 4d. Cash Collections (skip day_offset 1 & 3 -> Missing Cash Gaps; day 5 -> Merchant Estimate)
        if day_offset not in (1, 3):
            cash_amt = Decimal("3100.00" if is_weekend else "2450.00") + Decimal(
                (day_offset % 4) * 125
            )
            is_estimate = day_offset == 5
            cash_id = deterministic_uuid(f"tx:cash_sales:{day_offset}")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=cash_id,
                    merchant_id=merchant_id,
                    external_ref=f"CASH-CLOSE-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=20),
                    direction="INFLOW",
                    entry_type="COLLECTION",
                    channel="CASH",
                    category="SALES",
                    amount_inr=cash_amt,
                    counterparty="Cash Register Daily Tally",
                    notes=(
                        f"Merchant estimated cash close ({tx_date.isoformat()})"
                        if is_estimate
                        else f"Verified cash drawer count ({tx_date.isoformat()})"
                    ),
                    is_verified=not is_estimate,
                    source="SEEDED",
                    source_classification="MERCHANT_ESTIMATE" if is_estimate else "MERCHANT_ACTUAL",
                    confidence_level="ESTIMATED" if is_estimate else "CONFIRMED",
                ),
                cash_id,
            ):
                counts["transactions"] += 1

        # 4e. Customer Refunds & Reversals (reduces net collections cleanly)
        if day_offset == 2:
            refund_id = deterministic_uuid("tx:paytm_customer_refund_day2")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=refund_id,
                    merchant_id=merchant_id,
                    external_ref=f"PAYTM-REFUND-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=17),
                    direction="OUTFLOW",
                    entry_type="REFUND",
                    channel="PAYTM_UPI",
                    category="SALES",
                    amount_inr=Decimal("320.00"),
                    counterparty="Customer Duplicate QR Scan Refund",
                    notes="Refunded accidental double Paytm UPI scan",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="PAYTM_SETTLEMENT",
                    confidence_level="CONFIRMED",
                ),
                refund_id,
            ):
                counts["transactions"] += 1

        if day_offset == 9:
            rev_id = deterministic_uuid("tx:other_upi_reversal_day9")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=rev_id,
                    merchant_id=merchant_id,
                    external_ref=f"OTHER-UPI-REV-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=18),
                    direction="OUTFLOW",
                    entry_type="REVERSAL",
                    channel="OTHER_UPI",
                    category="SALES",
                    amount_inr=Decimal("180.00"),
                    counterparty="Customer Returned Damaged Atta Pack",
                    notes="Other UPI reversal for returned item",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="BANK_FEED",
                    confidence_level="CONFIRMED",
                ),
                rev_id,
            ):
                counts["transactions"] += 1

        # 4f. Supplier Expenditure (every 3 days) + 1 Supplier Credit Note Reversal
        if day_offset % 3 == 0 and day_offset > 0:
            payout_id = deterministic_uuid(f"tx:supplier_payout:{day_offset}")
            payout_amt = Decimal("12400.00") + Decimal((day_offset % 4) * 750)
            if _upsert_by_pk(
                session,
                Transaction(
                    id=payout_id,
                    merchant_id=merchant_id,
                    external_ref=f"SUP-INV-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=11),
                    direction="OUTFLOW",
                    entry_type="EXPENSE",
                    channel="PAYTM_UPI",
                    category="SUPPLIER_PAYOUT",
                    amount_inr=payout_amt,
                    counterparty=supplier_names[(day_offset // 3) % len(supplier_names)],
                    notes=f"Wholesale restock invoice payment ({tx_date.isoformat()})",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="PAYTM_SETTLEMENT",
                    confidence_level="CONFIRMED",
                ),
                payout_id,
            ):
                counts["transactions"] += 1

        if day_offset == 4:
            sup_rev_id = deterministic_uuid("tx:supplier_reversal_day4")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=sup_rev_id,
                    merchant_id=merchant_id,
                    external_ref=f"SUP-REV-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=14),
                    direction="INFLOW",
                    entry_type="REVERSAL",
                    channel="PAYTM_UPI",
                    category="SUPPLIER_PAYOUT",
                    amount_inr=Decimal("650.00"),
                    counterparty="Sri Lakshmi Edible Oils & Spices",
                    notes="Credit reversal for leaked 1L oil carton",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="PAYTM_SETTLEMENT",
                    confidence_level="CONFIRMED",
                ),
                sup_rev_id,
            ):
                counts["transactions"] += 1

        # 4g. Operating Expenses (Rent, Electricity, Staff, Store Packaging)
        if day_offset == 25:
            rent_id = deterministic_uuid("tx:shop_rent")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=rent_id,
                    merchant_id=merchant_id,
                    external_ref=f"OPEX-RENT-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=10),
                    direction="OUTFLOW",
                    entry_type="EXPENSE",
                    channel="BANK_TRANSFER",
                    category="RENT",
                    amount_inr=Decimal("18000.00"),
                    counterparty="Indiranagar Shop Landlord",
                    notes="Monthly Kirana store rent",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="BANK_FEED",
                    confidence_level="CONFIRMED",
                ),
                rent_id,
            ):
                counts["transactions"] += 1

        if day_offset == 12:
            power_id = deterministic_uuid("tx:bescom_power")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=power_id,
                    merchant_id=merchant_id,
                    external_ref=f"OPEX-POWER-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=12),
                    direction="OUTFLOW",
                    entry_type="EXPENSE",
                    channel="PAYTM_UPI",
                    category="UTILITY",
                    amount_inr=Decimal("3850.00"),
                    counterparty="BESCOM Commercial Electricity",
                    notes="Chiller & store electricity bill",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="PAYTM_SETTLEMENT",
                    confidence_level="CONFIRMED",
                ),
                power_id,
            ):
                counts["transactions"] += 1

        if day_offset == 6:
            staff_id = deterministic_uuid("tx:staff_salary")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=staff_id,
                    merchant_id=merchant_id,
                    external_ref=f"OPEX-STAFF-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=18),
                    direction="OUTFLOW",
                    entry_type="EXPENSE",
                    channel="PAYTM_UPI",
                    category="STAFF",
                    amount_inr=Decimal("9500.00"),
                    counterparty="Store Helper Salary (Ramesh)",
                    notes="Monthly helper wage payout",
                    is_verified=True,
                    source="SEEDED",
                    source_classification="PAYTM_SETTLEMENT",
                    confidence_level="CONFIRMED",
                ),
                staff_id,
            ):
                counts["transactions"] += 1

        # 4h. Incomplete Expense Records (missing vendor/invoice details -> Smart Gap-Filling)
        if day_offset in (5, 2):
            inc_id = deterministic_uuid(f"tx:incomplete_expense:{day_offset}")
            inc_amt = Decimal("1150.00") if day_offset == 5 else Decimal("890.00")
            if _upsert_by_pk(
                session,
                Transaction(
                    id=inc_id,
                    merchant_id=merchant_id,
                    external_ref=f"INC-EXP-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=19),
                    direction="OUTFLOW",
                    entry_type="EXPENSE",
                    channel="CASH",
                    category="OPERATING_EXPENSE",
                    amount_inr=inc_amt,
                    counterparty="",
                    notes="",
                    is_verified=False,
                    source="SEEDED",
                    source_classification="MERCHANT_ESTIMATE",
                    confidence_level="INCOMPLETE",
                ),
                inc_id,
            ):
                counts["transactions"] += 1
            incomplete_expenses.append((inc_id, tx_date, inc_amt))

        # 4i. Uncategorized UPI Outflows (category='UNCAT' -> Smart Gap-Filling)
        if day_offset in (4, 1):
            uncat_id = deterministic_uuid(f"tx:uncat_outflow:{day_offset}")
            uncat_amt = Decimal("2450.00") if day_offset == 4 else Decimal("1680.00")
            counterparty = (
                "Suresh Transport Tempo" if day_offset == 4 else "Local Ice & Milk Crate Vendor"
            )
            if _upsert_by_pk(
                session,
                Transaction(
                    id=uncat_id,
                    merchant_id=merchant_id,
                    external_ref=f"UNCAT-UPI-{tx_date.isoformat()}",
                    occurred_at=tx_day_dt.replace(hour=16),
                    direction="OUTFLOW",
                    entry_type="EXPENSE",
                    channel="OTHER_UPI",
                    category="UNCAT",
                    amount_inr=uncat_amt,
                    counterparty=counterparty,
                    notes="Uncategorized UPI outflow detected by Money Map",
                    is_verified=False,
                    source="SEEDED",
                    source_classification="BANK_FEED",
                    confidence_level="UNVERIFIED",
                ),
                uncat_id,
            ):
                counts["transactions"] += 1
            uncategorized.append((uncat_id, tx_date, uncat_amt, counterparty))

    session.flush()

    # 5. Open Smart Gap-Filling items (2 Missing Cash + 2 Incomplete Expenses + 2 Uncategorized Txns)
    gap_specs = [
        (
            deterministic_uuid("gap:missing_cash_day1"),
            "MISSING_CASH_CLOSE",
            today - timedelta(days=1),
            None,
            "INFLOW",
            "CASH",
            "SALES",
            Decimal("2650.00"),
            "Cash drawer close was not logged yesterday while Paytm & Other UPI sales were active.",
            "How much cash did you collect yesterday? (Never assumed ₹0 — confirm actual count or mark an estimate.)",
            "MERCHANT_ESTIMATE",
            "UNVERIFIED",
        ),
        (
            deterministic_uuid("gap:missing_cash_day3"),
            "MISSING_CASH_CLOSE",
            today - timedelta(days=3),
            None,
            "INFLOW",
            "CASH",
            "SALES",
            Decimal("2575.00"),
            "Cash counter close is missing for 3 days ago despite normal UPI collections.",
            "Please enter your cash register total from 3 days ago so your Money Map cash coverage is complete.",
            "MERCHANT_ESTIMATE",
            "UNVERIFIED",
        ),
    ]
    for inc_id, tx_date, inc_amt in incomplete_expenses:
        gap_specs.append(
            (
                deterministic_uuid(f"gap:incomplete_exp:{inc_id}"),
                "INCOMPLETE_EXPENSE",
                tx_date,
                inc_id,
                "OUTFLOW",
                "CASH",
                "OPERATING_EXPENSE",
                inc_amt,
                f"Cash expense of ₹{inc_amt:,.2f} on {tx_date.isoformat()} has no vendor name or receipt note.",
                f"Who was paid ₹{inc_amt:,.0f} in cash on {tx_date.isoformat()}, and was it a supplier payout or store operating expense?",
                "MERCHANT_ESTIMATE",
                "INCOMPLETE",
            )
        )
    for uncat_id, tx_date, uncat_amt, counterparty in uncategorized:
        gap_specs.append(
            (
                deterministic_uuid(f"gap:uncat:{uncat_id}"),
                "UNCATEGORIZED_TXN",
                tx_date,
                uncat_id,
                "OUTFLOW",
                "OTHER_UPI",
                "SUPPLIER_PAYOUT",
                uncat_amt,
                f"UPI outflow of ₹{uncat_amt:,.2f} to {counterparty} has no category assigned.",
                f"Should the ₹{uncat_amt:,.0f} payment to {counterparty} be classified as Supplier Payout or Operating Expense?",
                "BANK_FEED",
                "UNVERIFIED",
            )
        )

    for (
        gap_id,
        gap_type,
        ref_date,
        tx_id,
        direction,
        channel,
        category,
        amount,
        summary,
        question,
        src_cls,
        conf,
    ) in gap_specs:
        if _upsert_by_pk(
            session,
            DataGap(
                id=gap_id,
                merchant_id=merchant_id,
                gap_type=gap_type,
                reference_date=ref_date,
                transaction_id=tx_id,
                suggested_direction=direction,
                suggested_channel=channel,
                suggested_category=category,
                suggested_amount_inr=amount,
                prompt_summary=summary,
                question_text=question,
                source_classification=src_cls,
                confidence_level=conf,
                status="OPEN",
            ),
            gap_id,
        ):
            counts["data_gaps"] += 1

    # 6. Trust Ladder State
    trust_id = deterministic_uuid("trust:sharma_kirana")
    _upsert_by_pk(
        session,
        TrustLadderState(
            id=trust_id,
            merchant_id=merchant_id,
            current_level=1,
            approved_orders_count=2,
            edited_orders_count=1,
            undone_orders_count=0,
            gaps_resolved_count=3,
            safety_blocks_respected=1,
            manual_override_level=None,
        ),
        trust_id,
    )

    # 7. Anonymized Bilingual Peer Playbooks ("What Worked?")
    playbook_specs = [
        (
            "peer:friday_dairy_buffer",
            "Bengaluru Kirana · 18 stores",
            "INVENTORY",
            "Increase Friday evening milk & curd stock by 25%",
            "शुक्रवार शाम दूध और दही का स्टॉक 25% बढ़ाएं",
            "Neighborhood stores that placed Friday evening dairy top-ups avoided Saturday morning stockouts and lifted weekend basket size without spoilage.",
            "जिन किराना दुकानों ने शुक्रवार शाम को दूध-दही का अतिरिक्त स्टॉक मंगाया, उनमें शनिवार सुबह स्टॉक खत्म होने की समस्या नहीं आई और वीकेंड बिक्री बढ़ी।",
            "+14% weekend dairy sell-through",
            18,
        ),
        (
            "peer:daily_cash_close",
            "Tier-1 Urban Kirana · 24 stores",
            "CASHFLOW",
            "Log cash counter totals at 9 PM daily",
            "रोज़ रात 9 बजे कैश गल्ले का हिसाब दर्ज करें",
            "Merchants who closed daily cash gaps within 24 hours reduced untracked cash variance by over ₹4,200 per month on average.",
            "जो दुकानदार 24 घंटे के भीतर रोज़ाना कैश का मिलान दर्ज करते हैं, उन्होंने औसतन ₹4,200 प्रति माह का अनट्रेक्ड कैश अंतर कम किया।",
            "-68% untracked cash variance",
            24,
        ),
        (
            "peer:oil_atta_bundle",
            "South Bengaluru Grocery · 15 stores",
            "PRICING",
            "Pair 10kg Atta with 1L Refined Oil at counter display",
            "10 किलो आटा और 1 लीटर तेल को काउंटर पर साथ रखें",
            "Placing top-selling 10kg atta bags near 1L oil pouches improved repeat family-basket conversions on the 1st–7th of each month.",
            "महीने की 1 से 7 तारीख के बीच 10 किलो आटा और 1 लीटर तेल साथ डिस्प्ले करने पर फैमिली ग्राहकों की खरीद में तेज़ी आई।",
            "+11% staple combo conversion",
            15,
        ),
        (
            "peer:split_supplier_payouts",
            "Neighborhood Kirana · 21 stores",
            "SUPPLIER",
            "Stagger large distributor payouts across Tuesday & Friday",
            "बड़े सप्लायर भुगतान मंगलवार और शुक्रवार में बांटें",
            "Splitting wholesale settlements across two weekdays preserved a steady ₹15,000+ working-capital buffer before monthly rent due dates.",
            "थोक भुगतान को सप्ताह के दो दिनों में बांटने से महीने के किराए से पहले ₹15,000+ का सुरक्षित कैश बफर बना रहा।",
            "Zero cash-buffer dips across 60 days",
            21,
        ),
        (
            "peer:small_pack_snacks",
            "Residential Colony Stores · 14 stores",
            "INVENTORY",
            "Keep 4-day cover on ₹10–₹20 evening snack multipacks",
            "₹10–₹20 वाले शाम के स्नैक्स का 4 दिन का स्टॉक रखें",
            "Maintaining a 4-day safety buffer on high-velocity biscuits and noodles prevented lost evening UPI impulse purchases between 5 PM and 8 PM.",
            "बिस्किट और नूडल्स जैसे तेज़ी से बिकने वाले पैक पर 4 दिन का स्टॉक रखने से शाम 5 से 8 बजे की यूपीआई बिक्री में नुकसान रुका।",
            "+9% evening UPI ticket count",
            14,
        ),
    ]
    for label, cohort, cat, t_en, t_hi, s_en, s_hi, impact, sample in playbook_specs:
        pb_id = deterministic_uuid(label)
        if _upsert_by_pk(
            session,
            PeerPlaybook(
                id=pb_id,
                cohort_label=cohort,
                category=cat,
                title_en=t_en,
                title_hi=t_hi,
                summary_en=s_en,
                summary_hi=s_hi,
                measured_impact_metric=impact,
                sample_size=sample,
                is_active=True,
            ),
            pb_id,
        ):
            counts["peer_playbooks"] += 1

    # 7b. Anonymized Peer Cohort Metrics for DiD ("What Worked?")
    # 34 eligible consented similar peers (>= 30 minimum) + 5 non-consented + 3 mismatched business types
    base_start = today - timedelta(days=27)
    base_end = today - timedelta(days=14)
    post_start = today - timedelta(days=13)
    post_end = today

    for idx in range(1, 35):
        peer_id = deterministic_uuid(f"peer_cohort:eligible:{idx}")
        # Deterministic realistic variation around ₹48.50/₹100 baseline with mild +₹0.35 drift
        base_val = Decimal("46.50") + Decimal((idx % 9) * 0.55)
        drift = Decimal("0.35") + Decimal(((idx % 5) - 2) * 0.45)
        post_val = (base_val + drift).quantize(Decimal("0.01"))
        if _upsert_by_pk(
            session,
            PeerCohortMetric(
                id=peer_id,
                peer_hash=f"PEER-BLR-KIR-{idx:03d}",
                category="kirana_grocery",
                city="Bengaluru",
                revenue_band="MID_VOLUME",
                peer_sharing_opt_in=True,
                baseline_start=base_start,
                baseline_end=base_end,
                post_start=post_start,
                post_end=post_end,
                baseline_supplier_per_100=base_val.quantize(Decimal("0.01")),
                post_supplier_per_100=post_val,
            ),
            peer_id,
        ):
            counts["peer_cohort_metrics"] += 1

    # 5 non-consented peers in same cohort -> MUST be excluded from all peer statistics!
    for idx in range(1, 6):
        peer_id = deterministic_uuid(f"peer_cohort:no_consent:{idx}")
        if _upsert_by_pk(
            session,
            PeerCohortMetric(
                id=peer_id,
                peer_hash=f"PEER-BLR-NOCONSENT-{idx:03d}",
                category="kirana_grocery",
                city="Bengaluru",
                revenue_band="MID_VOLUME",
                peer_sharing_opt_in=False,
                baseline_start=base_start,
                baseline_end=base_end,
                post_start=post_start,
                post_end=post_end,
                baseline_supplier_per_100=Decimal("60.00"),
                post_supplier_per_100=Decimal("40.00"),
            ),
            peer_id,
        ):
            counts["peer_cohort_metrics"] += 1

    # 3 consented peers from mismatched business characteristics -> MUST be excluded!
    mismatched_specs = [
        ("peer_cohort:mismatch:1", "PEER-MUM-CAFE-001", "cafe_bakery", "Mumbai", "MID_VOLUME"),
        ("peer_cohort:mismatch:2", "PEER-BLR-PHARM-002", "pharmacy", "Bengaluru", "MID_VOLUME"),
        ("peer_cohort:mismatch:3", "PEER-BLR-KIR-LARGE-003", "kirana_grocery", "Bengaluru", "LARGE"),
    ]
    for label, p_hash, cat, city, band in mismatched_specs:
        peer_id = deterministic_uuid(label)
        if _upsert_by_pk(
            session,
            PeerCohortMetric(
                id=peer_id,
                peer_hash=p_hash,
                category=cat,
                city=city,
                revenue_band=band,
                peer_sharing_opt_in=True,
                baseline_start=base_start,
                baseline_end=base_end,
                post_start=post_start,
                post_end=post_end,
                baseline_supplier_per_100=Decimal("35.00"),
                post_supplier_per_100=Decimal("34.00"),
            ),
            peer_id,
        ):
            counts["peer_cohort_metrics"] += 1

    # 8. Initial Audit Log
    audit_id = deterministic_uuid("audit:seed_initialized")
    _upsert_by_pk(
        session,
        AuditLog(
            id=audit_id,
            merchant_id=merchant_id,
            actor="SYSTEM",
            event_type="DEMO_SEED_INITIALIZED",
            entity_type="merchant",
            entity_id=merchant_id,
            before_state_json=None,
            after_state_json={"store_name": "Sharma Kirana & General Store", **counts},
            summary="Initialized Sharma Kirana & General Store Money Map dataset via SQLAlchemy.",
        ),
        audit_id,
    )

    session.commit()
    return counts


def main() -> None:
    """CLI entrypoint for seeding demo data into Supabase PostgreSQL."""
    parser = argparse.ArgumentParser(description="Seed Paytm Business Pulse demo data.")
    parser.add_argument("--reset", action="store_true", help="Reset and re-seed demo merchant.")
    args = parser.parse_args()

    try:
        init_tables()
        factory = get_session_factory()
        if factory is None:
            raise RuntimeError("DATABASE_URL is not configured.")
        settings = get_settings()
        with factory() as session:
            counts = seed_demo_data(
                session=session,
                merchant_id=uuid.UUID(settings.default_merchant_id),
                reset=args.reset,
            )
        print("Seed completed successfully for Sharma Kirana & General Store:")
        for key, val in counts.items():
            print(f"  - {key}: {val}")
    finally:
        dispose_engine()


if __name__ == "__main__":
    main()
