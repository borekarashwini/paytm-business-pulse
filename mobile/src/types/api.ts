/**
 * Strict TypeScript contracts matching the Paytm Business Pulse FastAPI Pydantic v2 schemas.
 * Decimal values serialized from FastAPI may arrive as numeric strings or numbers; DecimalValue handles both.
 */

export type DecimalValue = string | number;
export type LanguageCode = "en" | "hi";

// ---------------------------------------------------------------------------
// Health
// ---------------------------------------------------------------------------

export interface HealthResponse {
  status: string;
  service: string;
  environment?: string;
  version?: string;
  timestamp_utc?: string;
}

// ---------------------------------------------------------------------------
// Merchant
// ---------------------------------------------------------------------------

export interface MerchantProfile {
  id: string;
  store_name: string;
  owner_name: string;
  category: string;
  city: string;
  preferred_language: LanguageCode;
  min_cash_buffer_inr: DecimalValue;
  max_single_order_inr: DecimalValue;
  peer_sharing_opt_in: boolean;
  created_at: string;
}

// ---------------------------------------------------------------------------
// Money Map & Smart Gap-Filling
// ---------------------------------------------------------------------------

export interface SourceConfidenceBucket {
  source_classification: string;
  confidence_level: string;
  record_count: number;
  total_amount_inr: DecimalValue;
}

export interface ActualVsEstimateBreakdown {
  confirmed_actual_collections_inr: DecimalValue;
  merchant_estimate_collections_inr: DecimalValue;
  confirmed_actual_expenses_inr: DecimalValue;
  merchant_estimate_or_incomplete_expenses_inr: DecimalValue;
  actual_records_count: number;
  merchant_estimate_records_count: number;
  incomplete_or_unverified_records_count: number;
}

export interface RefundsAndReversalsBreakdown {
  customer_refunds_reversals_inr: DecimalValue;
  supplier_refunds_reversals_inr: DecimalValue;
  operating_expense_reversals_inr: DecimalValue;
  refund_reversal_count: number;
}

export interface PeriodFinancialSummary {
  period_label: string;
  period_start: string;
  period_end: string;
  total_collections_inr: DecimalValue;
  paytm_upi_collections_inr: DecimalValue;
  other_upi_collections_inr: DecimalValue;
  cash_collections_inr: DecimalValue | null;
  cash_entry_missing: boolean;
  cash_missing_days_count: number;
  supplier_expenditure_inr: DecimalValue;
  operating_expenses_inr: DecimalValue;
  uncategorized_outflows_inr: DecimalValue;
  net_cash_movement_inr: DecimalValue;
  transaction_count: number;
}

export interface WeekOverWeekMetric {
  current_7d_inr: DecimalValue;
  previous_7d_inr: DecimalValue;
  delta_inr: DecimalValue;
  pct_change: DecimalValue | null;
}

export interface WeekOverWeekComparison {
  current_week_start: string;
  current_week_end: string;
  previous_week_start: string;
  previous_week_end: string;
  total_collections: WeekOverWeekMetric;
  paytm_upi_collections: WeekOverWeekMetric;
  other_upi_collections: WeekOverWeekMetric;
  cash_collections: WeekOverWeekMetric;
  supplier_expenditure: WeekOverWeekMetric;
  operating_expenses: WeekOverWeekMetric;
  net_cash_movement: WeekOverWeekMetric;
}

export interface UnexplainedCashGapItem {
  missing_date: string;
  upi_collections_on_day_inr: DecimalValue;
  estimated_typical_cash_inr: DecimalValue;
  cash_assumed_zero: false;
  source_classification: string;
  confidence_level: string;
  explanation: string;
}

export interface UnexplainedCashGapSummary {
  missing_cash_days_count: number;
  estimated_unreported_cash_inr: DecimalValue;
  incomplete_expense_count: number;
  incomplete_expense_inr: DecimalValue;
  uncategorized_outflow_count: number;
  uncategorized_outflow_inr: DecimalValue;
  missing_cash_days: UnexplainedCashGapItem[];
}

