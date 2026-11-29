/**
 * Module 10: Cancel Action
 * Dedicated confirmation screen for cancelling an eligible reorder draft (DRAFT, APPROVED, or FAILED)
 * with mandatory cancellation reason and immutable backend audit recording.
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
import { ErrorState, LoadingState, SimulationBanner } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { ActionDraft } from "@/types/api";
import { formatDateTime, formatInr, humanizeCode } from "@/utils/formatters";

const CANCELLABLE_STATUSES = new Set(["DRAFT", "APPROVED", "FAILED"]);

const PRESET_REASONS = [
  "Stock already sufficient on shelf",
  "Supplier quoted a different price",
  "Switching to another supplier",
  "Protecting daily cash buffer",
  "Order no longer needed",
];

export default function CancelActionScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { merchant } = useMerchant();

  const [draft, setDraft] = useState<ActionDraft | null>(null);
  const [reason, setReason] = useState(PRESET_REASONS[0]);

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cancelledMsg, setCancelledMsg] = useState<string | null>(null);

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
          : "Could not load draft for cancellation."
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

  const handleConfirmCancel = async () => {
    if (!draft) return;
    const trimmed = reason.trim();
    if (trimmed.length < 3) {
      setError("Please provide a short reason (at least 3 characters) for the audit log.");
      return;
    }

    setSubmitting(true);
    setError(null);
    setCancelledMsg(null);
    try {
      const updated = await pulseApi.cancelActionDraft(draft.id, {
        cancelled_by: merchant?.owner_name ?? "Rajesh Sharma",
        reason: trimmed,
      });
      setDraft(updated);
      setCancelledMsg(
        `Draft cancelled on FastAPI at ${formatDateTime(
          updated.cancelled_at
        )}. No supplier request will be dispatched, and the cancellation has been written to the immutable audit log.`
      );
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "FastAPI could not cancel this draft."
      );
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !draft) {
    return <LoadingState message="Loading draft details..." />;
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

  const canCancel = CANCELLABLE_STATUSES.has(draft.status);

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.container}>
      <SimulationBanner compact />

      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.eyebrow}>Cancel Reorder Action</Text>
          <StatusBadge
            label={humanizeCode(draft.status)}
            tone={toneForActionStatus(draft.status)}
          />
        </View>
        <Text style={styles.heroTitle}>{draft.product}</Text>
        <Text style={styles.heroSubtitle}>
          {draft.supplier_name} · {draft.quantity} {draft.unit_label} · Rev{" "}
          {draft.revision_number}
        </Text>
        <Text style={styles.heroTotal}>
          Estimated Total: {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
        </Text>
      </HeroNavyCard>

      {cancelledMsg ? (
        <View style={styles.successBanner}>
          <Ionicons name="checkmark-circle" size={20} color={Colors.success} />
          <Text style={styles.successText}>{cancelledMsg}</Text>
        </View>
      ) : null}

      {error ? (
        <ErrorState title="Cancellation Error" message={error} />
      ) : null}

      {canCancel ? (
        <FintechCard>
          <SectionHeader
            title="Select Cancellation Reason"
            subtitle="Recorded permanently in the merchant audit trail"
          />

          <View style={styles.reasonList}>
            {PRESET_REASONS.map((preset) => {
              const selected = reason === preset;
              return (
                <Pressable
                  key={preset}
                  onPress={() => setReason(preset)}
                  accessibilityRole="radio"
                  accessibilityState={{ selected }}
                  style={[
                    styles.reasonOption,
                    selected && styles.reasonOptionSelected,
                  ]}
                >
                  <Ionicons
                    name={selected ? "radio-button-on" : "radio-button-off"}
                    size={18}
                    color={selected ? Colors.navy : Colors.textMuted}
                  />
                  <Text
                    style={[
                      styles.reasonOptionText,
                      selected && styles.reasonOptionTextSelected,
                    ]}
                  >
                    {preset}
                  </Text>
                </Pressable>
              );
            })}
          </View>

          <Text style={styles.inputLabel}>Cancellation Reason Details</Text>
          <TextInput
            value={reason}
            onChangeText={setReason}
            style={styles.input}
            multiline
            placeholder="Describe why this reorder draft is being cancelled"
            placeholderTextColor={Colors.textMuted}
          />

          <View style={styles.warnBox}>
            <Ionicons name="information-circle-outline" size={18} color={Colors.navy} />
            <Text style={styles.warnText}>
              Cancelling stops this draft from being approved or dispatched. You can always create a fresh reorder draft later from the Supplier Reorder Agent.
            </Text>
          </View>

          <View style={styles.btnStack}>
            <PrimaryButton
              label="Confirm Cancel Draft"
              variant="danger"
              icon="close-circle-outline"
              loading={submitting}
              onPress={() => void handleConfirmCancel()}
            />
            <PrimaryButton
              label="Keep Draft & Go Back"
              variant="outline"
              onPress={() => router.back()}
            />
          </View>
        </FintechCard>
      ) : (
        <FintechCard>
          <SectionHeader
            title={
              draft.status === "CANCELLED"
                ? "Draft Already Cancelled"
                : "Cannot Cancel in Current State"
            }
            subtitle={`Current backend status: ${humanizeCode(draft.status)}`}
          />
          <Text style={styles.lockedText}>
            {draft.status === "SENT"
              ? "This simulated supplier request has already been dispatched. If you are within the 30-minute undo window, use Action Status to trigger a compensating Undo."
              : draft.status === "CANCELLED"
              ? `Cancelled on ${formatDateTime(draft.cancelled_at)}. Full details remain available in the Audit History.`
              : "This draft is in a terminal or active transition state and cannot be cancelled."}
          </Text>
          <View style={styles.btnStack}>
            <PrimaryButton
              label="Open Action Status"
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
            <PrimaryButton
              label="Back to Reorder Agent"
              variant="outline"
              onPress={() => router.replace("/(tabs)/reorder-agent")}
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
    marginBottom: Spacing.sm,
  },
  heroTotal: {
    ...Typography.cardTitle,
    color: Colors.cyan,
  },
  successBanner: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: Spacing.sm,
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
    borderWidth: 1,
    borderRadius: Radii.lg,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  successText: {
    ...Typography.body,
    color: Colors.textPrimary,
    flex: 1,
    lineHeight: 20,
  },
  reasonList: {
    gap: Spacing.xs + 2,
    marginBottom: Spacing.md,
  },
  reasonOption: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    minHeight: TouchTarget.minHeight,
    paddingHorizontal: Spacing.md,
    paddingVertical: Spacing.sm,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.surfaceSubtle,
  },
  reasonOptionSelected: {
    borderColor: Colors.navy,
    backgroundColor: "#EBF0FA",
  },
  reasonOptionText: {
    ...Typography.body,
    color: Colors.textSecondary,
    flex: 1,
  },
  reasonOptionTextSelected: {
    color: Colors.navy,
    fontWeight: "600",
  },
  inputLabel: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
    marginBottom: 6,
  },
  input: {
    minHeight: 72,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.md,
    paddingTop: Spacing.sm + 2,
    fontSize: 15,
    color: Colors.textPrimary,
    textAlignVertical: "top",
    marginBottom: Spacing.md,
  },
  warnBox: {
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
  warnText: {
    ...Typography.caption,
    color: Colors.navy,
    flex: 1,
    lineHeight: 18,
  },
  btnStack: {
    gap: Spacing.sm,
  },
  lockedText: {
    ...Typography.body,
    color: Colors.textSecondary,
    lineHeight: 20,
    marginBottom: Spacing.md,
  },
});
