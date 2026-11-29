import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowUpRight,
  Check,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  Copy,
  ExternalLink,
  LayoutDashboard,
  Minus,
  PackageCheck,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Terminal,
  TrendingUp,
  Wallet,
  X,
} from 'lucide-react';
import {
  DemoAuditEvent,
  DemoGapItem,
  DemoReorderDraft,
  formatInr,
  INITIAL_DEMO_AUDIT,
  INITIAL_DEMO_DRAFT,
  INITIAL_DEMO_GAPS,
  INITIAL_DEMO_STORE,
  PreviewTab,
} from './data/demoData';

const NAV_ITEMS: {
  id: PreviewTab;
  label: string;
  mobileLabel: string;
  icon: React.ComponentType<{ className?: string }>;
}[] = [
  { id: 'dashboard', label: 'Dashboard', mobileLabel: 'Home', icon: LayoutDashboard },
  { id: 'money-map', label: 'Money Map', mobileLabel: 'Money', icon: Wallet },
  { id: 'smart-gaps', label: 'Smart Gaps', mobileLabel: 'Gaps', icon: ClipboardCheck },
  { id: 'reorder-agent', label: 'Reorder Agent', mobileLabel: 'Agent', icon: PackageCheck },
  { id: 'what-worked', label: 'What Worked?', mobileLabel: 'Impact', icon: TrendingUp },
];

type WindowKey = '7D' | '14D' | '30D';

interface LiveDashboardPayload {
  merchant?: { store_name?: string; owner_name?: string; city?: string };
  today_collections_inr?: string | number;
  total_expenses_inr?: string | number;
  supplier_expenditure_inr?: string | number;
  net_cash_movement_inr?: string | number;
  data_coverage_pct?: string | number;
  health_score?: { score?: number; band?: string };
}

const BACKEND_CMD = `cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`;

const MOBILE_CMD = `cd mobile
npm install
npx expo start`;

