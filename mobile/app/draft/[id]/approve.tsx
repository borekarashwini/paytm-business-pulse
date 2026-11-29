/**
 * Screen 7 / Module 9: Approval Confirmation
 * Displays a complete pre-approval confirmation summary (supplier, product, quantity,
 * backend-computed total, spending limit indicator, and all Safety Gate checks).
 * Never bypasses backend Safety Gate blocks; only shows Simulated Send after APPROVED status.
 */

import React, { useCallback, useRef, useState } from "react";
import {
  Pressable,
  ScrollView,
  StyleSheet,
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
import { SpendingLimitIndicator } from "@/components/ReorderAgentWidgets";
import { ErrorState, LoadingState, SimulationBanner } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { ActionDraft } from "@/types/api";
import { formatInr, humanizeCode } from "@/utils/formatters";

export default function ApprovalConfirmationScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { merchant } = useMerchant();

  const [draft, setDraft] = useState<ActionDraft | null>(null);
  const [approverName, setApproverName] = useState(
    merchant?.owner_name ?? "Rajesh Sharma"
  );
  const [approvalNote, setApprovalNote] = useState("");
  const [explicitChecked, setExplicitChecked] = useState(false);
  const [simChannel, setSimChannel] = useState<
    "SIMULATED_WHATSAPP" | "SIMULATED_SMS" | "SIMULATED_PORTAL"
  >("SIMULATED_WHATSAPP");

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const loadDraft = useCallback(async () => {
    if (!id) return;
    if (!hasLoadedRef.current) setLoading(true);
    setError(null);
    try {
      const res = await pulseApi.getActionDraft(id);
      setDraft(res);
      hasLoadedRef.current = true;
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not load draft for approval."
      );
    } finally {
      setLoading(false);
    }
  }, [id]);

  useFocusEffect(
    useCallback(() => {
      void loadDraft();
    }, [loadDraft])
  );

  const handleApprove = async () => {
    if (!draft) return;
    if (!explicitChecked) {
      setError("Please tick the explicit confirmation checkbox before approving.");
      return;
    }
    setBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const approved = await pulseApi.approveActionDraft(draft.id, {
        approved_by: approverName.trim() || "Rajesh Sharma",
        explicit_confirmation: true,
        approval_note: approvalNote.trim(),
      });
      setDraft(approved);
      setSuccessMsg(
        `Approval recorded by ${approved.approved_by} (Rev ${approved.revision_number}). You can now execute the simulated supplier request below.`
      );
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Backend Safety Gate blocked approval."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleSimulateSend = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const sent = await pulseApi.simulateSupplierSend(draft.id, {
        requested_by: approverName.trim() || "Rajesh Sharma",
        channel: simChannel,
      });
      setDraft(sent);
      setSuccessMsg(
        `Simulated request recorded (${sent.simulated_dispatch_ref}). No real order or payment was sent. Undo is eligible for 30 minutes.`
      );
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Simulated send failed.");
    } finally {
      setBusy(false);
    }
  };

  if (loading && !draft) {
    return <LoadingState message="Loading pre-approval confirmation summary..." />;
  }

  if (!draft) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState
          message={error || "Draft not found."}
          onRetry={() => void loadDraft()}
        />
      </ScrollView>
    );
  }

  const hasSafetyBlock = draft.safety_status === "BLOCK";
  const isDraft = draft.status === "DRAFT";
  const isEligibleApproved = draft.status === "APPROVED" && !hasSafetyBlock;
  const isSent = draft.status === "SENT";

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
    <ScrollView style={styles.screen} contentContainerStyle={styles.container}>
      <SimulationBanner />

      {/* Pre-Approval Confirmation Summary Hero */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.eyebrow}>Approval Confirmation Summary</Text>
          <StatusBadge
            label={humanizeCode(draft.status)}
            tone={toneForActionStatus(draft.status)}
          />
        </View>
        <Text style={styles.heroProduct}>{draft.product}</Text>
        <Text style={styles.heroSupplier}>
          {draft.supplier_name} · {draft.supplier_is_verified ? "Verified" : "Unverified"} · Rev{" "}
          {draft.revision_number}
        </Text>

        <View style={styles.heroAmountRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.heroSubLabel}>Estimated Order Total</Text>
            <Text style={styles.heroAmount}>
              {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
            </Text>
          </View>
          <View style={{ alignItems: "flex-end" }}>
            <Text style={styles.heroSubLabel}>Quantity × Price</Text>
            <Text style={styles.heroQty}>
              {draft.quantity} {draft.unit_label}
            </Text>
            <Text style={styles.heroSubLabel}>
              @ {formatInr(draft.unit_price_inr, { decimals: 2 })}
            </Text>
          </View>
        </View>
      </HeroNavyCard>

      {successMsg ? (
        <View style={styles.successBanner}>
          <Ionicons name="checkmark-circle" size={20} color={Colors.success} />
          <Text style={styles.successText}>{successMsg}</Text>
        </View>
      ) : null}

      {error ? <ErrorState title="Backend Guardrail Response" message={error} /> : null}

      {/* Confirmation Summary Details + Spending Limit */}
      <FintechCard>
        <SectionHeader
          title="Order Confirmation Summary"
          subtitle="Verify these backend-calculated numbers before approving"
        />
        <SummaryLine label="Supplier" value={draft.supplier_name} />
        <SummaryLine label="Product" value={`${draft.product} (${draft.sku_code})`} />
        <SummaryLine
          label="Quantity"
          value={`${draft.quantity} ${draft.unit_label}`}
        />
        <SummaryLine
          label="Unit Price"
          value={formatInr(draft.unit_price_inr, { decimals: 2 })}
        />
        <SummaryLine
          label="Estimated Total"
          value={formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
        />
        <SummaryLine
          label="Confidence"
          value={`${draft.confidence} (${draft.confidence_score_pct}%)`}
        />

        <View style={{ marginTop: Spacing.md }}>
          <SpendingLimitIndicator
            orderTotalInr={draft.total_estimated_cost_inr}
            maxSingleOrderInr={maxOrderInr}
            usagePct={spendingUsagePct}
            withinLimit={withinLimit}
            cashBufferInr={minCashBufferInr}
            projectedCashAfterInr={projectedCashInr}
          />
        </View>
      </FintechCard>

      {/* Safety Gate Verification */}
      <FintechCard>
        <View style={styles.rowBetween}>
          <Text style={styles.cardHeading}>Backend Safety Gate Verification</Text>
          <StatusBadge
            label={draft.safety_status}
            tone={toneForActionStatus(draft.safety_status)}
          />
        </View>
        {hasSafetyBlock ? (
          <View style={styles.blockNotice}>
            <Ionicons name="hand-left-outline" size={18} color={Colors.danger} />
            <Text style={styles.blockNoticeText}>
              One or more mandatory backend Safety Gate rules blocked this draft. Edit the quantity/price to bring it within limits, or cancel the draft. Approval cannot be bypassed.
            </Text>
          </View>
        ) : null}

        {draft.safety_checks.map((chk, idx) => (
          <View key={`${chk.rule_code}-${idx}`} style={styles.checkLine}>
            <Ionicons
              name={
                chk.outcome === "PASS"
                  ? "checkmark-circle"
                  : chk.outcome === "WARN"
                  ? "alert-circle"
                  : "close-circle"
              }
              size={18}
              color={
                chk.outcome === "PASS"
                  ? Colors.success
                  : chk.outcome === "WARN"
                  ? Colors.warning
                  : Colors.danger
              }
            />
            <View style={{ flex: 1 }}>
              <Text style={styles.checkRule}>{humanizeCode(chk.rule_code)}</Text>
              <Text style={styles.checkDesc}>{chk.explanation_text}</Text>
            </View>
          </View>
        ))}

        {hasSafetyBlock && isDraft ? (
          <View style={styles.blockActionsRow}>
            <View style={{ flex: 1 }}>
              <PrimaryButton
                label="Edit Quantities"
                variant="outline"
                icon="create-outline"
                onPress={() => router.push(`/draft/${draft.id}/edit`)}
              />
            </View>
            <View style={{ flex: 1 }}>
              <PrimaryButton
                label="Cancel Draft"
                variant="danger"
                icon="close-circle-outline"
                onPress={() => router.push(`/draft/${draft.id}/cancel`)}
              />
            </View>
          </View>
        ) : null}
      </FintechCard>

      {/* Step 1: Explicit Merchant Approval (ONLY when DRAFT) */}
      {isDraft ? (
        <FintechCard>
          <Text style={styles.cardHeading}>Step 1: Explicit Merchant Approval</Text>
          <Text style={styles.subCopy}>
            No action can execute without your recorded approval. If you later edit quantity or price, FastAPI recalculates the draft and revokes approval automatically.
          </Text>

          <Text style={styles.inputLabel}>Approver Name</Text>
          <TextInput
            value={approverName}
            onChangeText={setApproverName}
            style={styles.input}
            placeholder="Merchant owner name"
            placeholderTextColor={Colors.textMuted}
          />

          <Text style={styles.inputLabel}>Optional Approval Note</Text>
          <TextInput
            value={approvalNote}
            onChangeText={setApprovalNote}
            style={styles.input}
            placeholder="e.g., Confirmed against shelf count"
            placeholderTextColor={Colors.textMuted}
          />

          <Pressable
            onPress={() => setExplicitChecked((v) => !v)}
            accessibilityRole="checkbox"
            accessibilityState={{ checked: explicitChecked }}
            style={styles.checkboxRow}
          >
            <View
              style={[
                styles.checkboxBox,
                explicitChecked && styles.checkboxChecked,
              ]}
            >
              {explicitChecked ? (
                <Ionicons name="checkmark" size={16} color={Colors.textOnDark} />
              ) : null}
            </View>
            <Text style={styles.checkboxText}>
              I explicitly approve {draft.quantity} {draft.unit_label} of{" "}
              {draft.product} (
              {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}) and
              understand supplier requests are simulated for this demo.
            </Text>
          </Pressable>

          <View style={styles.approvalBtnStack}>
            <PrimaryButton
              label={
                hasSafetyBlock
                  ? "Blocked by Backend Safety Gate"
                  : "Approve Draft"
              }
              variant="navy"
              icon="checkmark-done-outline"
              disabled={!explicitChecked || hasSafetyBlock}
              loading={busy}
              onPress={() => void handleApprove()}
            />
            <PrimaryButton
              label="Edit Quantity / Price Instead"
              variant="outline"
              icon="create-outline"
              onPress={() => router.push(`/draft/${draft.id}/edit`)}
            />
          </View>
        </FintechCard>
      ) : null}

      {/* Step 2: Simulated Supplier Request (ONLY shown for eligible APPROVED actions) */}
      {isEligibleApproved ? (
        <FintechCard style={styles.simCard}>
          <Text style={styles.cardHeading}>
            Step 2: Send Simulated Supplier Request
          </Text>
          <Text style={styles.subCopy}>
            Approved by {draft.approved_by}. Choose a simulated demo channel below. No real supplier order, message, or payment is transmitted.
          </Text>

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

          <View style={styles.approvalBtnStack}>
            <PrimaryButton
              label="Send Simulated Supplier Request"
              variant="cyan"
              icon="paper-plane-outline"
              loading={busy}
              onPress={() => void handleSimulateSend()}
            />
            <PrimaryButton
              label="Open Action Status Screen"
              variant="outline"
              icon="pulse-outline"
              onPress={() => router.replace(`/draft/${draft.id}/status`)}
            />
          </View>
        </FintechCard>
      ) : null}

      {/* Step 3: Post-Dispatch Confirmation */}
      {isSent ? (
        <FintechCard>
          <Text style={styles.cardHeading}>Simulated Request Completed</Text>
          <Text style={styles.subCopy}>
            Reference: {draft.simulated_dispatch_ref}. View live status, undo options, or immutable audit history below.
          </Text>
          <View style={styles.approvalBtnStack}>
            <PrimaryButton
              label="Open Action Status & Undo"
              variant="navy"
              icon="pulse-outline"
              onPress={() => router.replace(`/draft/${draft.id}/status`)}
            />
            <PrimaryButton
              label="View Immutable Audit History"
              variant="outline"
              icon="time-outline"
              onPress={() => router.replace(`/draft/${draft.id}/audit`)}
            />
          </View>
        </FintechCard>
      ) : null}
    </ScrollView>
  );
}

