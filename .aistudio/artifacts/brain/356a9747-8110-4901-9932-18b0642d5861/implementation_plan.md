# Paytm Business Pulse — Master Implementation Plan

Paytm Business Pulse is a mobile-first, AI-assisted business management companion for Indian neighborhood merchants. It combines 100% deterministic financial math (Python, Pandas, and PostgreSQL) with plain-language Gemini explanations in English and Hindi, plus a human-approved, safety-gated Supplier Reorder Agent with full undo and auditability.

---

## User Review & Critical Decisions

> [!IMPORTANT]
> **Confirmed Preferences from Discovery**
> All four product and workflow choices below are locked into this plan. Please review the architecture, database entities, API contracts, and 8-stage development sequence below before approving implementation.

- **Confirmed Merchant Persona**: **Neighborhood Kirana & Grocery Store** — Seeded demo data models *Sharma Kirana & General Store* (daily UPI/cash collections, wholesale distributor payouts, fast-moving staples like atta, edible oil, dairy, biscuits, detergents, and realistic festival/weekend demand patterns in INR ₹).
- **Confirmed AI Language Experience**: **English with Optional Hindi Toggle** — Every Gemini-generated insight and reorder rationale supports switching cleanly between English (`en`) and Hindi (`hi`) while preserving exact deterministic INR figures.
- **Confirmed Database Workflow**: **Live Supabase PostgreSQL via `DATABASE_URL`** — FastAPI connects directly to your Supabase PostgreSQL instance using parameterized SQL; automated `pytest` tests run safely against isolated transactions/test fixtures without corrupting demo data.
- **Confirmed Mobile Preview Workflow**: **Expo Go on Physical Phone** — The mobile client uses pure React Native + Expo Router components with `EXPO_PUBLIC_API_BASE_URL` pointing to your FastAPI server (local LAN IP during development, or Google Cloud Run URL after deployment).

> [!NOTE]
> **Environment & Execution Clarity**
> This workspace will house both the **Python FastAPI backend** and the **React Native (Expo) mobile app** cleanly separated into two top-level project folders, with zero Node.js/Express backend code and zero Firebase dependencies. Because Expo Go runs on your phone and FastAPI + Supabase run via Python, every development stage will include plain-English, copy-pasteable commands and verification checklists so you can test each stage step by step.

---

## 1. Overview & Core Concept

- **What It Does**: Gives a busy Kirana store owner a single mobile screen to see true net cashflow ("Money Map"), fix missing cash/expense records ("Smart Gap-Filling"), read plain-language daily business insights in English or Hindi, review AI-drafted supplier reorders protected by a deterministic Safety Gate, approve/edit/cancel/undo orders with full transparency, unlock higher automation confidence gradually ("Trust Ladder"), learn from privacy-safe anonymized merchant strategies ("What Worked?"), and inspect a tamper-evident Audit Log backed by an automated Proof Pack.
- **Target Audience / Persona**: Independent Indian retail merchants (specifically a Neighborhood Kirana & Grocery store owner managing 150–400 daily UPI and cash transactions, weekly distributor credit cycles, and thin working-capital margins).
- **Key Value**: Eliminates silent cashflow leaks and stockouts without asking the merchant to trust a "black-box" AI with money. Every rupee is computed deterministically in Python/Pandas/SQL, Gemini only translates verified numbers into clear English or Hindi guidance, and no supplier order ever executes without explicit merchant approval.

---

## 2. User Experience & Visual Design

### Key User Flows

1. **Morning Pulse (Merchant Dashboard -> Money Map)**
   - Merchant opens the app and lands on the **Pulse Dashboard** showing today's deterministic cash position, 7-day net inflow vs. outflow, low-stock alerts, pending reorder approvals, and the current **Trust Ladder** level.
   - Tapping **Money Map** opens a clear inflow/outflow breakdown (UPI settlements, cash register sales, distributor payouts, rent/utility bills, and projected 7-day working-capital buffer).
2. **Closing Data Blind Spots (Smart Gap-Filling)**
   - When deterministic Pandas checks detect uncategorized UPI transfers, missing daily cash-drawer logs, or unrecorded wholesaler deliveries, a calm inline banner invites the merchant to resolve gaps in 2 taps (confirm suggested category, enter cash total, or dismiss).
   - Submitting a gap immediately recalculates Money Map metrics and writes an audit entry.