export interface DataCoverageMetrics {
  total_operating_days: number;
  days_with_cash_logged: number;
  missing_cash_days: number;
  cash_day_coverage_pct: DecimalValue;
  total_non_transfer_transactions: number;
  categorized_transactions: number;
  uncategorized_transactions: number;
  categorized_coverage_pct: DecimalValue;
  total_expense_records: number;
  complete_expense_records: number;
  incomplete_expense_records: number;
  expense_completeness_pct: DecimalValue;
  overall_data_coverage_pct: DecimalValue;
  open_gaps_count: number;
  resolved_gaps_count: number;
  cash_weight_pct?: DecimalValue;
  categorized_weight_pct?: DecimalValue;
  expense_weight_pct?: DecimalValue;
  formula_explanation?: string;
}

export interface MoneyMapResponse {
  merchant_id: string;
  store_name: string;
  window_days: number;
  window_start: string;
  window_end: string;
  computed_at_utc: string;
  calculation_engine: string;
  is_seeded_demo_data?: boolean;
  demo_data_label?: string | null;
  total_collections_inr: DecimalValue;
  paytm_upi_collections_inr: DecimalValue;
  other_upi_collections_inr: DecimalValue;
  cash_collections_inr: DecimalValue;
  paytm_upi_share_pct?: DecimalValue | null;
  other_upi_share_pct?: DecimalValue | null;
  cash_share_pct?: DecimalValue | null;
  supplier_expenditure_inr: DecimalValue;
  operating_expenses_inr: DecimalValue;
  uncategorized_outflows_inr: DecimalValue;
  net_cash_movement_inr: DecimalValue;
  supplier_expenditure_pct_of_collections: DecimalValue | null;
  supplier_spend_per_100_inr: DecimalValue | null;
  excluded_internal_transfers_inr: DecimalValue;
  excluded_internal_transfers_count: number;
  duplicates_prevented_count: number;
  refunds_and_reversals: RefundsAndReversalsBreakdown;
  actual_vs_estimate: ActualVsEstimateBreakdown;
  source_confidence_breakdown: SourceConfidenceBucket[];
  week_over_week: WeekOverWeekComparison;
  daily_summaries: PeriodFinancialSummary[];
  weekly_summaries: PeriodFinancialSummary[];
  monthly_summaries: PeriodFinancialSummary[];
  unexplained_cash_gaps: UnexplainedCashGapSummary;
  data_coverage: DataCoverageMetrics;
}

export interface GapQuestionItem {
  id: string;
  gap_type: "MISSING_CASH_CLOSE" | "INCOMPLETE_EXPENSE" | "UNCATEGORIZED_TXN" | "MISSING_COST_BASIS" | string;
  reference_date: string;
  transaction_id: string | null;
  suggested_direction: string;
  suggested_channel: string;
  suggested_category: string;
  suggested_amount_inr: DecimalValue;
  prompt_summary: string;
  question_text: string;
  suggested_options: string[];
  source_classification: string;
  confidence_level: string;
  status: "OPEN" | "RESOLVED" | "DISMISSED" | string;
  resolved_at: string | null;
  merchant_response?: Record<string, unknown> | null;
}

export interface GapListResponse {
  merchant_id: string;
  open_count: number;
  resolved_count: number;
  dismissed_count: number;
  estimated_unreported_cash_inr: DecimalValue;
  missing_cash_days_count?: number;
  incomplete_expense_count?: number;
  incomplete_expense_inr?: DecimalValue;
  uncategorized_outflow_count?: number;
  uncategorized_outflow_inr?: DecimalValue;
  actual_vs_estimate?: ActualVsEstimateBreakdown | null;
  gaps: GapQuestionItem[];
  data_coverage: DataCoverageMetrics;
}

export interface GapResponsePayload {
  action: "CONFIRM_ACTUAL" | "RECORD_ESTIMATE" | "CATEGORIZE" | "COMPLETE_EXPENSE" | "DISMISS";
  amount_inr?: number;
  category?: string;
  counterparty?: string;
  notes?: string;
}

