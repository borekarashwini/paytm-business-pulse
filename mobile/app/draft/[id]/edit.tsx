/**
 * Module 8: Edit Quantities & Price
 * Lets the merchant modify quantity, unit price, or notes for an editable reorder draft.
 * Zero client-side total calculation: FastAPI recalculates total_estimated_cost_inr with Decimal,
 * re-runs the 10-rule Safety Gate, increments revision_number, and revokes any prior approval.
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

const EDITABLE_STATUSES = new Set(["DRAFT", "APPROVED", "FAILED"]);

export default function EditDraftQuantitiesScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { merchant } = useMerchant();

  const [draft, setDraft] = useState<ActionDraft | null>(null);
  const [qtyText, setQtyText] = useState("");
  const [unitPriceText, setUnitPriceText] = useState("");
  const [editReason, setEditReason] = useState("");
  const [merchantNotes, setMerchantNotes] = useState("");

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<{
    message: string;
    revokedApproval: boolean;
  } | null>(null);

  const loadDraft = useCallback(async () => {
    if (!id) return;
    if (!hasLoadedRef.current) setLoading(true);
    setError(null);
    try {
      const res = await pulseApi.getActionDraft(id);
      setDraft(res);
      setQtyText(String(res.quantity));
      setUnitPriceText(String(res.unit_price_inr));
      setMerchantNotes(res.merchant_notes || "");
      hasLoadedRef.current = true;
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Could not load draft for editing."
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

  const adjustQty = (delta: number) => {
    const parsed = parseInt(qtyText, 10);
    const current = Number.isFinite(parsed) ? parsed : draft?.quantity ?? 1;
    const next = Math.max(1, current + delta);
    setQtyText(String(next));
  };

  const handleSaveChanges = async () => {
    if (!draft) return;
    const parsedQty = parseInt(qtyText.trim(), 10);
    const parsedPrice = Number(unitPriceText.trim());

    if (!Number.isInteger(parsedQty) || parsedQty <= 0) {
      setError("Quantity must be a positive whole number greater than zero.");
      return;
    }
    if (!Number.isFinite(parsedPrice) || parsedPrice <= 0) {
      setError("Unit price must be a positive INR amount.");
      return;
    }

    const wasApproved = draft.status === "APPROVED";
    setSaving(true);
    setError(null);
    setSaveSuccess(null);
    try {
      const updated = await pulseApi.editActionDraft(draft.id, {
        quantity: parsedQty,
        unit_price_inr: parsedPrice,
        merchant_notes: merchantNotes.trim(),
        edited_by: merchant?.owner_name ?? "Rajesh Sharma",
        edit_reason:
          editReason.trim() || "Merchant updated order quantity or unit price",
      });
      setDraft(updated);
      setQtyText(String(updated.quantity));
      setUnitPriceText(String(updated.unit_price_inr));
      setMerchantNotes(updated.merchant_notes || "");
      setEditReason("");
      setSaveSuccess({
        revokedApproval: wasApproved,
        message: wasApproved
          ? `Draft recalculated by FastAPI (Rev ${updated.revision_number}, new total ${formatInr(
              updated.total_estimated_cost_inr,
              { decimals: 2 }
            )}). Prior approval was revoked automatically — fresh approval is now required.`
          : `Draft recalculated by FastAPI (Rev ${updated.revision_number}). New estimated total is ${formatInr(
              updated.total_estimated_cost_inr,
              { decimals: 2 }
            )} · Safety Gate: ${updated.safety_status}.`,
      });
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "FastAPI rejected the draft update."
      );
    } finally {
      setSaving(false);
    }
  };

  if (loading && !draft) {
    return <LoadingState message="Loading draft for quantity editing..." />;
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

  const isEditable = EDITABLE_STATUSES.has(draft.status);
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
      <SimulationBanner compact />

      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.eyebrow}>
            Edit Quantities · Rev {draft.revision_number}
          </Text>
          <StatusBadge
            label={humanizeCode(draft.status)}
            tone={toneForActionStatus(draft.status)}
          />
        </View>
        <Text style={styles.heroTitle}>{draft.product}</Text>
        <Text style={styles.heroSubtitle}>
          {draft.supplier_name} · SKU {draft.sku_code}
        </Text>

        <View style={styles.heroBottomRow}>
          <View style={{ flex: 1 }}>
            <Text style={styles.heroLabel}>Current Backend Total</Text>
            <Text style={styles.heroAmount}>
              {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
            </Text>
          </View>
          <View style={{ alignItems: "flex-end" }}>
            <Text style={styles.heroLabel}>Current Qty × Price</Text>
            <Text style={styles.heroQty}>
              {draft.quantity} {draft.unit_label}
            </Text>
            <Text style={styles.heroLabel}>
              @ {formatInr(draft.unit_price_inr, { decimals: 2 })}
            </Text>
          </View>
        </View>
      </HeroNavyCard>

      {saveSuccess ? (
        <View style={styles.successCard}>
          <View style={styles.successHeader}>
            <Ionicons name="checkmark-circle" size={20} color={Colors.success} />
            <Text style={styles.successTitle}>
              {saveSuccess.revokedApproval
                ? "Recalculated & Re-Approval Required"
                : "Draft Recalculated by Backend"}
            </Text>
          </View>
          <Text style={styles.successBody}>{saveSuccess.message}</Text>
          <View style={styles.postSaveActions}>
            {draft.status === "DRAFT" ? (
              <PrimaryButton
                label="Proceed to Approval Confirmation"
                variant="navy"
                icon="checkmark-done-outline"
                onPress={() => router.replace(`/draft/${draft.id}/approve`)}
              />
            ) : null}
            <PrimaryButton
              label="Back to Draft Details"
              variant="outline"
              icon="document-text-outline"
              onPress={() => router.replace(`/draft/${draft.id}`)}
            />
          </View>
        </View>
      ) : null}

      {error ? (
        <ErrorState title="Validation or Backend Error" message={error} />
      ) : null}

      {draft.status === "APPROVED" ? (
        <View style={styles.reapprovalNotice}>
          <Ionicons name="alert-circle" size={20} color={Colors.warning} />
          <Text style={styles.reapprovalText}>
            This draft is currently APPROVED. Saving any quantity or price edit
            will recalculate totals on FastAPI, re-run the Safety Gate, and
            revoke your previous approval so you must review and approve again.
          </Text>
        </View>
      ) : null}

      <FintechCard>
        <SectionHeader
          title="Current Spending Limit Standing"
          subtitle="Re-evaluated by FastAPI after every edit"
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

      {isEditable ? (
        <FintechCard>
          <SectionHeader
            title="Modify Quantity & Unit Price"
            subtitle="Backend recalculates exact INR totals using Decimal arithmetic"
          />

          <Text style={styles.inputLabel}>
            Order Quantity ({draft.unit_label})
          </Text>
          <View style={styles.stepperRow}>
            <Pressable
              onPress={() => adjustQty(-5)}
              accessibilityRole="button"
              accessibilityLabel="Decrease quantity by 5"
              style={({ pressed }) => [
                styles.stepBtn,
                pressed && { opacity: 0.75 },
              ]}
            >
              <Text style={styles.stepBtnText}>-5</Text>
            </Pressable>
            <Pressable
              onPress={() => adjustQty(-1)}
              accessibilityRole="button"
              accessibilityLabel="Decrease quantity by 1"
              style={({ pressed }) => [
                styles.stepBtn,
                pressed && { opacity: 0.75 },
              ]}
            >
              <Ionicons name="remove" size={20} color={Colors.navy} />
            </Pressable>
            <TextInput
              value={qtyText}
              onChangeText={setQtyText}
              keyboardType="number-pad"
              style={styles.qtyInput}
              accessibilityLabel="Order quantity"
            />
            <Pressable
              onPress={() => adjustQty(1)}
              accessibilityRole="button"
              accessibilityLabel="Increase quantity by 1"
              style={({ pressed }) => [
                styles.stepBtn,
                pressed && { opacity: 0.75 },
              ]}
            >
              <Ionicons name="add" size={20} color={Colors.navy} />
            </Pressable>
            <Pressable
              onPress={() => adjustQty(5)}
              accessibilityRole="button"
              accessibilityLabel="Increase quantity by 5"
              style={({ pressed }) => [
                styles.stepBtn,
                pressed && { opacity: 0.75 },
              ]}
            >
              <Text style={styles.stepBtnText}>+5</Text>
            </Pressable>
          </View>

          <Text style={styles.inputLabel}>Unit Price (₹ INR)</Text>
          <TextInput
            value={unitPriceText}
            onChangeText={setUnitPriceText}
            keyboardType="decimal-pad"
            style={styles.input}
            placeholder="e.g., 165.00"
            placeholderTextColor={Colors.textMuted}
          />

          <View style={styles.backendCalcNote}>
            <Ionicons
              name="calculator-outline"
              size={16}
              color={Colors.cyanDark}
            />
            <Text style={styles.backendCalcText}>
              Estimated order total and Spending Limit usage are calculated
              exclusively by FastAPI when you tap Save & Recalculate.
            </Text>
          </View>

          <Text style={styles.inputLabel}>Reason for Edit</Text>
          <TextInput
            value={editReason}
            onChangeText={setEditReason}
            style={styles.input}
            placeholder="e.g., Festival weekend demand or shelf count adjustment"
            placeholderTextColor={Colors.textMuted}
          />

          <Text style={styles.inputLabel}>Merchant Notes (Optional)</Text>
          <TextInput
            value={merchantNotes}
            onChangeText={setMerchantNotes}
            style={[styles.input, styles.notesInput]}
            multiline
            placeholder="Optional instructions recorded in the audit log"
            placeholderTextColor={Colors.textMuted}
          />

          <View style={styles.btnStack}>
            <PrimaryButton
              label={
                draft.status === "APPROVED"
                  ? "Save, Recalculate & Reset Approval"
                  : "Save & Recalculate on Backend"
              }
              variant="navy"
              icon="save-outline"
              loading={saving}
              onPress={() => void handleSaveChanges()}
            />
            <PrimaryButton
              label="Cancel Editing"
              variant="outline"
              onPress={() => router.back()}
            />
          </View>
        </FintechCard>
      ) : (
        <FintechCard>
          <SectionHeader
            title="Editing Locked for Current State"
            subtitle={`Status is ${humanizeCode(draft.status)}`}
          />
          <Text style={styles.lockedCopy}>
            Quantities and prices cannot be edited after a simulated supplier
            request is sent, cancelled, or undone. Every historical state is
            preserved in the immutable audit log.
          </Text>
          <View style={styles.btnStack}>
            <PrimaryButton
              label="Open Action Status"
              variant="navy"
              icon="pulse-outline"
              onPress={() => router.replace(`/draft/${draft.id}/status`)}
            />
            <PrimaryButton
              label="View Audit History"
              variant="outline"
              icon="time-outline"
              onPress={() => router.replace(`/draft/${draft.id}/audit`)}
            />
          </View>
        </FintechCard>
      )}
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
  heroBottomRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.16)",
    paddingTop: Spacing.md,
  },
  heroLabel: {
    fontSize: 11,
    color: "#9FC6E8",
  },
  heroAmount: {
    ...Typography.heroAmount,
    fontSize: 24,
    color: Colors.textOnDark,
  },
  heroQty: {
    ...Typography.sectionTitle,
    color: Colors.cyan,
  },
  successCard: {
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
    borderWidth: 1,
    borderRadius: Radii.xl,
    padding: Spacing.lg,
    marginBottom: Spacing.md,
    gap: Spacing.sm,
  },
  successHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
  },
  successTitle: {
    ...Typography.cardTitle,
    color: Colors.success,
    flex: 1,
  },
  successBody: {
    ...Typography.body,
    color: Colors.textPrimary,
    lineHeight: 20,
  },
  postSaveActions: {
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  reapprovalNotice: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    backgroundColor: Colors.warningBg,
    borderColor: Colors.warningBorder,
    borderWidth: 1,
    borderRadius: Radii.lg,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  reapprovalText: {
    ...Typography.caption,
    color: Colors.textPrimary,
    flex: 1,
    lineHeight: 18,
  },
  inputLabel: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    marginBottom: 6,
  },
  stepperRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.xs + 2,
    marginBottom: Spacing.md,
  },
  stepBtn: {
    minWidth: TouchTarget.minWidth,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.surfaceSubtle,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Spacing.sm,
  },
  stepBtnText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  qtyInput: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    backgroundColor: Colors.surface,
    borderWidth: 1.5,
    borderColor: Colors.navy,
    borderRadius: Radii.md,
    textAlign: "center",
    fontSize: 18,
    fontWeight: "700",
    color: Colors.navy,
    paddingHorizontal: Spacing.sm,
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
  notesInput: {
    minHeight: 76,
    paddingTop: Spacing.sm + 2,
    textAlignVertical: "top",
  },
  backendCalcNote: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    backgroundColor: Colors.cyanSoft,
    borderColor: Colors.cyanBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  backendCalcText: {
    ...Typography.caption,
    color: Colors.navy,
    flex: 1,
    lineHeight: 18,
  },
  btnStack: {
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  lockedCopy: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 20,
    marginBottom: Spacing.md,
  },
});