3. **Plain-Language Clarity (AI Business Insights + English/Hindi Toggle)**
   - Merchant taps **Insights** and switches freely between **English** and **हिन्दी (Hindi)** using a clean top-bar segmented toggle.
   - Backend computes exact anomalies (e.g., cooking oil margin dip, weekend dairy surge, cash buffer drop) via Pandas, then passes only verified JSON numbers to Gemini to generate a 2–3 sentence explanation and concrete next action—never allowing Gemini to alter figures.
4. **Safe Supplier Reordering (Agent Proposal -> Safety Gate -> Approval / Edit / Cancel / Undo)**
   - The **Supplier Reorder Action Agent** identifies SKUs approaching stockout using deterministic sales velocity and lead time.
   - Before any proposal reaches the merchant, the **Rule-Based Safety Gate** evaluates 6 hard guardrails (working-capital floor, single-order cap, duplicate order check, supplier verification, max quantity multiplier, and Trust Ladder permission).
   - Merchant opens a draft order in a bottom sheet, inspects the Safety Gate checklist and plain-language rationale, optionally edits item quantities or delivery notes, and taps **Approve Order** or **Reject**.
   - After approval, an explicit **Cancel / Undo** action remains available during the confirmation window (and before supplier dispatch), rolling back stock/ledger commitments cleanly and logging the reversal.
5. **Progressive Confidence & Community Learning (Trust Ladder, What Worked?, Audit Log)**
   - **Trust Ladder** shows the merchant's transparent progression across 4 levels (Level 0: Observe Only -> Level 1: Draft Proposals -> Level 2: Batched Review -> Level 3: Pre-Checked Priority Drafts; **every level still enforces explicit merchant approval**).
   - **What Worked?** lets the merchant browse anonymized, peer-controlled strategies from similar Kirana stores (e.g., shifting dairy restocks to Friday evening) and control their own opt-in/opt-out sharing toggle at any time.
   - **Audit Log** provides a filterable, chronological ledger of every calculation snapshot, safety-gate check, approval, edit, cancellation, undo, and privacy toggle.

### Visual Identity & Mobile Ergonomics

- **Aesthetic Direction**: Calm, high-trust Indian fintech utility—crisp, daylight-legible, zero visual clutter, designed for one-handed use behind a busy shop counter.
- **Color Palette (60-30-10 Discipline)**:
  - **60% Dominant Neutral Canvas**: Crisp Cool Off-White (`#F6F8FB`) screen canvas and Pure White (`#FFFFFF`) primary cards.
  - **30% Structural Surfaces & Typography**: Deep Paytm-inspired Midnight Navy (`#0B2545`) for primary text and headers, Slate Neutral (`#475569` / `#64748B`) for secondary labels, and subtle hairline borders (`#E2E8F0`).
  - **10% High-Intent Accent**: Paytm Cyan-Blue (`#00B9F1` / `#0077B6` for accessible contrast on light surfaces) reserved strictly for primary CTAs, active tabs, and interactive toggles.
  - **Semantic States (Never Hue-Only)**: Forest Green (`#15803D`) paired with explicit labels (`Passed`, `Approved`, `Inflow`), Amber (`#B45309`) with (`Needs Review`, `Low Stock`), and Crimson (`#B91C1C`) with (`Blocked`, `Cancelled`, `Outflow`).
- **Typography & Tabular Discipline**:
  - Native system sans-serif stack (`System` / `Plus Jakarta Sans` via Expo Font) with clear two-weight hierarchy (Regular `400` and SemiBold/Bold `600–700`), supporting Devanagari script cleanly for Hindi mode.
  - All INR currency figures (`₹42,850`), stock counts, and percentages use `fontVariant: ['tabular-nums']` so columns align vertically.
- **Zero-Pill Metadata & Anti-Clutter Rules**:
  - Metadata (timestamps, supplier names, SKU units, audit categories) renders as clean unboxed text separated by `·` rather than noisy colored capsule pills.
  - Single-elevation cards separated by whitespace and subtle hairline dividers—no nested "cards within cards" and no thick left accent bars.
- **Touch Targets & Thumb-Zone Ergonomics**:
  - Every tappable control (buttons, tab icons, list rows, quantity steppers, language toggle) enforces a minimum **`44 × 44 pt`** hitbox (`48 pt` height for primary bottom CTAs).
  - Primary 5-tab bottom navigation (`Pulse`, `Money`, `Reorder`, `Peers`, `More/Audit`) sits in the natural lower thumb zone; combined top header + bottom bar stays within the **15% mobile sticky height cap**.