export interface GapResolutionResponse {
  gap: GapQuestionItem;
  data_coverage_before: DataCoverageMetrics;
  data_coverage_after: DataCoverageMetrics;
  updated_net_cash_movement_inr: DecimalValue;
  updated_total_collections_inr: DecimalValue;
  updated_supplier_expenditure_inr?: DecimalValue | null;
  updated_operating_expenses_inr?: DecimalValue | null;
  updated_supplier_spend_per_100_inr?: DecimalValue | null;
  audit_log_id: string;
}

// ---------------------------------------------------------------------------
// Statistics & Peer-Controlled "What Worked?"
// ---------------------------------------------------------------------------

export interface AnomalyItem {
  tx_date: string;
  weekday_name: string;
  metric_name: "DAILY_COLLECTIONS" | "DAILY_SUPPLIER_SPEND";
  direction: "SPIKE" | "DROP";
  severity: "MODERATE" | "HIGH";
  observed_inr: DecimalValue;
  baseline_median_inr: DecimalValue;
  baseline_mad_inr: DecimalValue;
  modified_z_score: DecimalValue;
  baseline_scope: string;
  explanation: string;
}

export interface SupplierConcentrationItem {
  supplier_name: string;
  total_spend_inr: DecimalValue;
  share_of_supplier_spend_pct: DecimalValue;
  payment_count: number;
}

export interface SupplierSpendingTrendSummary {
  weeks_analyzed: number;
  latest_week_supplier_per_100_inr: DecimalValue | null;
  earliest_week_supplier_per_100_inr: DecimalValue | null;
  slope_per_week_inr_per_100: DecimalValue | null;
  trend_direction: "INCREASING" | "DECREASING" | "STABLE" | "INSUFFICIENT_DATA";
  top_suppliers: SupplierConcentrationItem[];
}

export interface StatisticalAnalysisResponse {
  merchant_id: string;
  store_name: string;
  window_days: number;
  window_start: string;
  window_end: string;
  computed_at_utc: string;
  anomalies: AnomalyItem[];
  supplier_trends: SupplierSpendingTrendSummary;
}

export interface WhatWorkedDiDResponse {
  merchant_id: string;
  store_name: string;
  computed_at_utc: string;
  calculation_engine?: string;
  is_seeded_demo_data?: boolean;
  demo_data_label?: string | null;
  merchant_baseline_supplier_per_100: DecimalValue | null;
  merchant_post_supplier_per_100: DecimalValue | null;
  merchant_change_per_100: DecimalValue | null;
  peer_baseline_supplier_per_100: DecimalValue | null;
  peer_post_supplier_per_100: DecimalValue | null;
  peer_group_change_per_100: DecimalValue | null;
  peer_change_std_dev?: DecimalValue | null;
  estimated_did_effect_per_100: DecimalValue | null;
  confidence_interval: {
    confidence_level_pct: DecimalValue;
    lower_bound_per_100: DecimalValue | null;
    upper_bound_per_100: DecimalValue | null;
    standard_error: DecimalValue | null;
    t_critical?: DecimalValue | null;
    t_statistic?: DecimalValue | null;
  };
  confidence_classification: "HIGH" | "MODERATE" | "LOW" | "INSUFFICIENT";
  causal_improvement_established: boolean;
  verdict_message: string;
  plain_language_verdict?: string;
  insufficiency_reasons?: string[];
  data_coverage?: DataCoverageMetrics | null;
  sample_size: {
    eligible_peer_count: number;
    min_peers_required: number;
    peer_sample_sufficient: boolean;
    merchant_baseline_days: number;
    merchant_post_days: number;
    min_period_days_required?: number;
    merchant_period_sufficient?: boolean;
    all_sample_checks_passed: boolean;
  };
  methodology: {
    methodology_name: string;
    outcome_metric: string;
    baseline_start: string;
    baseline_end: string;
    post_start: string;
    post_end: string;
    matching_category: string;
    matching_city: string;
    matching_revenue_band: string;
    min_peers_required?: number;
    min_period_days_required?: number;
    excluded_non_consented_peers_count: number;
    excluded_mismatched_cohort_peers_count?: number;
  };
  limitations: string[];
}

