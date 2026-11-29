/**
 * Screen 4: Business Insights
 * Renders backend-only Gemini language explanations grounded in verified Python metrics
 * (6 mandatory sections: Explanation, Verified Figures, Recommendation, Benefit, Limitations, Coverage)
 * plus MAD statistical anomalies and a direct link to "What Worked?".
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
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import {
  FintechCard,
  LanguageToggle,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
  toneForActionStatus,
} from "@/components/FintechCard";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import {
  BusinessInsightResponse,
  RecommendationSummaryAIResponse,
  StatisticalAnalysisResponse,
  StructuredRecommendation,
} from "@/types/api";
import { formatInr, formatShortDate } from "@/utils/formatters";

const FOCUS_OPTIONS = [
  { key: "OVERALL", label: "Overall" },
  { key: "CASHFLOW", label: "Cashflow" },
  { key: "SUPPLIER_SPEND", label: "Suppliers" },
  { key: "DATA_GAPS", label: "Gaps" },
] as const;

export default function BusinessInsightsScreen() {
  const router = useRouter();
  const { language, setLanguage } = useMerchant();

  const [focus, setFocus] = useState<"OVERALL" | "CASHFLOW" | "SUPPLIER_SPEND" | "DATA_GAPS">("OVERALL");
  const [insightRes, setInsightRes] = useState<BusinessInsightResponse | null>(null);
  const [summaryRes, setSummaryRes] = useState<RecommendationSummaryAIResponse | null>(null);
  const [statsRes, setStatsRes] = useState<StatisticalAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadInsights = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const [ins, sum, stats] = await Promise.all([
          pulseApi.generateBusinessInsight(language, focus, 30),
          pulseApi.generateRecommendationSummary(language, 30),
          pulseApi.getStatisticalOverview(35),
        ]);
        setInsightRes(ins);
        setSummaryRes(sum);
        setStatsRes(stats);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load AI insights.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [language, focus]
  );

  useEffect(() => {
    void loadInsights(false);
  }, [loadInsights]);

  if (loading && !insightRes) {
    return <LoadingState message="Preparing verified business insights..." />;
  }

  if (error && !insightRes) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadInsights(false)} />
      </ScrollView>
    );
  }

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadInsights(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      {/* Top Language & Focus Controls */}
      <View style={styles.headerRow}>
        <View style={{ flex: 1 }}>
          <Text style={styles.leadTitle}>Verified AI Narratives</Text>
          <Text style={styles.leadSub}>
            Language layer only — every figure is calculated by Python/SQL
          </Text>
        </View>
        <LanguageToggle language={language} onChange={(lang) => void setLanguage(lang)} />
      </View>

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.chipRow}
      >
        {FOCUS_OPTIONS.map((item) => {
          const active = focus === item.key;
          return (
            <Pressable
              key={item.key}
              onPress={() => setFocus(item.key)}
              accessibilityRole="button"
              style={[styles.focusChip, active && styles.focusChipActive]}
            >
              <Text style={[styles.focusChipText, active && styles.focusChipTextActive]}>
                {item.label}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>

      {/* Fallback disclosure if Gemini key is not set or timed out */}
      {insightRes?.fallback_used ? (
        <View style={styles.fallbackNotice}>
          <Ionicons name="information-circle-outline" size={18} color={Colors.info} />
          <Text style={styles.fallbackText}>
            Serving verified deterministic language summary ({insightRes.fallback_reason}).
          </Text>
        </View>
      ) : null}

      {/* Primary Focused Insight Card */}
      {insightRes ? (
        <RecommendationCardView card={insightRes.insight} primary />
      ) : null}

      {/* Link to Peer-Controlled What Worked? */}
      <FintechCard style={styles.whatWorkedPromo}>
        <View style={styles.promoRow}>
          <View style={styles.promoIcon}>
            <Ionicons name="analytics" size={22} color={Colors.navy} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={styles.promoTitle}>What Worked? (Peer-Controlled DiD)</Text>
            <Text style={styles.promoSub}>
              Compare your supplier efficiency against 30+ matched consented Kirana stores.
            </Text>
          </View>
        </View>
        <PrimaryButton
          label="Open What Worked?"
          variant="cyan"
          icon="arrow-forward"
          onPress={() => router.push("/what-worked")}
        />
      </FintechCard>

      {/* Executive Recommendations */}
      {summaryRes ? (
        <>
          <SectionHeader
            title="Actionable Recommendations"
            subtitle={summaryRes.executive_summary}
          />
          {summaryRes.recommendations.map((rec, idx) => (
            <RecommendationCardView key={`${rec.title}-${idx}`} card={rec} />
          ))}
        </>
      ) : null}

      {/* Robust MAD Statistical Anomalies */}
      <SectionHeader
        title="Unusual Day Alerts (Median + MAD)"
        subtitle="Deterministic statistical outlier detection"
      />
      {statsRes && statsRes.anomalies.length > 0 ? (
        statsRes.anomalies.map((item, idx) => (
          <FintechCard key={`${item.tx_date}-${idx}`}>
            <View style={styles.rowBetween}>
              <Text style={styles.anomalyTitle}>
                {formatShortDate(item.tx_date)} ({item.weekday_name})
              </Text>
              <StatusBadge
                label={`${item.direction} • ${item.severity}`}
                tone={item.direction === "DROP" ? "danger" : "warning"}
              />
            </View>
            <Text style={styles.anomalyAmount}>
              Observed: {formatInr(item.observed_inr)} vs Median{" "}
              {formatInr(item.baseline_median_inr)}
            </Text>
            <Text style={styles.bodyText}>{item.explanation}</Text>
          </FintechCard>
        ))
      ) : (
        <EmptyState
          icon="pulse-outline"
          title="No unusual daily spikes or drops"
          message="Your recent daily collections and supplier payments stayed within normal weekday ranges."
        />
      )}
    </ScrollView>
  );
}

function RecommendationCardView({
  card,
  primary = false,
}: {
  card: StructuredRecommendation;
  primary?: boolean;
}) {
  return (
    <FintechCard style={primary ? styles.primaryRecCard : undefined}>
      <View style={styles.rowBetween}>
        <Text style={styles.recTitle}>{card.title}</Text>
        <StatusBadge
          label={card.data_coverage_status.status_label.replace(/_/g, " ")}
          tone={toneForActionStatus(card.data_coverage_status.status_label)}
        />
      </View>

      <Text style={styles.sectionMiniLabel}>EXPLANATION</Text>
      <Text style={styles.bodyText}>{card.explanation}</Text>

      <Text style={styles.sectionMiniLabel}>SUPPORTING VERIFIED FIGURES</Text>
      <View style={styles.figuresWrap}>
        {card.supporting_verified_figures.map((fig, idx) => (
          <View key={`${fig.label}-${idx}`} style={styles.figureBox}>
            <Text style={styles.figureLabel}>{fig.label}</Text>
            <Text style={styles.figureValue}>{fig.value}</Text>
          </View>
        ))}
      </View>

      <View style={styles.nextStepBox}>
        <Text style={styles.nextStepHeading}>Recommended Action</Text>
        <Text style={styles.nextStepText}>{card.recommendation}</Text>
        <Text style={styles.benefitText}>Potential Benefit: {card.potential_benefit}</Text>
      </View>

      <Text style={styles.sectionMiniLabel}>LIMITATIONS & DATA COVERAGE</Text>
      {card.relevant_limitations.map((lim, i) => (
        <Text key={i} style={styles.limitationItem}>
          • {lim}
        </Text>
      ))}
    </FintechCard>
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
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    marginBottom: Spacing.md,
  },
  leadTitle: {
    ...Typography.screenTitle,
    color: Colors.textPrimary,
  },
  leadSub: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  chipRow: {
    gap: Spacing.sm,
    paddingBottom: Spacing.md,
  },
  focusChip: {
    minHeight: TouchTarget.minHeight,
    paddingHorizontal: Spacing.lg,
    borderRadius: Radii.full,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  focusChipActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  focusChipText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    fontWeight: "700",
  },
  focusChipTextActive: {
    color: Colors.textOnDark,
  },
  fallbackNotice: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    backgroundColor: Colors.infoBg,
    borderWidth: 1,
    borderColor: Colors.infoBorder,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  fallbackText: {
    ...Typography.caption,
    color: Colors.textPrimary,
    flex: 1,
  },
  primaryRecCard: {
    borderTopWidth: 4,
    borderTopColor: Colors.navy,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.sm,
  },
  recTitle: {
    ...Typography.sectionTitle,
    color: Colors.navy,
    flex: 1,
  },
  sectionMiniLabel: {
    ...Typography.micro,
    color: Colors.textMuted,
    marginTop: Spacing.md,
    marginBottom: 4,
  },
  bodyText: {
    ...Typography.body,
    color: Colors.textSecondary,
  },
  figuresWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
  },
  figureBox: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
    borderWidth: 1,
    borderColor: Colors.border,
    minWidth: "47%",
    flexGrow: 1,
  },
  figureLabel: {
    ...Typography.micro,
    color: Colors.textMuted,
  },
  figureValue: {
    ...Typography.cardTitle,
    color: Colors.navy,
    marginTop: 2,
  },
  nextStepBox: {
    backgroundColor: Colors.cyanSoft,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginTop: Spacing.md,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
  },
  nextStepHeading: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
    marginBottom: 4,
  },
  nextStepText: {
    ...Typography.bodyMedium,
    color: Colors.textPrimary,
  },
  benefitText: {
    ...Typography.caption,
    color: Colors.navyMuted,
    marginTop: 6,
  },
  limitationItem: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginBottom: 3,
  },
  whatWorkedPromo: {
    backgroundColor: Colors.surface,
    borderColor: Colors.cyanBorder,
  },
  promoRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    marginBottom: Spacing.md,
  },
  promoIcon: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: Colors.cyanSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  promoTitle: {
    ...Typography.cardTitle,
    color: Colors.navy,
  },
  promoSub: {
    ...Typography.caption,
    color: Colors.textSecondary,
    marginTop: 2,
  },
  anomalyTitle: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
  },
  anomalyAmount: {
    ...Typography.bodyMedium,
    color: Colors.navy,
    marginBottom: 4,
  },
});