- **Interactive Feedback, Loading & Error States**:
  - Skeleton placeholders during API fetches, pull-to-refresh on all data screens, explicit offline/API-error banners with a **Retry** button, inline validation messages on quantity edits and gap-filling forms, and instant confirmation banners with an **Undo** button after order approval.

---

## 3. Key Product Decisions & Trade-Offs

- **Decision 1: Strict Separation of Deterministic Math vs. Gemini Language Generation**
  - *Chosen Approach*: All KPIs, Money Map totals, cashflow buffers, demand forecasts, reorder quantities, and safety checks are computed strictly by Python, Pandas, and PostgreSQL queries. The backend serializes a frozen JSON payload of verified facts and passes it to **Gemini (`gemini-4-hydrogen`)** via the official `google-genai` Python SDK solely to produce clear English or Hindi narrative explanations. A post-generation validator verifies that any numeric figures returned match the deterministic payload; if Gemini is unavailable or times out, the endpoint returns structured deterministic summaries with a clear fallback notice rather than failing the merchant's workflow.
  - *Why*: Guarantees zero financial hallucinations—a core requirement for merchant trust and hackathon judging.
  - *Alternatives Considered*: Letting an LLM calculate totals or generate SQL dynamically (rejected due to hallucination risk and non-determinism).

- **Decision 2: Rule-Based Safety Gate as a Mandatory Pre-Approval Firewall**
  - *Chosen Approach*: Every supplier reorder proposal generated by the Reorder Agent passes through a pure-Python deterministic Safety Gate that evaluates 6 explicit rules: (1) minimum post-order cash buffer maintained (`>= ₹15,000`), (2) single-order spend cap (`<= ₹25,000`), (3) unit quantity within `2.5x` 14-day average velocity, (4) verified active supplier only, (5) no duplicate pending/approved order for the same SKU within 24 hours, and (6) valid positive quantity and unit cost. Each check produces an auditable pass/warn/block record.
  - *Why*: Makes AI safety tangible, testable via `pytest`, and easy for judges and merchants to inspect.
  - *Alternatives Considered*: Prompt-only safety instructions inside Gemini (rejected because prompt guardrails are probabilistic, not deterministic).

- **Decision 3: Explicit Approval + Edit + Cancel/Undo State Machine**
  - *Chosen Approach*: Reorder actions follow a strict persisted state machine: `DRAFT -> PENDING_APPROVAL -> APPROVED -> (CANCELLED | UNDONE | DISPATCHED)` plus `REJECTED` and `BLOCKED_BY_SAFETY_GATE`. Approving an order opens a deterministic undo window (e.g., 15 minutes / while status is `APPROVED` and not yet `DISPATCHED`), allowing one-tap **Undo** (restoring the draft to `PENDING_APPROVAL` and reversing reserved working capital) or **Cancel** (permanently closing the order and releasing reserved cash). Every state transition atomically inserts a row into `audit_logs`.
  - *Why*: Builds merchant confidence—mistakes are always reversible before money leaves the business.

- **Decision 4: Supabase PostgreSQL with Parameterized SQL & Transaction-Safe `pytest`**
  - *Chosen Approach*: Use SQLAlchemy Core / `psycopg` with strict parameterized SQL queries against Supabase PostgreSQL (`DATABASE_URL`), backed by idempotent SQL migration and Kirana seed scripts. Automated `pytest` Proof Pack tests execute inside isolated database transactions or dedicated test schemas so running tests never corrupts the hackathon demo dataset.
  - *Why*: Production-grade relational integrity, zero SQL injection risk, clean Cloud Run portability, and beginner-friendly setup.

- **Decision 5: Privacy-First Peer-Controlled "What Worked?"**
  - *Chosen Approach*: Peer playbooks store only anonymized, k-aggregated cohort metrics (e.g., "Bengaluru Kirana Stores · 12 merchants") with zero store names, phone numbers, or raw rupee ledgers exposed. Each merchant has an explicit `peer_sharing_opt_in` control (with opt-out/revoke immediately logged in `audit_logs`) and can bookmark or mark a peer tactic as "Tried" without leaking private data.
  - *Why*: Respects merchant commercial privacy while delivering practical neighborhood retail benchmarks.

---

## 4. Technical Architecture & Data Strategy *(Technical Reference)*

### System Architecture Diagram

