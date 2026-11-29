/**
 * Screen 2: Money Map
 * Displays all deterministic Python/Pandas financial intelligence metrics from GET /api/v1/money-map.
 * Zero financial calculations in the mobile frontend; refreshes automatically when returning from Smart Gap-Filling.
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import {
  CashflowTrendBarChart,
  CollectionMixChart,
  CoverageProgressBar,
} from "@/components/Charts";
import {
  FintechCard,
  HeroNavyCard,
  MetricTile,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
} from "@/components/FintechCard";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { MoneyMapResponse, PeriodFinancialSummary } from "@/types/api";
import {
  formatInr,
  formatPercent,
  formatShortDate,
  parseDisplayNumber,
} from "@/utils/formatters";

const PRESET_WINDOWS = [7, 14, 30, 60, 90] as const;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

type DateFilterState =
  | { mode: "PRESET"; windowDays: number }
  | { mode: "CUSTOM"; startDate: string; endDate: string };

export default function MoneyMapScreen() {
  const router = useRouter();
  const [dateFilter, setDateFilter] = useState<DateFilterState>({
    mode: "PRESET",
    windowDays: 30,
  });
  const [customPanelOpen, setCustomPanelOpen] = useState(false);
  const [customStartInput, setCustomStartInput] = useState("");
  const [customEndInput, setCustomEndInput] = useState("");
  const [customError, setCustomError] = useState<string | null>(null);

  const [chartGranularity, setChartGranularity] = useState<"DAILY" | "WEEKLY">("DAILY");
  const [selectedPeriod, setSelectedPeriod] = useState<PeriodFinancialSummary | null>(null);
  const [showCoverageFormula, setShowCoverageFormula] = useState(false);

  const [data, setData] = useState<MoneyMapResponse | null>(null);
  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadMoneyMap = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const res =
          dateFilter.mode === "CUSTOM"
            ? await pulseApi.getMoneyMap({
                startDate: dateFilter.startDate,
                endDate: dateFilter.endDate,
              })
            : await pulseApi.getMoneyMap({ windowDays: dateFilter.windowDays });

        setData(res);
        hasLoadedRef.current = true;
        setCustomStartInput((prev) => prev || res.window_start);
        setCustomEndInput((prev) => prev || res.window_end);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load Money Map.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [dateFilter]
  );

  // Refresh automatically whenever the merchant navigates back (e.g., after Smart Gap-Filling confirmation)
  useFocusEffect(
    useCallback(() => {
      void loadMoneyMap(hasLoadedRef.current);
    }, [loadMoneyMap])
  );

  // Keep selected chart period synced when switching Daily / Weekly or reloading data
  useEffect(() => {
    if (!data) {
      setSelectedPeriod(null);
      return;
    }
    const list =
      chartGranularity === "DAILY" ? data.daily_summaries : data.weekly_summaries;
    if (list.length === 0) {
      setSelectedPeriod(null);
      return;
    }
    setSelectedPeriod((prev) => {
      if (prev) {
        const match = list.find((item) => item.period_label === prev.period_label);
        if (match) return match;
      }
      return list[list.length - 1];
    });
  }, [data, chartGranularity]);

  const handleSelectPreset = (days: number) => {
    setCustomPanelOpen(false);
    setCustomError(null);
    setDateFilter({ mode: "PRESET", windowDays: days });
  };

  const handleApplyCustomRange = () => {
    const start = customStartInput.trim();
    const end = customEndInput.trim();
    if (!ISO_DATE_RE.test(start) || !ISO_DATE_RE.test(end)) {
      setCustomError("Enter both dates in YYYY-MM-DD format (e.g., 2026-11-01).");
      return;
    }
    if (start > end) {
      setCustomError("Start date must be on or before end date.");
      return;
    }
    setCustomError(null);
    setCustomPanelOpen(false);
    setDateFilter({ mode: "CUSTOM", startDate: start, endDate: end });
  };

  const handleResetCustomRange = () => {
    setCustomError(null);
    setCustomPanelOpen(false);
    setDateFilter({ mode: "PRESET", windowDays: 30 });
  };

  if (loading && !data) {
    return <LoadingState message="Loading deterministic Money Map from FastAPI..." />;
  }

  if (error && !data) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadMoneyMap(false)} />
      </ScrollView>
    );
  }

  if (!data) return null;

  const activePeriods =
    chartGranularity === "DAILY" ? data.daily_summaries : data.weekly_summaries;
  const isZeroWindow =
    data.daily_summaries.length === 0 &&
    parseDisplayNumber(data.total_collections_inr) === 0 &&
    parseDisplayNumber(data.supplier_expenditure_inr) === 0;
  const coverageNum = parseDisplayNumber(data.data_coverage.overall_data_coverage_pct);

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadMoneyMap(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      {/* Explicit Demo Data Banner (from FastAPI) */}
      {data.is_seeded_demo_data ? (
        <View style={styles.demoNotice}>
          <Ionicons name="information-circle-outline" size={16} color={Colors.navy} />
          <Text style={styles.demoNoticeText}>
            {data.demo_data_label || "Illustrative demo data"} · {data.store_name}
          </Text>
        </View>
      ) : null}

      {/* Date Filter Presets + Custom Range Trigger */}
      <View style={styles.filterBar}>
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.presetRow}
        >
          {PRESET_WINDOWS.map((days) => {
            const active =
              dateFilter.mode === "PRESET" &&
              dateFilter.windowDays === days &&
              !customPanelOpen;
            return (
              <Pressable
                key={days}
                onPress={() => handleSelectPreset(days)}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
                style={[styles.filterBtn, active && styles.filterBtnActive]}
              >
                <Text style={[styles.filterBtnText, active && styles.filterBtnTextActive]}>
                  {days}D
                </Text>
              </Pressable>
            );
          })}
          <Pressable
            onPress={() => {
              setCustomStartInput(data.window_start);
              setCustomEndInput(data.window_end);
              setCustomError(null);
              setCustomPanelOpen((prev) => !prev);
            }}
            accessibilityRole="button"
            accessibilityState={{
              selected: dateFilter.mode === "CUSTOM" || customPanelOpen,
            }}
            style={[
              styles.filterBtn,
              styles.customFilterBtn,
              (dateFilter.mode === "CUSTOM" || customPanelOpen) &&
                styles.filterBtnActive,
            ]}
          >
            <Ionicons
              name="calendar-outline"
              size={14}
              color={
                dateFilter.mode === "CUSTOM" || customPanelOpen
                  ? Colors.textOnDark
                  : Colors.navy
              }
            />
            <Text
              style={[
                styles.filterBtnText,
                (dateFilter.mode === "CUSTOM" || customPanelOpen) &&
                  styles.filterBtnTextActive,
              ]}
            >
              Custom
            </Text>
          </Pressable>
        </ScrollView>
      </View>

      {/* Custom Date Range Panel */}
      {customPanelOpen ? (
        <FintechCard style={styles.customRangeCard}>
          <Text style={styles.customTitle}>Filter by Custom Date Range</Text>
          <Text style={styles.customSubtitle}>
            Backend recalculates all collections, expenses, and trends for your dates.
          </Text>
          <View style={styles.dateInputsRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.inputLabel}>From (YYYY-MM-DD)</Text>
              <TextInput
                value={customStartInput}
                onChangeText={setCustomStartInput}
                placeholder="2026-11-01"
                placeholderTextColor={Colors.textMuted}
                autoCapitalize="none"
                autoCorrect={false}
                style={styles.dateInput}
              />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.inputLabel}>To (YYYY-MM-DD)</Text>
              <TextInput
                value={customEndInput}
                onChangeText={setCustomEndInput}
                placeholder="2026-11-28"
                placeholderTextColor={Colors.textMuted}
                autoCapitalize="none"
                autoCorrect={false}
                style={styles.dateInput}
              />
            </View>
          </View>
          {customError ? <Text style={styles.inlineError}>{customError}</Text> : null}
          <View style={styles.customActionsRow}>
            <View style={{ flex: 1 }}>
              <PrimaryButton
                label="Apply Dates"
                variant="navy"
                icon="checkmark-outline"
                onPress={handleApplyCustomRange}
              />
            </View>
            <Pressable
              onPress={handleResetCustomRange}
              accessibilityRole="button"
              style={styles.resetDateBtn}
            >
              <Text style={styles.resetDateText}>Reset 30D</Text>
            </Pressable>
          </View>
        </FintechCard>
      ) : null}

      {error ? (
        <ErrorState message={error} onRetry={() => void loadMoneyMap(true)} />
      ) : null}

      {/* Hero Card: Net Cash Movement & Reporting Window */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.heroPeriod}>
            {formatShortDate(data.window_start)} – {formatShortDate(data.window_end)} ({data.window_days}d)
          </Text>
          <Pressable
            onPress={() => router.push("/gap-filling")}
            accessibilityRole="button"
            style={styles.heroCoverageBtn}
          >
            <Ionicons
              name={coverageNum >= 95 ? "checkmark-circle" : "alert-circle"}
              size={14}
              color={coverageNum >= 95 ? "#6EE7B7" : "#FCD34D"}
            />
            <Text style={styles.heroCoverageText}>
              {formatPercent(data.data_coverage.overall_data_coverage_pct)} Coverage
            </Text>
          </Pressable>
        </View>

        <Text style={styles.heroLabel}>Net Cash Movement</Text>
        <Text style={styles.heroValue} numberOfLines={1} adjustsFontSizeToFit>
          {formatInr(data.net_cash_movement_inr)}
        </Text>
        <Text style={styles.heroMeta}>
          Week-over-Week{" "}
          {formatPercent(data.week_over_week.net_cash_movement.pct_change, {
            showSign: true,
          })}{" "}
          · Verified Ledger
        </Text>

        <View style={styles.heroDivider} />

        <View style={styles.heroFooterRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.heroFooterLabel}>Total Collections</Text>
            <Text style={styles.heroFooterVal}>
              {formatInr(data.total_collections_inr)}
            </Text>
          </View>
          <View style={styles.heroFooterSep} />
          <View style={{ flex: 1 }}>
            <Text style={styles.heroFooterLabel}>Supplier Spend / ₹100</Text>
            <Text style={styles.heroFooterVal}>
              {data.supplier_spend_per_100_inr !== null
                ? formatInr(data.supplier_spend_per_100_inr, { decimals: 2 })
                : "N/A"}
            </Text>
          </View>
        </View>
      </HeroNavyCard>

      {isZeroWindow ? (
        <EmptyState
          icon="calendar-outline"
          title="No transactions in this date range"
          message="Try widening your date filter or tap Reset 30D to inspect recent store activity."
          actionLabel="Reset to 30 Days"
          onAction={handleResetCustomRange}
        />
      ) : (
        <>
          {/* Collections Breakdown (Paytm UPI, Other UPI, Cash) */}
          <FintechCard>
            <SectionHeader
              title="Collections Breakdown"
              subtitle={`Net of customer refunds · WoW ${formatPercent(
                data.week_over_week.total_collections.pct_change,
                { showSign: true }
              )}`}
            />
            <CollectionMixChart
              paytmUpi={data.paytm_upi_collections_inr}
              otherUpi={data.other_upi_collections_inr}
              cash={data.cash_collections_inr}
              paytmUpiSharePct={data.paytm_upi_share_pct}
              otherUpiSharePct={data.other_upi_share_pct}
              cashSharePct={data.cash_share_pct}
            />

            <View style={styles.channelList}>
              <ChannelRow
                dotColor={Colors.chartPaytmUpi}
                title="Paytm UPI Collections"
                meta={`WoW ${formatPercent(
                  data.week_over_week.paytm_upi_collections.pct_change,
                  { showSign: true }
                )}`}
                value={formatInr(data.paytm_upi_collections_inr)}
              />
              <ChannelRow
                dotColor={Colors.chartOtherUpi}
                title="Other UPI Collections"
                meta={`WoW ${formatPercent(
                  data.week_over_week.other_upi_collections.pct_change,
                  { showSign: true }
                )}`}
                value={formatInr(data.other_upi_collections_inr)}
              />
              <ChannelRow
                dotColor={Colors.chartCash}
                title="Cash Collections"
                meta={
                  data.unexplained_cash_gaps.missing_cash_days_count > 0
                    ? `${data.unexplained_cash_gaps.missing_cash_days_count} day(s) unlogged · never assumed ₹0`
                    : `WoW ${formatPercent(
                        data.week_over_week.cash_collections.pct_change,
                        { showSign: true }
                      )}`
                }
                value={formatInr(data.cash_collections_inr)}
                last
              />
            </View>
          </FintechCard>

          {/* Outflows & Supplier Efficiency Grid */}
          <SectionHeader
            title="Outflows & Efficiency"
            subtitle="Supplier payments, operating costs, and spend per ₹100 collected"
          />
          <View style={styles.tileRow}>
            <MetricTile
              label="Supplier Payments"
              value={formatInr(data.supplier_expenditure_inr)}
              sublabel={`WoW ${formatPercent(
                data.week_over_week.supplier_expenditure.pct_change,
                { showSign: true }
              )}`}
              accentColor={Colors.navy}
            />
            <MetricTile
              label="Supplier Spend / ₹100"
              value={
                data.supplier_spend_per_100_inr !== null
                  ? formatInr(data.supplier_spend_per_100_inr, { decimals: 2 })
                  : "N/A"
              }
              sublabel={
                data.supplier_expenditure_pct_of_collections !== null
                  ? `${formatPercent(data.supplier_expenditure_pct_of_collections)} of sales`
                  : "No collections"
              }
              accentColor={Colors.cyan}
            />
          </View>
          <View style={styles.tileRow}>
            <MetricTile
              label="Operating Expenses"
              value={formatInr(data.operating_expenses_inr)}
              sublabel={`WoW ${formatPercent(
                data.week_over_week.operating_expenses.pct_change,
                { showSign: true }
              )}`}
              accentColor={Colors.success}
            />
            <MetricTile
              label="Uncategorized Outflows"
              value={formatInr(data.uncategorized_outflows_inr)}
              sublabel={`${data.unexplained_cash_gaps.uncategorized_outflow_count} item(s) to tag`}
              accentColor={Colors.warning}
            />
          </View>

          {/* Daily & Weekly Trends Card */}
          <FintechCard>
            <View style={styles.rowBetween}>
              <View style={{ flex: 1, paddingRight: Spacing.sm }}>
                <Text style={styles.cardHeading}>Daily & Weekly Trends</Text>
                <Text style={styles.cardSub}>
                  Tap any bar to inspect collections, cash & outflows
                </Text>
              </View>
              <View style={styles.miniToggle} accessibilityRole="tablist">
                {(["DAILY", "WEEKLY"] as const).map((mode) => (
                  <Pressable
                    key={mode}
                    onPress={() => setChartGranularity(mode)}
                    accessibilityRole="tab"
                    accessibilityState={{ selected: chartGranularity === mode }}
                    style={[
                      styles.miniToggleBtn,
                      chartGranularity === mode && styles.miniToggleBtnActive,
                    ]}
                  >
                    <Text
                      style={[
                        styles.miniToggleText,
                        chartGranularity === mode && styles.miniToggleTextActive,
                      ]}
                    >
                      {mode === "DAILY" ? "Daily" : "Weekly"}
                    </Text>
                  </Pressable>
                ))}
              </View>
            </View>

            <CashflowTrendBarChart
              periods={activePeriods}
              selectedLabel={selectedPeriod?.period_label ?? null}
              onSelectPeriod={setSelectedPeriod}
            />

            {selectedPeriod ? (
              <View style={styles.periodDetailBox}>
                <View style={styles.rowBetween}>
                  <Text style={styles.periodDetailTitle}>
                    {chartGranularity === "WEEKLY"
                      ? `Week of ${formatShortDate(selectedPeriod.period_start)}`
                      : formatShortDate(selectedPeriod.period_start)}
                  </Text>
                  <Text style={styles.periodDetailTxns}>
                    {selectedPeriod.transaction_count} txn(s)
                  </Text>
                </View>

                <View style={styles.periodMetricGrid}>
                  <View style={styles.periodMetricCell}>
                    <Text style={styles.periodMetricLabel}>Collections</Text>
                    <Text style={styles.periodMetricVal}>
                      {formatInr(selectedPeriod.total_collections_inr)}
                    </Text>
                  </View>
                  <View style={styles.periodMetricCell}>
                    <Text style={styles.periodMetricLabel}>Cash Logged</Text>
                    <Text
                      style={[
                        styles.periodMetricVal,
                        selectedPeriod.cash_collections_inr === null && {
                          color: Colors.warning,
                        },
                      ]}
                    >
                      {selectedPeriod.cash_collections_inr !== null
                        ? formatInr(selectedPeriod.cash_collections_inr)
                        : "Missing (≠ ₹0)"}
                    </Text>
                  </View>
                  <View style={styles.periodMetricCell}>
                    <Text style={styles.periodMetricLabel}>Supplier Paid</Text>
                    <Text style={styles.periodMetricVal}>
                      {formatInr(selectedPeriod.supplier_expenditure_inr)}
                    </Text>
                  </View>
                  <View style={styles.periodMetricCell}>
                    <Text style={styles.periodMetricLabel}>Net Movement</Text>
                    <Text
                      style={[
                        styles.periodMetricVal,
                        {
                          color:
                            parseDisplayNumber(selectedPeriod.net_cash_movement_inr) >= 0
                              ? Colors.success
                              : Colors.danger,
                        },
                      ]}
                    >
                      {formatInr(selectedPeriod.net_cash_movement_inr)}
                    </Text>
                  </View>
                </View>

                {selectedPeriod.cash_entry_missing ? (
                  <View style={styles.periodMissingNotice}>
                    <Ionicons name="warning-outline" size={14} color={Colors.warning} />
                    <Text style={styles.periodMissingText}>
                      Cash close missing on{" "}
                      {selectedPeriod.cash_missing_days_count} day(s) in this period — never assumed ₹0.
                    </Text>
                  </View>
                ) : null}
              </View>
            ) : null}
          </FintechCard>

          {/* Confirmed vs. Estimated vs. Missing Data Card */}
          <FintechCard>
            <SectionHeader
              title="Confirmed vs. Estimated vs. Missing"
              subtitle="Explicit separation so estimates never disguise verified actuals"
            />

            <ReliabilityTierRow
              icon="checkmark-circle"
              tone="success"
              badgeText="Confirmed"
              title="Confirmed Actual Records"
              detail={`${data.actual_vs_estimate.actual_records_count} verified record(s) from Paytm settlements, bank feeds & confirmed cash`}
              primaryLabel="Collections"
              primaryValue={formatInr(
                data.actual_vs_estimate.confirmed_actual_collections_inr
              )}
              secondaryLabel="Expenses"
              secondaryValue={formatInr(
                data.actual_vs_estimate.confirmed_actual_expenses_inr
              )}
            />

            <ReliabilityTierRow
              icon="create-outline"
              tone="cyan"
              badgeText="Estimated"
              title="Merchant Estimates"
              detail={`${data.actual_vs_estimate.merchant_estimate_records_count} approximate record(s) logged by merchant`}
              primaryLabel="Est. Cash"
              primaryValue={formatInr(
                data.actual_vs_estimate.merchant_estimate_collections_inr
              )}
              secondaryLabel="Est. / Incomplete Exp."
              secondaryValue={formatInr(
                data.actual_vs_estimate.merchant_estimate_or_incomplete_expenses_inr
              )}
            />

            <ReliabilityTierRow
              icon="alert-circle-outline"
              tone="warning"
              badgeText="Missing"
              title="Missing & Incomplete Data"
              detail={`${data.unexplained_cash_gaps.missing_cash_days_count} missing cash day(s) · ${data.unexplained_cash_gaps.incomplete_expense_count} incomplete expense(s) · ${data.unexplained_cash_gaps.uncategorized_outflow_count} uncategorized`}
              primaryLabel="Est. Unlogged Cash"
              primaryValue={formatInr(
                data.unexplained_cash_gaps.estimated_unreported_cash_inr
              )}
              secondaryLabel="Uncategorized"
              secondaryValue={formatInr(
                data.unexplained_cash_gaps.uncategorized_outflow_inr
              )}
              last
            />

            <View style={{ marginTop: Spacing.md }}>
              <PrimaryButton
                label={
                  data.data_coverage.open_gaps_count > 0
                    ? `Resolve ${data.data_coverage.open_gaps_count} Open Data Gap(s)`
                    : "Review Smart Gap-Filling & Saved Answers"
                }
                variant={data.data_coverage.open_gaps_count > 0 ? "cyan" : "outline"}
                icon="checkmark-done-outline"
                onPress={() => router.push("/gap-filling")}
              />
            </View>
          </FintechCard>

          {/* Data Coverage & Accounting Integrity Card */}
          <FintechCard>
            <SectionHeader
              title="Data Coverage & Ledger Integrity"
              subtitle="Deterministic Python/Pandas Decimal audit guardrails"
              actionLabel={showCoverageFormula ? "Hide Formula" : "How it's calculated"}
              onAction={() => setShowCoverageFormula((prev) => !prev)}
            />

            <CoverageProgressBar
              label={`Overall Data Coverage (${data.data_coverage.days_with_cash_logged}/${data.data_coverage.total_operating_days} cash days)`}
              pct={data.data_coverage.overall_data_coverage_pct}
            />

            {showCoverageFormula ? (
              <View style={styles.formulaBox}>
                <Text style={styles.formulaTitle}>How Data Coverage is Calculated</Text>
                <Text style={styles.formulaBody}>
                  {data.data_coverage.formula_explanation ||
                    "Overall Data Coverage = (45% × Cash-Day Coverage) + (30% × Categorized Transactions) + (25% × Expense Completeness). Missing cash days are never assumed ₹0.00."}
                </Text>
                <Text style={styles.formulaStats}>
                  Cash Days: {formatPercent(data.data_coverage.cash_day_coverage_pct)} · Categorized:{" "}
                  {formatPercent(data.data_coverage.categorized_coverage_pct)} · Complete Expenses:{" "}
                  {formatPercent(data.data_coverage.expense_completeness_pct)}
                </Text>
              </View>
            ) : null}

            <InfoLine
              label="Customer Refunds Deducted"
              value={formatInr(data.refunds_and_reversals.customer_refunds_reversals_inr)}
            />
            <InfoLine
              label="Supplier Credit Reversals"
              value={formatInr(data.refunds_and_reversals.supplier_refunds_reversals_inr)}
            />
            <InfoLine
              label={`Internal Transfers Excluded (${data.excluded_internal_transfers_count})`}
              value={formatInr(data.excluded_internal_transfers_inr)}
            />
            <InfoLine
              label="Duplicate Records Blocked"
              value={String(data.duplicates_prevented_count)}
              last
            />
          </FintechCard>
        </>
      )}
    </ScrollView>
  );
}

