/**
 * Module 11: Action Status, Simulated Dispatch & Eligible Undo
 * - Displays the canonical 8-state ActionLifecycleTracker and backend timestamps.
 * - Shows Send Simulated Supplier Request ONLY for eligible APPROVED actions (safety_status !== BLOCK).
 * - Clearly labels supplier dispatch as Hackathon Simulation Only and supports an optional demo failure switch.
 * - Shows Undo Eligible Action ONLY for SENT actions and enforces backend undo deadline & compensating audit records.
 */

import React, { useCallback, useRef, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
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
  SpendingLimitIndicator,
} from "@/components/ReorderAgentWidgets";
import { ErrorState, LoadingState, SimulationBanner } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { ActionDraft } from "@/types/api";
import { formatDateTime, formatInr, humanizeCode } from "@/utils/formatters";

export default function ActionStatusScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { merchant } = useMerchant();

  const [draft, setDraft] = useState<ActionDraft | null>(null);
  const [simChannel, setSimChannel] = useState<
    "SIMULATED_WHATSAPP" | "SIMULATED_SMS" | "SIMULATED_PORTAL"
  >("SIMULATED_WHATSAPP");
  const [simulateFailure, setSimulateFailure] = useState(false);
  const [undoReason, setUndoReason] = useState(
    "Merchant requested compensating undo during demo review"
  );

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{
    tone: "success" | "warning";
    text: string;
  } | null>(null);

  const loadDraft = useCallback(
    async (isRefresh = false) => {
      if (!id) return;
      if (isRefresh) setRefreshing(true);
      else if (!hasLoadedRef.current) setLoading(true);
      setError(null);
      try {
        const res = await pulseApi.getActionDraft(id);
        setDraft(res);
        hasLoadedRef.current = true;
      } catch (err: unknown) {
        setError(
          err instanceof Error
            ? err.message
            : "Could not load live action status."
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
      void loadDraft(false);
    }, [loadDraft])
  );

  const handleSimulatedSend = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await pulseApi.simulateSupplierSend(draft.id, {
        requested_by: merchant?.owner_name ?? "Rajesh Sharma",
        channel: simChannel,
        simulate_failure: simulateFailure,
      });
      setDraft(updated);
      if (updated.status === "FAILED") {
        setFeedback({
          tone: "warning",
          text: "Simulated gateway returned FAILED as requested. You can edit & re-approve to retry, or cancel the draft. Audit event recorded.",
        });
      } else {
        setFeedback({
          tone: "success",
          text: `Simulated supplier request sent (${updated.simulated_dispatch_ref}). No real order or payment was executed. Undo is eligible until ${formatDateTime(
            updated.undo_deadline_at
          )}.`,
        });
      }
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "FastAPI rejected simulated supplier dispatch."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleUndo = async () => {
    if (!draft) return;
    const trimmed = undoReason.trim();
    if (trimmed.length < 3) {
      setError("Please enter a short reason before requesting Undo.");
      return;
    }
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await pulseApi.undoActionDraft(draft.id, {
        requested_by: merchant?.owner_name ?? "Rajesh Sharma",
        reason: trimmed,
      });
      setDraft(updated);
      setFeedback({
        tone: "success",
        text: `Compensating Undo completed (Event ID: ${
          updated.compensating_event_id ?? "recorded"
        }). Historical audit entries remain intact.`,
      });
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "FastAPI could not undo this action."
      );
    } finally {
      setBusy(false);
    }
  };

  if (loading && !draft) {
    return <LoadingState message="Loading live action status..." />;
  }

  if (!draft) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState
          message={error || "Action draft not found."}
          onRetry={() => void loadDraft(false)}
        />
      </ScrollView>
    );
  }

  const isEligibleToSend =
    draft.status === "APPROVED" && draft.safety_status !== "BLOCK";
  const isSent = draft.status === "SENT";
  const undoWindowExpiredLocally = Boolean(
    draft.undo_deadline_at &&
      new Date(draft.undo_deadline_at).getTime() < Date.now()
  );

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
          onRefresh={() => void loadDraft(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      <SimulationBanner />

      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.eyebrow}>
            Live Action Status · Rev {draft.revision_number}
          </Text>
          <StatusBadge
            label={humanizeCode(draft.status)}
            tone={toneForActionStatus(draft.status)}
          />
        </View>
        <Text style={styles.heroTitle}>{draft.product}</Text>
        <Text style={styles.heroSubtitle}>
          {draft.supplier_name} · {draft.quantity} {draft.unit_label} ·{" "}
          {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
        </Text>
        <View style={styles.simPill}>
          <Ionicons name="flask-outline" size={14} color={Colors.cyan} />
          <Text style={styles.simPillText}>
            Integration Mode: {humanizeCode(draft.integration_mode)} (No Real
            Payment)
          </Text>
        </View>
      </HeroNavyCard>

      {feedback ? (
        <View
          style={[
            styles.feedbackBox,
            feedback.tone === "warning"
              ? styles.feedbackWarn
              : styles.feedbackSuccess,
          ]}
        >
          <Ionicons
            name={
              feedback.tone === "warning"
                ? "alert-circle"
                : "checkmark-circle"
            }
            size={20}
            color={
              feedback.tone === "warning" ? Colors.warning : Colors.success
            }
          />
          <Text style={styles.feedbackText}>{feedback.text}</Text>
        </View>
      ) : null}

      {error ? (
        <ErrorState title="Backend Action Response" message={error} />
      ) : null}

      {/* Canonical 8-State Lifecycle Tracker */}
      <FintechCard>
        <SectionHeader
          title="Action Lifecycle Tracker"
          subtitle="Every transition is enforced and logged on FastAPI"
        />
        <ActionLifecycleTracker status={draft.status} />

        <View style={styles.metaBlock}>
          <MetaLine label="Created At" value={formatDateTime(draft.created_at)} />
          {draft.approved_at ? (
            <MetaLine
              label="Approved By"
              value={`${draft.approved_by ?? "Merchant"} · ${formatDateTime(
                draft.approved_at
              )}`}
            />
          ) : null}
          {draft.simulated_dispatch_ref ? (
            <MetaLine
              label="Simulated Dispatch Ref"
              value={draft.simulated_dispatch_ref}
            />
          ) : null}
          {draft.sent_at ? (
            <MetaLine
              label="Simulated Sent At"
              value={formatDateTime(draft.sent_at)}
            />
          ) : null}
          {draft.undo_deadline_at ? (
            <MetaLine
              label="Undo Window Deadline"
              value={formatDateTime(draft.undo_deadline_at)}
            />
          ) : null}
          {draft.cancelled_at ? (
            <MetaLine
              label="Cancelled At"
              value={formatDateTime(draft.cancelled_at)}
            />
          ) : null}
          {draft.undone_at ? (
            <MetaLine
              label="Undone At"
              value={formatDateTime(draft.undone_at)}
            />
          ) : null}
          {draft.compensating_event_id ? (
            <MetaLine
              label="Compensating Event ID"
              value={draft.compensating_event_id}
            />
          ) : null}
        </View>
      </FintechCard>

      {/* Send Simulated Supplier Request — ONLY shown for eligible APPROVED drafts */}
      {isEligibleToSend ? (
        <FintechCard style={styles.simHighlightCard}>
          <View style={styles.rowBetween}>
            <Text style={styles.cardHeading}>
              Send Simulated Supplier Request
            </Text>
            <StatusBadge label="SIMULATION ONLY" tone="cyan" />
          </View>
          <Text style={styles.bodyCopy}>
            This draft is APPROVED and passed the backend Safety Gate. Dispatch
            a simulated request to verify the full lifecycle — no real supplier
            message or UPI transfer is sent.
          </Text>

          <Text style={styles.inputLabel}>Simulated Channel</Text>
          <View style={styles.channelRow}>
            {(
              [
                { key: "SIMULATED_WHATSAPP", label: "Sim. WhatsApp" },
                { key: "SIMULATED_SMS", label: "Sim. SMS" },
                { key: "SIMULATED_PORTAL", label: "Sim. Portal" },
              ] as const
            ).map((ch) => {
              const active = simChannel === ch.key;
              return (
                <Pressable
                  key={ch.key}
                  onPress={() => setSimChannel(ch.key)}
                  accessibilityRole="radio"
                  accessibilityState={{ selected: active }}
                  style={[styles.channelBtn, active && styles.channelBtnActive]}
                >
                  <Text
                    style={[
                      styles.channelText,
                      active && styles.channelTextActive,
                    ]}
                  >
                    {ch.label}
                  </Text>
                </Pressable>
              );
            })}
          </View>

          <View style={styles.switchRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.switchTitle}>
                Simulate Gateway Failure (Demo)
              </Text>
              <Text style={styles.switchSub}>
                Test real FAILED API status handling & retry flow
              </Text>
            </View>
            <Switch
              value={simulateFailure}
              onValueChange={setSimulateFailure}
              trackColor={{ false: Colors.border, true: Colors.warning }}
              thumbColor={Colors.surface}
            />
          </View>

          <PrimaryButton
            label={
              simulateFailure
                ? "Run Simulated Failure Test"
                : "Execute Simulated Supplier Request"
            }
            variant={simulateFailure ? "danger" : "cyan"}
            icon="paper-plane-outline"
            loading={busy}
            onPress={() => void handleSimulatedSend()}
          />
        </FintechCard>
      ) : null}

      {/* Undo Eligible Action — ONLY shown for SENT drafts */}
      {isSent ? (
        <FintechCard style={styles.undoCard}>
          <View style={styles.rowBetween}>
            <Text style={styles.cardHeading}>Undo Eligible Action</Text>
            <StatusBadge
              label={
                undoWindowExpiredLocally ? "Window Elapsed" : "Undo Eligible"
              }
              tone={undoWindowExpiredLocally ? "neutral" : "warning"}
            />
          </View>
          <Text style={styles.bodyCopy}>
            {undoWindowExpiredLocally
              ? "The 30-minute undo window appears to have elapsed. Attempting undo will be verified against the backend clock."
              : `Eligible for compensating Undo until ${formatDateTime(
                  draft.undo_deadline_at
                )}. Undo creates a compensating audit event without deleting history.`}
          </Text>

          <Text style={styles.inputLabel}>Undo Reason</Text>
          <TextInput
            value={undoReason}
            onChangeText={setUndoReason}
            style={styles.input}
            placeholder="Reason for undoing this simulated order"
            placeholderTextColor={Colors.textMuted}
          />

          <PrimaryButton
            label="Request Compensating Undo"
            variant="danger"
            icon="arrow-undo-outline"
            loading={busy}
            onPress={() => void handleUndo()}
          />
        </FintechCard>
      ) : null}

      {/* Contextual Actions for DRAFT or FAILED states */}
      {draft.status === "DRAFT" || draft.status === "FAILED" ? (
        <FintechCard>
          <SectionHeader
            title="Next Available Actions"
            subtitle={
              draft.status === "DRAFT"
                ? "Explicit merchant approval is required before execution is shown"
                : "Edit and re-approve this failed draft to retry, or cancel it"
            }
          />
          <View style={styles.btnStack}>
            {draft.status === "DRAFT" ? (
              <PrimaryButton
                label="Review & Approve Draft"
                variant="navy"
                icon="checkmark-done-outline"
                onPress={() => router.push(`/draft/${draft.id}/approve`)}
              />
            ) : null}
            <PrimaryButton
              label="Edit Quantities / Price"
              variant="outline"
              icon="create-outline"
              onPress={() => router.push(`/draft/${draft.id}/edit`)}
            />
            <PrimaryButton
              label="Cancel Draft"
              variant="danger"
              icon="close-circle-outline"
              onPress={() => router.push(`/draft/${draft.id}/cancel`)}
            />
          </View>
        </FintechCard>
      ) : null}

      {/* Spending Limit Snapshot */}
      <FintechCard>
        <SectionHeader
          title="Spending Limit Snapshot"
          subtitle="Verified on FastAPI"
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

      {/* Navigation Footer */}
      <View style={styles.btnStack}>
        <PrimaryButton
          label="View Immutable Audit History"
          variant="navy"
          icon="time-outline"
          onPress={() => router.push(`/draft/${draft.id}/audit`)}
        />
        <PrimaryButton
          label="Open Full Draft Details"
          variant="outline"
          icon="document-text-outline"
          onPress={() => router.push(`/draft/${draft.id}`)}
        />
      </View>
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
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.xs,
  },
  eyebrow: {
    ...Typography.caption,
    color: Colors.cyan,
    fontWeight: "700",
  },
  heroTitle: {
    ...Typography.screenTitle,
    color: Colors.textOnDark,
  },
  heroSubtitle: {
    ...Typography.caption,
    color: "#B9D4EC",
    marginTop: 2,
    marginBottom: Spacing.md,
  },
  simPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    backgroundColor: "rgba(0,186,242,0.14)",
    borderRadius: Radii.sm,
    paddingHorizontal: Spacing.sm + 2,
    paddingVertical: 6,
    alignSelf: "flex-start",
  },
  simPillText: {
    fontSize: 11,
    fontWeight: "700",
    color: Colors.cyan,
  },
  feedbackBox: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    borderWidth: 1,
    borderRadius: Radii.lg,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  feedbackSuccess: {
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
  },
  feedbackWarn: {
    backgroundColor: Colors.warningBg,
    borderColor: Colors.warningBorder,
  },
  feedbackText: {
    ...Typography.body,
    color: Colors.textPrimary,
    flex: 1,
    lineHeight: 20,
  },
  metaBlock: {
    marginTop: Spacing.md,
    paddingTop: Spacing.sm,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  metaLine: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 6,
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  metaLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  metaValue: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    maxWidth: "60%",
    textAlign: "right",
  },
  simHighlightCard: {
    borderColor: Colors.cyanBorder,
    borderWidth: 1.5,
  },
  undoCard: {
    borderColor: Colors.warningBorder,
    borderWidth: 1.5,
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.navy,
    flex: 1,
  },
  bodyCopy: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 20,
    marginBottom: Spacing.md,
  },
  inputLabel: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    marginBottom: 6,
  },
  channelRow: {
    flexDirection: "row",
    gap: Spacing.xs + 2,
    marginBottom: Spacing.md,
  },
  channelBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.surfaceSubtle,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 4,
  },
  channelBtnActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  channelText: {
    fontSize: 11,
    fontWeight: "700",
    color: Colors.textSecondary,
  },
  channelTextActive: {
    color: Colors.textOnDark,
  },
  switchRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.md,
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  switchTitle: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
  },
  switchSub: {
    fontSize: 11,
    color: Colors.textMuted,
    marginTop: 2,
  },
  input: {
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    fontSize: 14,
    color: Colors.textPrimary,
    marginBottom: Spacing.md,
  },
  btnStack: {
    gap: Spacing.sm,
  },
});
