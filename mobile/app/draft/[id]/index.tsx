/**
 * Screen 6 / Module 7: Reorder Draft Details
 * Displays all 11 mandatory Action Agent draft fields, Spending Limit Indicator,
 * Recommendation Explanation (verified + on-demand Gemini), Rule-by-Rule Safety Gate report,
 * and dedicated action navigation for Approve, Edit, Cancel, Action Status (Send/Undo), and Audit History.
 */

import React, { useCallback, useRef, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import {
  FintechCard,
  HeroNavyCard,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
  toneForActionStatus,
} from "@/components/FintechCard";
import {
  ActionLifecycleTracker,
  RecommendationExplanationCard,
  SpendingLimitIndicator,
} from "@/components/ReorderAgentWidgets";
import { ErrorState, LoadingState, SimulationBanner } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { ActionDraft, ReorderDraftAIResponse } from "@/types/api";
import { formatDateTime, formatInr, humanizeCode } from "@/utils/formatters";

export default function ReorderDraftDetailsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { language, merchant } = useMerchant();

  const [draft, setDraft] = useState<ActionDraft | null>(null);
  const [aiExplanation, setAiExplanation] =
    useState<ReorderDraftAIResponse | null>(null);
  const [loadingAi, setLoadingAi] = useState(false);

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDetails = useCallback(
    async (isRefresh = false) => {
      if (!id) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const d = await pulseApi.getActionDraft(id);
        setDraft(d);
        hasLoadedRef.current = true;
      } catch (err: unknown) {
        setError(
          err instanceof Error ? err.message : "Failed to load draft details."
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [id]
  );

  useFocusEffect(
    useCallback(() => {
      void loadDetails(hasLoadedRef.current);
    }, [loadDetails])
  );

  const handleLoadAiExplanation = async () => {
    if (!draft) return;
    setLoadingAi(true);
    try {
      const res = await pulseApi.generateReorderDraftExplanation(
        language,
        draft.inventory_item_id
      );
      setAiExplanation(res);
    } catch {
      // Keep deterministic explanation cleanly displayed
    } finally {
      setLoadingAi(false);
    }
  };

  if (loading && !draft) {
    return <LoadingState message="Loading draft details & Safety Gate checks..." />;
  }

  if (error && !draft) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadDetails(false)} />
      </ScrollView>
    );
  }

  if (!draft) return null;

  const canApprove = draft.status === "DRAFT";
  const canSendSimulated =
    draft.status === "APPROVED" && draft.safety_status !== "BLOCK";
  const canEdit =
    draft.status === "DRAFT" ||
    draft.status === "APPROVED" ||
    draft.status === "FAILED";
  const canCancel =
    draft.status === "DRAFT" ||
    draft.status === "APPROVED" ||
    draft.status === "FAILED";
  const undoDeadlineMs = draft.undo_deadline_at
    ? new Date(draft.undo_deadline_at).getTime()
    : 0;
  const isUndoEligible =
    draft.status === "SENT" && (!undoDeadlineMs || undoDeadlineMs > Date.now());

  const metrics = draft.deterministic_metrics || {};
  const maxOrderInr =
    (metrics.merchant_max_single_order_inr as string | undefined) ||
    merchant?.max_single_order_inr ||
    "25000.00";
  const minCashBufferInr =
    (metrics.merchant_min_cash_buffer_inr as string | undefined) ||
    merchant?.min_cash_buffer_inr ||
    null;
  const projectedCashInr =
    (metrics.projected_cash_after_order_inr as string | undefined) || null;
  const spendingUsagePct =
    (metrics.spending_limit_usage_pct as string | undefined) || "0";
  const withinLimit =
    typeof metrics.within_spending_limit === "boolean"
      ? metrics.within_spending_limit
      : draft.safety_checks.find((c) => c.rule_code === "SPENDING_LIMIT")
          ?.outcome !== "BLOCK";

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadDetails(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      <SimulationBanner compact />

      {error ? (
        <ErrorState message={error} onRetry={() => void loadDetails(true)} />
      ) : null}

      {/* Hero Order Summary */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <StatusBadge
            label={humanizeCode(draft.status)}
            tone={toneForActionStatus(draft.status)}
          />
          <StatusBadge
            label={`Safety: ${draft.safety_status}`}
            tone={toneForActionStatus(draft.safety_status)}
          />
        </View>

        <Text style={styles.heroProduct}>{draft.product}</Text>
        <Text style={styles.heroSupplier}>
          {draft.supplier_name} · {draft.sku_code}
        </Text>

        <View style={styles.heroTotalsRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.heroLabel}>Estimated Order Total</Text>
            <Text style={styles.heroCost}>
              {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
            </Text>
          </View>
          <View style={{ alignItems: "flex-end" }}>
            <Text style={styles.heroLabel}>Quantity × Unit Price</Text>
            <Text style={styles.heroQty}>
              {draft.quantity} {draft.unit_label}
            </Text>
            <Text style={styles.heroUnit}>
              @ {formatInr(draft.unit_price_inr, { decimals: 2 })}
            </Text>
          </View>
        </View>
      </HeroNavyCard>

      {/* Primary Eligible Actions */}
      <FintechCard>
        <SectionHeader
          title="Available Actions"
          subtitle="Strictly enforced by FastAPI Action Agent & Safety Gate"
        />

        <View style={styles.actionStack}>
          {canApprove ? (
            <PrimaryButton
              label={
                draft.safety_status === "BLOCK"
                  ? "Review Safety Gate Block & Approval"
                  : "Review Summary & Approve Draft"
              }
              variant="cyan"
              icon="shield-checkmark-outline"
              onPress={() => router.push(`/draft/${draft.id}/approve`)}
            />
          ) : null}

          {canSendSimulated ? (
            <PrimaryButton
              label="Send Simulated Supplier Request"
              variant="cyan"
              icon="paper-plane-outline"
              onPress={() => router.push(`/draft/${draft.id}/status`)}
            />
          ) : null}

          {isUndoEligible ? (
            <PrimaryButton
              label="Undo Simulated Request (Eligible)"
              variant="danger"
              icon="arrow-undo-outline"
              onPress={() => router.push(`/draft/${draft.id}/status`)}
            />
          ) : null}

          <View style={styles.twoColRow}>
            {canEdit ? (
              <Pressable
                onPress={() => router.push(`/draft/${draft.id}/edit`)}
                accessibilityRole="button"
                style={styles.secondaryBtn}
              >
                <Ionicons name="create-outline" size={16} color={Colors.navy} />
                <Text style={styles.secondaryBtnText}>
                  {draft.status === "APPROVED" ? "Edit (Revokes)" : "Edit Qty / Price"}
                </Text>
              </Pressable>
            ) : null}

            {canCancel ? (
              <Pressable
                onPress={() => router.push(`/draft/${draft.id}/cancel`)}
                accessibilityRole="button"
                style={styles.dangerOutlineBtn}
              >
                <Ionicons name="close-circle-outline" size={16} color={Colors.danger} />
                <Text style={styles.dangerOutlineText}>Cancel Action</Text>
              </Pressable>
            ) : null}
          </View>

          <View style={styles.twoColRow}>
            <Pressable
              onPress={() => router.push(`/draft/${draft.id}/status`)}
              accessibilityRole="button"
              style={styles.navChipBtn}
            >
              <Ionicons name="pulse-outline" size={16} color={Colors.navy} />
              <Text style={styles.navChipText}>Action Status</Text>
            </Pressable>
            <Pressable
              onPress={() => router.push(`/draft/${draft.id}/audit`)}
              accessibilityRole="button"
              style={styles.navChipBtn}
            >
              <Ionicons name="time-outline" size={16} color={Colors.navy} />
              <Text style={styles.navChipText}>Audit History</Text>
            </Pressable>
          </View>
        </View>
      </FintechCard>

      {/* Spending Limit Indicator */}
      <FintechCard>
        <SectionHeader
          title="Spending Limit & Cash Buffer"
          subtitle="Recalculated on FastAPI for every edit or approval"
        />
        <SpendingLimitIndicator
          orderTotalInr={draft.total_estimated_cost_inr}
          maxSingleOrderInr={maxOrderInr}
          usagePct={spendingUsagePct}
          withinLimit={withinLimit}
          cashBufferInr={minCashBufferInr}
          projectedCashAfterInr={projectedCashInr}
        />
      </FintechCard>

      {/* Recommendation Explanation */}
      <FintechCard>
        <SectionHeader
          title="Recommendation Explanation"
          subtitle="Verified business rationale + optional AI phrasing"
          actionLabel={
            aiExplanation
              ? "Loaded"
              : loadingAi
              ? "Loading..."
              : "Load AI Draft"
          }
          onAction={
            !aiExplanation && !loadingAi
              ? () => void handleLoadAiExplanation()
              : undefined
          }
        />
        <RecommendationExplanationCard
          deterministicReason={draft.reason_for_recommendation}
          aiDraft={aiExplanation}
        />
      </FintechCard>

      {/* Mandatory Draft Metadata Fields */}
      <FintechCard>
        <SectionHeader title="Verified Draft Metadata" />
        <DetailRow label="Merchant ID" value={draft.merchant_id.slice(0, 13) + "..."} />
        <DetailRow label="Supplier ID" value={draft.supplier_id.slice(0, 13) + "..."} />
        <DetailRow
          label="Supplier Status"
          value={`${draft.supplier_is_active ? "Active" : "Inactive"} · ${
            draft.supplier_is_verified ? "Verified" : "Unverified"
          }`}
        />
        <DetailRow label="Data Source" value={humanizeCode(draft.data_source)} />
        <DetailRow
          label="Confidence"
          value={`${draft.confidence} (${draft.confidence_score_pct}%)`}
        />
        <DetailRow label="Created" value={formatDateTime(draft.created_at)} />
        <DetailRow label="Revision" value={`Rev ${draft.revision_number}`} />
        {draft.approved_by ? (
          <DetailRow
            label="Approved By"
            value={`${draft.approved_by} (${formatDateTime(draft.approved_at)})`}
          />
        ) : null}
        {draft.simulated_dispatch_ref ? (
          <DetailRow
            label="Simulated Dispatch Ref"
            value={draft.simulated_dispatch_ref}
          />
        ) : null}
        {draft.compensating_event_id ? (
          <DetailRow
            label="Compensating Event"
            value={draft.compensating_event_id.slice(0, 13) + "..."}
          />
        ) : null}
      </FintechCard>

      {/* Compact Action Lifecycle Preview */}
      <FintechCard>
        <SectionHeader
          title="Action Status Overview"
          actionLabel="Full Status"
          onAction={() => router.push(`/draft/${draft.id}/status`)}
        />
        <ActionLifecycleTracker status={draft.status} />
      </FintechCard>

      {/* Rule-by-Rule Safety Gate Breakdown */}
      <FintechCard>
        <SectionHeader
          title="Rule-Based Safety Gate Report"
          subtitle={`${draft.safety_checks.length} backend checks — cannot be bypassed`}
        />
        {draft.safety_checks.map((chk, idx) => (
          <View
            key={`${chk.rule_code}-${idx}`}
            style={[
              styles.ruleRow,
              idx < draft.safety_checks.length - 1 && styles.ruleRowBorder,
            ]}
          >
            <View style={styles.rowBetween}>
              <Text style={styles.ruleTitle}>{humanizeCode(chk.rule_code)}</Text>
              <StatusBadge
                label={chk.outcome}
                tone={toneForActionStatus(chk.outcome)}
              />
            </View>
            <Text style={styles.ruleMeta}>
              Actual: {chk.actual_value} · Limit: {chk.threshold_value}
            </Text>
            <Text style={styles.ruleDesc}>{chk.explanation_text}</Text>
          </View>
        ))}
      </FintechCard>
    </ScrollView>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.detailRow}>
      <Text style={styles.detailLabel}>{label}</Text>
      <Text style={styles.detailValue}>{value}</Text>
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
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.xs,
  },
  heroProduct: {
    ...Typography.screenTitle,
    color: Colors.textOnDark,
    marginTop: Spacing.xs,
  },
  heroSupplier: {
    ...Typography.caption,
    color: "#B9D4EC",
    marginTop: 2,
    marginBottom: Spacing.md,
  },
  heroTotalsRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    paddingTop: Spacing.md,
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.14)",
  },
  heroLabel: {
    fontSize: 11,
    color: "#9FC6E8",
  },
  heroCost: {
    ...Typography.heroAmount,
    fontSize: 28,
    color: Colors.textOnDark,
    marginTop: 2,
  },
  heroQty: {
    ...Typography.sectionTitle,
    color: Colors.cyan,
    marginTop: 2,
  },
  heroUnit: {
    fontSize: 11,
    color: "#B9D4EC",
  },
  actionStack: {
    gap: Spacing.sm,
  },
  twoColRow: {
    flexDirection: "row",
    gap: Spacing.sm,
  },
  secondaryBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.md,
    borderWidth: 1.5,
    borderColor: Colors.navy,
    backgroundColor: Colors.surface,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingHorizontal: Spacing.sm,
  },
  secondaryBtnText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  dangerOutlineBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.md,
    borderWidth: 1.5,
    borderColor: Colors.dangerBorder,
    backgroundColor: Colors.dangerBg,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    paddingHorizontal: Spacing.sm,
  },
  dangerOutlineText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.danger,
  },
  navChipBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.surfaceSubtle,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
  },
  navChipText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  detailRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  detailLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  detailValue: {
    ...Typography.caption,
    color: Colors.textPrimary,
    fontWeight: "700",
    maxWidth: "62%",
    textAlign: "right",
  },
  ruleRow: {
    paddingVertical: Spacing.md,
  },
  ruleRowBorder: {
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  ruleTitle: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.navy,
  },
  ruleMeta: {
    ...Typography.micro,
    color: Colors.textMuted,
    marginBottom: 4,
  },
  ruleDesc: {
    ...Typography.body,
    color: Colors.textSecondary,
  },
});