function ChannelRow({
  dotColor,
  title,
  meta,
  value,
  last = false,
}: {
  dotColor: string;
  title: string;
  meta: string;
  value: string;
  last?: boolean;
}) {
  return (
    <View style={[styles.channelRow, !last && styles.infoLineBorder]}>
      <View style={[styles.channelDot, { backgroundColor: dotColor }]} />
      <View style={{ flex: 1, paddingRight: Spacing.sm }}>
        <Text style={styles.channelTitle}>{title}</Text>
        <Text style={styles.channelMeta}>{meta}</Text>
      </View>
      <Text style={styles.channelVal}>{value}</Text>
    </View>
  );
}

function ReliabilityTierRow({
  icon,
  tone,
  badgeText,
  title,
  detail,
  primaryLabel,
  primaryValue,
  secondaryLabel,
  secondaryValue,
  last = false,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  tone: "success" | "cyan" | "warning";
  badgeText: string;
  title: string;
  detail: string;
  primaryLabel: string;
  primaryValue: string;
  secondaryLabel: string;
  secondaryValue: string;
  last?: boolean;
}) {
  const iconColor =
    tone === "success"
      ? Colors.success
      : tone === "cyan"
      ? Colors.cyanDark
      : Colors.warning;

  return (
    <View style={[styles.tierRow, !last && styles.infoLineBorder]}>
      <View style={styles.tierHeader}>
        <Ionicons name={icon} size={18} color={iconColor} />
        <Text style={styles.tierTitle}>{title}</Text>
        <StatusBadge label={badgeText} tone={tone} />
      </View>
      <Text style={styles.tierDetail}>{detail}</Text>
      <View style={styles.tierAmountsRow}>
        <Text style={styles.tierAmountItem}>
          {primaryLabel}: <Text style={styles.tierAmountStrong}>{primaryValue}</Text>
        </Text>
        <Text style={styles.tierAmountItem}>
          {secondaryLabel}: <Text style={styles.tierAmountStrong}>{secondaryValue}</Text>
        </Text>
      </View>
    </View>
  );
}