```text
┌──────────────────────────────────────────────────────────────────────┐
│              MOBILE CLIENT (React Native + Expo Router)              │
│   Env: EXPO_PUBLIC_API_BASE_URL ONLY  (No Gemini or DB credentials)  │
│                                                                      │
│  ┌───────────┐ ┌───────────┐ ┌───────────────┐ ┌────────┐ ┌───────┐ │
│  │   Pulse   │ │ Money Map │ │ Reorder Agent │ │ Peers  │ │ Audit │ │
│  │ Dashboard │ │ & Gaps    │ │ & Approval UI │ │ & Trust│ │  Log  │ │
│  └─────┬─────┘ └─────┬─────┘ └───────┬───────┘ └───┬────┘ └───┬───┘ │
│        └─────────────┴───────────────┴─────────────┴──────────┘     │
│                               │ Typed HTTP Client (JSON over HTTPS) │
└───────────────────────────────┼──────────────────────────────────────┘
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│           BACKEND API (Python 3.11+ · FastAPI · Cloud Run)           │
│               Env: DATABASE_URL, GEMINI_API_KEY                      │
│                                                                      │
│  ┌────────────────────────────────────────────────────────────────┐  │
│  │  FastAPI Routers & Pydantic v2 Input/Output Validation Layer   │  │
│  └───────────────┬───────────────────────────────┬────────────────┘  │
│                  ▼                               ▼                   │
│  ┌───────────────────────────────┐  ┌─────────────────────────────┐  │
│  │  Deterministic Analytics &    │  │  Gemini Language Service    │  │
│  │  Agent Core (Pandas + Python) │  │  (google-genai SDK)         │  │
│  │  • Money Map Engine           │  │  • Model: gemini-4-hydrogen │  │
│  │  • Gap Detector & Resolver    ├─►│  • EN / HI Explanations ONLY│  │
│  │  • Velocity & Reorder Planner │  │  • Strict Numeric Integrity │  │
│  │  • 6-Rule Safety Gate         │  │    Guard (Zero Math by AI)  │  │
│  │  • Approval/Edit/Cancel/Undo  │  └──────────────┬──────────────┘  │
│  │  • Trust Ladder & Peer Engine │                 │ HTTPS           │
│  │  • Immutable Audit Logger     │                 ▼                 │
│  └───────────────┬───────────────┘   ┌────────────────────────────┐  │
│                  │ Parameterized SQL │   Google Gemini API        │  │
└──────────────────┼───────────────────┴────────────────────────────┘  │
                   ▼                                                   │
┌──────────────────────────────────────────────────────────────────────┐
│                   DATABASE (Supabase PostgreSQL)                     │
│  merchants · transactions · data_gaps · inventory_items · suppliers  │
│  reorder_proposals · safety_gate_checks · trust_ladder_states        │
│  peer_playbooks · merchant_peer_controls · audit_logs                │
└──────────────────────────────────────────────────────────────────────┘
```

### Module Dependency Graph (All 10 Product Modules)

```text
                    ┌─────────────────────────┐
                    │ 10. Proof Pack & pytest │  (Verifies Modules 1–9)
                    └────────────┬────────────┘
                                 │ tests all layers
     ┌───────────────────────────┼───────────────────────────┐
     ▼                           ▼                           ▼
┌────────────────┐     ┌──────────────────┐       ┌──────────────────┐
│ 1. Merchant    │◄────│ 2. Money Map     │◄──────│ 3. Smart         │
│    Dashboard   │     │ (Pandas/SQL Math)│       │    Gap-Filling   │
└───────┬────────┘     └────────┬─────────┘       └────────┬─────────┘
        │                       │                          │
        │ reads verified facts  ▼                          │ logs fixes
        │              ┌──────────────────┐                │
        ├─────────────►│ 4. AI Business   │                │
        │              │    Insights      │                │
        │              │ (Gemini EN / HI) │                │
        │              └──────────────────┘                │
        │                                                  │
        │              ┌──────────────────┐                │
        ├─────────────►│ 5. Supplier      │                │
        │              │    Reorder Agent │                │
        │              │ (+ Safety Gate)  │                │
        │              └────────┬─────────┘                │
        │                       │ produces proposals       │
        │                       ▼                          │
        │              ┌──────────────────┐                │
        ├─────────────►│ 6. Merchant      │                │
        │              │    Approval, Edit│                │
        │              │    Cancel & Undo │                │
        │              └────────┬─────────┘                │
        │                       │ updates score/trust      │
        │                       ▼                          │
        │              ┌──────────────────┐                │
        ├─────────────►│ 7. Trust Ladder  │                │
        │              └────────┬─────────┘                │
        │                       │                          │
        │              ┌──────────────────┐                │
        ├─────────────►│ 8. Peer "What    │                │
        │              │    Worked?"      │                │
        │              └────────┬─────────┘                │
        │                       │                          │
        └───────────────────────┴──────────────────────────┴──────────►
                                                            ┌────────────────┐
                                                            │ 9. Audit Log   │
                                                            │ (Immutable)    │
                                                            └────────────────┘
```

