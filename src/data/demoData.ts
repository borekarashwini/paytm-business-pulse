export type PreviewTab =
  | 'dashboard'
  | 'money-map'
  | 'smart-gaps'
  | 'reorder-agent'
  | 'what-worked';

export interface DemoGapItem {
  id: string;
  gap_type: 'MISSING_CASH_CLOSE' | 'INCOMPLETE_EXPENSE' | 'UNCATEGORIZED_TXN';
  reference_date: string;
  title: string;
  question: string;
  suggested_amount_inr: number;
  status: 'OPEN' | 'RESOLVED';
  confidence_level: 'UNVERIFIED' | 'ESTIMATED' | 'CONFIRMED';
  resolved_amount_inr?: number;
}

export interface DemoAuditEvent {
  id: string;
  timestamp: string;
  actor: 'AGENT' | 'MERCHANT' | 'SAFETY_GATE' | 'SYSTEM';
  event_type: string;
  summary: string;
}

export interface DemoReorderDraft {
  id: string;
  product: string;
  supplier_name: string;
  supplier_active: boolean;
  supplier_verified: boolean;
  unit_label: string;
  current_stock: number;
  reorder_point: number;
  quantity: number;
  unit_price_inr: number;
  max_single_order_inr: number;
  min_cash_buffer_inr: number;
  available_net_cash_inr: number;
  revision_number: number;
  status: 'DRAFT' | 'APPROVED' | 'SENT' | 'CANCELLED' | 'UNDONE';
  approved_by: string | null;
  simulated_dispatch_ref: string | null;
  reason: string;
}

export function formatInr(value: number | string | null | undefined, showSign = false): string {
  if (value === null || value === undefined || value === '') return 'Unavailable';
  const num = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(num)) return 'Unavailable';
  const absFormatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Math.abs(num));
  if (num < 0) return `-₹${absFormatted}`;
  if (showSign && num > 0) return `+₹${absFormatted}`;
  return `₹${absFormatted}`;
}

export const INITIAL_DEMO_STORE = {
  store_name: 'Sharma Kirana & General Store',
  owner_name: 'Rajesh Sharma',
  city: 'Bengaluru',
  category: 'Kirana & General Store',
  demo_label: 'Illustrative demo data (Sharma Kirana & General Store)',
  today_collections_inr: 14850,
  today_expenses_inr: 6920,
  supplier_expenditure_30d_inr: 158400,
  operating_expenses_30d_inr: 34250,
  total_collections_30d_inr: 348900,
  paytm_upi_30d_inr: 192400,
  other_upi_30d_inr: 84200,
  cash_collections_30d_inr: 72300,
  net_cash_movement_30d_inr: 156250,
  supplier_spend_per_100_inr: 45.4,
  health_score: 82,
  health_label: 'Healthy',
  weekly_collections: [
    { label: 'Mon', collections: 10400, supplier: 4950 },
    { label: 'Tue', collections: 11200, supplier: 5100 },
    { label: 'Wed', collections: 10850, supplier: 4820 },
    { label: 'Thu', collections: 11900, supplier: 5300 },
    { label: 'Fri', collections: 13400, supplier: 5900 },
    { label: 'Sat', collections: 16200, supplier: 7100 },
    { label: 'Sun', collections: 14850, supplier: 6250 },
  ],
  ai_insight: {
    en: {
      title: 'Steady Paytm UPI Growth with 2 Missing Cash Days',
      explanation:
        'Over the last 30 days, verified collections reached ₹3,48,900.00 (Paytm UPI: ₹1,92,400.00). Supplier expenditure is ₹45.40 per ₹100 collected, leaving ₹1,56,250.00 in net cash movement.',
      recommendation:
        'Confirm your 2 missing cash drawer closes before approving next week’s wholesale staples reorder.',
      limitation:
        'Missing cash days are never assumed to be ₹0. Actual net cash movement may increase once confirmed.',
    },
    hi: {
      title: 'Paytm UPI कलेक्शन स्थिर, 2 दिन का कैश रिकॉर्ड लंबित',
      explanation:
        'पिछले 30 दिनों में सत्यापित कलेक्शन ₹3,48,900.00 रहा (Paytm UPI: ₹1,92,400.00)। हर ₹100 कलेक्शन पर सप्लायर खर्च ₹45.40 और नेट कैश मूवमेंट ₹1,56,250.00 है।',
      recommendation:
        'अगला होलसेल ऑर्डर स्वीकृत करने से पहले 2 छूटे हुए कैश क्लोज़ की पुष्टि करें।',
      limitation:
        'छूटे हुए कैश को कभी ₹0 नहीं माना जाता। पुष्टि के बाद कुल कैश मूवमेंट बदल सकता है।',
    },
  },
  what_worked: {
    merchant_baseline_per_100: 51.2,
    merchant_post_per_100: 45.4,
    merchant_change_per_100: -5.8,
    peer_baseline_per_100: 49.4,
    peer_post_per_100: 49.6,
    peer_change_per_100: 0.2,
    did_effect_per_100: -6.0,
    ci_lower_95: -8.92,
    ci_upper_95: -3.08,
    eligible_peers: 34,
    min_peers_required: 30,
    confidence_classification: 'HIGH',
    period: 'Baseline: Oct 31 – Nov 13 · Post-action: Nov 14 – Nov 27',
    verdict_established:
      'Yes — your store improved relative to 34 similar Bengaluru kirana stores that did not take this action. Your supplier spend fell by ₹5.80 per ₹100 collected while matched peers drifted +₹0.20, giving a peer-controlled net saving of ₹6.00 per ₹100 (95% CI: -₹8.92 to -₹3.08).',
  },
};