function InfoLine({
  label,
  value,
  last = false,
}: {
  label: string;
  value: string;
  last?: boolean;
}) {
  return (
    <View style={[styles.infoLine, !last && styles.infoLineBorder]}>
      <Text style={styles.infoLabel}>{label}</Text>
      <Text style={styles.infoVal}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: Colors.background,
  },
  container: {
    padding: Spacing.lg,
    paddingBottom: Spacing.xxxl,
  },
  demoNotice: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.xs + 2,
    backgroundColor: Colors.cyanSoft,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
    marginBottom: Spacing.md,
  },
  demoNoticeText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "600",
    flex: 1,
  },
  filterBar: {
    marginBottom: Spacing.md,
  },
  presetRow: {
    gap: Spacing.sm,
    paddingVertical: 2,
  },
  filterBtn: {
    minHeight: TouchTarget.minHeight,
    minWidth: 52,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.md,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  customFilterBtn: {
    flexDirection: "row",
    gap: 6,
    paddingHorizontal: Spacing.md + 2,
  },
  filterBtnActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  filterBtnText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textSecondary,
  },
  filterBtnTextActive: {
    color: Colors.textOnDark,
  },
  customRangeCard: {
    backgroundColor: Colors.surface,
    borderColor: Colors.cyanBorder,
  },
  customTitle: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
  },
  customSubtitle: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
    marginBottom: Spacing.md,
  },
  dateInputsRow: {
    flexDirection: "row",
    gap: Spacing.md,
    marginBottom: Spacing.sm,
  },
  inputLabel: {
    ...Typography.micro,
    color: Colors.textSecondary,
    marginBottom: 4,
  },
  dateInput: {
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    fontSize: 14,
    fontWeight: "600",
    color: Colors.textPrimary,
  },
  inlineError: {
    ...Typography.caption,
    color: Colors.danger,
    marginBottom: Spacing.sm,
  },
  customActionsRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  resetDateBtn: {
    minHeight: TouchTarget.primaryButtonHeight,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  resetDateText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    fontWeight: "700",
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: Spacing.sm,
  },
  heroPeriod: {
    ...Typography.caption,
    color: "#B9D4EC",
    fontWeight: "600",
  },
  heroCoverageBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingVertical: 4,
    paddingHorizontal: Spacing.sm,
    borderRadius: Radii.sm,
    backgroundColor: "rgba(255,255,255,0.12)",
  },
  heroCoverageText: {
    ...Typography.micro,
    color: Colors.textOnDark,
  },
  heroLabel: {
    ...Typography.caption,
    color: "#CBE4F9",
    marginTop: Spacing.xs,
  },
  heroValue: {
    ...Typography.heroAmount,
    color: Colors.textOnDark,
    marginTop: 2,
  },
  heroMeta: {
    ...Typography.caption,
    color: "#9FC6E8",
    marginTop: Spacing.xs,
  },
  heroDivider: {
    height: 1,
    backgroundColor: "rgba(255,255,255,0.14)",
    marginVertical: Spacing.md,
  },
  heroFooterRow: {
    flexDirection: "row",
    alignItems: "center",
  },
  heroFooterSep: {
    width: 1,
    height: 30,
    backgroundColor: "rgba(255,255,255,0.16)",
    marginHorizontal: Spacing.md,
  },
  heroFooterLabel: {
    fontSize: 11,
    color: "#9FC6E8",
  },
  heroFooterVal: {
    ...Typography.cardTitle,
    color: Colors.textOnDark,
    marginTop: 2,
  },
  channelList: {
    marginTop: Spacing.md,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
    paddingTop: Spacing.xs,
  },
  channelRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingVertical: Spacing.sm + 2,
  },
  channelDot: {
    width: 10,
    height: 10,
    borderRadius: 5,
    marginRight: Spacing.sm + 2,
  },
  channelTitle: {
    ...Typography.bodyMedium,
    color: Colors.textPrimary,
  },
  channelMeta: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 1,
  },
  channelVal: {
    ...Typography.cardTitle,
    fontSize: 15,
    color: Colors.navy,
  },
  tileRow: {
    flexDirection: "row",
    gap: Spacing.md,
    marginBottom: Spacing.md,
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.textPrimary,
  },
  cardSub: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  miniToggle: {
    flexDirection: "row",
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    padding: 3,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  miniToggleBtn: {
    minHeight: 36,
    paddingHorizontal: 12,
    borderRadius: 6,
    alignItems: "center",
    justifyContent: "center",
  },
  miniToggleBtnActive: {
    backgroundColor: Colors.navy,
  },
  miniToggleText: {
    ...Typography.micro,
    color: Colors.textSecondary,
  },
  miniToggleTextActive: {
    color: Colors.textOnDark,
  },
  periodDetailBox: {
    marginTop: Spacing.md,
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
  },
  periodDetailTitle: {
    ...Typography.cardTitle,
    color: Colors.navy,
  },
  periodDetailTxns: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  periodMetricGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  periodMetricCell: {
    width: "47%",
  },
  periodMetricLabel: {
    fontSize: 11,
    color: Colors.textMuted,
  },
  periodMetricVal: {
    ...Typography.bodyMedium,
    fontWeight: "700",
    color: Colors.textPrimary,
    marginTop: 2,
  },
  periodMissingNotice: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginTop: Spacing.sm,
    paddingTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  periodMissingText: {
    ...Typography.caption,
    color: Colors.warning,
    flex: 1,
  },
  tierRow: {
    paddingVertical: Spacing.md,
  },
  tierHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
  },
  tierTitle: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.textPrimary,
    flex: 1,
  },
  tierDetail: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 4,
  },
  tierAmountsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.md,
    marginTop: Spacing.sm,
  },
  tierAmountItem: {
    ...Typography.caption,
    color: Colors.textSecondary,
  },
  tierAmountStrong: {
    color: Colors.textPrimary,
    fontWeight: "700",
  },
  formulaBox: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
    marginTop: Spacing.xs,
    marginBottom: Spacing.sm,
  },
  formulaTitle: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
    marginBottom: 4,
  },
  formulaBody: {
    ...Typography.caption,
    color: Colors.textSecondary,
    lineHeight: 18,
  },
  formulaStats: {
    ...Typography.micro,
    color: Colors.textMuted,
    marginTop: Spacing.xs + 2,
  },
  infoLine: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: Spacing.sm + 2,
  },
  infoLineBorder: {
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  infoLabel: {
    ...Typography.body,
    color: Colors.textSecondary,
    flex: 1,
    paddingRight: Spacing.sm,
  },
  infoVal: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.textPrimary,
  },
});
