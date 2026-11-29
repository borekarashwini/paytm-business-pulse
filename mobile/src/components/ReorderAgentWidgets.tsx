/**
 * Reusable Supplier Reorder Agent UI Widgets:
 * - SpendingLimitIndicator: Backend-computed order total vs merchant spending cap (zero client math).
 * - ActionLifecycleTracker: Visual tracker for the canonical 8-state Action Agent machine.
 * - RecommendationExplanationCard: Verified deterministic rationale + optional Gemini language explanation.
 */

import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";

import { StatusBadge, toneForActionStatus } from "@/components/FintechCard";
import { Colors, Radii, Spacing, Typography } from "@/theme/tokens";
import {
  ActionStatus,
  DecimalValue,
  ReorderDraftAIResponse,
} from "@/types/api";
import {
  formatInr,
  formatPercent,
  humanizeCode,
  parseDisplayNumber,
} from "@/utils/formatters";

export function SpendingLimitIndicator({
  orderTotalInr,
  maxSingleOrderInr,
  usagePct,
  withinLimit,
  cashBufferInr,
  projectedCashAfterInr,
}: {
  orderTotalInr: DecimalValue;
  maxSingleOrderInr: DecimalValue;
  usagePct: DecimalValue;
  withinLimit: boolean;
  cashBufferInr?: DecimalValue | null;
  projectedCashAfterInr?: DecimalValue | null;
}) {
  const numericPct = Math.max(0, parseDisplayNumber(usagePct));
  const barWidth = Math.min(100, numericPct);
  const isOver = !withinLimit || numericPct > 100;
  const isNear = !isOver && numericPct >= 80;

  const toneColor = isOver
    ? Colors.danger
    : isNear
    ? Colors.warning
    : Colors.success;
  const statusIcon: keyof typeof Ionicons.glyphMap = isOver
    ? "close-circle"
    : isNear
    ? "alert-circle"
    : "checkmark-circle";
  const statusText = isOver
    ? "Exceeds Limit (Blocked by Safety Gate)"
    : isNear
    ? "Near Single-Order Limit"
    : "Within Spending Limit";

  return (
    <View style={styles.limitWrap}>
      <View style={styles.rowBetween}>
        <View style={styles.limitHeaderLeft}>
          <Ionicons name={statusIcon} size={16} color={toneColor} />
          <Text style={[styles.limitStatusText, { color: toneColor }]}>
            {statusText}
          </Text>
        </View>
        <Text style={[styles.limitPctText, { color: toneColor }]}>
          {formatPercent(usagePct)}
        </Text>
      </View>

      <View style={styles.limitTrack}>
        <View
          style={[
            styles.limitFill,
            { width: `${barWidth}%`, backgroundColor: toneColor },
          ]}
        />
      </View>

      <View style={styles.rowBetween}>
        <Text style={styles.limitMeta}>
          Order: {formatInr(orderTotalInr, { decimals: 2 })}
        </Text>
        <Text style={styles.limitMeta}>
          Max Single Order: {formatInr(maxSingleOrderInr, { decimals: 2 })}
        </Text>
      </View>

      {cashBufferInr !== undefined &&
      cashBufferInr !== null &&
      projectedCashAfterInr !== undefined &&
      projectedCashAfterInr !== null ? (
        <Text style={styles.bufferMeta}>
          Projected Cash After Order: {formatInr(projectedCashAfterInr, { decimals: 2 })} · Min Buffer:{" "}
          {formatInr(cashBufferInr, { decimals: 2 })}
        </Text>
      ) : null}
    </View>
  );
}

const PRIMARY_STEPS: Array<{ key: ActionStatus; label: string }> = [
  { key: "DRAFT", label: "Draft Created" },
  { key: "APPROVED", label: "Merchant Approved" },
  { key: "EXECUTION_PENDING", label: "Execution Pending" },
  { key: "SENT", label: "Simulated Request Sent" },
];