export interface PlantedEffectValidationResult {
  scenario_name: string;
  planted_effect_per_100: DecimalValue;
  estimated_did_effect_per_100: DecimalValue | null;
  ci_lower_95: DecimalValue | null;
  ci_upper_95: DecimalValue | null;
  planted_effect_within_ci: boolean;
  causal_improvement_established: boolean;
  passed: boolean;
}

export interface PlaceboValidationResult {
  scenario_name: string;
  true_effect_per_100: DecimalValue;
  estimated_did_effect_per_100: DecimalValue | null;
  ci_lower_95: DecimalValue | null;
  ci_upper_95: DecimalValue | null;
  causal_improvement_established: boolean;
  verdict_message: string;
  passed: boolean;
}

export interface StatisticalValidationSuiteResponse {
  executed_at_utc: string;
  planted_effect_check: PlantedEffectValidationResult;
  placebo_check: PlaceboValidationResult;
  all_checks_passed: boolean;
}

// ---------------------------------------------------------------------------
// Gemini AI Language Layer Responses
// ---------------------------------------------------------------------------

export interface VerifiedFigure {
  label: string;
  value: string;
  source_classification: string;
  confidence_level: string;
}

export interface DataCoverageStatusSummary {
  overall_data_coverage_pct: DecimalValue;
  cash_day_coverage_pct: DecimalValue;
  missing_cash_days: number;
  open_gaps_count: number;
  status_label: "COMPLETE" | "PARTIAL_WITH_GAPS" | "INSUFFICIENT_DATA";
  uncertainty_notice: string;
}

export interface StructuredRecommendation {
  title: string;
  explanation: string;
  supporting_verified_figures: VerifiedFigure[];
  recommendation: string;
  potential_benefit: string;
  relevant_limitations: string[];
  data_coverage_status: DataCoverageStatusSummary;
}

export interface BusinessInsightResponse {
  merchant_id: string;
  language: LanguageCode;
  focus: string;
  generated_at_utc: string;
  model_used: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  uncertainty_communicated: boolean;
  gemini_performed_arithmetic: false;
  insight: StructuredRecommendation;
}

export interface RecommendationSummaryAIResponse {
  merchant_id: string;
  language: LanguageCode;
  generated_at_utc: string;
  model_used: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  executive_summary: string;
  recommendations: StructuredRecommendation[];
  data_coverage_status: DataCoverageStatusSummary;
  gemini_performed_arithmetic: false;
}

export interface WhatWorkedAIResponse {
  merchant_id: string;
  language: LanguageCode;
  generated_at_utc: string;
  model_used: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  causal_improvement_established: boolean;
  confidence_classification: string;
  verified_verdict_message: string;
  causal_guard_passed: boolean;
  explanation_card: StructuredRecommendation;
}

export interface GeneratedGapQuestion {
  gap_id: string;
  gap_type: string;
  reference_date: string;
  verified_suggested_amount_inr: DecimalValue;
  source_classification: string;
  confidence_level: string;
  friendly_question: string;
  why_it_matters: string;
}

export interface GapQuestionsAIResponse {
  merchant_id: string;
  language: LanguageCode;
  generated_at_utc: string;
  model_used: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  intro_summary: string;
  questions: GeneratedGapQuestion[];
  data_coverage_status: DataCoverageStatusSummary;
  uncertainty_notice: string;
}

