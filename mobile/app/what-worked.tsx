/**
 * Screen 8: What Worked? (Major Product Differentiator)
 * Peer-Controlled Difference-in-Differences (DiD) outcome measurement powered by:
 *   - GET  /api/v1/analytics/what-worked
 *   - POST /api/v1/ai/what-worked-explanation
 *   - GET  /api/v1/analytics/validation-checks (Live Planted-Effect & Placebo Proof Pack)
 *
 * Rules strictly enforced:
 * - Zero financial or statistical calculations in the mobile frontend (100% Python backend).
 * - Gemini only explains verified Python results (never computes or overrides causal verdicts).
 * - When statistical evidence is insufficient, NEVER claims improvement — displays
 *   "Not enough data to establish an improvement." verbatim with backend-verified reasons why.
 * - Explicitly displays "Illustrative demo data" labels whenever seeded demo data is shown.
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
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

import { CoverageProgressBar, DiDComparisonChart } from "@/components/Charts";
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
import { ErrorState, LoadingState } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import {
  StatisticalValidationSuiteResponse,
  WhatWorkedAIResponse,
  WhatWorkedDiDResponse,
} from "@/types/api";
import {
  formatInr,
  formatPercent,
  formatShortDate,
  humanizeCode,
} from "@/utils/formatters";

const INSUFFICIENT_HEADLINE = "Not enough data to establish an improvement.";

const PERIOD_PRESETS: Array<{ label: string; days: number }> = [
  { label: "7d vs 7d", days: 7 },
  { label: "14d vs 14d", days: 14 },
  { label: "21d vs 21d", days: 21 },
];

export default function WhatWorkedScreen() {
  const router = useRouter();
  const { language, setLanguage } = useMerchant();

  const [periodDays, setPeriodDays] = useState<number>(14);
  const [did, setDid] = useState<WhatWorkedDiDResponse | null>(null);
  const [aiExp, setAiExp] = useState<WhatWorkedAIResponse | null>(null);
  const [aiError, setAiError] = useState<string | null>(null);
  const [validation, setValidation] =
    useState<StatisticalValidationSuiteResponse | null>(null);
  const [validationLoading, setValidationLoading] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadWhatWorked = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else if (!hasLoadedRef.current) setLoading(true);
      else setRefreshing(true);

      setError(null);
      setAiError(null);

      try {
        // Fetch verified deterministic DiD first (always authoritative)
        const didRes = await pulseApi.getWhatWorkedDiD(periodDays, periodDays);
        setDid(didRes);
        hasLoadedRef.current = true;

        // Fetch Gemini plain-language explanation of the verified Python result
        try {
          const aiRes = await pulseApi.generateWhatWorkedExplanation(
            language,
            periodDays,
            periodDays
          );
          setAiExp(aiRes);
        } catch (aiErr: unknown) {
          setAiExp(null);
          setAiError(
            aiErr instanceof Error
              ? aiErr.message
              : "AI explanation is temporarily unavailable. All verified Python figures are shown above."
          );
        }
      } catch (err: unknown) {
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load What Worked? statistical results from FastAPI."
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [language, periodDays]
  );

  useEffect(() => {
    void loadWhatWorked(false);
  }, [loadWhatWorked]);

  const handleRunProofPack = async () => {
    setValidationLoading(true);
    setValidationError(null);
    try {
      const res = await pulseApi.getValidationChecks();
      setValidation(res);
    } catch (err: unknown) {
      setValidationError(
        err instanceof Error
          ? err.message
          : "Could not execute live validation checks."
      );
    } finally {
      setValidationLoading(false);
    }
  };

  if (loading && !did) {
    return (
      <LoadingState message="Computing peer-controlled Difference-in-Differences on Python backend..." />
    );
  }

  if (error && !did) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState
          message={error}
          onRetry={() => void loadWhatWorked(false)}
        />
      </ScrollView>
    );
  }

  if (!did) return null;

  const improved = did.causal_improvement_established;
  const coverage = did.data_coverage ?? null;
  const ciHasBounds =
    did.confidence_interval.lower_bound_per_100 !== null &&
    did.confidence_interval.upper_bound_per_100 !== null;
  const insufficiencyReasons =
    did.insufficiency_reasons && did.insufficiency_reasons.length > 0
      ? did.insufficiency_reasons
      : did.limitations.slice(0, 2);

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadWhatWorked(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      {/* Top Bar: Title + Language Toggle */}
      <View style={styles.topRow}>
        <View style={{ flex: 1 }}>
          <Text style={styles.heading}>What Worked?</Text>
          <Text style={styles.subHeading}>
            Peer-controlled Difference-in-Differences · Verified in Python
          </Text>
        </View>
        <LanguageToggle
          language={language}
          onChange={(lang) => void setLanguage(lang)}
        />
      </View>

      {/* Explicit Illustrative Demo Data Indicator */}
      {did.is_seeded_demo_data ? (
        <View style={styles.demoBanner}>
          <Ionicons
            name="information-circle-outline"
            size={18}
            color={Colors.navy}
          />
          <Text style={styles.demoBannerText}>
            {did.demo_data_label ||
              "Illustrative demo data — seeded store ledger & synthetic consented peer cohort"}
          </Text>
        </View>
      ) : null}

      {/* Comparison Period Selector (Functional Interactive Control) */}
      <View style={styles.periodRow} accessibilityRole="radiogroup">
        {PERIOD_PRESETS.map((preset) => {
          const active = periodDays === preset.days;
          return (
            <Pressable
              key={preset.days}
              onPress={() => setPeriodDays(preset.days)}
              accessibilityRole="radio"
              accessibilityState={{ selected: active }}
              style={[styles.periodBtn, active && styles.periodBtnActive]}
            >
              <Text
                style={[styles.periodText, active && styles.periodTextActive]}
              >
                {preset.label}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {error ? (
        <ErrorState
          title="Refresh Issue"
          message={error}
          onRetry={() => void loadWhatWorked(true)}
        />
      ) : null}

      {/* Dominant Focal Anchor: Verdict & DiD Effect Hero Card */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.eyebrow}>
            {improved
              ? "Verified Difference-in-Differences Effect"
              : "Causal Evidence Check"}
          </Text>
          <StatusBadge
            label={`Confidence: ${did.confidence_classification}`}
            tone={toneForActionStatus(did.confidence_classification)}
          />
        </View>

        {improved ? (
          <>
            <Text style={styles.heroAmount}>
              {formatInr(did.estimated_did_effect_per_100, {
                decimals: 2,
                showSign: true,
              })}
              <Text style={styles.heroUnit}> / ₹100 collected</Text>
            </Text>
            <View style={styles.verdictStatusRow}>
              <Ionicons
                name="checkmark-circle"
                size={18}
                color={Colors.cyan}
              />
              <Text style={styles.verdictHeadline}>
                Statistically supported supplier efficiency improvement
              </Text>
            </View>
            <Text style={styles.verdictText}>{did.verdict_message}</Text>
          </>
        ) : (
          <>
            <View style={styles.verdictStatusRow}>
              <Ionicons
                name="alert-circle"
                size={20}
                color={Colors.warning}
              />
              <Text style={styles.insufficientHeroTitle}>
                {INSUFFICIENT_HEADLINE}
              </Text>
            </View>
            <Text style={styles.verdictSubtle}>
              Estimated DiD Effect:{" "}
              {did.estimated_did_effect_per_100 !== null
                ? `${formatInr(did.estimated_did_effect_per_100, {
                    decimals: 2,
                    showSign: true,
                  })} per ₹100 collected`
                : "Unavailable (sample check failed)"}
            </Text>
          </>
        )}

        {/* 95% Confidence Interval Box */}
        <View style={styles.ciFooterBox}>
          <View style={styles.ciFooterCol}>
            <Text style={styles.ciLabel}>
              {did.confidence_interval.confidence_level_pct}% Confidence
              Interval
            </Text>
            <Text style={styles.ciValue}>
              {ciHasBounds
                ? `[${formatInr(did.confidence_interval.lower_bound_per_100, {
                    decimals: 2,
                    showSign: true,
                  })}, ${formatInr(
                    did.confidence_interval.upper_bound_per_100,
                    { decimals: 2, showSign: true }
                  )}]`
                : "Unavailable"}
            </Text>
          </View>
          <View style={styles.ciFooterColRight}>
            <Text style={styles.ciLabel}>Eligible Peers</Text>
            <Text style={styles.ciValue}>
              {did.sample_size.eligible_peer_count} stores
            </Text>
          </View>
        </View>
      </HeroNavyCard>

      {/* Plain-Language Relative Outcome Card (+ Why Evidence Is Insufficient) */}
      <FintechCard>
        <SectionHeader
          title="Did Your Store Improve vs. Similar Merchants?"
          subtitle="Plain-language summary of the Python statistical verdict"
        />
        <Text style={styles.plainVerdictText}>
          {did.plain_language_verdict || did.verdict_message}
        </Text>

        {!improved ? (
          <View style={styles.whyBox}>
            <View style={styles.whyHeaderRow}>
              <Ionicons
                name="shield-outline"
                size={18}
                color={Colors.warning}
              />
              <Text style={styles.whyTitle}>
                Why We Do Not Claim an Improvement Yet
              </Text>
            </View>
            {insufficiencyReasons.map((reason, idx) => (
              <Text key={idx} style={styles.whyItem}>
                • {reason}
              </Text>
            ))}
          </View>
        ) : null}
      </FintechCard>

      {/* Core Metric Tiles: Before, After, Similar Merchants, Eligible Peers */}
      <SectionHeader
        title="Supplier Spend per ₹100 Collected"
        subtitle={`${formatShortDate(
          did.methodology.baseline_start
        )} – ${formatShortDate(
          did.methodology.baseline_end
        )} (Before) vs ${formatShortDate(
          did.methodology.post_start
        )} – ${formatShortDate(did.methodology.post_end)} (After)`}
      />

      <View style={styles.tileRow}>
        <MetricTile
          label="Your Store — Before"
          value={formatInr(did.merchant_baseline_supplier_per_100, {
            decimals: 2,
          })}
          sublabel={`${did.sample_size.merchant_baseline_days} active days`}
          accentColor={Colors.navy}
        />
        <MetricTile
          label="Your Store — After"
          value={formatInr(did.merchant_post_supplier_per_100, {
            decimals: 2,
          })}
          sublabel={
            did.merchant_change_per_100 !== null
              ? `Change: ${formatInr(did.merchant_change_per_100, {
                  decimals: 2,
                  showSign: true,
                })}`
              : `${did.sample_size.merchant_post_days} active days`
          }
          accentColor={Colors.cyan}
        />
      </View>

      <View style={styles.tileRow}>
        <MetricTile
          label="Similar Merchants — Before"
          value={
            did.peer_baseline_supplier_per_100 !== null
              ? formatInr(did.peer_baseline_supplier_per_100, { decimals: 2 })
              : "Withheld"
          }
          sublabel={
            did.sample_size.peer_sample_sufficient
              ? `${did.sample_size.eligible_peer_count} consented peers`
              : `Needs ≥${did.sample_size.min_peers_required} peers`
          }
          accentColor={Colors.chartPeer}
        />
        <MetricTile
          label="Similar Merchants — After"
          value={
            did.peer_post_supplier_per_100 !== null
              ? formatInr(did.peer_post_supplier_per_100, { decimals: 2 })
              : "Withheld"
          }
          sublabel={
            did.peer_group_change_per_100 !== null
              ? `Peer Change: ${formatInr(did.peer_group_change_per_100, {
                  decimals: 2,
                  showSign: true,
                })}`
              : "Privacy protected"
          }
          accentColor={Colors.textSecondary}
        />
      </View>

      {/* Visual Comparison Chart + 95% Confidence Interval Plot */}
      <FintechCard>
        <SectionHeader
          title="Before vs. After Comparison Chart"
          subtitle="Your store alongside matched consented stores that did not act"
        />
        <DiDComparisonChart
          merchantBaseline={did.merchant_baseline_supplier_per_100}
          merchantPost={did.merchant_post_supplier_per_100}
          merchantChange={did.merchant_change_per_100}
          peerBaseline={did.peer_baseline_supplier_per_100}
          peerPost={did.peer_post_supplier_per_100}
          peerChange={did.peer_group_change_per_100}
          didEffect={did.estimated_did_effect_per_100}
          ciLower={did.confidence_interval.lower_bound_per_100}
          ciUpper={did.confidence_interval.upper_bound_per_100}
          causalEstablished={did.causal_improvement_established}
        />
        {did.is_seeded_demo_data ? (
          <Text style={styles.chartDemoFootnote}>
            Illustrative demo data · All values calculated by the Python DiD
            engine.
          </Text>
        ) : null}
      </FintechCard>

      {/* Data Coverage Card (Item 9) */}
      {coverage ? (
        <FintechCard>
          <View style={styles.rowBetween}>
            <View style={{ flex: 1 }}>
              <Text style={styles.cardHeading}>Comparison Window Data Coverage</Text>
              <Text style={styles.cardSub}>
                Higher record completeness sharpens causal accuracy
              </Text>
            </View>
            <StatusBadge
              label={formatPercent(coverage.overall_data_coverage_pct)}
              tone={
                Number(coverage.overall_data_coverage_pct) >= 95
                  ? "success"
                  : Number(coverage.overall_data_coverage_pct) >= 75
                  ? "cyan"
                  : "warning"
              }
            />
          </View>

          <CoverageProgressBar
            label={`Overall Data Coverage (${coverage.total_operating_days} operating days)`}
            pct={coverage.overall_data_coverage_pct}
          />
          <CoverageProgressBar
            label={`Cash-Day Completeness (${coverage.days_with_cash_logged}/${coverage.total_operating_days} days logged)`}
            pct={coverage.cash_day_coverage_pct}
          />
          <CoverageProgressBar
            label={`Categorized Transactions (${coverage.categorized_transactions}/${coverage.total_non_transfer_transactions})`}
            pct={coverage.categorized_coverage_pct}
          />
          <CoverageProgressBar
            label={`Complete Expense Records (${coverage.complete_expense_records}/${coverage.total_expense_records})`}
            pct={coverage.expense_completeness_pct}
          />

          {coverage.open_gaps_count > 0 || coverage.missing_cash_days > 0 ? (
            <View style={styles.gapActionWrap}>
              <Text style={styles.gapHint}>
                {coverage.missing_cash_days} missing cash day(s) and{" "}
                {coverage.open_gaps_count} open gap(s) detected. Missing cash is
                never assumed to be ₹0.
              </Text>
              <PrimaryButton
                label="Review Smart Gap-Filling"
                variant="outline"
                icon="sparkles-outline"
                onPress={() => router.push("/gap-filling")}
              />
            </View>
          ) : null}
        </FintechCard>
      ) : null}

      {/* Gemini AI Plain-Language Explanation Card (Item 10) */}
      <FintechCard>
        <View style={styles.rowBetween}>
          <View style={styles.aiTag}>
            <Ionicons name="sparkles" size={16} color={Colors.cyanDark} />
            <Text style={styles.aiTagText}>
              AI Explanation ({language === "hi" ? "हिन्दी" : "English"})
            </Text>
          </View>
          {aiExp ? (
            <StatusBadge
              label={
                aiExp.causal_guard_passed
                  ? aiExp.fallback_used
                    ? "Verified Summary"
                    : "Gemini · Guard OK"
                  : "Causal Guard Active"
              }
              tone={aiExp.causal_guard_passed ? "success" : "warning"}
            />
          ) : null}
        </View>

        <Text style={styles.aiRoleNote}>
          Gemini only explains verified Python statistics — it never calculates
          rupee figures or overrides statistical significance.
        </Text>

        {aiExp ? (
          <>
            <Text style={styles.cardHeading}>
              {aiExp.explanation_card.title}
            </Text>
            <Text style={styles.bodyText}>
              {aiExp.explanation_card.explanation}
            </Text>

            {aiExp.explanation_card.supporting_verified_figures.length > 0 ? (
              <View style={styles.verifiedGrid}>
                {aiExp.explanation_card.supporting_verified_figures.map(
                  (fig, idx) => (
                    <View
                      key={`${fig.label}-${idx}`}
                      style={styles.verifiedTile}
                    >
                      <Text style={styles.verifiedLabel}>{fig.label}</Text>
                      <Text style={styles.verifiedValue}>{fig.value}</Text>
                    </View>
                  )
                )}
              </View>
            ) : null}

            <View style={styles.recBox}>
              <Text style={styles.recTitle}>Recommended Next Step</Text>
              <Text style={styles.recBody}>
                {aiExp.explanation_card.recommendation}
              </Text>
              <Text style={styles.benefitText}>
                Potential Benefit: {aiExp.explanation_card.potential_benefit}
              </Text>
            </View>
          </>
        ) : aiError ? (
          <Text style={styles.bodyText}>{aiError}</Text>
        ) : (
          <Text style={styles.bodyText}>
            Loading AI explanation of verified results...
          </Text>
        )}
      </FintechCard>

      {/* Comparison Period, Peer Cohort, Privacy & Limitations */}
      <FintechCard>
        <SectionHeader
          title="Comparison Period, Cohort & Peer Privacy"
          subtitle="Aggregated statistics only — zero individual peer records exposed"
        />
        <MetaLine label="Method" value={did.methodology.methodology_name} />
        <MetaLine
          label="Before Period (Baseline)"
          value={`${formatShortDate(
            did.methodology.baseline_start
          )} – ${formatShortDate(did.methodology.baseline_end)} (${
            did.sample_size.merchant_baseline_days
          }d)`}
        />
        <MetaLine
          label="After Period (Post-Action)"
          value={`${formatShortDate(
            did.methodology.post_start
          )} – ${formatShortDate(did.methodology.post_end)} (${
            did.sample_size.merchant_post_days
          }d)`}
        />
        <MetaLine
          label="Eligible Consented Peers"
          value={`${did.sample_size.eligible_peer_count} stores (min ${did.sample_size.min_peers_required})`}
        />
        <MetaLine
          label="Peer Cohort Match"
          value={`${humanizeCode(did.methodology.matching_category)} · ${
            did.methodology.matching_city
          } · ${humanizeCode(did.methodology.matching_revenue_band)}`}
        />
        <MetaLine
          label="Non-Consented Peers Excluded"
          value={String(did.methodology.excluded_non_consented_peers_count)}
        />
        {did.methodology.excluded_mismatched_cohort_peers_count !== undefined ? (
          <MetaLine
            label="Mismatched Cohort Peers Excluded"
            value={String(
              did.methodology.excluded_mismatched_cohort_peers_count
            )}
          />
        ) : null}
        {did.confidence_interval.standard_error !== null ? (
          <MetaLine
            label="Standard Error / t-Statistic"
            value={`SE ₹${did.confidence_interval.standard_error} · t = ${
              did.confidence_interval.t_statistic ?? "—"
            }`}
          />
        ) : null}

        <Text style={styles.limHeader}>Key Statistical Limitations</Text>
        {did.limitations.map((lim, idx) => (
          <Text key={idx} style={styles.limText}>
            • {lim}
          </Text>
        ))}
      </FintechCard>

      {/* Live Proof Pack Self-Verification (Planted-Effect & Placebo Tests) */}
      <FintechCard>
        <SectionHeader
          title="Live Statistical Proof Check"
          subtitle="Verify that the Python engine detects real gains and rejects false positives"
        />
        <Text style={styles.cardSubCopy}>
          Run a live planted-effect test (known -₹6.00/₹100 saving) and a
          zero-effect placebo test directly on the FastAPI backend.
        </Text>

        <PrimaryButton
          label={
            validation
              ? "Re-Run Planted-Effect & Placebo Check"
              : "Run Planted-Effect & Placebo Check"
          }
          variant="outline"
          icon="flask-outline"
          loading={validationLoading}
          onPress={() => void handleRunProofPack()}
        />

        {validationError ? (
          <Text style={styles.valError}>{validationError}</Text>
        ) : null}

        {validation ? (
          <View style={styles.valWrap}>
            <View style={styles.valBox}>
              <View style={styles.rowBetween}>
                <Text style={styles.valTitle}>
                  {validation.planted_effect_check.scenario_name}
                </Text>
                <StatusBadge
                  label={
                    validation.planted_effect_check.passed ? "PASS" : "FAIL"
                  }
                  tone={
                    validation.planted_effect_check.passed
                      ? "success"
                      : "danger"
                  }
                />
              </View>
              <Text style={styles.valDetail}>
                Estimated:{" "}
                {formatInr(
                  validation.planted_effect_check.estimated_did_effect_per_100,
                  { decimals: 2, showSign: true }
                )}{" "}
                · 95% CI: [
                {formatInr(validation.planted_effect_check.ci_lower_95, {
                  decimals: 2,
                  showSign: true,
                })}
                ,{" "}
                {formatInr(validation.planted_effect_check.ci_upper_95, {
                  decimals: 2,
                  showSign: true,
                })}
                ]
              </Text>
            </View>

            <View style={styles.valBox}>
              <View style={styles.rowBetween}>
                <Text style={styles.valTitle}>
                  {validation.placebo_check.scenario_name}
                </Text>
                <StatusBadge
                  label={validation.placebo_check.passed ? "PASS" : "FAIL"}
                  tone={validation.placebo_check.passed ? "success" : "danger"}
                />
              </View>
              <Text style={styles.valDetail}>
                True Effect: ₹0.00 · Verdict:{" "}
                {validation.placebo_check.verdict_message}
              </Text>
            </View>
          </View>
        ) : null}
      </FintechCard>
    </ScrollView>
  );
}

function MetaLine({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.metaLine}>
      <Text style={styles.metaLabel}>{label}</Text>
      <Text style={styles.metaValue}>{value}</Text>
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
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    marginBottom: Spacing.md,
  },
  heading: {
    ...Typography.screenTitle,
    color: Colors.textPrimary,
  },
  subHeading: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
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
    lineHeight: 17,
  },
  periodRow: {
    flexDirection: "row",
    gap: Spacing.xs + 2,
    backgroundColor: Colors.surface,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: 4,
    marginBottom: Spacing.md,
  },
  periodBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.sm,
    alignItems: "center",
    justifyContent: "center",
  },
  periodBtnActive: {
    backgroundColor: Colors.navy,
  },
  periodText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textSecondary,
  },
  periodTextActive: {
    color: Colors.textOnDark,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.sm,
  },
  eyebrow: {
    ...Typography.caption,
    color: Colors.cyan,
    fontWeight: "700",
    flex: 1,
  },
  heroAmount: {
    ...Typography.heroAmount,
    color: Colors.textOnDark,
    marginBottom: Spacing.xs,
  },
  heroUnit: {
    fontSize: 14,
    fontWeight: "600",
    color: "#B9D4EC",
  },
  verdictStatusRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    marginBottom: Spacing.xs,
  },
  verdictHeadline: {
    ...Typography.cardTitle,
    color: Colors.cyan,
    flex: 1,
  },
  insufficientHeroTitle: {
    ...Typography.screenTitle,
    fontSize: 20,
    lineHeight: 26,
    color: Colors.textOnDark,
    flex: 1,
  },
  verdictText: {
    ...Typography.body,
    color: "#D8E8F8",
    lineHeight: 20,
    marginBottom: Spacing.md,
  },
  verdictSubtle: {
    ...Typography.caption,
    color: "#B9D4EC",
    marginTop: 2,
    marginBottom: Spacing.md,
  },
  ciFooterBox: {
    flexDirection: "row",
    justifyContent: "space-between",
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.16)",
    paddingTop: Spacing.md,
    gap: Spacing.md,
  },
  ciFooterCol: {
    flex: 1,
  },
  ciFooterColRight: {
    alignItems: "flex-end",
  },
  ciLabel: {
    fontSize: 11,
    color: "#9FC6E8",
    marginBottom: 2,
  },
  ciValue: {
    ...Typography.caption,
    color: Colors.cyan,
    fontWeight: "700",
  },
  plainVerdictText: {
    ...Typography.bodyMedium,
    color: Colors.textPrimary,
    lineHeight: 22,
  },
  whyBox: {
    marginTop: Spacing.md,
    backgroundColor: Colors.warningBg,
    borderColor: Colors.warningBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    padding: Spacing.md,
    gap: Spacing.xs,
  },
  whyHeaderRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.xs + 2,
    marginBottom: 2,
  },
  whyTitle: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    flex: 1,
  },
  whyItem: {
    ...Typography.caption,
    color: Colors.textSecondary,
    lineHeight: 18,
  },
  tileRow: {
    flexDirection: "row",
    gap: Spacing.md,
    marginBottom: Spacing.md,
  },
  chartDemoFootnote: {
    fontSize: 11,
    color: Colors.textMuted,
    marginTop: Spacing.md,
    paddingTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.navy,
    marginBottom: 4,
  },
  cardSub: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  cardSubCopy: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 20,
    marginBottom: Spacing.md,
  },
  gapActionWrap: {
    marginTop: Spacing.sm,
    paddingTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
    gap: Spacing.sm,
  },
  gapHint: {
    ...Typography.caption,
    color: Colors.textSecondary,
    lineHeight: 18,
  },
  aiTag: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  aiTagText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
  },
  aiRoleNote: {
    fontSize: 11,
    color: Colors.textMuted,
    marginBottom: Spacing.sm,
    lineHeight: 16,
  },
  bodyText: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 21,
    marginBottom: Spacing.md,
  },
  verifiedGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
    marginBottom: Spacing.md,
  },
  verifiedTile: {
    width: "47%",
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.sm + 2,
  },
  verifiedLabel: {
    fontSize: 10,
    color: Colors.textMuted,
  },
  verifiedValue: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
    marginTop: 2,
  },
  recBox: {
    backgroundColor: Colors.cyanSoft,
    borderColor: Colors.cyanBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    padding: Spacing.md,
    gap: Spacing.xs,
  },
  recTitle: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  recBody: {
    ...Typography.bodyMedium,
    color: Colors.textPrimary,
    lineHeight: 20,
  },
  benefitText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "600",
    marginTop: 2,
  },
  metaLine: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 7,
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
    gap: Spacing.sm,
  },
  metaLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  metaValue: {
    ...Typography.caption,
    color: Colors.textPrimary,
    fontWeight: "700",
    flex: 1,
    textAlign: "right",
  },
  limHeader: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    marginTop: Spacing.md,
    marginBottom: 6,
  },
  limText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    lineHeight: 18,
    marginBottom: 4,
  },
  valError: {
    ...Typography.caption,
    color: Colors.danger,
    marginTop: Spacing.sm,
  },
  valWrap: {
    gap: Spacing.sm,
    marginTop: Spacing.md,
  },
  valBox: {
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    padding: Spacing.md,
  },
  valTitle: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
    flex: 1,
  },
  valDetail: {
    ...Typography.caption,
    color: Colors.textSecondary,
    lineHeight: 18,
  },
});