### Database Entities (Supabase PostgreSQL)

All tables use `UUID` primary keys, `TIMESTAMPTZ` UTC timestamps, `NUMERIC(12, 2)` for exact INR currency (never floating-point money), and strict foreign keys with `CHECK` constraints.

| Entity (Table) | Purpose | Key Columns & Constraints |
| :--- | :--- | :--- |
| `merchants` | Store profile, safety caps, language preference, peer opt-in | `id (UUID PK)`, `store_name`, `owner_name`, `category` (`kirana_grocery`), `city`, `preferred_language` (`en` \| `hi`), `min_cash_buffer_inr (NUMERIC)`, `max_single_order_inr (NUMERIC)`, `peer_sharing_opt_in (BOOLEAN)`, `created_at` |
| `transactions` | Seeded & gap-filled inflows/outflows (UPI, Cash, Supplier, Expense) | `id (UUID PK)`, `merchant_id (FK)`, `occurred_at`, `direction` (`INFLOW` \| `OUTFLOW`), `channel` (`UPI` \| `CASH` \| `BANK_TRANSFER`), `category` (`SALES`, `SUPPLIER_PAYOUT`, `RENT`, `UTILITY`, `UNCAT`), `amount_inr (NUMERIC > 0)`, `counterparty`, `is_verified (BOOLEAN)`, `source` (`SEEDED` \| `GAP_FILLED` \| `REORDER_RESERVE`) |
| `data_gaps` | Missing or ambiguous records detected by Smart Gap-Filling | `id (UUID PK)`, `merchant_id (FK)`, `gap_type` (`MISSING_CASH_CLOSE` \| `UNCATEGORIZED_TXN` \| `MISSING_COST_BASIS`), `reference_date`, `transaction_id (FK nullable)`, `suggested_category`, `suggested_amount_inr`, `prompt_summary`, `status` (`OPEN` \| `RESOLVED` \| `DISMISSED`), `resolved_at` |
| `suppliers` | Verified neighborhood Kirana distributors | `id (UUID PK)`, `merchant_id (FK)`, `name`, `category`, `lead_time_days (INT)`, `is_verified (BOOLEAN)`, `phone_masked`, `payment_terms` |
| `inventory_items` | Kirana SKUs, current stock, reorder thresholds, unit costs | `id (UUID PK)`, `merchant_id (FK)`, `supplier_id (FK)`, `sku_code`, `name`, `unit_label` (`10kg bag`, `1L pouch`, etc.), `current_stock (INT >= 0)`, `reorder_point (INT)`, `unit_cost_inr (NUMERIC)`, `selling_price_inr (NUMERIC)`, `avg_daily_sales (NUMERIC)` |
| `reorder_proposals` | Agent-generated supplier order drafts & approval lifecycle | `id (UUID PK)`, `merchant_id (FK)`, `supplier_id (FK)`, `inventory_item_id (FK)`, `recommended_qty (INT > 0)`, `approved_qty (INT nullable)`, `unit_cost_inr (NUMERIC)`, `total_cost_inr (NUMERIC)`, `status` (`PENDING_APPROVAL` \| `BLOCKED_BY_SAFETY_GATE` \| `APPROVED` \| `REJECTED` \| `CANCELLED` \| `UNDONE` \| `DISPATCHED`), `safety_status` (`PASS` \| `WARN` \| `BLOCK`), `deterministic_reason_json (JSONB)`, `ai_explanation_en (TEXT)`, `ai_explanation_hi (TEXT)`, `merchant_notes (TEXT)`, `undo_deadline_at (TIMESTAMPTZ)`, `approved_at`, `created_at`, `updated_at` |
| `safety_gate_checks` | Rule-by-rule deterministic evaluation linked to each proposal | `id (UUID PK)`, `proposal_id (FK)`, `rule_code` (`CASH_BUFFER`, `ORDER_CAP`, `VELOCITY_MULTIPLIER`, `VERIFIED_SUPPLIER`, `DUPLICATE_ORDER`, `VALID_QTY`), `outcome` (`PASS` \| `WARN` \| `BLOCK`), `threshold_value`, `actual_value`, `explanation_text`, `checked_at` |
| `trust_ladder_states` | Merchant's progressive trust tier and deterministic criteria | `id (UUID PK)`, `merchant_id (FK UNIQUE)`, `current_level (INT 0..3)`, `approved_orders_count (INT)`, `edited_orders_count (INT)`, `undone_orders_count (INT)`, `gaps_resolved_count (INT)`, `safety_blocks_respected (INT)`, `manual_override_level (INT nullable)`, `updated_at` |
| `peer_playbooks` | Anonymized, aggregated Kirana strategies ("What Worked?") | `id (UUID PK)`, `cohort_label` (`Bengaluru Kirana · 18 stores`), `category` (`INVENTORY` \| `CASHFLOW` \| `PRICING` \| `SUPPLIER`), `title_en`, `title_hi`, `summary_en`, `summary_hi`, `measured_impact_metric`, `sample_size (INT >= 10)`, `is_active (BOOLEAN)` |
| `merchant_peer_actions` | Merchant's personal bookmarks, "Tried" flags, and feedback on peer cards | `id (UUID PK)`, `merchant_id (FK)`, `playbook_id (FK)`, `status` (`BOOKMARKED` \| `TRIED` \| `DISMISSED`), `outcome_note`, `updated_at` |
| `audit_logs` | Append-only chronological record of all system & merchant actions | `id (UUID PK)`, `merchant_id (FK)`, `actor` (`MERCHANT` \| `AGENT` \| `SAFETY_GATE` \| `SYSTEM`), `event_type`, `entity_type`, `entity_id (UUID nullable)`, `before_state_json (JSONB)`, `after_state_json (JSONB)`, `summary`, `created_at` |