function SummaryLine({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.summaryLine}>
      <Text style={styles.summaryLabel}>{label}</Text>
      <Text style={styles.summaryValue}>{value}</Text>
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
    marginBottom: Spacing.sm,
  },
  eyebrow: {
    ...Typography.caption,
    color: Colors.cyan,
    fontWeight: "700",
  },
  heroProduct: {
    ...Typography.screenTitle,
    color: Colors.textOnDark,
  },
  heroSupplier: {
    ...Typography.caption,
    color: "#B9D4EC",
    marginTop: 2,
    marginBottom: Spacing.md,
  },
  heroAmountRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.16)",
    paddingTop: Spacing.md,
  },
  heroSubLabel: {
    fontSize: 11,
    color: "#9FC6E8",
  },
  heroAmount: {
    ...Typography.heroAmount,
    fontSize: 26,
    color: Colors.textOnDark,
  },
  heroQty: {
    ...Typography.sectionTitle,
    color: Colors.cyan,
  },
  successBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  successText: {
    ...Typography.bodyMedium,
    color: Colors.textPrimary,
    flex: 1,
  },
  summaryLine: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 7,
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  summaryLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  summaryValue: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    maxWidth: "62%",
    textAlign: "right",
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.navy,
    marginBottom: Spacing.xs,
  },
  subCopy: {
    ...Typography.body,
    color: Colors.textSecondary,
    marginBottom: Spacing.md,
  },
  blockNotice: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    backgroundColor: Colors.dangerBg,
    borderColor: Colors.dangerBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  blockNoticeText: {
    ...Typography.caption,
    color: Colors.danger,
    flex: 1,
    lineHeight: 18,
  },
  blockActionsRow: {
    flexDirection: "row",
    gap: Spacing.sm,
    marginTop: Spacing.md,
  },
  checkLine: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    paddingVertical: 6,
  },
  checkRule: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
  },
  checkDesc: {
    ...Typography.caption,
    color: Colors.textSecondary,
  },
  inputLabel: {
    ...Typography.caption,
    fontWeight: "600",
    color: Colors.textPrimary,
    marginBottom: 6,
  },
  input: {
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    fontSize: 15,
    color: Colors.textPrimary,
    marginBottom: Spacing.md,
  },
  checkboxRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.md,
    paddingVertical: Spacing.sm,
    marginBottom: Spacing.md,
  },
  checkboxBox: {
    width: 24,
    height: 24,
    borderRadius: 6,
    borderWidth: 2,
    borderColor: Colors.navy,
    alignItems: "center",
    justifyContent: "center",
    marginTop: 2,
  },
  checkboxChecked: {
    backgroundColor: Colors.navy,
  },
  checkboxText: {
    ...Typography.body,
    color: Colors.textPrimary,
    flex: 1,
  },
  approvalBtnStack: {
    gap: Spacing.sm,
  },
  simCard: {
    borderColor: Colors.cyanBorder,
    borderWidth: 1.5,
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
});
