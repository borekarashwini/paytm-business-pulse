-- ============================================================================
-- Paytm Business Pulse — Supabase PostgreSQL Schema (11 Tables)
-- Strict deterministic NUMERIC(12, 2) currency storage (INR ₹), explicit
-- source/confidence classifications, duplicate prevention, and audit trail.
-- ============================================================================

-- 1. Merchants
CREATE TABLE IF NOT EXISTS merchants (
    id UUID PRIMARY KEY,
    store_name TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'kirana_grocery',
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    revenue_band TEXT NOT NULL DEFAULT 'MID_VOLUME'
        CHECK (revenue_band IN ('SMALL', 'MID_VOLUME', 'LARGE')),
    preferred_language TEXT NOT NULL DEFAULT 'en'
        CHECK (preferred_language IN ('en', 'hi')),
    min_cash_buffer_inr NUMERIC(12, 2) NOT NULL DEFAULT 15000.00
        CHECK (min_cash_buffer_inr >= 0),
    max_single_order_inr NUMERIC(12, 2) NOT NULL DEFAULT 25000.00
        CHECK (max_single_order_inr > 0),
    peer_sharing_opt_in BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Financial Transactions (Deterministic INR ledger with source/confidence & duplicate guard)
CREATE TABLE IF NOT EXISTS transactions (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    external_ref TEXT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('INFLOW', 'OUTFLOW')),
    entry_type TEXT NOT NULL DEFAULT 'COLLECTION'
        CHECK (entry_type IN ('COLLECTION', 'EXPENSE', 'REFUND', 'REVERSAL', 'INTERNAL_TRANSFER')),
    channel TEXT NOT NULL
        CHECK (channel IN ('PAYTM_UPI', 'OTHER_UPI', 'CASH', 'BANK_TRANSFER', 'UPI')),
    category TEXT NOT NULL CHECK (
        category IN (
            'SALES',
            'SUPPLIER_PAYOUT',
            'RENT',
            'UTILITY',
            'STAFF',
            'OPERATING_EXPENSE',
            'INTERNAL_TRANSFER',
            'UNCAT',
            'REORDER_RESERVE'
        )
    ),
    amount_inr NUMERIC(12, 2) NOT NULL CHECK (amount_inr > 0),
    counterparty TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    is_verified BOOLEAN NOT NULL DEFAULT TRUE,
    source TEXT NOT NULL DEFAULT 'SEEDED'
        CHECK (source IN ('SEEDED', 'GAP_FILLED', 'REORDER_RESERVE')),
    source_classification TEXT NOT NULL DEFAULT 'PAYTM_SETTLEMENT'
        CHECK (
            source_classification IN (
                'PAYTM_SETTLEMENT',
                'BANK_FEED',
                'MERCHANT_ACTUAL',
                'MERCHANT_ESTIMATE',
                'INTERNAL_TRANSFER',
                'REORDER_RESERVE'
            )
        ),
    confidence_level TEXT NOT NULL DEFAULT 'CONFIRMED'
        CHECK (confidence_level IN ('CONFIRMED', 'ESTIMATED', 'INCOMPLETE', 'UNVERIFIED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (merchant_id, external_ref)
);

CREATE INDEX IF NOT EXISTS idx_transactions_merchant_occurred
    ON transactions (merchant_id, occurred_at DESC);

-- 3. Smart Gap-Filling Queue
CREATE TABLE IF NOT EXISTS data_gaps (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    gap_type TEXT NOT NULL CHECK (
        gap_type IN (
            'MISSING_CASH_CLOSE',
            'INCOMPLETE_EXPENSE',
            'UNCATEGORIZED_TXN',
            'MISSING_COST_BASIS'
        )
    ),
    reference_date DATE NOT NULL,
    transaction_id UUID NULL REFERENCES transactions(id) ON DELETE SET NULL,
    suggested_direction TEXT NOT NULL DEFAULT 'INFLOW'
        CHECK (suggested_direction IN ('INFLOW', 'OUTFLOW')),
    suggested_channel TEXT NOT NULL DEFAULT 'CASH'
        CHECK (suggested_channel IN ('PAYTM_UPI', 'OTHER_UPI', 'CASH', 'BANK_TRANSFER', 'UPI')),
    suggested_category TEXT NOT NULL DEFAULT 'SALES',
    suggested_amount_inr NUMERIC(12, 2) NOT NULL CHECK (suggested_amount_inr > 0),
    prompt_summary TEXT NOT NULL,
    question_text TEXT NOT NULL DEFAULT '',
    source_classification TEXT NOT NULL DEFAULT 'MERCHANT_ESTIMATE',
    confidence_level TEXT NOT NULL DEFAULT 'UNVERIFIED',
    merchant_response_json JSONB NULL,
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'RESOLVED', 'DISMISSED')),
    resolved_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_data_gaps_merchant_status
    ON data_gaps (merchant_id, status);

-- 4. Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    lead_time_days INTEGER NOT NULL DEFAULT 2 CHECK (lead_time_days >= 1),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_verified BOOLEAN NOT NULL DEFAULT TRUE,
    phone_masked TEXT NOT NULL DEFAULT '',
    payment_terms TEXT NOT NULL DEFAULT 'UPI on delivery',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Inventory Items (Kirana SKUs)
CREATE TABLE IF NOT EXISTS inventory_items (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    sku_code TEXT NOT NULL,
    name TEXT NOT NULL,
    unit_label TEXT NOT NULL,
    current_stock INTEGER NOT NULL DEFAULT 0 CHECK (current_stock >= 0),
    reorder_point INTEGER NOT NULL DEFAULT 10 CHECK (reorder_point >= 0),
    unit_cost_inr NUMERIC(12, 2) NOT NULL CHECK (unit_cost_inr > 0),
    selling_price_inr NUMERIC(12, 2) NOT NULL CHECK (selling_price_inr > 0),
    avg_daily_sales NUMERIC(10, 2) NOT NULL DEFAULT 1.00 CHECK (avg_daily_sales >= 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (merchant_id, sku_code)
);

CREATE INDEX IF NOT EXISTS idx_inventory_merchant
    ON inventory_items (merchant_id);

-- 6. Supplier Reorder Proposals (Action Agent Drafts & State Machine)
CREATE TABLE IF NOT EXISTS reorder_proposals (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    supplier_id UUID NOT NULL REFERENCES suppliers(id) ON DELETE RESTRICT,
    inventory_item_id UUID NOT NULL REFERENCES inventory_items(id) ON DELETE RESTRICT,
    product_name TEXT NOT NULL DEFAULT '',
    recommended_qty INTEGER NOT NULL CHECK (recommended_qty > 0),
    approved_qty INTEGER NULL CHECK (approved_qty IS NULL OR approved_qty > 0),
    unit_cost_inr NUMERIC(12, 2) NOT NULL CHECK (unit_cost_inr > 0),
    total_cost_inr NUMERIC(12, 2) NOT NULL CHECK (total_cost_inr > 0),
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (
        status IN (
            'DRAFT',
            'APPROVED',
            'CANCELLED',
            'EXECUTION_PENDING',
            'SENT',
            'FAILED',
            'UNDO_REQUESTED',
            'UNDONE'
        )
    ),
    safety_status TEXT NOT NULL DEFAULT 'PASS'
        CHECK (safety_status IN ('PASS', 'WARN', 'BLOCK')),
    reason_for_recommendation TEXT NOT NULL DEFAULT '',
    data_source TEXT NOT NULL DEFAULT 'INVENTORY_LEDGER_AND_MONEY_MAP',
    confidence_level TEXT NOT NULL DEFAULT 'HIGH'
        CHECK (confidence_level IN ('HIGH', 'MEDIUM', 'LOW')),
    confidence_score_pct NUMERIC(5, 2) NOT NULL DEFAULT 100.00,
    revision_number INTEGER NOT NULL DEFAULT 1 CHECK (revision_number >= 1),
    deterministic_reason_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_explanation_en TEXT NOT NULL DEFAULT '',
    ai_explanation_hi TEXT NOT NULL DEFAULT '',
    merchant_notes TEXT NOT NULL DEFAULT '',
    approved_by TEXT NULL,
    approved_at TIMESTAMPTZ NULL,
    simulated_dispatch_ref TEXT NULL,
    sent_at TIMESTAMPTZ NULL,
    cancelled_at TIMESTAMPTZ NULL,
    undone_at TIMESTAMPTZ NULL,
    compensating_event_id UUID NULL,
    reserved_transaction_id UUID NULL REFERENCES transactions(id) ON DELETE SET NULL,
    undo_deadline_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_reorders_merchant_status
    ON reorder_proposals (merchant_id, status, created_at DESC);

-- 7. Deterministic Safety Gate Check Records
CREATE TABLE IF NOT EXISTS safety_gate_checks (
    id UUID PRIMARY KEY,
    proposal_id UUID NOT NULL REFERENCES reorder_proposals(id) ON DELETE CASCADE,
    rule_code TEXT NOT NULL CHECK (
        rule_code IN (
            'SPENDING_LIMIT',
            'CASH_BUFFER',
            'POSITIVE_QUANTITY',
            'PRICE_VALIDATION',
            'SUPPLIER_ACTIVE',
            'DUPLICATE_DRAFT',
            'INVENTORY_DEMAND',
            'DATA_RELIABILITY',
            'EXPLICIT_APPROVAL'
        )
    ),
    outcome TEXT NOT NULL CHECK (outcome IN ('PASS', 'WARN', 'BLOCK')),
    threshold_value TEXT NOT NULL,
    actual_value TEXT NOT NULL,
    explanation_text TEXT NOT NULL,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_safety_checks_proposal
    ON safety_gate_checks (proposal_id);

-- 8. Trust Ladder States
CREATE TABLE IF NOT EXISTS trust_ladder_states (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL UNIQUE REFERENCES merchants(id) ON DELETE CASCADE,
    current_level INTEGER NOT NULL DEFAULT 1 CHECK (current_level BETWEEN 0 AND 3),
    approved_orders_count INTEGER NOT NULL DEFAULT 0 CHECK (approved_orders_count >= 0),
    edited_orders_count INTEGER NOT NULL DEFAULT 0 CHECK (edited_orders_count >= 0),
    undone_orders_count INTEGER NOT NULL DEFAULT 0 CHECK (undone_orders_count >= 0),
    gaps_resolved_count INTEGER NOT NULL DEFAULT 0 CHECK (gaps_resolved_count >= 0),
    safety_blocks_respected INTEGER NOT NULL DEFAULT 0 CHECK (safety_blocks_respected >= 0),
    manual_override_level INTEGER NULL CHECK (
        manual_override_level IS NULL OR manual_override_level BETWEEN 0 AND 3
    ),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. Anonymized Peer Playbooks ("What Worked?")
CREATE TABLE IF NOT EXISTS peer_playbooks (
    id UUID PRIMARY KEY,
    cohort_label TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('INVENTORY', 'CASHFLOW', 'PRICING', 'SUPPLIER')),
    title_en TEXT NOT NULL,
    title_hi TEXT NOT NULL,
    summary_en TEXT NOT NULL,
    summary_hi TEXT NOT NULL,
    measured_impact_metric TEXT NOT NULL,
    sample_size INTEGER NOT NULL CHECK (sample_size >= 10),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. Merchant Actions on Peer Playbooks
CREATE TABLE IF NOT EXISTS merchant_peer_actions (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    playbook_id UUID NOT NULL REFERENCES peer_playbooks(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('BOOKMARKED', 'TRIED', 'DISMISSED')),
    outcome_note TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (merchant_id, playbook_id)
);

-- 11. Peer Cohort Metrics (Strictly Aggregated DiD Benchmark Inputs; Never Exposed Individually)
CREATE TABLE IF NOT EXISTS peer_cohort_metrics (
    id UUID PRIMARY KEY,
    peer_hash TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    city TEXT NOT NULL,
    revenue_band TEXT NOT NULL CHECK (revenue_band IN ('SMALL', 'MID_VOLUME', 'LARGE')),
    peer_sharing_opt_in BOOLEAN NOT NULL DEFAULT FALSE,
    baseline_start DATE NOT NULL,
    baseline_end DATE NOT NULL,
    post_start DATE NOT NULL,
    post_end DATE NOT NULL,
    baseline_supplier_per_100 NUMERIC(10, 2) NOT NULL CHECK (baseline_supplier_per_100 >= 0),
    post_supplier_per_100 NUMERIC(10, 2) NOT NULL CHECK (post_supplier_per_100 >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_peer_cohort_match
    ON peer_cohort_metrics (category, city, revenue_band, peer_sharing_opt_in);

-- 12. Immutable Audit Log
CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY,
    merchant_id UUID NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
    actor TEXT NOT NULL CHECK (actor IN ('MERCHANT', 'AGENT', 'SAFETY_GATE', 'SYSTEM')),
    event_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id UUID NULL,
    before_state_json JSONB NULL,
    after_state_json JSONB NULL,
    summary TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_merchant_created
    ON audit_logs (merchant_id, created_at DESC);