### REST API Contracts (FastAPI)

All endpoints are versioned under `/api/v1`, validate inputs with Pydantic v2, accept `?merchant_id=<uuid>` (defaulting to the seeded Kirana demo store for frictionless hackathon demos), and return a uniform error envelope `{ "error_code": "...", "message": "...", "details": [...] }` on 4xx/5xx responses.

| Module | Method & Path | Request Payload / Query | Response Contract (Deterministic + Optional Gemini Narrative) |
| :--- | :--- | :--- | :--- |
| **Health** | `GET /api/v1/health` | — | `{ status, db_connected, gemini_configured, server_time_utc }` |
| **1. Dashboard** | `GET /api/v1/dashboard` | `?lang=en\|hi` | `{ merchant, cash_balance_inr, today_inflow_inr, today_outflow_inr, net_7d_inr, open_gaps_count, pending_reorders_count, low_stock_count, trust_level, headline_insight }` |
| **2. Money Map** | `GET /api/v1/money-map` | `?window_days=7\|14\|30` | `{ window_days, opening_balance_inr, total_inflow_inr, total_outflow_inr, net_cashflow_inr, reserved_for_orders_inr, available_buffer_inr, min_buffer_target_inr, inflow_by_channel[], outflow_by_category[], daily_series[] }` |
| **3. Gap-Filling** | `GET /api/v1/gaps` | `?status=OPEN\|ALL` | `{ open_count, estimated_untracked_inr, gaps: [{ id, gap_type, reference_date, suggested_category, suggested_amount_inr, prompt_summary, status }] }` |
| **3. Gap-Filling** | `POST /api/v1/gaps/{gap_id}/resolve` | `{ action: "RESOLVE"\|"DISMISS", category?, amount_inr?, direction?, notes? }` | `{ gap, created_or_updated_transaction, updated_money_map_summary, audit_log_id }` |
| **4. AI Insights** | `POST /api/v1/insights/generate` | `{ language: "en"\|"hi", focus?: "CASHFLOW"\|"INVENTORY"\|"OVERALL" }` | `{ language, generated_at, deterministic_facts_json, narrative_summary, action_bullets[], numeric_verification_passed, fallback_used }` |
| **5. Reorder Agent** | `POST /api/v1/reorders/generate` | `{ include_blocked?: boolean }` | `{ generated_count, proposals: [{ id, item_name, supplier_name, current_stock, days_of_cover, recommended_qty, total_cost_inr, safety_status, safety_checks[], status }] }` |
| **5 & 6. Reorders** | `GET /api/v1/reorders` | `?status=ALL\|PENDING_APPROVAL\|APPROVED\|...` | `{ proposals: [...] }` (each includes deterministic facts, `safety_checks[]`, `ai_explanation_en`, `ai_explanation_hi`, `can_undo`, `undo_deadline_at`) |
| **6. Approval/Edit** | `PATCH /api/v1/reorders/{id}/edit` | `{ approved_qty: int, merchant_notes?: str }` | Re-runs Safety Gate deterministically on edited quantity! Returns `{ proposal, safety_checks[], audit_log_id }` |
| **6. Approval** | `POST /api/v1/reorders/{id}/approve` | `{ approved_qty?: int, merchant_notes?: str, explicit_confirm: true }` | Rejects if Safety Gate is `BLOCK` or `explicit_confirm != true`. Reserves cash, sets `undo_deadline_at`, returns `{ proposal, audit_log_id }` |
| **6. Reject** | `POST /api/v1/reorders/{id}/reject` | `{ reason?: str }` | Moves `PENDING_APPROVAL -> REJECTED`, logs audit entry, returns `{ proposal, audit_log_id }` |
| **6. Cancel/Undo** | `POST /api/v1/reorders/{id}/undo` | `{ reason?: str }` | Valid while `APPROVED` & before `undo_deadline_at`. Reverts cash reservation, restores `PENDING_APPROVAL` (or marks `UNDONE`), returns `{ proposal, audit_log_id }` |
| **6. Cancel/Undo** | `POST /api/v1/reorders/{id}/cancel` | `{ reason?: str }` | Valid while `APPROVED` & not `DISPATCHED`. Permanently cancels order, releases cash reservation, returns `{ proposal, audit_log_id }` |
| **7. Trust Ladder** | `GET /api/v1/trust-ladder` | — | `{ current_level, levels_catalog[0..3], metrics, next_level_requirements[], manual_override_level }` |
| **7. Trust Ladder** | `PATCH /api/v1/trust-ladder/level` | `{ target_level: 0\|1\|2\|3 }` | Allows merchant to step down (or cap) automation level at any time; enforces explicit approval invariant; logs audit event |
| **8. Peer Insights** | `GET /api/v1/peers/what-worked` | `?lang=en\|hi&category=ALL\|...` | `{ peer_sharing_opt_in, privacy_guarantee_text, playbooks: [{ id, cohort_label, title, summary, measured_impact_metric, sample_size, merchant_status }] }` |
| **8. Peer Controls** | `PATCH /api/v1/peers/privacy` | `{ peer_sharing_opt_in: bool }` | Updates merchant sharing opt-in/opt-out and records audit log entry |
| **8. Peer Actions** | `POST /api/v1/peers/what-worked/{id}/action` | `{ status: "BOOKMARKED"\|"TRIED"\|"DISMISSED", outcome_note?: str }` | Persists merchant peer feedback and logs audit entry |
| **9. Audit Log** | `GET /api/v1/audit-logs` | `?actor=ALL\|...&event_type=...&limit=50` | `{ total_count, logs: [{ id, actor, event_type, entity_type, summary, before_state_json, after_state_json, created_at }] }` |
| **10. Proof Pack** | `GET /api/v1/proof-pack/summary` | — | Returns deterministic invariant status snapshot (math reproducibility, safety gate rules, zero-AI-math compliance, audit completeness) for demo inspection |

