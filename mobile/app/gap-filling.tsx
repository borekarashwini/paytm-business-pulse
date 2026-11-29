/**
 * Screen 3: Smart Gap-Filling
 * Displays current deterministic Data Coverage, coverage calculation formula, Confirmed vs.
 * Estimated vs. Missing breakdown, missing data categories, and an explicit Confirm & Edit
 * workflow that never modifies financial records before merchant confirmation.
 */

import React, { useCallback, useEffect, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import { CoverageProgressBar } from "@/components/Charts";
import {
  FintechCard,
  HeroNavyCard,
  LanguageToggle,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
} from "@/components/FintechCard";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import {
  GapListResponse,
  GapQuestionItem,
  GapResolutionResponse,
  GapResponsePayload,
  GeneratedGapQuestion,
} from "@/types/api";
import {
  formatInr,
  formatPercent,
  formatShortDate,
  humanizeCode,
} from "@/utils/formatters";

const EXPENSE_CATEGORIES = [
  "SUPPLIER_PAYOUT",
  "OPERATING_EXPENSE",
  "RENT",
  "UTILITY",
  "STAFF",
] as const;

type QueueTab = "OPEN" | "SAVED";
type CategoryFilter = "ALL" | "MISSING_CASH_CLOSE" | "INCOMPLETE_EXPENSE" | "UNCATEGORIZED_TXN";
type CardStage = "VIEW" | "EDIT" | "CONFIRM" | "CONFIRM_DISMISS";

interface DraftAnswerState {
  amountText: string;
  category: string;
  counterparty: string;
  notes: string;
  cashAction: "CONFIRM_ACTUAL" | "RECORD_ESTIMATE";
}

function buildInitialDraft(gap: GapQuestionItem): DraftAnswerState {
  const saved = gap.merchant_response || {};
  const savedAmount =
    typeof saved.amount_inr === "string" || typeof saved.amount_inr === "number"
      ? String(saved.amount_inr)
      : String(gap.suggested_amount_inr);
  const savedCategory =
    typeof saved.category === "string" && saved.category
      ? saved.category
      : gap.suggested_category || "OPERATING_EXPENSE";
  const savedCounterparty =
    typeof saved.counterparty === "string" ? saved.counterparty : "";
  const savedNotes = typeof saved.notes === "string" ? saved.notes : "";
  const savedAction =
    saved.action === "RECORD_ESTIMATE" ? "RECORD_ESTIMATE" : "CONFIRM_ACTUAL";

  return {
    amountText: savedAmount,
    category: savedCategory,
    counterparty: savedCounterparty,
    notes: savedNotes,
    cashAction: savedAction,
  };
}

export default function SmartGapFillingScreen() {
  const router = useRouter();
  const { language, setLanguage } = useMerchant();

  const [queueTab, setQueueTab] = useState<QueueTab>("OPEN");
  const [categoryFilter, setCategoryFilter] = useState<CategoryFilter>("ALL");

  const [gapList, setGapList] = useState<GapListResponse | null>(null);
  const [aiQuestionsById, setAiQuestionsById] = useState<
    Record<string, GeneratedGapQuestion>
  >({});

  const [cardStages, setCardStages] = useState<Record<string, CardStage>>({});
  const [drafts, setDrafts] = useState<Record<string, DraftAnswerState>>({});
  const [cardErrors, setCardErrors] = useState<Record<string, string | null>>({});

  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [lastResolution, setLastResolution] = useState<GapResolutionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadGaps = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const [allGapsRes, aiRes] = await Promise.all([
          pulseApi.listGaps("ALL", 30),
          pulseApi.generateGapQuestions(language, 30).catch(() => null),
        ]);
        setGapList(allGapsRes);

        if (aiRes) {
          const qMap: Record<string, GeneratedGapQuestion> = {};
          for (const q of aiRes.questions) {
            qMap[q.gap_id] = q;
          }
          setAiQuestionsById(qMap);
        }

        setDrafts((prev) => {
          const next = { ...prev };
          for (const g of allGapsRes.gaps) {
            if (!next[g.id]) {
              next[g.id] = buildInitialDraft(g);
            }
          }
          return next;
        });
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load data gaps.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [language]
  );

  useEffect(() => {
    void loadGaps(false);
  }, [loadGaps]);

  const updateDraft = (gapId: string, patch: Partial<DraftAnswerState>) => {
    setDrafts((prev) => ({
      ...prev,
      [gapId]: {
        ...(prev[gapId] || {
          amountText: "",
          category: "OPERATING_EXPENSE",
          counterparty: "",
          notes: "",
          cashAction: "CONFIRM_ACTUAL",
        }),
        ...patch,
      },
    }));
    setCardErrors((prev) => ({ ...prev, [gapId]: null }));
  };

  const setStage = (gapId: string, stage: CardStage) => {
    setCardStages((prev) => ({ ...prev, [gapId]: stage }));
    setCardErrors((prev) => ({ ...prev, [gapId]: null }));
  };

  const validateBeforeConfirm = (gap: GapQuestionItem, draft: DraftAnswerState): string | null => {
    const isCashGap = gap.gap_type === "MISSING_CASH_CLOSE";
    const isIncomplete = gap.gap_type === "INCOMPLETE_EXPENSE";

    if (isCashGap || isIncomplete) {
      const numericAmount = Number(draft.amountText);
      if (!Number.isFinite(numericAmount) || numericAmount <= 0) {
        return "Please enter a valid positive INR amount before confirming.";
      }
    }
    if (isIncomplete && !draft.counterparty.trim()) {
      return "Please enter the vendor / counterparty name to complete this expense.";
    }
    return null;
  };

  const handleOpenConfirm = (gap: GapQuestionItem) => {
    const draft = drafts[gap.id] || buildInitialDraft(gap);
    if (!drafts[gap.id]) {
      setDrafts((prev) => ({ ...prev, [gap.id]: draft }));
    }
    const validationErr = validateBeforeConfirm(gap, draft);
    if (validationErr) {
      setCardErrors((prev) => ({ ...prev, [gap.id]: validationErr }));
      setStage(gap.id, "EDIT");
      return;
    }
    setStage(gap.id, "CONFIRM");
  };

  const handleSubmitConfirmed = async (
    gap: GapQuestionItem,
    isDismiss = false
  ) => {
    const draft = drafts[gap.id] || buildInitialDraft(gap);
    if (!isDismiss) {
      const validationErr = validateBeforeConfirm(gap, draft);
      if (validationErr) {
        setCardErrors((prev) => ({ ...prev, [gap.id]: validationErr }));
        setStage(gap.id, "EDIT");
        return;
      }
    }

    setSubmittingId(gap.id);
    setCardErrors((prev) => ({ ...prev, [gap.id]: null }));
    setError(null);

    try {
      let payload: GapResponsePayload;
      if (isDismiss) {
        payload = {
          action: "DISMISS",
          notes: draft.notes.trim() || "Dismissed after merchant review",
        };
      } else if (gap.gap_type === "MISSING_CASH_CLOSE") {
        payload = {
          action: draft.cashAction,
          amount_inr: Number(draft.amountText),
          notes:
            draft.notes.trim() ||
            (draft.cashAction === "CONFIRM_ACTUAL"
              ? "Merchant confirmed exact cash close via Smart Gap-Filling"
              : "Merchant recorded approximate cash estimate via Smart Gap-Filling"),
        };
      } else if (gap.gap_type === "UNCATEGORIZED_TXN") {
        payload = {
          action: "CATEGORIZE",
          category: draft.category || "OPERATING_EXPENSE",
          counterparty: draft.counterparty.trim() || undefined,
          notes: draft.notes.trim() || "Merchant confirmed transaction category",
        };
      } else {
        payload = {
          action: "COMPLETE_EXPENSE",
          amount_inr: Number(draft.amountText),
          category: draft.category || "OPERATING_EXPENSE",
          counterparty: draft.counterparty.trim(),
          notes: draft.notes.trim() || "Merchant completed expense record",
        };
      }

      const res =
        gap.status === "OPEN"
          ? await pulseApi.respondToGap(gap.id, payload, 30)
          : await pulseApi.editGapResponse(gap.id, payload, 30);

      setLastResolution(res);
      setStage(gap.id, "VIEW");
      setDrafts((prev) => ({ ...prev, [gap.id]: buildInitialDraft(res.gap) }));

      // Refresh backend gaps & Money Map calculations immediately after confirmation
      await loadGaps(true);
    } catch (err: unknown) {
      setCardErrors((prev) => ({
        ...prev,
        [gap.id]: err instanceof Error ? err.message : "Could not save response.",
      }));
    } finally {
      setSubmittingId(null);
    }
  };

  if (loading && !gapList) {
    return <LoadingState message="Analyzing ledger coverage & missing records..." />;
  }

  if (error && !gapList) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadGaps(false)} />
      </ScrollView>
    );
  }

  if (!gapList) return null;

  const cov = gapList.data_coverage;
  const filteredGaps = gapList.gaps.filter((g) => {
    const matchesQueue =
      queueTab === "OPEN" ? g.status === "OPEN" : g.status !== "OPEN";
    const matchesCat =
      categoryFilter === "ALL" ? true : g.gap_type === categoryFilter;
    return matchesQueue && matchesCat;
  });

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadGaps(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      {/* Top Bar */}
      <View style={styles.topRow}>
        <View style={{ flex: 1 }}>
          <Text style={styles.heading}>Smart Gap-Filling</Text>
          <Text style={styles.subHeading}>
            Nothing updates your ledger until you explicitly confirm
          </Text>
        </View>
        <LanguageToggle
          language={language}
          onChange={(lang) => void setLanguage(lang)}
        />
      </View>

      {/* Updated Coverage & Refreshed Financials Banner (Right After Confirmation/Edit) */}
      {lastResolution ? (
        <FintechCard style={styles.updatedBannerCard}>
          <View style={styles.updatedHeader}>
            <Ionicons name="checkmark-circle" size={20} color={Colors.success} />
            <Text style={styles.updatedTitle}>
              Confirmed & Financial Calculations Refreshed
            </Text>
          </View>

          <View style={styles.deltaGrid}>
            <View style={styles.deltaCell}>
              <Text style={styles.deltaLabel}>Overall Coverage</Text>
              <Text style={styles.deltaValue}>
                {formatPercent(lastResolution.data_coverage_before.overall_data_coverage_pct)}{" "}
                →{" "}
                <Text style={{ color: Colors.success }}>
                  {formatPercent(lastResolution.data_coverage_after.overall_data_coverage_pct)}
                </Text>
              </Text>
            </View>
            <View style={styles.deltaCell}>
              <Text style={styles.deltaLabel}>Cash-Day Coverage</Text>
              <Text style={styles.deltaValue}>
                {formatPercent(lastResolution.data_coverage_before.cash_day_coverage_pct)} →{" "}
                {formatPercent(lastResolution.data_coverage_after.cash_day_coverage_pct)}
              </Text>
            </View>
            <View style={styles.deltaCell}>
              <Text style={styles.deltaLabel}>Updated Collections</Text>
              <Text style={styles.deltaValue}>
                {formatInr(lastResolution.updated_total_collections_inr)}
              </Text>
            </View>
            <View style={styles.deltaCell}>
              <Text style={styles.deltaLabel}>Updated Net Cash</Text>
              <Text style={styles.deltaValue}>
                {formatInr(lastResolution.updated_net_cash_movement_inr)}
              </Text>
            </View>
          </View>

          <Pressable
            onPress={() => router.push("/(tabs)/money-map")}
            accessibilityRole="button"
            style={styles.jumpMoneyMapBtn}
          >
            <Text style={styles.jumpMoneyMapText}>Open Updated Money Map</Text>
            <Ionicons name="arrow-forward" size={14} color={Colors.navy} />
          </Pressable>
        </FintechCard>
      ) : null}

      {error ? (
        <ErrorState message={error} onRetry={() => void loadGaps(true)} />
      ) : null}

      {/* 1. Current Data Coverage Hero Card */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.heroKicker}>Current Data Coverage</Text>
          <Text style={styles.heroQueueCount}>
            {gapList.open_count} open · {gapList.resolved_count} confirmed
          </Text>
        </View>

        <Text style={styles.heroPct}>
          {formatPercent(cov.overall_data_coverage_pct)}
        </Text>
        <Text style={styles.heroDesc}>
          Weighted score from FastAPI combining cash closes, categorized transactions, and complete expense records.
        </Text>

        <View style={styles.heroMetricsStrip}>
          <View style={styles.heroMiniStat}>
            <Text style={styles.heroMiniLabel}>Cash Days (45%)</Text>
            <Text style={styles.heroMiniVal}>
              {formatPercent(cov.cash_day_coverage_pct)}
            </Text>
            <Text style={styles.heroMiniSub}>
              {cov.days_with_cash_logged}/{cov.total_operating_days} days
            </Text>
          </View>
          <View style={styles.heroMiniStat}>
            <Text style={styles.heroMiniLabel}>Categorized (30%)</Text>
            <Text style={styles.heroMiniVal}>
              {formatPercent(cov.categorized_coverage_pct)}
            </Text>
            <Text style={styles.heroMiniSub}>
              {cov.categorized_transactions}/{cov.total_non_transfer_transactions} txns
            </Text>
          </View>
          <View style={styles.heroMiniStat}>
            <Text style={styles.heroMiniLabel}>Expenses (25%)</Text>
            <Text style={styles.heroMiniVal}>
              {formatPercent(cov.expense_completeness_pct)}
            </Text>
            <Text style={styles.heroMiniSub}>
              {cov.complete_expense_records}/{cov.total_expense_records} bills
            </Text>
          </View>
        </View>
      </HeroNavyCard>

      {/* 2. Clear Explanation of How Data Coverage is Calculated */}
      <FintechCard>
        <SectionHeader
          title="How Data Coverage is Calculated"
          subtitle="Transparent deterministic formula — zero guesswork"
        />
        <Text style={styles.formulaText}>
          {cov.formula_explanation ||
            "Overall Data Coverage = (45% × Cash-Day Coverage) + (30% × Categorized Transactions) + (25% × Expense Completeness). Missing cash days are never assumed ₹0.00."}
        </Text>

        <View style={{ marginTop: Spacing.md }}>
          <CoverageProgressBar
            label={`Cash-Day Completeness (${cov.days_with_cash_logged}/${cov.total_operating_days} operating days)`}
            pct={cov.cash_day_coverage_pct}
          />
          <CoverageProgressBar
            label={`Transaction Categorization (${cov.categorized_transactions}/${cov.total_non_transfer_transactions} records)`}
            pct={cov.categorized_coverage_pct}
          />
          <CoverageProgressBar
            label={`Expense Details Complete (${cov.complete_expense_records}/${cov.total_expense_records} expenses)`}
            pct={cov.expense_completeness_pct}
          />
        </View>
      </FintechCard>

      {/* 3. Confirmed vs. Estimated vs. Missing Data Distinction */}
      {gapList.actual_vs_estimate ? (
        <FintechCard>
          <SectionHeader
            title="Confirmed vs. Estimated vs. Missing"
            subtitle="Each record carries an explicit confidence classification"
          />
          <View style={styles.trustGrid}>
            <View style={[styles.trustTile, styles.trustConfirmed]}>
              <View style={styles.trustHeader}>
                <Ionicons name="checkmark-circle" size={16} color={Colors.success} />
                <Text style={[styles.trustTag, { color: Colors.success }]}>
                  Confirmed
                </Text>
              </View>
              <Text style={styles.trustValue} numberOfLines={1} adjustsFontSizeToFit>
                {formatInr(gapList.actual_vs_estimate.confirmed_actual_collections_inr)}
              </Text>
              <Text style={styles.trustCaption}>
                {gapList.actual_vs_estimate.actual_records_count} verified actuals
              </Text>
            </View>

            <View style={[styles.trustTile, styles.trustEstimated]}>
              <View style={styles.trustHeader}>
                <Ionicons name="create-outline" size={16} color={Colors.cyanDark} />
                <Text style={[styles.trustTag, { color: Colors.cyanDark }]}>
                  Estimated
                </Text>
              </View>
              <Text style={styles.trustValue} numberOfLines={1} adjustsFontSizeToFit>
                {formatInr(gapList.actual_vs_estimate.merchant_estimate_collections_inr)}
              </Text>
              <Text style={styles.trustCaption}>
                {gapList.actual_vs_estimate.merchant_estimate_records_count} merchant estimates
              </Text>
            </View>

            <View style={[styles.trustTile, styles.trustMissing]}>
              <View style={styles.trustHeader}>
                <Ionicons name="alert-circle-outline" size={16} color={Colors.warning} />
                <Text style={[styles.trustTag, { color: Colors.warning }]}>
                  Missing
                </Text>
              </View>
              <Text style={styles.trustValue} numberOfLines={1} adjustsFontSizeToFit>
                {formatInr(gapList.estimated_unreported_cash_inr)}
              </Text>
              <Text style={styles.trustCaption}>
                {gapList.open_count} open gap(s) ≠ ₹0
              </Text>
            </View>
          </View>
        </FintechCard>
      ) : null}

      {/* 4. Missing Data Categories Summary + Category Filter */}
      <FintechCard>
        <SectionHeader
          title="Missing Data Categories"
          subtitle="Tap a category to filter questions below"
        />
        <View style={styles.catSummaryList}>
          <MissingCategoryRow
            active={categoryFilter === "MISSING_CASH_CLOSE"}
            icon="cash-outline"
            label="Missing Cash Closes"
            detail={`${gapList.missing_cash_days_count ?? cov.missing_cash_days} day(s) without cash close`}
            amount={formatInr(gapList.estimated_unreported_cash_inr)}
            onPress={() =>
              setCategoryFilter((prev) =>
                prev === "MISSING_CASH_CLOSE" ? "ALL" : "MISSING_CASH_CLOSE"
              )
            }
          />
          <MissingCategoryRow
            active={categoryFilter === "INCOMPLETE_EXPENSE"}
            icon="receipt-outline"
            label="Incomplete Expenses"
            detail={`${gapList.incomplete_expense_count ?? cov.incomplete_expense_records} bill(s) missing vendor details`}
            amount={formatInr(gapList.incomplete_expense_inr ?? 0)}
            onPress={() =>
              setCategoryFilter((prev) =>
                prev === "INCOMPLETE_EXPENSE" ? "ALL" : "INCOMPLETE_EXPENSE"
              )
            }
          />
          <MissingCategoryRow
            active={categoryFilter === "UNCATEGORIZED_TXN"}
            icon="pricetag-outline"
            label="Uncategorized Transactions"
            detail={`${gapList.uncategorized_outflow_count ?? cov.uncategorized_transactions} outflow(s) needing category`}
            amount={formatInr(gapList.uncategorized_outflow_inr ?? 0)}
            onPress={() =>
              setCategoryFilter((prev) =>
                prev === "UNCATEGORIZED_TXN" ? "ALL" : "UNCATEGORIZED_TXN"
              )
            }
            last
          />
        </View>
      </FintechCard>

      {/* Queue Switch: Needs Confirmation vs Confirmed & Saved */}
      <View style={styles.queueToggleRow} accessibilityRole="tablist">
        <Pressable
          onPress={() => setQueueTab("OPEN")}
          accessibilityRole="tab"
          accessibilityState={{ selected: queueTab === "OPEN" }}
          style={[
            styles.queueTabBtn,
            queueTab === "OPEN" && styles.queueTabBtnActive,
          ]}
        >
          <Text
            style={[
              styles.queueTabText,
              queueTab === "OPEN" && styles.queueTabTextActive,
            ]}
          >
            Needs Confirmation ({gapList.open_count})
          </Text>
        </Pressable>
        <Pressable
          onPress={() => setQueueTab("SAVED")}
          accessibilityRole="tab"
          accessibilityState={{ selected: queueTab === "SAVED" }}
          style={[
            styles.queueTabBtn,
            queueTab === "SAVED" && styles.queueTabBtnActive,
          ]}
        >
          <Text
            style={[
              styles.queueTabText,
              queueTab === "SAVED" && styles.queueTabTextActive,
            ]}
          >
            Confirmed & Saved ({gapList.resolved_count + gapList.dismissed_count})
          </Text>
        </Pressable>
      </View>

      {categoryFilter !== "ALL" ? (
        <View style={styles.activeFilterRow}>
          <Text style={styles.activeFilterText}>
            Filtered: {humanizeCode(categoryFilter)}
          </Text>
          <Pressable
            onPress={() => setCategoryFilter("ALL")}
            accessibilityRole="button"
            style={styles.clearFilterBtn}
          >
            <Text style={styles.clearFilterText}>Show All</Text>
          </Pressable>
        </View>
      ) : null}

      {/* 5. Gap Questions List (Confirm & Edit Workflow) */}
      {filteredGaps.length === 0 ? (
        <EmptyState
          icon={queueTab === "OPEN" ? "shield-checkmark" : "document-text-outline"}
          title={
            queueTab === "OPEN"
              ? "No open gaps in this view"
              : "No saved responses yet"
          }
          message={
            queueTab === "OPEN"
              ? "Your Money Map cash closes and expenses for this filter are confirmed."
              : "Once you confirm or edit a Smart Gap-Filling question, it will appear here so you can review or edit it anytime."
          }
          actionLabel={categoryFilter !== "ALL" ? "Show All Categories" : undefined}
          onAction={
            categoryFilter !== "ALL" ? () => setCategoryFilter("ALL") : undefined
          }
        />
      ) : (
        filteredGaps.map((gap) => {
          const aiQ = aiQuestionsById[gap.id];
          const stage: CardStage = cardStages[gap.id] || "VIEW";
          const draft = drafts[gap.id] || buildInitialDraft(gap);
          const cardErr = cardErrors[gap.id];
          const isBusy = submittingId === gap.id;
          const isCashGap = gap.gap_type === "MISSING_CASH_CLOSE";
          const isUncat = gap.gap_type === "UNCATEGORIZED_TXN";
          const isIncomplete = gap.gap_type === "INCOMPLETE_EXPENSE";
          const isOpen = gap.status === "OPEN";

          const statusTone =
            gap.status === "DISMISSED"
              ? "neutral"
              : gap.confidence_level === "CONFIRMED"
              ? "success"
              : gap.confidence_level === "ESTIMATED"
              ? "cyan"
              : "warning";

          const statusLabel =
            gap.status === "OPEN"
              ? "Missing · Awaiting Confirmation"
              : gap.status === "DISMISSED"
              ? "Dismissed"
              : gap.confidence_level === "ESTIMATED"
              ? "Saved as Estimate"
              : "Confirmed in Ledger";

          return (
            <FintechCard key={gap.id}>
              {/* Header: Type + Date */}
              <View style={styles.rowBetween}>
                <StatusBadge label={statusLabel} tone={statusTone} />
                <Text style={styles.dateLabel}>{formatShortDate(gap.reference_date)}</Text>
              </View>

              <Text style={styles.gapCategoryKicker}>{humanizeCode(gap.gap_type)}</Text>
              <Text style={styles.questionText}>
                {aiQ?.friendly_question || gap.question_text}
              </Text>
              <Text style={styles.whyText}>
                {aiQ?.why_it_matters || gap.prompt_summary}
              </Text>

              {/* Suggested / Saved Summary Box */}
              {stage === "VIEW" ? (
                <View style={styles.summaryStrip}>
                  <View style={{ flex: 1 }}>
                    <Text style={styles.summaryStripLabel}>
                      {isOpen ? "Suggested Value (Not Saved Yet)" : "Saved Response"}
                    </Text>
                    <Text style={styles.summaryStripValue}>
                      {!isUncat ? formatInr(draft.amountText || gap.suggested_amount_inr) : null}
                      {!isUncat && !isCashGap ? " · " : ""}
                      {!isCashGap ? humanizeCode(draft.category) : "Cash Collection"}
                      {draft.counterparty ? ` · ${draft.counterparty}` : ""}
                    </Text>
                  </View>
                </View>
              ) : null}

              {/* EDIT STAGE: Editable fields (no DB writes yet) */}
              {stage === "EDIT" ? (
                <View style={styles.editPanel}>
                  <Text style={styles.stageBannerText}>
                    Edit Details — Financial records will not change until you confirm
                  </Text>

                  {isCashGap ? (
                    <View style={styles.inputGroup}>
                      <Text style={styles.inputLabel}>Record Classification</Text>
                      <View style={styles.classificationRow}>
                        {(
                          [
                            {
                              key: "CONFIRM_ACTUAL",
                              label: "Confirmed Actual",
                              icon: "checkmark-circle-outline",
                            },
                            {
                              key: "RECORD_ESTIMATE",
                              label: "Merchant Estimate",
                              icon: "create-outline",
                            },
                          ] as const
                        ).map((opt) => {
                          const active = draft.cashAction === opt.key;
                          return (
                            <Pressable
                              key={opt.key}
                              onPress={() =>
                                updateDraft(gap.id, { cashAction: opt.key })
                              }
                              accessibilityRole="radio"
                              accessibilityState={{ selected: active }}
                              style={[
                                styles.classBtn,
                                active && styles.classBtnActive,
                              ]}
                            >
                              <Ionicons
                                name={opt.icon}
                                size={15}
                                color={active ? Colors.textOnDark : Colors.navy}
                              />
                              <Text
                                style={[
                                  styles.classBtnText,
                                  active && styles.classBtnTextActive,
                                ]}
                              >
                                {opt.label}
                              </Text>
                            </Pressable>
                          );
                        })}
                      </View>
                    </View>
                  ) : null}

                  {!isUncat ? (
                    <View style={styles.inputGroup}>
                      <Text style={styles.inputLabel}>Amount (INR ₹)</Text>
                      <TextInput
                        value={draft.amountText}
                        onChangeText={(txt) =>
                          updateDraft(gap.id, { amountText: txt })
                        }
                        keyboardType="decimal-pad"
                        placeholder="Enter INR amount"
                        placeholderTextColor={Colors.textMuted}
                        style={styles.textInput}
                      />
                    </View>
                  ) : null}

                  {isIncomplete || isUncat ? (
                    <View style={styles.inputGroup}>
                      <Text style={styles.inputLabel}>
                        Vendor / Counterparty {isIncomplete ? "(Required)" : "(Optional)"}
                      </Text>
                      <TextInput
                        value={draft.counterparty}
                        onChangeText={(txt) =>
                          updateDraft(gap.id, { counterparty: txt })
                        }
                        placeholder="e.g., Balaji Packaging or Shree Traders"
                        placeholderTextColor={Colors.textMuted}
                        style={styles.textInput}
                      />
                    </View>
                  ) : null}

                  {!isCashGap ? (
                    <View style={styles.inputGroup}>
                      <Text style={styles.inputLabel}>Category</Text>
                      <View style={styles.catGrid}>
                        {EXPENSE_CATEGORIES.map((cat) => {
                          const active = draft.category === cat;
                          return (
                            <Pressable
                              key={cat}
                              onPress={() => updateDraft(gap.id, { category: cat })}
                              accessibilityRole="button"
                              accessibilityState={{ selected: active }}
                              style={[styles.catBtn, active && styles.catBtnActive]}
                            >
                              <Text
                                style={[
                                  styles.catBtnText,
                                  active && styles.catBtnTextActive,
                                ]}
                              >
                                {humanizeCode(cat)}
                              </Text>
                            </Pressable>
                          );
                        })}
                      </View>
                    </View>
                  ) : null}

                  <View style={styles.inputGroup}>
                    <Text style={styles.inputLabel}>Note (Optional)</Text>
                    <TextInput
                      value={draft.notes}
                      onChangeText={(txt) => updateDraft(gap.id, { notes: txt })}
                      placeholder="Short note for your audit trail"
                      placeholderTextColor={Colors.textMuted}
                      style={styles.textInput}
                    />
                  </View>
                </View>
              ) : null}

              {/* CONFIRM STAGE: Explicit Merchant Confirmation Gate */}
              {stage === "CONFIRM" ? (
                <View style={styles.confirmBox}>
                  <View style={styles.confirmHeader}>
                    <Ionicons
                      name="shield-checkmark-outline"
                      size={18}
                      color={Colors.navy}
                    />
                    <Text style={styles.confirmTitle}>
                      Confirm Before Updating Financial Ledger
                    </Text>
                  </View>
                  <Text style={styles.confirmLine}>
                    Date: {formatShortDate(gap.reference_date)}
                  </Text>
                  {!isUncat ? (
                    <Text style={styles.confirmLine}>
                      Amount: {formatInr(draft.amountText)}
                    </Text>
                  ) : null}
                  {!isCashGap ? (
                    <Text style={styles.confirmLine}>
                      Category: {humanizeCode(draft.category)}
                    </Text>
                  ) : null}
                  {draft.counterparty ? (
                    <Text style={styles.confirmLine}>
                      Vendor: {draft.counterparty}
                    </Text>
                  ) : null}
                  <Text style={styles.confirmLine}>
                    Classification:{" "}
                    {isCashGap && draft.cashAction === "RECORD_ESTIMATE"
                      ? "ESTIMATED (Merchant Estimate)"
                      : "CONFIRMED (Verified Actual)"}
                  </Text>
                </View>
              ) : null}

              {/* CONFIRM DISMISS STAGE */}
              {stage === "CONFIRM_DISMISS" ? (
                <View style={styles.dismissConfirmBox}>
                  <Text style={styles.confirmTitle}>Confirm Dismiss Gap?</Text>
                  <Text style={styles.whyText}>
                    Dismissing marks this item reviewed without adding a new ledger transaction. You can still edit it later from Confirmed & Saved.
                  </Text>
                </View>
              ) : null}

              {cardErr ? <Text style={styles.cardError}>{cardErr}</Text> : null}

              {/* Action Buttons per Stage */}
              {stage === "VIEW" ? (
                <View style={styles.actionRow}>
                  {isOpen ? (
                    <>
                      <Pressable
                        onPress={() => handleOpenConfirm(gap)}
                        disabled={isBusy}
                        accessibilityRole="button"
                        style={[styles.actionBtnPrimary, isBusy && { opacity: 0.5 }]}
                      >
                        <Text style={styles.actionBtnPrimaryText}>Confirm</Text>
                      </Pressable>
                      <Pressable
                        onPress={() => setStage(gap.id, "EDIT")}
                        disabled={isBusy}
                        accessibilityRole="button"
                        style={[styles.actionBtnSecondary, isBusy && { opacity: 0.5 }]}
                      >
                        <Text style={styles.actionBtnSecondaryText}>Edit</Text>
                      </Pressable>
                      <Pressable
                        onPress={() => setStage(gap.id, "CONFIRM_DISMISS")}
                        disabled={isBusy}
                        accessibilityRole="button"
                        style={styles.dismissBtn}
                      >
                        <Text style={styles.dismissText}>Dismiss</Text>
                      </Pressable>
                    </>
                  ) : (
                    <Pressable
                      onPress={() => setStage(gap.id, "EDIT")}
                      disabled={isBusy}
                      accessibilityRole="button"
                      style={styles.actionBtnSecondary}
                    >
                      <Ionicons name="create-outline" size={16} color={Colors.navy} />
                      <Text style={styles.actionBtnSecondaryText}>Edit Response</Text>
                    </Pressable>
                  )}
                </View>
              ) : null}

              {stage === "EDIT" ? (
                <View style={styles.actionRow}>
                  <Pressable
                    onPress={() => handleOpenConfirm(gap)}
                    disabled={isBusy}
                    accessibilityRole="button"
                    style={[styles.actionBtnPrimary, isBusy && { opacity: 0.5 }]}
                  >
                    <Text style={styles.actionBtnPrimaryText}>Review & Confirm</Text>
                  </Pressable>
                  <Pressable
                    onPress={() => {
                      setDrafts((prev) => ({
                        ...prev,
                        [gap.id]: buildInitialDraft(gap),
                      }));
                      setStage(gap.id, "VIEW");
                    }}
                    disabled={isBusy}
                    accessibilityRole="button"
                    style={styles.dismissBtn}
                  >
                    <Text style={styles.dismissText}>Cancel</Text>
                  </Pressable>
                </View>
              ) : null}

              {stage === "CONFIRM" ? (
                <View style={styles.actionRow}>
                  <Pressable
                    onPress={() => void handleSubmitConfirmed(gap, false)}
                    disabled={isBusy}
                    accessibilityRole="button"
                    style={[styles.actionBtnConfirm, isBusy && { opacity: 0.5 }]}
                  >
                    <Text style={styles.actionBtnPrimaryText}>
                      {isBusy ? "Updating Ledger..." : "Confirm & Save"}
                    </Text>
                  </Pressable>
                  <Pressable
                    onPress={() => setStage(gap.id, "EDIT")}
                    disabled={isBusy}
                    accessibilityRole="button"
                    style={styles.actionBtnSecondary}
                  >
                    <Text style={styles.actionBtnSecondaryText}>Edit Values</Text>
                  </Pressable>
                </View>
              ) : null}

              {stage === "CONFIRM_DISMISS" ? (
                <View style={styles.actionRow}>
                  <Pressable
                    onPress={() => void handleSubmitConfirmed(gap, true)}
                    disabled={isBusy}
                    accessibilityRole="button"
                    style={[styles.actionBtnPrimary, isBusy && { opacity: 0.5 }]}
                  >
                    <Text style={styles.actionBtnPrimaryText}>
                      {isBusy ? "Saving..." : "Confirm Dismiss"}
                    </Text>
                  </Pressable>
                  <Pressable
                    onPress={() => setStage(gap.id, "VIEW")}
                    disabled={isBusy}
                    accessibilityRole="button"
                    style={styles.dismissBtn}
                  >
                    <Text style={styles.dismissText}>Cancel</Text>
                  </Pressable>
                </View>
              ) : null}
            </FintechCard>
          );
        })
      )}

      {/* Bottom CTA back to Money Map */}
      <View style={{ marginTop: Spacing.sm }}>
        <PrimaryButton
          label="Return to Refreshed Money Map"
          variant="outline"
          icon="pie-chart-outline"
          onPress={() => router.push("/(tabs)/money-map")}
        />
      </View>
    </ScrollView>
  );
}