function stepIndexForStatus(status: ActionStatus): number {
  switch (status) {
    case "DRAFT":
      return 0;
    case "APPROVED":
      return 1;
    case "EXECUTION_PENDING":
      return 2;
    case "SENT":
    case "UNDO_REQUESTED":
    case "UNDONE":
      return 3;
    case "FAILED":
      return 2;
    case "CANCELLED":
    default:
      return 0;
  }
}

export function ActionLifecycleTracker({ status }: { status: ActionStatus }) {
  const activeIdx = stepIndexForStatus(status);
  const isTerminalBranch =
    status === "CANCELLED" ||
    status === "FAILED" ||
    status === "UNDO_REQUESTED" ||
    status === "UNDONE";

  return (
    <View style={styles.trackerWrap}>
      {PRIMARY_STEPS.map((step, idx) => {
        const completed =
          idx < activeIdx ||
          (status === "SENT" && idx === 3) ||
          ((status === "UNDO_REQUESTED" || status === "UNDONE") && idx <= 3);
        const current = idx === activeIdx && !isTerminalBranch && status !== "SENT";

        const circleColor = completed
          ? Colors.success
          : current
          ? Colors.cyan
          : Colors.border;

        return (
          <View key={step.key} style={styles.stepRow}>
            <View style={styles.stepRail}>
              <View style={[styles.stepDot, { backgroundColor: circleColor }]}>
                {completed ? (
                  <Ionicons name="checkmark" size={12} color={Colors.textOnDark} />
                ) : (
                  <Text style={styles.stepNum}>{idx + 1}</Text>
                )}
              </View>
              {idx < PRIMARY_STEPS.length - 1 ? (
                <View
                  style={[
                    styles.stepLine,
                    { backgroundColor: idx < activeIdx ? Colors.success : Colors.divider },
                  ]}
                />
              ) : null}
            </View>
            <View style={styles.stepContent}>
              <Text
                style={[
                  styles.stepLabel,
                  (completed || current) && { color: Colors.textPrimary, fontWeight: "700" },
                ]}
              >
                {step.label}
              </Text>
              <Text style={styles.stepHint}>
                {completed
                  ? "Completed"
                  : current
                  ? "Current step"
                  : "Pending"}
              </Text>
            </View>
          </View>
        );
      })}

      {isTerminalBranch ? (
        <View style={styles.branchNotice}>
          <StatusBadge
            label={humanizeCode(status)}
            tone={toneForActionStatus(status)}
          />
          <Text style={styles.branchText}>
            {status === "CANCELLED"
              ? "Draft was cancelled before supplier dispatch. Audit history preserved."
              : status === "FAILED"
              ? "Simulated gateway failed. Edit & re-approve to retry, or cancel this draft."
              : status === "UNDO_REQUESTED"
              ? "Compensating undo has been requested."
              : "Compensating undo completed. Historical audit records remain intact."}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

export function RecommendationExplanationCard({
  deterministicReason,
  aiDraft,
}: {
  deterministicReason: string;
  aiDraft: ReorderDraftAIResponse | null;
}) {
  return (
    <View style={styles.explainWrap}>
      <Text style={styles.explainKicker}>Verified Deterministic Rationale</Text>
      <Text style={styles.explainBody}>{deterministicReason}</Text>

      {aiDraft ? (
        <View style={styles.aiExplainBox}>
          <View style={styles.rowBetween}>
            <Text style={styles.aiExplainTitle}>
              {aiDraft.recommendation_card.title}
            </Text>
            <StatusBadge
              label={aiDraft.fallback_used ? "Verified Fallback" : "Gemini AI"}
              tone="cyan"
            />
          </View>
          <Text style={styles.explainBody}>
            {aiDraft.recommendation_card.explanation}
          </Text>

          {aiDraft.recommendation_card.supporting_verified_figures.length > 0 ? (
            <View style={styles.figuresList}>
              {aiDraft.recommendation_card.supporting_verified_figures.slice(0, 4).map((fig, idx) => (
                <View key={`${fig.label}-${idx}`} style={styles.figureItem}>
                  <Text style={styles.figureLabel}>{fig.label}</Text>
                  <Text style={styles.figureValue}>{fig.value}</Text>
                </View>
              ))}
            </View>
          ) : null}

          <Text style={styles.benefitText}>
            Potential Benefit: {aiDraft.recommendation_card.potential_benefit}
          </Text>

          <View style={styles.msgDraftBox}>
            <Text style={styles.msgDraftLabel}>
              Simulated Supplier Message Preview (Language Only · Never Auto-Sent)
            </Text>
            <Text style={styles.msgDraftText}>{aiDraft.supplier_message_draft}</Text>
          </View>

          {aiDraft.recommendation_card.relevant_limitations.length > 0 ? (
            <Text style={styles.limitFootnote}>
              Note: {aiDraft.recommendation_card.relevant_limitations[0]}
            </Text>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  limitWrap: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
  },
  limitHeaderLeft: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    flex: 1,
  },
  limitStatusText: {
    ...Typography.caption,
    fontWeight: "700",
    flex: 1,
  },
  limitPctText: {
    ...Typography.caption,
    fontWeight: "800",
  },
  limitTrack: {
    height: 10,
    borderRadius: Radii.full,
    backgroundColor: Colors.divider,
    overflow: "hidden",
    marginVertical: Spacing.sm,
  },
  limitFill: {
    height: "100%",
    borderRadius: Radii.full,
  },
  limitMeta: {
    fontSize: 11,
    color: Colors.textSecondary,
    fontWeight: "600",
  },
  bufferMeta: {
    fontSize: 11,
    color: Colors.textMuted,
    marginTop: 6,
    paddingTop: 6,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  trackerWrap: {
    paddingTop: Spacing.xs,
  },
  stepRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.md,
  },
  stepRail: {
    alignItems: "center",
    width: 24,
  },
  stepDot: {
    width: 22,
    height: 22,
    borderRadius: 11,
    alignItems: "center",
    justifyContent: "center",
  },
  stepNum: {
    fontSize: 11,
    fontWeight: "700",
    color: Colors.textOnDark,
  },
  stepLine: {
    width: 2,
    height: 24,
  },
  stepContent: {
    flex: 1,
    paddingBottom: Spacing.sm,
  },
  stepLabel: {
    ...Typography.bodyMedium,
    color: Colors.textMuted,
  },
  stepHint: {
    fontSize: 11,
    color: Colors.textMuted,
  },
  branchNotice: {
    marginTop: Spacing.sm,
    padding: Spacing.md,
    borderRadius: Radii.md,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    gap: Spacing.xs,
  },
  branchText: {
    ...Typography.caption,
    color: Colors.textSecondary,
  },
  explainWrap: {
    gap: Spacing.sm,
  },
  explainKicker: {
    ...Typography.micro,
    color: Colors.navy,
  },
  explainBody: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 20,
  },
  aiExplainBox: {
    marginTop: Spacing.xs,
    padding: Spacing.md,
    borderRadius: Radii.md,
    backgroundColor: Colors.cyanSoft,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
    gap: Spacing.sm,
  },
  aiExplainTitle: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.navy,
    flex: 1,
  },
  figuresList: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
  },
  figureItem: {
    width: "47%",
    backgroundColor: Colors.surface,
    borderRadius: Radii.sm,
    padding: Spacing.sm,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  figureLabel: {
    fontSize: 10,
    color: Colors.textMuted,
  },
  figureValue: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
    marginTop: 2,
  },
  benefitText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "600",
  },
  msgDraftBox: {
    backgroundColor: Colors.surface,
    borderRadius: Radii.sm,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.sm + 2,
  },
  msgDraftLabel: {
    fontSize: 10,
    fontWeight: "700",
    color: Colors.textMuted,
    marginBottom: 4,
  },
  msgDraftText: {
    ...Typography.caption,
    color: Colors.textPrimary,
    lineHeight: 18,
  },
  limitFootnote: {
    fontSize: 11,
    color: Colors.textMuted,
  },
});