### Interactive Component & State Mapping

- **Global Language & API Context (Mobile)**: Stores selected language (`en` | `hi`), active base URL from `EXPO_PUBLIC_API_BASE_URL`, and provides typed fetch hooks with automatic loading, error, and pull-to-refresh states.
- **Dashboard & Money Map Views**: Pull deterministic metrics from `/dashboard` and `/money-map`; timeframe segmented toggle (`7D` / `14D` / `30D`) re-queries backend Pandas aggregations without client-side financial guesswork.
- **Smart Gap-Filling Sheet**: Opens an interactive resolution sheet per gap with pre-filled deterministic suggestions, input validation (`amount > 0`, required category), optimistic loading spinner, and automatic refresh of Dashboard + Money Map totals upon save.
- **Reorder Approval & Edit Modal**: Shows item velocity math, full 6-rule Safety Gate breakdown, English/Hindi AI rationale, quantity stepper (`-` / `+`) that triggers live `PATCH /edit` Safety Gate re-evaluation before enabling **Approve Order**, plus post-approval **Undo** and **Cancel** buttons with countdown visibility.
- **Trust Ladder, Peer Controls & Audit Log Views**: Live interactive toggles (step-down Trust Ladder cap, opt-in/opt-out peer data sharing, bookmark/tried actions, audit actor filters) backed immediately by PostgreSQL persistence and audit entries.

---

## 5. Staged Development Sequence