export const INITIAL_DEMO_GAPS: DemoGapItem[] = [
  {
    id: 'gap-cash-1',
    gap_type: 'MISSING_CASH_CLOSE',
    reference_date: '2026-11-26',
    title: 'Missing Cash Drawer Close',
    question:
      'Paytm UPI recorded ₹6,420.00 on Nov 26, but no cash collection was logged. Cash is not assumed ₹0. What was your cash counter close?',
    suggested_amount_inr: 2650,
    status: 'OPEN',
    confidence_level: 'UNVERIFIED',
  },
  {
    id: 'gap-cash-2',
    gap_type: 'MISSING_CASH_CLOSE',
    reference_date: '2026-11-23',
    title: 'Missing Cash Drawer Close',
    question:
      'UPI sales reached ₹5,980.00 on Nov 23 with no cash close entry. Confirm actual cash received or save an estimate.',
    suggested_amount_inr: 2400,
    status: 'OPEN',
    confidence_level: 'UNVERIFIED',
  },
  {
    id: 'gap-exp-1',
    gap_type: 'INCOMPLETE_EXPENSE',
    reference_date: '2026-11-25',
    title: 'Incomplete Outflow Receipt',
    question:
      'Cash outflow of ₹850.00 on Nov 25 is missing supplier/vendor details. Confirm as Operating Expense (packaging & billing rolls)?',
    suggested_amount_inr: 850,
    status: 'OPEN',
    confidence_level: 'UNVERIFIED',
  },
  {
    id: 'gap-uncat-1',
    gap_type: 'UNCATEGORIZED_TXN',
    reference_date: '2026-11-24',
    title: 'Uncategorized UPI Outflow',
    question:
      '₹1,250.00 UPI payout on Nov 24 is uncategorized. Classify under Supplier Payout (wholesale delivery transport)?',
    suggested_amount_inr: 1250,
    status: 'OPEN',
    confidence_level: 'UNVERIFIED',
  },
];

export const INITIAL_DEMO_DRAFT: DemoReorderDraft = {
  id: 'draft-atta-10kg',
  product: 'Aashirvaad Whole Wheat Atta 10kg',
  supplier_name: 'Annapurna Staples Wholesale',
  supplier_active: true,
  supplier_verified: true,
  unit_label: 'bags',
  current_stock: 6,
  reorder_point: 12,
  quantity: 20,
  unit_price_inr: 395,
  max_single_order_inr: 25000,
  min_cash_buffer_inr: 15000,
  available_net_cash_inr: 156250,
  revision_number: 1,
  status: 'DRAFT',
  approved_by: null,
  simulated_dispatch_ref: null,
  reason:
    'Current stock is 6 bags (2.1 days cover vs 2-day supplier lead time). Deterministic velocity planning recommends 20 bags.',
};

export const INITIAL_DEMO_AUDIT: DemoAuditEvent[] = [
  {
    id: 'aud-1',
    timestamp: '2026-11-28 09:15 IST',
    actor: 'AGENT',
    event_type: 'ACTION_DRAFT_CREATED',
    summary:
      'Created DRAFT rev 1 for 20 bags of Aashirvaad Whole Wheat Atta 10kg (₹7,900.00) from verified inventory & Money Map data.',
  },
];