export default function App() {
  const [activeTab, setActiveTab] = useState<PreviewTab>('dashboard');
  const [language, setLanguage] = useState<'en' | 'hi'>('en');
  const [windowFilter, setWindowFilter] = useState<WindowKey>('30D');
  const [selectedDayIdx, setSelectedDayIdx] = useState<number>(
    INITIAL_DEMO_STORE.weekly_collections.length - 1,
  );
  const [gaps, setGaps] = useState<DemoGapItem[]>(INITIAL_DEMO_GAPS);
  const [gapAmounts, setGapAmounts] = useState<Record<string, string>>(() =>
    Object.fromEntries(INITIAL_DEMO_GAPS.map((g) => [g.id, String(g.suggested_amount_inr)])),
  );
  const [draft, setDraft] = useState<DemoReorderDraft>(INITIAL_DEMO_DRAFT);
  const [draftQtyInput, setDraftQtyInput] = useState<string>(String(INITIAL_DEMO_DRAFT.quantity));
  const [auditEvents, setAuditEvents] = useState<DemoAuditEvent[]>(INITIAL_DEMO_AUDIT);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [simulateInsufficientPeers, setSimulateInsufficientPeers] = useState(false);
  const [copiedCmd, setCopiedCmd] = useState<'backend' | 'mobile' | null>(null);

  // Live FastAPI Backend Connector state
  const [showConnectModal, setShowConnectModal] = useState(false);
  const [backendUrlInput, setBackendUrlInput] = useState('http://localhost:8000');
  const [connectedUrl, setConnectedUrl] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [liveDashboard, setLiveDashboard] = useState<LiveDashboardPayload | null>(null);

  useEffect(() => {
    if (!showConnectModal) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setShowConnectModal(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showConnectModal]);

  const switchTab = (nextTab: PreviewTab) => {
    setActiveTab(nextTab);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const openGaps = useMemo(() => gaps.filter((g) => g.status === 'OPEN'), [gaps]);
  const resolvedCashBonus = useMemo(
    () =>
      gaps
        .filter((g) => g.status === 'RESOLVED' && g.gap_type === 'MISSING_CASH_CLOSE')
        .reduce((sum, g) => sum + (g.resolved_amount_inr ?? g.suggested_amount_inr), 0),
    [gaps],
  );

  // Deterministic preview coverage calculation matching backend 45 / 30 / 25 weights
  const coverageMetrics = useMemo(() => {
    const openCashDays = openGaps.filter((g) => g.gap_type === 'MISSING_CASH_CLOSE').length;
    const openExp = openGaps.filter((g) => g.gap_type === 'INCOMPLETE_EXPENSE').length;
    const openUncat = openGaps.filter((g) => g.gap_type === 'UNCATEGORIZED_TXN').length;

    const cashPct = ((30 - openCashDays) / 30) * 100;
    const catPct = ((60 - openUncat) / 60) * 100;
    const expPct = ((20 - openExp) / 20) * 100;
    const overall = Number((cashPct * 0.45 + catPct * 0.3 + expPct * 0.25).toFixed(1));
    return {
      cashPct: Number(cashPct.toFixed(1)),
      catPct: Number(catPct.toFixed(1)),
      expPct: Number(expPct.toFixed(1)),
      overall,
      openCashDays,
    };
  }, [openGaps]);

  const windowScale = windowFilter === '7D' ? 0.24 : windowFilter === '14D' ? 0.48 : 1;
  const totalCollections = useMemo(
    () =>
      Math.round(
        (INITIAL_DEMO_STORE.total_collections_30d_inr + resolvedCashBonus) * windowScale,
      ),
    [resolvedCashBonus, windowScale],
  );
  const paytmUpi = Math.round(INITIAL_DEMO_STORE.paytm_upi_30d_inr * windowScale);
  const otherUpi = Math.round(INITIAL_DEMO_STORE.other_upi_30d_inr * windowScale);
  const cashCollections = Math.round(
    (INITIAL_DEMO_STORE.cash_collections_30d_inr + resolvedCashBonus) * windowScale,
  );
  const supplierSpend = Math.round(INITIAL_DEMO_STORE.supplier_expenditure_30d_inr * windowScale);
  const operatingExpenses = Math.round(INITIAL_DEMO_STORE.operating_expenses_30d_inr * windowScale);
  const netCashMovement = totalCollections - supplierSpend - operatingExpenses;
  const supplierPer100 =
    totalCollections > 0 ? Number(((supplierSpend / totalCollections) * 100).toFixed(2)) : 0;

  // Deterministic Safety Gate rules mirror backend RuleBasedSafetyGate
  const draftTotalInr = draft.quantity * draft.unit_price_inr;
  const spendingLimitPct = Math.min(
    140,
    Number(((draftTotalInr / draft.max_single_order_inr) * 100).toFixed(1)),
  );
  const spendingBlocked = draftTotalInr > draft.max_single_order_inr;
  const cashBufferBlocked =
    draft.available_net_cash_inr - draftTotalInr < draft.min_cash_buffer_inr;
  const qtyInvalid = draft.quantity <= 0;
  const safetyBlocked = spendingBlocked || cashBufferBlocked || qtyInvalid || !draft.supplier_verified;

  const appendAudit = (
    actor: DemoAuditEvent['actor'],
    event_type: string,
    summary: string,
  ) => {
    const now = new Date();
    const stamp = now.toLocaleTimeString('en-IN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
    });
    setAuditEvents((prev) => [
      ...prev,
      { id: `aud-${prev.length + 1}`, timestamp: `Today ${stamp}`, actor, event_type, summary },
    ]);
  };

  const handleResolveGap = (gap: DemoGapItem, mode: 'CONFIRMED' | 'ESTIMATED') => {
    const entered = Number(gapAmounts[gap.id] ?? gap.suggested_amount_inr);
    const safeAmount = Number.isFinite(entered) && entered > 0 ? entered : gap.suggested_amount_inr;
    setGaps((prev) =>
      prev.map((item) =>
        item.id === gap.id
          ? {
              ...item,
              status: 'RESOLVED',
              confidence_level: mode,
              resolved_amount_inr: safeAmount,
            }
          : item,
      ),
    );
  };

  const handleResetGaps = () => {
    setGaps(INITIAL_DEMO_GAPS);
    setGapAmounts(
      Object.fromEntries(INITIAL_DEMO_GAPS.map((g) => [g.id, String(g.suggested_amount_inr)])),
    );
  };

  const applyDraftQuantity = (targetQty: number) => {
    const parsed = Math.floor(targetQty);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setActionFeedback('Quantity must be a positive whole number.');
      return;
    }
    setDraftQtyInput(String(parsed));
    const wasApproved = draft.status === 'APPROVED';
    setDraft((prev) => ({
      ...prev,
      quantity: parsed,
      status: 'DRAFT',
      approved_by: null,
      revision_number: prev.revision_number + 1,
    }));
    if (wasApproved) {
      appendAudit(
        'MERCHANT',
        'ACTION_EDITED_APPROVAL_REVOKED',
        `Edited quantity to ${parsed} ${draft.unit_label} (${formatInr(parsed * draft.unit_price_inr)}). Prior approval revoked; renewed approval required.`,
      );
      setActionFeedback(
        'Quantity updated. Prior approval was automatically revoked — please review Safety Gate checks and re-approve.',
      );
    } else {
      appendAudit(
        'MERCHANT',
        'ACTION_DRAFT_EDITED',
        `Updated draft quantity to ${parsed} ${draft.unit_label} (${formatInr(parsed * draft.unit_price_inr)}).`,
      );
      setActionFeedback('Draft quantity recalculated and Safety Gate re-evaluated.');
    }
  };

  const handleUpdateDraftQuantity = () => {
    applyDraftQuantity(Number(draftQtyInput));
  };

  const handleStepDraftQuantity = (delta: number) => {
    const current = Math.floor(Number(draftQtyInput)) || draft.quantity;
    const next = Math.max(1, current + delta);
    applyDraftQuantity(next);
  };

  const handleApproveDraft = () => {
    if (safetyBlocked) {
      appendAudit(
        'SAFETY_GATE',
        'APPROVAL_BLOCKED_BY_SAFETY_GATE',
        `Blocked approval for ${draft.quantity} ${draft.unit_label} (${formatInr(draftTotalInr)}): exceeds ₹25,000 spending limit or cash buffer.`,
      );
      setActionFeedback(
        'Safety Gate blocked approval because the order exceeds your ₹25,000.00 single-order limit.',
      );
      return;
    }
    setDraft((prev) => ({
      ...prev,
      status: 'APPROVED',
      approved_by: INITIAL_DEMO_STORE.owner_name,
    }));
    appendAudit(
      'MERCHANT',
      'ACTION_APPROVED',
      `Explicitly approved rev ${draft.revision_number} for ${draft.quantity} ${draft.unit_label} (${formatInr(draftTotalInr)}).`,
    );
    setActionFeedback('Explicit merchant approval recorded. Simulated dispatch is now unlocked.');
  };

  const handleSimulateSend = () => {
    if (draft.status !== 'APPROVED') {
      appendAudit(
        'SAFETY_GATE',
        'EXECUTION_BLOCKED_UNAPPROVED',
        'Blocked simulated supplier request: explicit merchant approval has not been recorded.',
      );
      setActionFeedback('Blocked: unapproved drafts can never be sent.');
      return;
    }
    const ref = `SIM-REQ-${Math.floor(100000 + Math.random() * 900000)}`;
    setDraft((prev) => ({
      ...prev,
      status: 'SENT',
      simulated_dispatch_ref: ref,
    }));
    appendAudit(
      'SYSTEM',
      'SIMULATED_REQUEST_SENT',
      `Hackathon simulation dispatched (${ref}). No real supplier payment or order was transmitted.`,
    );
    setActionFeedback(
      `Simulated supplier request sent (${ref}). Undo remains available via a compensating audit event.`,
    );
  };

  const handleUndoSent = () => {
    if (draft.status !== 'SENT') return;
    setDraft((prev) => ({
      ...prev,
      status: 'UNDONE',
    }));
    appendAudit(
      'MERCHANT',
      'COMPENSATING_UNDO_COMPLETED',
      `Undid simulated request ${draft.simulated_dispatch_ref} via compensating reversal entry. All prior audit history preserved.`,
    );
    setActionFeedback('Simulated request undone via compensating event. Historical audit log preserved.');
  };

  const handleResetDraft = () => {
    setDraft(INITIAL_DEMO_DRAFT);
    setDraftQtyInput(String(INITIAL_DEMO_DRAFT.quantity));
    setAuditEvents(INITIAL_DEMO_AUDIT);
    setActionFeedback(null);
  };

  const handleCopyCommand = async (key: 'backend' | 'mobile', text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedCmd(key);
      window.setTimeout(() => setCopiedCmd((prev) => (prev === key ? null : prev)), 2000);
    } catch {
      setCopiedCmd(null);
    }
  };

  const handleConnectBackend = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = backendUrlInput.trim().replace(/\/+$/, '');
    if (!cleaned) return;
    setConnecting(true);
    setConnectionError(null);
    try {
      const healthRes = await fetch(`${cleaned}/health`, { method: 'GET' });
      if (!healthRes.ok) {
        throw new Error(`Health check returned HTTP ${healthRes.status}`);
      }
      const dashRes = await fetch(`${cleaned}/api/v1/dashboard`, { method: 'GET' });
      if (dashRes.ok) {
        const dashJson = (await dashRes.json()) as LiveDashboardPayload;
        setLiveDashboard(dashJson);
      }
      setConnectedUrl(cleaned);
      setShowConnectModal(false);
    } catch (err) {
      setConnectionError(
        err instanceof Error
          ? `Could not reach ${cleaned} (${err.message}). Verify FastAPI is running and CORS_ORIGINS allows this browser origin.`
          : 'Could not reach backend URL.',
      );
    } finally {
      setConnecting(false);
    }
  };

  const storeName = liveDashboard?.merchant?.store_name || INITIAL_DEMO_STORE.store_name;
  const ownerName = liveDashboard?.merchant?.owner_name || INITIAL_DEMO_STORE.owner_name;
  const storeCity = liveDashboard?.merchant?.city || INITIAL_DEMO_STORE.city;

  const maxWeeklyCollection = Math.max(
    ...INITIAL_DEMO_STORE.weekly_collections.map((d) => d.collections),
  );
  const activeDay =
    INITIAL_DEMO_STORE.weekly_collections[selectedDayIdx] ??
    INITIAL_DEMO_STORE.weekly_collections[0];
  const activeDayRatio =
    activeDay.collections > 0
      ? Number(((activeDay.supplier / activeDay.collections) * 100).toFixed(2))
      : 0;

  return (
    <div className="min-h-screen bg-[#F5F7FA] text-slate-900">
      {/* Top Bar Contract: Single compact row on mobile; 3 zones separated by gap-8 on desktop */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-md">
        <div className="mx-auto flex h-14 sm:h-16 max-w-6xl items-center justify-between gap-4 md:gap-8 px-4 sm:px-6 lg:px-8">
          <a
            href="#dashboard"
            onClick={(e) => {
              e.preventDefault();
              switchTab('dashboard');
            }}
            className="text-base sm:text-lg font-bold tracking-tight text-[#002970] whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00BAF2] rounded-sm"
          >
            Paytm Business Pulse
          </a>

          <nav
            aria-label="Primary sections"
            className="hidden md:flex items-center gap-6 text-sm font-medium text-slate-600"
          >
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => switchTab(item.id)}
                className={`whitespace-nowrap shrink-0 py-1.5 transition-colors border-b-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00BAF2] ${
                  activeTab === item.id
                    ? 'border-[#00BAF2] text-[#002970] font-semibold'
                    : 'border-transparent hover:text-[#002970]'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setShowConnectModal(true)}
              className="min-h-[40px] sm:min-h-[38px] rounded-lg bg-[#002970] px-3.5 sm:px-4 py-2 text-xs font-semibold text-white transition-all duration-150 hover:bg-[#001f54] active:scale-[0.98] whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00BAF2]"
            >
              {connectedUrl ? 'Live Backend' : 'Connect Backend'}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8 pt-5 sm:pt-8 pb-24 md:pb-12 space-y-6 sm:space-y-8">
        {/* Merchant context & Preview notice */}
        <section className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between border-b border-slate-200 pb-5 sm:pb-6">
          <div className="space-y-1.5 min-w-0">
            <p className="text-xs font-medium text-slate-500 leading-relaxed">
              {storeCity} · {INITIAL_DEMO_STORE.category} ·{' '}
              {connectedUrl ? `Connected to ${connectedUrl}` : INITIAL_DEMO_STORE.demo_label}
            </p>
            <h1 className="text-xl sm:text-2xl lg:text-3xl font-bold tracking-tight text-[#002970] leading-snug">
              Namaste, {ownerName} — {storeName}
            </h1>
            <p className="text-xs sm:text-sm text-slate-600 max-w-2xl leading-relaxed">
              Interactive browser preview of the React Native Expo mobile app in{' '}
              <code className="font-mono-num text-xs text-slate-800">mobile/</code> backed by
              Python FastAPI in{' '}
              <code className="font-mono-num text-xs text-slate-800">backend/</code>.
            </p>
          </div>

          <div className="w-full sm:w-auto shrink-0">
            <div
              role="group"
              aria-label="Insight language"
              className="grid grid-cols-2 sm:inline-flex w-full sm:w-auto rounded-lg bg-slate-200/70 p-1 text-xs font-medium"
            >
              <button
                type="button"
                onClick={() => setLanguage('en')}
                className={`min-h-[40px] sm:min-h-[34px] rounded-md px-3.5 py-1.5 transition-all duration-150 whitespace-nowrap shrink-0 active:scale-[0.98] ${
                  language === 'en' ? 'bg-white text-[#002970] shadow-xs font-semibold' : 'text-slate-600'
                }`}
              >
                English
              </button>
              <button
                type="button"
                onClick={() => setLanguage('hi')}
                className={`min-h-[40px] sm:min-h-[34px] rounded-md px-3.5 py-1.5 transition-all duration-150 whitespace-nowrap shrink-0 active:scale-[0.98] ${
                  language === 'hi' ? 'bg-white text-[#002970] shadow-xs font-semibold' : 'text-slate-600'
                }`}
              >
                हिन्दी
              </button>
            </div>
          </div>
        </section>

        {/* DASHBOARD TAB */}
        {activeTab === 'dashboard' && (
          <div className="space-y-6 sm:space-y-8">
            {/* Responsive KPI Strip: 1 col (<360px) -> 2x2 mobile/tablet -> 4 col desktop */}
            <section className="grid grid-cols-1 min-[360px]:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
              <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5 min-w-0">
                <p className="text-xs font-medium text-slate-500">Today’s Collections</p>
                <p className="mt-1.5 sm:mt-2 font-mono-num text-lg sm:text-2xl font-semibold text-[#002970] truncate">
                  {formatInr(
                    liveDashboard?.today_collections_inr ??
                      INITIAL_DEMO_STORE.today_collections_inr,
                  )}
                </p>
                <p className="mt-1.5 text-[11px] sm:text-xs text-emerald-700 leading-snug">
                  Paytm UPI · Other UPI · Cash
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5 min-w-0">
                <p className="text-xs font-medium text-slate-500">30-Day Supplier Spend</p>
                <p className="mt-1.5 sm:mt-2 font-mono-num text-lg sm:text-2xl font-semibold text-slate-900 truncate">
                  {formatInr(liveDashboard?.supplier_expenditure_inr ?? supplierSpend)}
                </p>
                <p className="mt-1.5 text-[11px] sm:text-xs text-slate-500 leading-snug">
                  {formatInr(supplierPer100)} per ₹100 collected
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5 min-w-0">
                <p className="text-xs font-medium text-slate-500">30-Day Net Cash</p>
                <p className="mt-1.5 sm:mt-2 font-mono-num text-lg sm:text-2xl font-semibold text-emerald-700 truncate">
                  {formatInr(liveDashboard?.net_cash_movement_inr ?? netCashMovement, true)}
                </p>
                <p className="mt-1.5 text-[11px] sm:text-xs text-slate-500 leading-snug">
                  After {formatInr(operatingExpenses)} op-ex
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5 min-w-0">
                <p className="text-xs font-medium text-slate-500">Coverage · Health</p>
                <p className="mt-1.5 sm:mt-2 font-mono-num text-lg sm:text-2xl font-semibold text-[#002970] truncate">
                  {liveDashboard?.data_coverage_pct ?? coverageMetrics.overall}%{' '}
                  <span className="text-sm sm:text-base font-medium text-slate-400">/</span>{' '}
                  {liveDashboard?.health_score?.score ?? INITIAL_DEMO_STORE.health_score}
                </p>
                <p className="mt-1.5 text-[11px] sm:text-xs text-amber-700 leading-snug">
                  {openGaps.length === 0
                    ? 'All cash & expense gaps confirmed'
                    : `${openGaps.length} open gap(s) · never ₹0`}
                </p>
              </div>
            </section>

            {/* Primary 2-Column Workspace */}
            <section className="grid grid-cols-1 gap-5 sm:gap-6 lg:grid-cols-12 items-start">
              {/* Weekly Collections Chart + AI Insight */}
              <div className="lg:col-span-7 space-y-5 sm:space-y-6 min-w-0">
                <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-base font-semibold text-[#002970]">
                        Weekly Collections vs Supplier Spend
                      </h2>
                      <p className="text-xs text-slate-500 mt-0.5">
                        Tap any day bar to inspect verified INR totals
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => switchTab('money-map')}
                      className="inline-flex min-h-[36px] items-center gap-1 text-xs font-semibold text-[#002970] hover:text-[#00BAF2] transition-colors whitespace-nowrap shrink-0"
                    >
                      Open Money Map
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  {/* Interactive Selected Day Readout (touch + desktop friendly) */}
                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[#F5F7FA] px-3.5 py-2.5 text-xs">
                    <span className="font-semibold text-[#002970]">{activeDay.label} Snapshot</span>
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono-num">
                      <span className="text-[#002970]">
                        In: <strong>{formatInr(activeDay.collections)}</strong>
                      </span>
                      <span className="text-slate-700">
                        Supplier: <strong>{formatInr(activeDay.supplier)}</strong>
                      </span>
                      <span className="text-slate-500">₹{activeDayRatio.toFixed(2)} / ₹100</span>
                    </div>
                  </div>

                  <div className="mt-4 grid grid-cols-7 gap-1 sm:gap-2.5 items-end pt-3">
                    {INITIAL_DEMO_STORE.weekly_collections.map((day, idx) => {
                      const colH = Math.max(
                        16,
                        Math.round((day.collections / maxWeeklyCollection) * 120),
                      );
                      const supH = Math.max(
                        10,
                        Math.round((day.supplier / maxWeeklyCollection) * 120),
                      );
                      const isSelected = idx === selectedDayIdx;
                      return (
                        <button
                          key={day.label}
                          type="button"
                          onClick={() => setSelectedDayIdx(idx)}
                          onMouseEnter={() => setSelectedDayIdx(idx)}
                          aria-pressed={isSelected}
                          className={`flex flex-col items-center gap-2 rounded-lg py-2 px-0.5 transition-colors focus-visible:outline-2 focus-visible:outline-[#00BAF2] ${
                            isSelected ? 'bg-[#00BAF2]/10' : 'hover:bg-slate-50'
                          }`}
                        >
                          <div className="flex items-end gap-1 sm:gap-1.5 h-32">
                            <div
                              className={`w-2.5 sm:w-3.5 md:w-4 rounded-t transition-all duration-200 ${
                                isSelected ? 'bg-[#002970]' : 'bg-[#002970]/75'
                              }`}
                              style={{ height: `${colH}px` }}
                            />
                            <div
                              className={`w-2.5 sm:w-3.5 md:w-4 rounded-t transition-all duration-200 ${
                                isSelected ? 'bg-[#00BAF2]' : 'bg-[#00BAF2]/70'
                              }`}
                              style={{ height: `${supH}px` }}
                            />
                          </div>
                          <span
                            className={`text-[11px] sm:text-xs font-medium ${
                              isSelected ? 'text-[#002970] font-semibold' : 'text-slate-500'
                            }`}
                          >
                            {day.label}
                          </span>
                        </button>
                      );
                    })}
                  </div>

                  <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-slate-100 pt-3 text-xs text-slate-600">
                    <span className="inline-flex items-center gap-2">
                      <span className="h-2.5 w-2.5 rounded-xs bg-[#002970]" />
                      Total Collections
                    </span>
                    <span className="inline-flex items-center gap-2">
                      <span className="h-2.5 w-2.5 rounded-xs bg-[#00BAF2]" />
                      Supplier Payouts
                    </span>
                  </div>
                </div>

                {/* AI Business Insight Card */}
                <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-medium text-slate-500">
                      Gemini Explanation · Grounded in Deterministic Python Figures
                    </p>
                    <button
                      type="button"
                      onClick={() => switchTab('smart-gaps')}
                      className="min-h-[36px] inline-flex items-center text-xs font-semibold text-[#002970] hover:text-[#00BAF2] transition-colors whitespace-nowrap shrink-0"
                    >
                      Resolve {openGaps.length} Gap(s)
                    </button>
                  </div>
                  <h2 className="text-base font-semibold text-slate-900">
                    {INITIAL_DEMO_STORE.ai_insight[language].title}
                  </h2>
                  <p className="text-sm leading-relaxed text-slate-700">
                    {INITIAL_DEMO_STORE.ai_insight[language].explanation}
                  </p>
                  <p className="text-sm font-medium text-[#002970] leading-relaxed">
                    Recommendation: {INITIAL_DEMO_STORE.ai_insight[language].recommendation}
                  </p>
                  <p className="text-xs text-slate-500 border-t border-slate-100 pt-3 leading-relaxed">
                    Limitation: {INITIAL_DEMO_STORE.ai_insight[language].limitation}
                  </p>
                </div>
              </div>

              {/* Right Column: Pending Reorder + What Worked? Preview */}
              <div className="lg:col-span-5 space-y-5 sm:space-y-6 min-w-0">
                <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-4">
                  <div className="flex items-center justify-between gap-3">
                    <h2 className="text-base font-semibold text-[#002970]">
                      Pending Supplier Reorder Draft
                    </h2>
                    <span className="text-xs font-semibold text-slate-600 shrink-0">
                      {draft.status}
                    </span>
                  </div>
                  <div className="space-y-1">
                    <p className="text-sm font-semibold text-slate-900">{draft.product}</p>
                    <p className="text-xs text-slate-500">
                      {draft.supplier_name} · {draft.quantity} {draft.unit_label} ×{' '}
                      {formatInr(draft.unit_price_inr)}
                    </p>
                  </div>
                  <div className="flex items-baseline justify-between gap-3 border-y border-slate-100 py-3">
                    <span className="text-xs text-slate-500">Estimated Order Total</span>
                    <span className="font-mono-num text-xl font-semibold text-[#002970]">
                      {formatInr(draftTotalInr)}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 leading-relaxed">{draft.reason}</p>
                  <button
                    type="button"
                    onClick={() => switchTab('reorder-agent')}
                    className="w-full min-h-[44px] rounded-lg bg-[#002970] px-4 py-2.5 text-sm font-semibold text-white transition-all duration-150 hover:bg-[#001f54] active:scale-[0.98]"
                  >
                    Review & Approve Draft
                  </button>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-base font-semibold text-[#002970]">What Worked?</h2>
                    <span className="text-xs font-medium text-emerald-700">
                      HIGH Confidence · 34 Peers
                    </span>
                  </div>
                  <p className="font-mono-num text-2xl font-semibold text-emerald-700">
                    -₹6.00{' '}
                    <span className="text-sm font-normal text-slate-600">per ₹100 collected</span>
                  </p>
                  <p className="text-xs leading-relaxed text-slate-600">
                    Peer-controlled Difference-in-Differences saving vs 34 matched consented
                    Bengaluru kirana stores (95% CI: -₹8.92 to -₹3.08).
                  </p>
                  <button
                    type="button"
                    onClick={() => switchTab('what-worked')}
                    className="inline-flex min-h-[40px] items-center gap-1 text-xs font-semibold text-[#002970] hover:text-[#00BAF2] transition-colors"
                  >
                    Inspect Peer-Controlled Evidence
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </section>
          </div>
        )}

        {/* MONEY MAP TAB */}
        {activeTab === 'money-map' && (
          <section className="space-y-5 sm:space-y-6">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-[#002970]">Money Map</h2>
                <p className="text-xs sm:text-sm text-slate-600">
                  Deterministic INR ledger breakdown excluding internal bank transfers.
                </p>
              </div>
              <div
                role="group"
                aria-label="Date window filter"
                className="grid grid-cols-3 sm:inline-flex w-full sm:w-auto rounded-lg bg-slate-200/70 p-1 text-xs font-semibold"
              >
                {(['7D', '14D', '30D'] as WindowKey[]).map((key) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setWindowFilter(key)}
                    className={`min-h-[40px] sm:min-h-[34px] rounded-md px-3 py-1.5 transition-all duration-150 active:scale-[0.98] ${
                      windowFilter === key ? 'bg-white text-[#002970] shadow-xs' : 'text-slate-600'
                    }`}
                  >
                    Last {key}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-5 sm:gap-6 lg:grid-cols-2">
              <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-5 min-w-0">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-base font-semibold text-[#002970]">Collections by Channel</h3>
                  <span className="font-mono-num text-lg font-semibold text-[#002970]">
                    {formatInr(totalCollections)}
                  </span>
                </div>
                {[
                  { label: 'Paytm UPI Settlements', value: paytmUpi, color: 'bg-[#002970]' },
                  { label: 'Other UPI (Bank Feed)', value: otherUpi, color: 'bg-[#00BAF2]' },
                  { label: 'Cash Counter Collections', value: cashCollections, color: 'bg-emerald-600' },
                ].map((row) => {
                  const pct = totalCollections > 0 ? Math.round((row.value / totalCollections) * 100) : 0;
                  return (
                    <div key={row.label} className="space-y-1.5">
                      <div className="flex items-baseline justify-between gap-3 text-xs sm:text-sm">
                        <span className="text-slate-700">{row.label}</span>
                        <span className="font-mono-num font-medium text-slate-900 shrink-0">
                          {formatInr(row.value)} ({pct}%)
                        </span>
                      </div>
                      <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                        <div
                          className={`h-2.5 rounded-full transition-all duration-300 ${row.color}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
                <p className="text-xs text-slate-500 border-t border-slate-100 pt-3 leading-relaxed">
                  {coverageMetrics.openCashDays > 0
                    ? `${coverageMetrics.openCashDays} operating day(s) have no logged cash close. Missing cash is never assumed ₹0.`
                    : 'All operating days in this window have confirmed or estimated cash closes.'}
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-4 min-w-0">
                <h3 className="text-base font-semibold text-[#002970]">
                  Outflows & Efficiency Ratio
                </h3>
                <div className="divide-y divide-slate-100 text-xs sm:text-sm">
                  <div className="flex items-baseline justify-between gap-3 py-3">
                    <span className="text-slate-600">Supplier Payments</span>
                    <span className="font-mono-num font-semibold text-slate-900 shrink-0">
                      {formatInr(supplierSpend)}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between gap-3 py-3">
                    <span className="text-slate-600">Operating Expenses (Rent, Utility, Staff)</span>
                    <span className="font-mono-num font-semibold text-slate-900 shrink-0">
                      {formatInr(operatingExpenses)}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between gap-3 py-3">
                    <span className="text-slate-600">Net Cash Movement</span>
                    <span className="font-mono-num font-semibold text-emerald-700 shrink-0">
                      {formatInr(netCashMovement, true)}
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between gap-3 py-3">
                    <span className="text-slate-600">Supplier Spend per ₹100 Collected</span>
                    <span className="font-mono-num font-semibold text-[#002970] shrink-0">
                      {formatInr(supplierPer100)}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* SMART GAP-FILLING TAB */}
        {activeTab === 'smart-gaps' && (
          <section className="space-y-4 sm:space-y-6">
            <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <h2 className="text-lg sm:text-xl font-bold text-[#002970]">Smart Gap-Filling</h2>
                <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">
                  Coverage formula: 45% cash-day completeness ({coverageMetrics.cashPct}%) + 30%
                  categorized txns ({coverageMetrics.catPct}%) + 25% complete expenses (
                  {coverageMetrics.expPct}%).
                </p>
              </div>
              <div className="flex items-center justify-between sm:block sm:text-right border-t sm:border-t-0 border-slate-100 pt-3 sm:pt-0 shrink-0">
                <div>
                  <p className="text-xs font-medium text-slate-500">Current Data Coverage</p>
                  <p className="font-mono-num text-2xl sm:text-3xl font-bold text-[#002970]">
                    {coverageMetrics.overall}%
                  </p>
                </div>
                {openGaps.length < INITIAL_DEMO_GAPS.length && (
                  <button
                    type="button"
                    onClick={handleResetGaps}
                    className="sm:mt-2 inline-flex min-h-[36px] items-center gap-1 text-xs font-medium text-slate-500 hover:text-[#002970]"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Reset Gaps
                  </button>
                )}
              </div>
            </div>

            {gaps.map((gap) => (
              <div
                key={gap.id}
                className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between"
              >
                <div className="space-y-1.5 max-w-2xl">
                  <p className="text-xs font-medium text-slate-500">
                    {gap.reference_date} · {gap.title} · {gap.status} ({gap.confidence_level})
                  </p>
                  <p className="text-sm text-slate-800 leading-relaxed">{gap.question}</p>
                </div>

                {gap.status === 'OPEN' ? (
                  <div className="grid grid-cols-2 sm:flex sm:items-center gap-2.5 w-full lg:w-auto shrink-0">
                    <div className="relative col-span-2 sm:w-32">
                      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 font-mono-num text-sm text-slate-400">
                        ₹
                      </span>
                      <input
                        type="number"
                        inputMode="numeric"
                        min="1"
                        step="10"
                        aria-label={`Amount for ${gap.title}`}
                        value={gapAmounts[gap.id] ?? ''}
                        onChange={(e) =>
                          setGapAmounts((prev) => ({ ...prev, [gap.id]: e.target.value }))
                        }
                        className="w-full min-h-[44px] rounded-lg border border-slate-300 pl-7 pr-3 py-2 font-mono-num text-sm text-slate-900 focus:border-[#002970] focus:outline-none"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => handleResolveGap(gap, 'CONFIRMED')}
                      className="min-h-[44px] rounded-lg bg-[#002970] px-4 py-2 text-xs font-semibold text-white transition-all duration-150 hover:bg-[#001f54] active:scale-[0.98] whitespace-nowrap"
                    >
                      Confirm Actual
                    </button>
                    <button
                      type="button"
                      onClick={() => handleResolveGap(gap, 'ESTIMATED')}
                      className="min-h-[44px] rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition-all duration-150 hover:bg-slate-50 active:scale-[0.98] whitespace-nowrap"
                    >
                      Save Estimate
                    </button>
                  </div>
                ) : (
                  <div className="inline-flex items-center gap-2 text-xs font-semibold text-emerald-700 shrink-0">
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    Recorded {formatInr(gap.resolved_amount_inr ?? gap.suggested_amount_inr)} (
                    {gap.confidence_level})
                  </div>
                )}
              </div>
            ))}
          </section>
        )}

        {/* SUPPLIER REORDER AGENT TAB */}
        {activeTab === 'reorder-agent' && (
          <section className="grid grid-cols-1 gap-5 sm:gap-6 lg:grid-cols-12 items-start">
            <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-5 sm:space-y-6 min-w-0">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-500">
                    Hackathon Simulation Only · Rev {draft.revision_number} · Status: {draft.status}
                  </p>
                  <h2 className="mt-1 text-lg sm:text-xl font-bold text-[#002970]">
                    {draft.product}
                  </h2>
                  <p className="text-xs sm:text-sm text-slate-600">{draft.supplier_name}</p>
                </div>
                <button
                  type="button"
                  onClick={handleResetDraft}
                  className="inline-flex min-h-[38px] items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:border-slate-300 hover:text-[#002970] transition-colors whitespace-nowrap shrink-0"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Reset Demo
                </button>
              </div>

              {actionFeedback && (
                <div
                  role="status"
                  className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs sm:text-sm text-slate-800 leading-relaxed"
                >
                  {actionFeedback}
                </div>
              )}

              {/* Quantity editor & Spending limit meter */}
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2 border-y border-slate-100 py-5">
                <div className="space-y-2.5">
                  <label
                    htmlFor="qty-input"
                    className="block text-xs font-medium text-slate-600"
                  >
                    Order Quantity ({draft.unit_label})
                  </label>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      aria-label="Decrease quantity by 5"
                      onClick={() => handleStepDraftQuantity(-5)}
                      className="min-h-[44px] min-w-[44px] inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 active:scale-95 transition-all"
                    >
                      <Minus className="h-4 w-4" />
                    </button>
                    <input
                      id="qty-input"
                      type="number"
                      inputMode="numeric"
                      min="1"
                      value={draftQtyInput}
                      onChange={(e) => setDraftQtyInput(e.target.value)}
                      className="w-20 sm:w-24 min-h-[44px] rounded-lg border border-slate-300 px-3 py-2 text-center font-mono-num text-sm focus:border-[#002970] focus:outline-none"
                    />
                    <button
                      type="button"
                      aria-label="Increase quantity by 5"
                      onClick={() => handleStepDraftQuantity(5)}
                      className="min-h-[44px] min-w-[44px] inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 active:scale-95 transition-all"
                    >
                      <Plus className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      onClick={handleUpdateDraftQuantity}
                      className="flex-1 sm:flex-none min-h-[44px] rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 active:scale-[0.98] transition-all whitespace-nowrap"
                    >
                      Apply
                    </button>
                  </div>
                  <div className="flex flex-wrap gap-2 pt-0.5">
                    <button
                      type="button"
                      onClick={() => applyDraftQuantity(20)}
                      className="min-h-[34px] rounded-md border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-[#002970] hover:text-[#002970] transition-colors"
                    >
                      Recommended (20)
                    </button>
                    <button
                      type="button"
                      onClick={() => applyDraftQuantity(80)}
                      className="min-h-[34px] rounded-md border border-amber-200 bg-amber-50/50 px-2.5 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-50 transition-colors"
                    >
                      Test ₹25k Limit Block (80)
                    </button>
                  </div>
                </div>

                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                    <span className="text-slate-600">Order Total vs ₹25,000 Limit</span>
                    <span
                      className={`font-mono-num font-semibold ${
                        spendingBlocked ? 'text-red-700' : 'text-[#002970]'
                      }`}
                    >
                      {formatInr(draftTotalInr)} ({spendingLimitPct}%)
                    </span>
                  </div>
                  <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className={`h-2.5 rounded-full transition-all duration-300 ${
                        spendingBlocked ? 'bg-red-600' : 'bg-[#00BAF2]'
                      }`}
                      style={{ width: `${Math.min(100, spendingLimitPct)}%` }}
                    />
                  </div>
                  <p className="text-xs text-slate-500 leading-relaxed">
                    Unit price: {formatInr(draft.unit_price_inr)} · Editing after approval revokes
                    approval automatically.
                  </p>
                </div>
              </div>

              {/* Deterministic Safety Gate Checks */}
              <div className="space-y-2">
                <h3 className="text-sm font-semibold text-slate-900">
                  Rule-Based Safety Gate Evaluation
                </h3>
                <div className="divide-y divide-slate-100">
                  {[
                    {
                      rule: 'Spending Limit',
                      passed: !spendingBlocked,
                      detail: `${formatInr(draftTotalInr)} vs max ${formatInr(draft.max_single_order_inr)}`,
                    },
                    {
                      rule: 'Cash Buffer Protection',
                      passed: !cashBufferBlocked,
                      detail: `Projected cash ${formatInr(draft.available_net_cash_inr - draftTotalInr)} vs min ${formatInr(draft.min_cash_buffer_inr)}`,
                    },
                    {
                      rule: 'Verified Active Supplier',
                      passed: draft.supplier_active && draft.supplier_verified,
                      detail: `${draft.supplier_name} verified`,
                    },
                    {
                      rule: 'Explicit Merchant Approval',
                      passed: draft.status === 'APPROVED' || draft.status === 'SENT',
                      detail:
                        draft.approved_by
                          ? `Approved by ${draft.approved_by}`
                          : 'Pending explicit merchant confirmation',
                    },
                  ].map((check) => (
                    <div
                      key={check.rule}
                      className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1 sm:gap-4 py-2.5 text-sm"
                    >
                      <div className="flex items-center gap-2">
                        {check.passed ? (
                          <ShieldCheck className="h-4 w-4 text-emerald-700 shrink-0" />
                        ) : (
                          <ShieldAlert className="h-4 w-4 text-amber-700 shrink-0" />
                        )}
                        <span className="font-medium text-slate-800">{check.rule}</span>
                      </div>
                      <span className="text-xs text-slate-500 pl-6 sm:pl-0 sm:text-right">
                        {check.detail}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Action Buttons */}
              <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-3 pt-1">
                {draft.status === 'DRAFT' && (
                  <button
                    type="button"
                    onClick={handleApproveDraft}
                    className="w-full sm:w-auto min-h-[44px] rounded-lg bg-[#002970] px-5 py-2.5 text-sm font-semibold text-white transition-all duration-150 hover:bg-[#001f54] active:scale-[0.98]"
                  >
                    Approve Draft
                  </button>
                )}
                {draft.status === 'APPROVED' && (
                  <button
                    type="button"
                    onClick={handleSimulateSend}
                    className="w-full sm:w-auto min-h-[44px] rounded-lg bg-emerald-700 px-5 py-2.5 text-sm font-semibold text-white transition-all duration-150 hover:bg-emerald-800 active:scale-[0.98]"
                  >
                    Simulate Send to Supplier
                  </button>
                )}
                {draft.status === 'SENT' && (
                  <button
                    type="button"
                    onClick={handleUndoSent}
                    className="w-full sm:w-auto min-h-[44px] inline-flex items-center justify-center gap-1.5 rounded-lg border border-red-300 bg-white px-4 py-2.5 text-sm font-semibold text-red-700 transition-all duration-150 hover:bg-red-50 active:scale-[0.98]"
                  >
                    <RotateCcw className="h-4 w-4" />
                    Undo Simulated Request
                  </button>
                )}
              </div>
            </div>

            {/* Chronological Audit Trail */}
            <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-4 min-w-0">
              <div className="flex items-center gap-2">
                <ClipboardList className="h-4 w-4 text-[#002970] shrink-0" />
                <h3 className="text-base font-semibold text-[#002970]">
                  Immutable Audit History ({auditEvents.length})
                </h3>
              </div>
              <div className="divide-y divide-slate-100">
                {auditEvents.map((ev) => (
                  <div key={ev.id} className="py-3 space-y-1">
                    <p className="text-[11px] sm:text-xs font-medium text-slate-500 break-words">
                      {ev.timestamp} · {ev.actor} · {ev.event_type}
                    </p>
                    <p className="text-xs sm:text-sm text-slate-800 leading-relaxed">
                      {ev.summary}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}

        {/* WHAT WORKED? TAB */}
        {activeTab === 'what-worked' && (
          <section className="space-y-5 sm:space-y-6">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-lg sm:text-xl font-bold text-[#002970]">
                  What Worked? — Peer-Controlled Outcome
                </h2>
                <p className="text-xs sm:text-sm text-slate-600">
                  {INITIAL_DEMO_STORE.what_worked.period}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSimulateInsufficientPeers((v) => !v)}
                className="w-full sm:w-auto min-h-[44px] sm:min-h-[38px] rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition-all duration-150 hover:bg-slate-50 active:scale-[0.98] whitespace-nowrap"
              >
                {simulateInsufficientPeers
                  ? 'Show Sufficient Sample (34 Peers)'
                  : 'Test Insufficient Sample (< 30 Peers)'}
              </button>
            </div>

            {simulateInsufficientPeers ? (
              <div className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6 space-y-3">
                <p className="text-xs font-semibold text-amber-700">
                  Confidence: INSUFFICIENT · 24 Eligible Consented Peers (Min 30 Required)
                </p>
                <h3 className="text-base sm:text-lg font-bold text-slate-900">
                  Not enough data to establish an improvement.
                </h3>
                <p className="text-sm text-slate-600 leading-relaxed">
                  Peer group statistics are withheld below the 30-merchant privacy and statistical
                  validity threshold. Individual peer merchant transactions are never exposed.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-5 sm:gap-6 lg:grid-cols-12">
                <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-5 min-w-0">
                  <p className="text-xs font-medium text-emerald-700">
                    Confidence: {INITIAL_DEMO_STORE.what_worked.confidence_classification} ·{' '}
                    {INITIAL_DEMO_STORE.what_worked.eligible_peers} Consented Similar Peers
                  </p>
                  <p className="text-sm leading-relaxed text-slate-800">
                    {INITIAL_DEMO_STORE.what_worked.verdict_established}
                  </p>

                  {/* Comparison Bars */}
                  <div className="space-y-4 pt-2">
                    {[
                      {
                        label: 'Your Store (Before)',
                        val: INITIAL_DEMO_STORE.what_worked.merchant_baseline_per_100,
                        bar: 'bg-slate-400',
                      },
                      {
                        label: 'Your Store (After)',
                        val: INITIAL_DEMO_STORE.what_worked.merchant_post_per_100,
                        bar: 'bg-[#002970]',
                      },
                      {
                        label: '34 Matched Peers (Before)',
                        val: INITIAL_DEMO_STORE.what_worked.peer_baseline_per_100,
                        bar: 'bg-slate-300',
                      },
                      {
                        label: '34 Matched Peers (After)',
                        val: INITIAL_DEMO_STORE.what_worked.peer_post_per_100,
                        bar: 'bg-[#00BAF2]',
                      },
                    ].map((row) => (
                      <div key={row.label} className="space-y-1.5">
                        <div className="flex items-baseline justify-between gap-3 text-xs font-medium">
                          <span className="text-slate-700">{row.label}</span>
                          <span className="font-mono-num text-slate-900 shrink-0">
                            ₹{row.val.toFixed(2)} / ₹100
                          </span>
                        </div>
                        <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden">
                          <div
                            className={`h-2.5 rounded-full transition-all duration-300 ${row.bar}`}
                            style={{ width: `${Math.min(100, (row.val / 65) * 100)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white p-4 sm:p-6 space-y-4 min-w-0">
                  <h3 className="text-base font-semibold text-[#002970]">
                    Verified Statistical Output
                  </h3>
                  <div className="divide-y divide-slate-100 text-xs sm:text-sm">
                    <div className="flex items-baseline justify-between gap-3 py-2.5">
                      <span className="text-slate-600">Estimated DiD Effect</span>
                      <span className="font-mono-num font-semibold text-emerald-700 shrink-0">
                        -₹6.00 / ₹100
                      </span>
                    </div>
                    <div className="flex items-baseline justify-between gap-3 py-2.5">
                      <span className="text-slate-600">95% Confidence Interval</span>
                      <span className="font-mono-num font-medium text-slate-900 shrink-0">
                        -₹8.92 to -₹3.08
                      </span>
                    </div>
                    <div className="flex items-baseline justify-between gap-3 py-2.5">
                      <span className="text-slate-600">Eligible Consented Peers</span>
                      <span className="font-mono-num font-medium text-slate-900 shrink-0">
                        34 peers
                      </span>
                    </div>
                    <div className="flex items-baseline justify-between gap-3 py-2.5">
                      <span className="text-slate-600">Data Coverage</span>
                      <span className="font-mono-num font-medium text-slate-900 shrink-0">
                        {coverageMetrics.overall}%
                      </span>
                    </div>
                  </div>
                  <p className="text-xs text-slate-500 leading-relaxed">
                    All figures are computed by the Python/Pandas Difference-in-Differences engine;
                    Gemini only generates plain-language explanations.
                  </p>
                </div>
              </div>
            )}
          </section>
        )}

        {/* Native Expo + FastAPI Launch Strip */}
        <section className="rounded-xl border border-slate-200 bg-white p-4 sm:p-6">
          <div className="grid grid-cols-1 gap-5 sm:gap-6 md:grid-cols-2">
            <div className="space-y-2 min-w-0">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs sm:text-sm font-semibold text-[#002970]">
                  <Terminal className="h-4 w-4 shrink-0" />
                  <span>Python FastAPI Backend (`backend/`)</span>
                </div>
                <button
                  type="button"
                  onClick={() => handleCopyCommand('backend', BACKEND_CMD)}
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-[#002970] transition-colors shrink-0"
                >
                  {copiedCmd === 'backend' ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-700" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>
              <pre className="max-w-full overflow-x-auto rounded-lg bg-slate-900 p-3.5 font-mono-num text-[11px] sm:text-xs text-slate-100 leading-relaxed">
                {BACKEND_CMD}
              </pre>
            </div>

            <div className="space-y-2 min-w-0">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs sm:text-sm font-semibold text-[#002970]">
                  <Smartphone className="h-4 w-4 shrink-0" />
                  <span>React Native Expo App (`mobile/`)</span>
                </div>
                <button
                  type="button"
                  onClick={() => handleCopyCommand('mobile', MOBILE_CMD)}
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-[#002970] transition-colors shrink-0"
                >
                  {copiedCmd === 'mobile' ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-700" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>
              <pre className="max-w-full overflow-x-auto rounded-lg bg-slate-900 p-3.5 font-mono-num text-[11px] sm:text-xs text-slate-100 leading-relaxed">
                {MOBILE_CMD}
              </pre>
            </div>
          </div>
        </section>
      </main>

      {/* Mobile Thumb-Zone Bottom Tab Bar (< 768px) */}
      <nav
        aria-label="Mobile sections"
        className="fixed bottom-0 inset-x-0 z-40 border-t border-slate-200 bg-white/95 backdrop-blur-md md:hidden safe-pb"
      >
        <div className="grid grid-cols-5 h-16">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => switchTab(item.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`relative flex flex-col items-center justify-center gap-1 min-h-[44px] transition-colors active:scale-95 focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-[#00BAF2] ${
                  isActive ? 'text-[#002970] font-semibold' : 'text-slate-500'
                }`}
              >
                {isActive && (
                  <span className="absolute top-0 inset-x-3 h-0.5 rounded-b-full bg-[#00BAF2]" />
                )}
                <Icon className={`h-5 w-5 ${isActive ? 'text-[#002970]' : 'text-slate-400'}`} />
                <span className="text-[11px] leading-none">{item.mobileLabel}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Connect Live FastAPI Backend Modal: Bottom Sheet on mobile, centered dialog on desktop */}
      {showConnectModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="connect-backend-title"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowConnectModal(false);
          }}
          className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-slate-900/50 sm:p-4"
        >
          <div className="w-full sm:max-w-md rounded-t-2xl sm:rounded-xl border-t sm:border border-slate-200 bg-white p-5 sm:p-6 space-y-4 safe-pb">
            <div className="mx-auto h-1 w-10 rounded-full bg-slate-200 sm:hidden" />
            <div className="flex items-center justify-between gap-3">
              <h2 id="connect-backend-title" className="text-base font-bold text-[#002970]">
                Connect Live FastAPI Backend
              </h2>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setShowConnectModal(false)}
                className="min-h-[44px] min-w-[44px] -mr-2 inline-flex items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700 transition-colors"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-sm text-slate-600 leading-relaxed">
              Enter your running FastAPI URL (local or Google Cloud Run) to load live PostgreSQL
              metrics directly into this preview.
            </p>
            <form onSubmit={handleConnectBackend} className="space-y-4">
              <input
                type="url"
                required
                placeholder="https://paytm-business-pulse-api-xxxx.a.run.app"
                value={backendUrlInput}
                onChange={(e) => setBackendUrlInput(e.target.value)}
                className="w-full min-h-[44px] rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:border-[#002970] focus:outline-none"
              />
              {connectionError && (
                <p className="text-xs text-red-700 leading-relaxed">{connectionError}</p>
              )}
              <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
                {connectedUrl && (
                  <button
                    type="button"
                    onClick={() => {
                      setConnectedUrl(null);
                      setLiveDashboard(null);
                      setShowConnectModal(false);
                    }}
                    className="w-full sm:w-auto min-h-[44px] sm:min-h-[38px] rounded-lg border border-slate-300 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Use Demo Data
                  </button>
                )}
                <button
                  type="submit"
                  disabled={connecting}
                  className="w-full sm:w-auto min-h-[44px] sm:min-h-[38px] inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#002970] px-5 py-2 text-xs font-semibold text-white transition-all duration-150 hover:bg-[#001f54] active:scale-[0.98] disabled:opacity-60"
                >
                  {connecting ? 'Connecting...' : 'Connect'}
                  <ExternalLink className="h-3.5 w-3.5" />
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