export interface ReorderDraftAIResponse {
  merchant_id: string;
  inventory_item_id: string;
  sku_name: string;
  supplier_name: string;
  supplier_is_verified: boolean;
  deterministic_recommended_qty: number;
  unit_cost_inr: DecimalValue;
  deterministic_total_cost_inr: DecimalValue;
  days_of_cover: DecimalValue;
  requires_explicit_merchant_approval: true;
  gemini_can_approve_orders: false;
  language: LanguageCode;
  generated_at_utc: string;
  model_used: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  supplier_message_draft: string;
  recommendation_card: StructuredRecommendation;
}

// ---------------------------------------------------------------------------
// Action Agent, Safety Gate & Audit Log
// ---------------------------------------------------------------------------

export type ActionStatus =
  | "DRAFT"
  | "APPROVED"
  | "CANCELLED"
  | "EXECUTION_PENDING"
  | "SENT"
  | "FAILED"
  | "UNDO_REQUESTED"
  | "UNDONE";

export type SafetyOutcome = "PASS" | "WARN" | "BLOCK";

export interface SafetyRuleCheck {
  rule_code: string;
  outcome: SafetyOutcome;
  threshold_value: string;
  actual_value: string;
  explanation_text: string;
  checked_at: string;
}

export interface ActionDraft {
  id: string;
  merchant_id: string;
  supplier_id: string;
  supplier_name: string;
  supplier_is_active: boolean;
  supplier_is_verified: boolean;
  inventory_item_id: string;
  product: string;
  sku_code: string;
  unit_label: string;
  quantity: number;
  approved_quantity: number | null;
  unit_price_inr: DecimalValue;
  total_estimated_cost_inr: DecimalValue;
  reason_for_recommendation: string;
  data_source: string;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  confidence_score_pct: DecimalValue;
  created_at: string;
  updated_at: string;
  status: ActionStatus;
  safety_status: SafetyOutcome;
  safety_checks: SafetyRuleCheck[];
  revision_number: number;
  approved_by: string | null;
  approved_at: string | null;
  requires_explicit_approval: boolean;
  is_simulated: true;
  integration_mode: "HACKATHON_SIMULATION";
  simulated_dispatch_ref: string | null;
  simulation_disclaimer: string;
  sent_at: string | null;
  cancelled_at: string | null;
  undo_deadline_at: string | null;
  undone_at: string | null;
  compensating_event_id: string | null;
  merchant_notes: string;
  deterministic_metrics: Record<string, unknown>;
}

export interface ActionDraftListResponse {
  merchant_id: string;
  total_count: number;
  drafts: ActionDraft[];
}

export interface AuditLogItem {
  id: string;
  merchant_id: string;
  actor: "MERCHANT" | "AGENT" | "SAFETY_GATE" | "SYSTEM" | string;
  event_type: string;
  entity_type: string;
  entity_id: string | null;
  before_state_json: Record<string, unknown> | null;
  after_state_json: Record<string, unknown> | null;
  summary: string;
  created_at: string;
}

export interface AuditHistoryResponse {
  merchant_id: string;
  draft_id: string | null;
  total_events: number;
  events: AuditLogItem[];
}

// ---------------------------------------------------------------------------
// Live Supplier & Product Reorder Catalog (/api/v1/actions/catalog)
// ---------------------------------------------------------------------------

export interface SupplierCatalogItem {
  id: string;
  name: string;
  phone: string;
  is_active: boolean;
  is_verified: boolean;
  lead_time_days: number;
  sku_count: number;
  low_stock_count: number;
}

export interface CatalogSkuItem {
  inventory_item_id: string;
  sku_code: string;
  name: string;
  unit_label: string;
  supplier_id: string;
  supplier_name: string;
  supplier_is_active: boolean;
  supplier_is_verified: boolean;
  supplier_lead_time_days: number;
  current_stock: number;
  reorder_point: number;
  is_low_stock: boolean;
  avg_daily_sales: DecimalValue;
  unit_cost_inr: DecimalValue;
  suggested_quantity: number;
  suggested_order_total_inr: DecimalValue;
  spending_limit_usage_pct: DecimalValue;
  within_spending_limit: boolean;
  recommendation_reason: string;
  has_active_pending_draft: boolean;
  active_draft_id: string | null;
  active_draft_status: ActionStatus | null;
}

