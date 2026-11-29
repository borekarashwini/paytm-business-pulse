/**
 * Screen 1: Paytm Business Pulse — Merchant Dashboard
 *
 * Displays all 13 live hackathon-demo components powered strictly by FastAPI:
 *  1. Greeting and merchant profile (+ explicit "Illustrative demo data" badge when seeded)
 *  2. Today's collections
 *  3. Total expenses
 *  4. Supplier expenditure
 *  5. Net cash movement
 *  6. Data Coverage percentage
 *  7. Business Health Score (documented 4-pillar deterministic Python rules)
 *  8. AI business insight card (backend Gemini EN/HI language layer)
 *  9. Money Map preview (stacked Paytm UPI / Other UPI / Cash chart)
 * 10. Pending reorder approval card (live Action Agent draft)
 * 11. Weekly collections chart
 * 12. Supplier spending trend (with navigation to What Worked?)
 * 13. Recent business activity (tappable to Transaction Details)
 *
 * ZERO client-side financial calculations — every number comes verbatim from FastAPI.
 */

import React, { useCallback, useEffect, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import {
  BusinessHealthPillarBars,
  CollectionMixChart,
  CoverageProgressBar,
  WeeklyCollectionsBarChart,
} from "@/components/Charts";
import {
  FintechCard,
  HeroNavyCard,
  LanguageToggle,
  MetricTile,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
  toneForActionStatus,
} from "@/components/FintechCard";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { BusinessInsightResponse, DashboardResponse } from "@/types/api";
import {
  formatDateTime,
  formatInr,
  formatPercent,
  formatShortDate,
  humanizeCode,
} from "@/utils/formatters";

function getTimeGreeting(language: "en" | "hi"): string {
  const hour = new Date().getHours();
  if (language === "hi") {
    if (hour < 12) return "सुप्रभात";
    if (hour < 17) return "नमस्ते";
    return "शुभ संध्या";
  }
  if (hour < 12) return "Good Morning";
  if (hour < 17) return "Good Afternoon";
  return "Good Evening";
}

export default function MerchantDashboardScreen() {
  const router = useRouter();
  const { language, setLanguage } = useMerchant();

  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [aiInsight, setAiInsight] = useState<BusinessInsightResponse | null>(null);
  const [showHealthBreakdown, setShowHealthBreakdown] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const [dashRes, insightRes] = await Promise.all([
          pulseApi.getDashboard(30),
          pulseApi.generateBusinessInsight(language, "OVERALL", 30),
        ]);
        setDashboard(dashRes);
        setAiInsight(insightRes);
      } catch (err: unknown) {
        setError(
          err instanceof Error
            ? err.message
            : "Could not load Merchant Dashboard from FastAPI."
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [language]
  );

  useFocusEffect(
    useCallback(() => {
      void loadDashboard(false);
    }, [loadDashboard])
  );

  useEffect(() => {
    void loadDashboard(false);
  }, [loadDashboard]);

  if (loading && !dashboard) {
    return <LoadingState message="Loading Paytm Business Pulse Dashboard..." />;
  }

  if (error && !dashboard) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState
          title="Dashboard Unavailable"
          message={error}
          onRetry={() => void loadDashboard(false)}
        />
      </ScrollView>
    );
  }

  if (!dashboard) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <EmptyState
          icon="storefront-outline"
          title="No store dashboard data yet"
          message="Seed Sharma Kirana & General Store on your FastAPI backend and tap Refresh."
          actionLabel="Refresh Dashboard"
          onAction={() => void loadDashboard(false)}
        />
      </ScrollView>
    );
  }

  const firstName = dashboard.owner_name.split(" ")[0] || dashboard.owner_name;
  const health = dashboard.business_health;
  const healthTone =
    health.grade === "EXCELLENT" || health.grade === "GOOD"
      ? "success"
      : health.grade === "FAIR"
      ? "warning"
      : "danger";
  const trendDir = dashboard.supplier_trend.trend_direction;
  const trendTone =
    trendDir === "DECREASING"
      ? "success"
      : trendDir === "INCREASING"
      ? "danger"
      : "cyan";

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadDashboard(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      {/* 1. Greeting, Merchant Profile, Language Toggle & Explicit Refresh Button */}
      <View style={styles.greetingRow}>
        <View style={{ flex: 1 }}>
          <Text style={styles.greetingText}>
            {getTimeGreeting(language)}, {firstName}
          </Text>
          <Text style={styles.storeTitle} numberOfLines={1}>
            {dashboard.store_name}
          </Text>
          <Text style={styles.storeMeta}>
            {dashboard.city} • {humanizeCode(dashboard.category)}
          </Text>
        </View>

        <View style={styles.headerControls}>
          <LanguageToggle
            language={language}
            onChange={(lang) => void setLanguage(lang)}
          />
          <Pressable
            onPress={() => void loadDashboard(true)}
            accessibilityRole="button"
            accessibilityLabel="Refresh dashboard"
            style={({ pressed }) => [
              styles.refreshIconBtn,
              pressed && { opacity: 0.75 },
            ]}
          >
            <Ionicons
              name="refresh"
              size={19}
              color={refreshing ? Colors.cyan : Colors.navy}
            />
          </Pressable>
        </View>
      </View>

      {/* Explicit Illustrative Demo Data Indicator (strictly driven by FastAPI) */}
      {dashboard.is_seeded_demo_data ? (
        <View style={styles.demoBanner}>
          <Ionicons name="flask-outline" size={16} color={Colors.navy} />
          <Text style={styles.demoBannerText}>
            {dashboard.demo_data_label ?? "Illustrative demo data"} — Seeded Bengaluru Kirana ledger via FastAPI + Supabase
          </Text>
        </View>
      ) : null}

      {error ? (
        <ErrorState message={error} onRetry={() => void loadDashboard(true)} />
      ) : null}

      {/* 2. Today's Collections Hero Card */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <View>
            <Text style={styles.heroEyebrow}>
              TODAY&apos;S COLLECTIONS ({formatShortDate(dashboard.today_collections.reference_date)})
            </Text>
          </View>
          <StatusBadge
            label={`WoW ${formatPercent(dashboard.wow_collections_pct_change, { showSign: true })}`}
            tone="cyan"
          />
        </View>

        <Text style={styles.heroAmount} adjustsFontSizeToFit numberOfLines={1}>
          {formatInr(dashboard.today_collections.total_collections_inr)}
        </Text>

        <View style={styles.todayChannelsRow}>
          <View style={styles.todayChannelItem}>
            <Text style={styles.todayChannelLabel}>Paytm UPI</Text>
            <Text style={styles.todayChannelVal}>
              {formatInr(dashboard.today_collections.paytm_upi_inr)}
            </Text>
          </View>
          <View style={styles.todayChannelItem}>
            <Text style={styles.todayChannelLabel}>Other UPI</Text>
            <Text style={styles.todayChannelVal}>
              {formatInr(dashboard.today_collections.other_upi_inr)}
            </Text>
          </View>
          <View style={styles.todayChannelItem}>
            <Text style={styles.todayChannelLabel}>Cash</Text>
            <Text
              style={[
                styles.todayChannelVal,
                dashboard.today_collections.cash_entry_missing && {
                  color: Colors.warningBorder,
                },
              ]}
            >
              {dashboard.today_collections.cash_entry_missing
                ? "Unlogged"
                : formatInr(dashboard.today_collections.cash_inr)}
            </Text>
          </View>
        </View>

        <View style={styles.heroFooterRow}>
          <Text style={styles.heroFooterText}>
            30d Net Collections: {formatInr(dashboard.total_collections_inr)}
          </Text>
          <Pressable
            onPress={() => router.push("/(tabs)/money-map")}
            accessibilityRole="button"
            style={styles.heroLinkBtn}
          >
            <Text style={styles.heroLinkText}>Open Money Map</Text>
            <Ionicons name="arrow-forward" size={14} color={Colors.cyan} />
          </Pressable>
        </View>
      </HeroNavyCard>

      {/* 3, 4, 5, 6. Core 2x2 Deterministic Financial KPI Grid */}
      <View style={styles.kpiRow}>
        <MetricTile
          label="Total Expenses (30d)"
          value={formatInr(dashboard.total_expenses_inr)}
          sublabel="Supplier + OpEx + Uncat"
          accentColor={Colors.warning}
        />
        <MetricTile
          label="Supplier Expenditure"
          value={formatInr(dashboard.supplier_expenditure_inr)}
          sublabel={`${formatInr(dashboard.supplier_spend_per_100_inr, { decimals: 2 })} / ₹100 sales`}
          accentColor={Colors.navy}
        />
      </View>

      <View style={styles.kpiRow}>
        <MetricTile
          label="Net Cash Movement"
          value={formatInr(dashboard.net_cash_movement_inr)}
          sublabel={`WoW ${formatPercent(dashboard.wow_net_cash_pct_change, { showSign: true })}`}
          accentColor={Colors.success}
        />
        <Pressable
          style={{ flex: 1 }}
          onPress={() => router.push("/gap-filling")}
          accessibilityRole="button"
          accessibilityLabel="Open Smart Gap-Filling"
        >
          <MetricTile
            label="Data Coverage"
            value={formatPercent(dashboard.data_coverage_pct)}
            sublabel={
              dashboard.open_gaps_count > 0
                ? `${dashboard.open_gaps_count} open gap(s) • Tap to fix`
                : "100% verified"
            }
            accentColor={
              Number(dashboard.data_coverage_pct) >= 95 ? Colors.success : Colors.cyan
            }
          />
        </Pressable>
      </View>

      {/* 7. Business Health Score (Documented Deterministic Rules) */}
      <FintechCard>
        <View style={styles.healthHeader}>
          <View style={styles.scoreBadge}>
            <Text style={styles.scoreNumber}>{health.score}</Text>
            <Text style={styles.scoreOutOf}>/100</Text>
          </View>
          <View style={{ flex: 1 }}>
            <View style={styles.rowBetween}>
              <Text style={styles.cardHeading}>Business Health Score</Text>
              <StatusBadge label={humanizeCode(health.grade)} tone={healthTone} />
            </View>
            <Text style={styles.healthSummary}>{health.methodology_summary}</Text>
          </View>
        </View>

        <Pressable
          onPress={() => setShowHealthBreakdown((prev) => !prev)}
          accessibilityRole="button"
          style={styles.toggleBreakdownBtn}
        >
          <Text style={styles.toggleBreakdownText}>
            {showHealthBreakdown
              ? "Hide Deterministic Rule Breakdown"
              : "View Documented 4-Pillar Rules"}
          </Text>
          <Ionicons
            name={showHealthBreakdown ? "chevron-up" : "chevron-down"}
            size={16}
            color={Colors.cyanDark}
          />
        </Pressable>

        {showHealthBreakdown ? (
          <View style={styles.breakdownWrap}>
            <BusinessHealthPillarBars components={health.components} />
          </View>
        ) : null}
      </FintechCard>

      {/* 10. Pending Reorder Approval Card (High-Priority Action Agent Card) */}
      <FintechCard
        style={
          dashboard.pending_reorder
            ? styles.pendingReorderActiveCard
            : styles.pendingReorderEmptyCard
        }
      >
        <View style={styles.rowBetween}>
          <View style={styles.inlineIconTitle}>
            <Ionicons name="shield-checkmark" size={18} color={Colors.navy} />
            <Text style={styles.cardHeading}>Pending Reorder Approval</Text>
          </View>
          <StatusBadge
            label={
              dashboard.pending_reorders_count > 0
                ? `${dashboard.pending_reorders_count} Pending`
                : "Up to Date"
            }
            tone={dashboard.pending_reorders_count > 0 ? "warning" : "success"}
          />
        </View>

        {dashboard.pending_reorder ? (
          <>
            <Text style={styles.pendingProduct}>{dashboard.pending_reorder.product}</Text>
            <Text style={styles.pendingMeta}>
              {dashboard.pending_reorder.supplier_name} •{" "}
              {dashboard.pending_reorder.quantity} {dashboard.pending_reorder.unit_label} •{" "}
              {formatInr(dashboard.pending_reorder.total_estimated_cost_inr, { decimals: 2 })}
            </Text>
            <View style={styles.pendingBadges}>
              <StatusBadge
                label={humanizeCode(dashboard.pending_reorder.status)}
                tone={toneForActionStatus(dashboard.pending_reorder.status)}
              />
              <StatusBadge
                label={`Safety: ${dashboard.pending_reorder.safety_status}`}
                tone={toneForActionStatus(dashboard.pending_reorder.safety_status)}
              />
            </View>
            <PrimaryButton
              label="Open Pending Action"
              variant="cyan"
              icon="arrow-forward-circle-outline"
              onPress={() => router.push(`/draft/${dashboard.pending_reorder!.id}`)}
            />
          </>
        ) : (
          <>
            <Text style={styles.bodyText}>
              No supplier reorder drafts are awaiting approval right now. Review low-stock Kirana staples to generate a safety-gated draft.
            </Text>
            <PrimaryButton
              label="Open Supplier Reorder Agent"
              variant="outline"
              icon="cube-outline"
              onPress={() => router.push("/(tabs)/reorder-agent")}
            />
          </>
        )}
      </FintechCard>

      {/* 8. AI Business Insight Card */}
      <FintechCard style={styles.aiInsightCard}>
        <View style={styles.rowBetween}>
          <View style={styles.inlineIconTitle}>
            <Ionicons name="sparkles" size={17} color={Colors.cyanDark} />
            <Text style={styles.cardHeading}>
              AI Business Insight ({language.toUpperCase()})
            </Text>
          </View>
          <StatusBadge
            label={
              aiInsight?.insight.data_coverage_status.status_label.replace(/_/g, " ") ??
              "VERIFIED"
            }
            tone={
              aiInsight
                ? toneForActionStatus(aiInsight.insight.data_coverage_status.status_label)
                : "cyan"
            }
          />
        </View>

        {aiInsight ? (
          <>
            <Text style={styles.aiHeadline}>{aiInsight.insight.title}</Text>
            <Text style={styles.bodyText}>{aiInsight.insight.explanation}</Text>
            <View style={styles.aiRecPill}>
              <Text style={styles.aiRecText}>
                Next Step: {aiInsight.insight.recommendation}
              </Text>
            </View>
          </>
        ) : (
          <Text style={styles.bodyText}>
            Verified AI explanations grounded strictly in Python calculations.
          </Text>
        )}

        <PrimaryButton
          label="Open AI Insights"
          variant="navy"
          icon="sparkles-outline"
          onPress={() => router.push("/(tabs)/insights")}
        />
      </FintechCard>

      {/* 9. Money Map Preview */}
      <FintechCard>
        <SectionHeader
          title="Money Map Preview (30 Days)"
          subtitle="Verified Paytm UPI, Other UPI & Cash channels"
          actionLabel="Open Money Map"
          onAction={() => router.push("/(tabs)/money-map")}
        />
        <CollectionMixChart
          paytmUpi={dashboard.paytm_upi_collections_inr}
          otherUpi={dashboard.other_upi_collections_inr}
          cash={dashboard.cash_collections_inr}
        />
        <View style={styles.coverageMiniWrap}>
          <CoverageProgressBar
            label={`Data Coverage (${dashboard.missing_cash_days} missing cash day(s) never assumed ₹0)`}
            pct={dashboard.data_coverage_pct}
          />
        </View>
      </FintechCard>

      {/* 11. Weekly Collections Chart */}
      <FintechCard>
        <SectionHeader
          title="Weekly Collections Trend"
          subtitle="Verified weekly totals & WoW % change from FastAPI"
        />
        <WeeklyCollectionsBarChart weeks={dashboard.weekly_collections} />
      </FintechCard>

      {/* 12. Supplier Spending Trend + Navigate to What Worked? */}
      <FintechCard>
        <View style={styles.rowBetween}>
          <View style={{ flex: 1 }}>
            <Text style={styles.cardHeading}>Supplier Spending Trend</Text>
            <Text style={styles.subCaption}>
              {dashboard.supplier_trend.weeks_analyzed} weeks analyzed • Spend per ₹100 collected
            </Text>
          </View>
          <StatusBadge label={humanizeCode(trendDir)} tone={trendTone} />
        </View>

        <View style={styles.trendStatsRow}>
          <View style={styles.trendBox}>
            <Text style={styles.microLabel}>EARLIEST WEEK</Text>
            <Text style={styles.trendVal}>
              {formatInr(dashboard.supplier_trend.earliest_week_supplier_per_100_inr, {
                decimals: 2,
              })}
            </Text>
          </View>
          <View style={styles.trendBox}>
            <Text style={styles.microLabel}>LATEST WEEK</Text>
            <Text style={[styles.trendVal, { color: Colors.cyanDark }]}>
              {formatInr(dashboard.supplier_trend.latest_week_supplier_per_100_inr, {
                decimals: 2,
              })}
            </Text>
          </View>
          <View style={styles.trendBox}>
            <Text style={styles.microLabel}>WEEKLY SLOPE</Text>
            <Text style={styles.trendVal}>
              {dashboard.supplier_trend.slope_per_week_inr_per_100 !== null
                ? formatInr(dashboard.supplier_trend.slope_per_week_inr_per_100, {
                    decimals: 2,
                    showSign: true,
                  })
                : "—"}
            </Text>
          </View>
        </View>

        {dashboard.supplier_trend.top_suppliers.slice(0, 3).map((sup) => (
          <View key={sup.supplier_name} style={styles.supplierLine}>
            <Text style={styles.supplierNameText} numberOfLines={1}>
              {sup.supplier_name}
            </Text>
            <Text style={styles.supplierShareText}>
              {formatInr(sup.total_spend_inr)} ({formatPercent(sup.share_of_supplier_spend_pct)})
            </Text>
          </View>
        ))}

        <View style={{ marginTop: Spacing.md }}>
          <PrimaryButton
            label="Explore What Worked? (Peer DiD)"
            variant="outline"
            icon="analytics-outline"
            onPress={() => router.push("/what-worked")}
          />
        </View>
      </FintechCard>

      {/* 13. Recent Business Activity (Tap Any Row -> Transaction Details) */}
      <SectionHeader
        title="Recent Business Activity"
        subtitle="Tap any transaction for verified ledger details"
        actionLabel="Audit Log"
        onAction={() => router.push("/(tabs)/activity")}
      />
      <FintechCard padded={false}>
        {dashboard.recent_transactions.length === 0 ? (
          <View style={{ padding: Spacing.lg }}>
            <Text style={styles.bodyText}>No recent business transactions recorded.</Text>
          </View>
        ) : (
          dashboard.recent_transactions.slice(0, 6).map((tx, idx, arr) => {
            const isInflow = tx.direction === "INFLOW";
            return (
              <Pressable
                key={tx.id}
                onPress={() => router.push(`/transaction/${tx.id}`)}
                accessibilityRole="button"
                accessibilityLabel={`Open transaction ${tx.counterparty || tx.category}`}
                style={({ pressed }) => [
                  styles.txRow,
                  idx < arr.length - 1 && styles.txRowBorder,
                  pressed && { backgroundColor: Colors.surfaceSubtle },
                ]}
              >
                <View
                  style={[
                    styles.txIconCircle,
                    { backgroundColor: isInflow ? Colors.successBg : Colors.warningBg },
                  ]}
                >
                  <Ionicons
                    name={isInflow ? "arrow-down-outline" : "arrow-up-outline"}
                    size={18}
                    color={isInflow ? Colors.success : Colors.warning}
                  />
                </View>

                <View style={{ flex: 1 }}>
                  <Text style={styles.txTitle} numberOfLines={1}>
                    {tx.counterparty || humanizeCode(tx.category)}
                  </Text>
                  <Text style={styles.txSub} numberOfLines={1}>
                    {humanizeCode(tx.channel)} • {formatDateTime(tx.occurred_at)}
                  </Text>
                </View>

                <View style={styles.txRight}>
                  <Text
                    style={[
                      styles.txAmount,
                      { color: isInflow ? Colors.success : Colors.textPrimary },
                    ]}
                  >
                    {isInflow ? "+" : "-"}
                    {formatInr(tx.amount_inr)}
                  </Text>
                  <Ionicons name="chevron-forward" size={14} color={Colors.textMuted} />
                </View>
              </Pressable>
            );
          })
        )}
      </FintechCard>
    </ScrollView>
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
  greetingRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.md,
  },
  greetingText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
  },
  storeTitle: {
    ...Typography.screenTitle,
    color: Colors.textPrimary,
  },
  storeMeta: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 1,
  },
  headerControls: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.xs,
  },
  refreshIconBtn: {
    width: 44,
    height: 44,
    borderRadius: Radii.md,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  demoBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    backgroundColor: Colors.cyanSoft,
    borderColor: Colors.cyanBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm + 2,
    marginBottom: Spacing.md,
  },
  demoBannerText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "600",
    flex: 1,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.xs,
  },
  heroEyebrow: {
    ...Typography.micro,
    color: Colors.cyan,
    letterSpacing: 0.7,
  },
  heroAmount: {
    ...Typography.heroAmount,
    color: Colors.textOnDark,
    marginVertical: Spacing.xs,
  },
  todayChannelsRow: {
    flexDirection: "row",
    gap: Spacing.sm,
    backgroundColor: "rgba(255,255,255,0.09)",
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginTop: Spacing.sm,
  },
  todayChannelItem: {
    flex: 1,
  },
  todayChannelLabel: {
    fontSize: 11,
    color: Colors.textOnDarkMuted,
    fontWeight: "500",
  },
  todayChannelVal: {
    fontSize: 14,
    fontWeight: "700",
    color: Colors.textOnDark,
    marginTop: 2,
  },
  heroFooterRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: Spacing.md,
    paddingTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.14)",
  },
  heroFooterText: {
    ...Typography.caption,
    color: Colors.textOnDarkMuted,
  },
  heroLinkBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    minHeight: 36,
  },
  heroLinkText: {
    ...Typography.caption,
    color: Colors.cyan,
    fontWeight: "700",
  },
  kpiRow: {
    flexDirection: "row",
    gap: Spacing.md,
    marginBottom: Spacing.md,
  },
  healthHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
  },
  scoreBadge: {
    width: 68,
    height: 68,
    borderRadius: 34,
    backgroundColor: Colors.navy,
    borderWidth: 3,
    borderColor: Colors.cyan,
    alignItems: "center",
    justifyContent: "center",
  },
  scoreNumber: {
    fontSize: 22,
    fontWeight: "800",
    color: Colors.textOnDark,
    lineHeight: 24,
  },
  scoreOutOf: {
    fontSize: 10,
    fontWeight: "600",
    color: Colors.cyan,
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.navy,
  },
  healthSummary: {
    ...Typography.caption,
    color: Colors.textSecondary,
    marginTop: 2,
  },
  toggleBreakdownBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    minHeight: TouchTarget.minHeight,
    marginTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  toggleBreakdownText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
  },
  breakdownWrap: {
    paddingTop: Spacing.sm,
  },
  pendingReorderActiveCard: {
    borderColor: Colors.warningBorder,
    borderWidth: 1.5,
  },
  pendingReorderEmptyCard: {
    borderColor: Colors.border,
  },
  inlineIconTitle: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    flex: 1,
  },
  pendingProduct: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
    marginTop: Spacing.xs,
  },
  pendingMeta: {
    ...Typography.bodyMedium,
    color: Colors.navy,
    marginTop: 2,
    marginBottom: Spacing.sm,
  },
  pendingBadges: {
    flexDirection: "row",
    gap: Spacing.sm,
    marginBottom: Spacing.md,
  },
  aiInsightCard: {
    borderTopWidth: 3,
    borderTopColor: Colors.cyan,
  },
  aiHeadline: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
    marginTop: Spacing.xs,
    marginBottom: 4,
  },
  bodyText: {
    ...Typography.body,
    color: Colors.textSecondary,
    marginBottom: Spacing.md,
  },
  aiRecPill: {
    backgroundColor: Colors.cyanSoft,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginBottom: Spacing.md,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
  },
  aiRecText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "600",
  },
  coverageMiniWrap: {
    marginTop: Spacing.md,
    paddingTop: Spacing.md,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  subCaption: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  trendStatsRow: {
    flexDirection: "row",
    gap: Spacing.sm,
    marginVertical: Spacing.md,
  },
  trendBox: {
    flex: 1,
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    padding: Spacing.sm + 2,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  microLabel: {
    fontSize: 10,
    fontWeight: "700",
    color: Colors.textMuted,
  },
  trendVal: {
    ...Typography.cardTitle,
    color: Colors.navy,
    marginTop: 2,
  },
  supplierLine: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 6,
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
    gap: Spacing.sm,
  },
  supplierNameText: {
    ...Typography.caption,
    color: Colors.textPrimary,
    flex: 1,
  },
  supplierShareText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  txRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    paddingHorizontal: Spacing.lg,
    paddingVertical: Spacing.md,
    minHeight: 64,
  },
  txRowBorder: {
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  txIconCircle: {
    width: 38,
    height: 38,
    borderRadius: 19,
    alignItems: "center",
    justifyContent: "center",
  },
  txTitle: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.textPrimary,
  },
  txSub: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  txRight: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
  },
  txAmount: {
    ...Typography.cardTitle,
    fontSize: 14,
  },
});