We will build and verify **Paytm Business Pulse** in **8 small, testable stages**. Before every stage, I will list the exact files to be created or modified; after every stage, I will provide plain-English commands and a verification checklist.

1. **Stage 1 — Backend Foundation, Supabase PostgreSQL Schema & Kirana Seed Data**
   - Set up the Python FastAPI project structure, `.env.example` (`DATABASE_URL`, `GEMINI_API_KEY`), PostgreSQL connection layer, SQL schema migrations for all 11 tables, idempotent *Sharma Kirana & General Store* seed script, and `/api/v1/health`.
   - *Verify*: Run seed script against Supabase PostgreSQL and confirm `/api/v1/health` returns `db_connected: true`.

2. **Stage 2 — Deterministic Money Map, Dashboard & Smart Gap-Filling Engine (Pandas + SQL)**
   - Implement Pandas-based cashflow, channel breakdown, working-capital buffer, and anomaly/gap detection services, plus `/dashboard`, `/money-map`, `/gaps`, and `/gaps/{id}/resolve` with automatic audit logging.
   - *Verify*: Hit endpoints via FastAPI Swagger docs (`/docs`), resolve a missing cash-close gap, and observe deterministic Money Map totals and `audit_logs` update immediately.

3. **Stage 3 — Gemini Language Service & AI Business Insights (English + Hindi)**
   - Integrate the official `google-genai` Python SDK (`gemini-4-hydrogen`) exclusively in the backend with strict numeric-integrity verification, English/Hindi prompt templates, safe fallback handling, and `/insights/generate`.
   - *Verify*: Generate insights in both `en` and `hi` via `/docs` and confirm every ₹ figure matches deterministic Pandas output.

4. **Stage 4 — Supplier Reorder Agent, 6-Rule Safety Gate, Approval/Edit/Cancel/Undo & Audit Log**
   - Build deterministic stockout forecasting, the 6-rule Safety Gate engine, proposal generation, quantity editing (with live Safety Gate re-check), explicit approval, rejection, time-bounded undo, cancellation, and `/audit-logs`.
   - *Verify*: Trigger a safe proposal and an over-budget blocked proposal; edit, approve, undo, and cancel via `/docs`; inspect the full immutable Audit Log trail.

5. **Stage 5 — Trust Ladder & Peer-Controlled "What Worked?" Backend Modules**
   - Implement deterministic Trust Ladder progression + merchant step-down control, anonymized Kirana peer playbooks, opt-in/opt-out privacy controls, and `/proof-pack/summary`.
   - *Verify*: Toggle peer sharing opt-out, mark a playbook as Tried, verify Trust Ladder metrics recalculate, and confirm audit entries exist for each change.

6. **Stage 6 — Automated Proof Pack (`pytest` Suite)**
   - Write comprehensive `pytest` unit and API integration tests proving: (a) deterministic Money Map math accuracy, (b) Gemini zero-math/numeric-integrity guard, (c) all 6 Safety Gate rules (including blocking unsafe orders), (d) Approval/Edit/Cancel/Undo state machine & cash-reservation rollback, (e) Peer privacy controls, and (f) Audit Log completeness.
   - *Verify*: Run `pytest -v` and confirm 100% pass rate with a clean Proof Pack report.

7. **Stage 7 — React Native (Expo Router) Mobile App: Core Navigation, Dashboard, Money Map, Gaps & Insights**
   - Initialize the TypeScript Expo Router mobile app (`EXPO_PUBLIC_API_BASE_URL` only), typed API client, design system tokens, bottom tab navigation, English/Hindi toggle, Pulse Dashboard, Money Map charts/breakdowns, Smart Gap-Filling modal, and AI Business Insights screen.
   - *Verify*: Scan QR code in **Expo Go** on your phone, connect to FastAPI, toggle English/Hindi insights, and resolve a gap live on mobile.

8. **Stage 8 — Mobile Reorder Agent, Approval/Undo, Trust Ladder, Peers, Audit Log & Cloud Run Deployment Pack**
   - Build mobile screens for Supplier Reorder Agent, Safety Gate checklist, Approval/Edit/Cancel/Undo bottom sheet, Trust Ladder controls, Peer "What Worked?" with privacy switch, and Audit Log viewer. Add production `Dockerfile` and step-by-step Google Cloud Run deployment commands for the FastAPI backend.
   - *Verify*: Complete an end-to-end hackathon demo walkthrough on Expo Go (Gap-Fill -> Hindi/English Insight -> Reorder Edit & Approve -> Undo -> Audit Log) and verify Docker/Cloud Run readiness.