export interface ReorderCatalogResponse {
  merchant_id: string;
  store_name: string;
  max_single_order_inr: DecimalValue;
  min_cash_buffer_inr: DecimalValue;
  available_net_cash_inr: DecimalValue;
  data_coverage_pct: DecimalValue;
  suppliers: SupplierCatalogItem[];
  items: CatalogSkuItem[];
}

// ---------------------------------------------------------------------------
// Merchant Dashboard & Transaction Details (/api/v1/dashboard)
// ---------------------------------------------------------------------------

export interface WeeklyComparisonRow {
  week_start: string;
  week_end: string;
  total_collections_inr: DecimalValue;
  supplier_expenditure_inr: DecimalValue;
  operating_expenses_inr: DecimalValue;
  net_cash_movement_inr: DecimalValue;
  supplier_spend_per_100_inr: DecimalValue | null;
  rolling_4w_collections_inr: DecimalValue | null;
  rolling_4w_supplier_per_100_inr: DecimalValue | null;
  wow_collections_delta_inr: DecimalValue | null;
  wow_collections_pct_change: DecimalValue | null;
  wow_expenses_delta_inr: DecimalValue | null;
}

export interface TransactionDetail {
  id: string;
  merchant_id: string;
  external_ref: string | null;
  occurred_at: string;
  direction: "INFLOW" | "OUTFLOW" | string;
  entry_type: string;
  channel: string;
  category: string;
  amount_inr: DecimalValue;
  counterparty: string;
  notes: string;
  is_verified: boolean;
  source: string;
  source_classification: string;
  confidence_level: string;
}

export interface HealthScoreComponent {
  rule_code: string;
  rule_name: string;
  score: number;
  max_score: number;
  status: "STRONG" | "MODERATE" | "ATTENTION";
  actual_metric: string;
  formula_summary: string;
}

export interface BusinessHealthScore {
  score: number;
  max_score: 100;
  grade: "EXCELLENT" | "GOOD" | "FAIR" | "NEEDS_ATTENTION";
  methodology_summary: string;
  components: HealthScoreComponent[];
}

export interface TodayCollectionsSummary {
  reference_date: string;
  total_collections_inr: DecimalValue;
  paytm_upi_inr: DecimalValue;
  other_upi_inr: DecimalValue;
  cash_inr: DecimalValue | null;
  cash_entry_missing: boolean;
  transaction_count: number;
}

export interface DashboardResponse {
  merchant_id: string;
  store_name: string;
  owner_name: string;
  category: string;
  city: string;
  preferred_language: LanguageCode;
  computed_at_utc: string;
  window_days: number;
  is_seeded_demo_data: boolean;
  demo_data_label: string | null;
  today_collections: TodayCollectionsSummary;
  total_collections_inr: DecimalValue;
  total_expenses_inr: DecimalValue;
  supplier_expenditure_inr: DecimalValue;
  operating_expenses_inr: DecimalValue;
  uncategorized_outflows_inr: DecimalValue;
  net_cash_movement_inr: DecimalValue;
  paytm_upi_collections_inr: DecimalValue;
  other_upi_collections_inr: DecimalValue;
  cash_collections_inr: DecimalValue;
  supplier_spend_per_100_inr: DecimalValue | null;
  supplier_expenditure_pct_of_collections: DecimalValue | null;
  wow_collections_pct_change: DecimalValue | null;
  wow_net_cash_pct_change: DecimalValue | null;
  data_coverage_pct: DecimalValue;
  cash_day_coverage_pct: DecimalValue;
  missing_cash_days: number;
  open_gaps_count: number;
  business_health: BusinessHealthScore;
  weekly_collections: WeeklyComparisonRow[];
  supplier_trend: SupplierSpendingTrendSummary;
  pending_reorders_count: number;
  pending_reorder: ActionDraft | null;
  recent_transactions: TransactionDetail[];
  recent_audit_events: AuditLogItem[];
}