function MissingCategoryRow({
  active,
  icon,
  label,
  detail,
  amount,
  onPress,
  last = false,
}: {
  active: boolean;
  icon: keyof typeof Ionicons.glyphMap;
  label: string;
  detail: string;
  amount: string;
  onPress: () => void;
  last?: boolean;
}) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: active }}
      style={[
        styles.catSummaryRow,
        !last && styles.rowBorder,
        active && styles.catSummaryRowActive,
      ]}
    >
      <View style={[styles.catIconWrap, active && styles.catIconWrapActive]}>
        <Ionicons
          name={icon}
          size={18}
          color={active ? Colors.textOnDark : Colors.navy}
        />
      </View>
      <View style={{ flex: 1, paddingRight: Spacing.sm }}>
        <Text style={styles.catSummaryLabel}>{label}</Text>
        <Text style={styles.catSummaryDetail}>{detail}</Text>
      </View>
      <View style={{ alignItems: "flex-end" }}>
        <Text style={styles.catSummaryAmount}>{amount}</Text>
        <Text style={styles.catFilterHint}>{active ? "Selected" : "Filter"}</Text>
      </View>
    </Pressable>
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
  updatedBannerCard: {
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
  },
  updatedHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    marginBottom: Spacing.sm,
  },
  updatedTitle: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
    flex: 1,
  },
  deltaGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
  },
  deltaCell: {
    width: "47%",
  },
  deltaLabel: {
    fontSize: 11,
    color: Colors.textSecondary,
  },
  deltaValue: {
    ...Typography.bodyMedium,
    fontWeight: "700",
    color: Colors.navy,
    marginTop: 2,
  },
  jumpMoneyMapBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    marginTop: Spacing.md,
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.surface,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.successBorder,
  },
  jumpMoneyMapText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  rowBetween: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    marginBottom: Spacing.sm,
  },
  heroKicker: {
    ...Typography.caption,
    color: "#B9D4EC",
    fontWeight: "700",
  },
  heroQueueCount: {
    ...Typography.micro,
    color: "#CBE4F9",
  },
  heroPct: {
    ...Typography.heroAmount,
    color: Colors.textOnDark,
    marginTop: 2,
  },
  heroDesc: {
    ...Typography.caption,
    color: "#B9D4EC",
    marginTop: Spacing.xs,
  },
  heroMetricsStrip: {
    flexDirection: "row",
    gap: Spacing.sm,
    marginTop: Spacing.md,
    paddingTop: Spacing.md,
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.14)",
  },
  heroMiniStat: {
    flex: 1,
  },
  heroMiniLabel: {
    fontSize: 11,
    color: "#9FC6E8",
  },
  heroMiniVal: {
    ...Typography.cardTitle,
    color: Colors.textOnDark,
    marginTop: 2,
  },
  heroMiniSub: {
    fontSize: 10,
    color: "#B9D4EC",
    marginTop: 1,
  },
  formulaText: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 20,
  },
  trustGrid: {
    flexDirection: "row",
    gap: Spacing.sm,
  },
  trustTile: {
    flex: 1,
    borderRadius: Radii.md,
    borderWidth: 1,
    padding: Spacing.sm + 2,
  },
  trustConfirmed: {
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
  },
  trustEstimated: {
    backgroundColor: Colors.cyanSoft,
    borderColor: Colors.cyanBorder,
  },
  trustMissing: {
    backgroundColor: Colors.warningBg,
    borderColor: Colors.warningBorder,
  },
  trustHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    marginBottom: 4,
  },
  trustTag: {
    fontSize: 11,
    fontWeight: "700",
  },
  trustValue: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.textPrimary,
  },
  trustCaption: {
    fontSize: 10,
    color: Colors.textSecondary,
    marginTop: 2,
  },
  catSummaryList: {
    marginTop: Spacing.xs,
  },
  catSummaryRow: {
    flexDirection: "row",
    alignItems: "center",
    minHeight: 58,
    paddingVertical: Spacing.sm,
    paddingHorizontal: Spacing.xs,
    borderRadius: Radii.md,
  },
  catSummaryRowActive: {
    backgroundColor: Colors.cyanSoft,
  },
  rowBorder: {
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  catIconWrap: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: Colors.surfaceSubtle,
    alignItems: "center",
    justifyContent: "center",
    marginRight: Spacing.sm + 2,
  },
  catIconWrapActive: {
    backgroundColor: Colors.navy,
  },
  catSummaryLabel: {
    ...Typography.bodyMedium,
    fontWeight: "600",
    color: Colors.textPrimary,
  },
  catSummaryDetail: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  catSummaryAmount: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.navy,
  },
  catFilterHint: {
    fontSize: 11,
    color: Colors.cyanDark,
    fontWeight: "600",
  },
  queueToggleRow: {
    flexDirection: "row",
    backgroundColor: Colors.surface,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: 4,
    marginBottom: Spacing.md,
  },
  queueTabBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.sm,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Spacing.sm,
  },
  queueTabBtnActive: {
    backgroundColor: Colors.navy,
  },
  queueTabText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textSecondary,
  },
  queueTabTextActive: {
    color: Colors.textOnDark,
  },
  activeFilterRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: Spacing.sm,
    paddingHorizontal: 2,
  },
  activeFilterText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    fontWeight: "600",
  },
  clearFilterBtn: {
    minHeight: 36,
    justifyContent: "center",
    paddingHorizontal: Spacing.sm,
  },
  clearFilterText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
  },
  dateLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  gapCategoryKicker: {
    ...Typography.micro,
    color: Colors.textMuted,
    marginBottom: 4,
  },
  questionText: {
    ...Typography.sectionTitle,
    color: Colors.textPrimary,
    marginBottom: 4,
  },
  whyText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    marginBottom: Spacing.md,
  },
  summaryStrip: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  summaryStripLabel: {
    fontSize: 11,
    color: Colors.textMuted,
    marginBottom: 2,
  },
  summaryStripValue: {
    ...Typography.cardTitle,
    color: Colors.navy,
  },
  editPanel: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  stageBannerText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "600",
    marginBottom: Spacing.md,
  },
  classificationRow: {
    flexDirection: "row",
    gap: Spacing.sm,
  },
  classBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    borderRadius: Radii.md,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    paddingHorizontal: Spacing.sm,
  },
  classBtnActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  classBtnText: {
    fontSize: 12,
    fontWeight: "700",
    color: Colors.navy,
  },
  classBtnTextActive: {
    color: Colors.textOnDark,
  },
  inputGroup: {
    marginBottom: Spacing.md,
  },
  inputLabel: {
    ...Typography.caption,
    color: Colors.textPrimary,
    fontWeight: "600",
    marginBottom: 6,
  },
  textInput: {
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    fontSize: 15,
    color: Colors.textPrimary,
    fontWeight: "600",
  },
  catGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
  },
  catBtn: {
    minHeight: 40,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.sm,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    justifyContent: "center",
  },
  catBtnActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  catBtnText: {
    ...Typography.caption,
    color: Colors.textSecondary,
  },
  catBtnTextActive: {
    color: Colors.textOnDark,
    fontWeight: "700",
  },
  confirmBox: {
    backgroundColor: Colors.cyanSoft,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  dismissConfirmBox: {
    backgroundColor: Colors.warningBg,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.warningBorder,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  confirmHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.xs + 2,
    marginBottom: Spacing.xs + 2,
  },
  confirmTitle: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.navy,
    flex: 1,
  },
  confirmLine: {
    ...Typography.body,
    color: Colors.textPrimary,
    marginTop: 2,
  },
  cardError: {
    ...Typography.caption,
    color: Colors.danger,
    marginBottom: Spacing.sm,
    fontWeight: "600",
  },
  actionRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  actionBtnPrimary: {
    flex: 1,
    minWidth: 120,
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.navy,
    borderRadius: Radii.md,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Spacing.md,
  },
  actionBtnConfirm: {
    flex: 1,
    minWidth: 140,
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.success,
    borderRadius: Radii.md,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Spacing.md,
  },
  actionBtnPrimaryText: {
    ...Typography.caption,
    color: Colors.textOnDark,
    fontWeight: "700",
  },
  actionBtnSecondary: {
    flex: 1,
    minWidth: 110,
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.cyanSoft,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
    borderRadius: Radii.md,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingHorizontal: Spacing.md,
  },
  actionBtnSecondaryText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "700",
  },
  dismissBtn: {
    minHeight: TouchTarget.minHeight,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.md,
    alignItems: "center",
    justifyContent: "center",
  },
  dismissText: {
    ...Typography.caption,
    color: Colors.textMuted,
    fontWeight: "600",
  },
});
