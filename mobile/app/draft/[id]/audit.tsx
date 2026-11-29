/**
 * Module 12: Draft Audit History
 * Displays the complete append-only, immutable audit trail for a specific reorder draft
 * from GET /api/v1/actions/drafts/{id}/audit-history, including expandable before/after state snapshots.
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
  BadgeTone,
} from "@/components/FintechCard";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { ActionDraft, AuditLogItem } from "@/types/api";
import { formatDateTime, formatInr, humanizeCode } from "@/utils/formatters";

function toneForActor(actor: string): BadgeTone {
  switch (actor) {
    case "MERCHANT":
      return "navy";
    case "SAFETY_GATE":
      return "warning";
    case "AGENT":
      return "cyan";
    default:
      return "neutral";
  }
}

export default function DraftAuditHistoryScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();

  const [draft, setDraft] = useState<ActionDraft | null>(null);
  const [events, setEvents] = useState<AuditLogItem[]>([]);
  const [totalEvents, setTotalEvents] = useState(0);
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAudit = useCallback(
    async (isRefresh = false) => {
      if (!id) return;
      if (isRefresh) setRefreshing(true);
      else if (!hasLoadedRef.current) setLoading(true);
      setError(null);
      try {
        const [draftRes, auditRes] = await Promise.all([
          pulseApi.getActionDraft(id),
          pulseApi.getDraftAuditHistory(id, 100),
        ]);
        setDraft(draftRes);
        setEvents(auditRes.events);
        setTotalEvents(auditRes.total_events);
        hasLoadedRef.current = true;
      } catch (err: unknown) {
        setError(
          err instanceof Error
            ? err.message
            : "Could not load draft audit history."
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
      void loadAudit(false);
    }, [loadAudit])
  );

  const toggleExpand = (eventId: string) => {
    setExpandedIds((prev) => ({ ...prev, [eventId]: !prev[eventId] }));
  };

  if (loading && !draft) {
    return <LoadingState message="Loading immutable draft audit log..." />;
  }

  if (error && !draft) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadAudit(false)} />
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
          onRefresh={() => void loadAudit(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      {draft ? (
        <HeroNavyCard>
          <View style={styles.rowBetween}>
            <Text style={styles.eyebrow}>Immutable Audit History</Text>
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

          <View style={styles.heroFooter}>
            <View style={styles.heroBadge}>
              <Ionicons
                name="shield-checkmark-outline"
                size={14}
                color={Colors.cyan}
              />
              <Text style={styles.heroBadgeText}>
                {totalEvents} Append-Only Records · Rev {draft.revision_number}
              </Text>
            </View>
          </View>
        </HeroNavyCard>
      ) : null}

      {error ? (
        <ErrorState message={error} onRetry={() => void loadAudit(true)} />
      ) : null}

      <SectionHeader
        title="State Transition Timeline"
        subtitle="Every creation, edit, safety check, approval, dispatch, cancel, or undo"
      />

      {events.length === 0 ? (
        <EmptyState
          icon="document-text-outline"
          title="No Audit Events Found"
          message="State transitions for this reorder draft will appear here as they are recorded by FastAPI."
        />
      ) : (
        events.map((ev, index) => {
          const isExpanded = Boolean(expandedIds[ev.id]);
          const hasStateDiff =
            (ev.before_state_json &&
              Object.keys(ev.before_state_json).length > 0) ||
            (ev.after_state_json &&
              Object.keys(ev.after_state_json).length > 0);

          return (
            <FintechCard key={ev.id} style={styles.eventCard}>
              <View style={styles.rowBetween}>
                <View style={styles.eventTitleWrap}>
                  <View style={styles.eventIndexDot}>
                    <Text style={styles.eventIndexText}>
                      {events.length - index}
                    </Text>
                  </View>
                  <Text style={styles.eventType}>
                    {humanizeCode(ev.event_type)}
                  </Text>
                </View>
                <StatusBadge
                  label={humanizeCode(ev.actor)}
                  tone={toneForActor(ev.actor)}
                />
              </View>

              <Text style={styles.eventTime}>{formatDateTime(ev.created_at)}</Text>
              <Text style={styles.eventSummary}>{ev.summary}</Text>

              {hasStateDiff ? (
                <Pressable
                  onPress={() => toggleExpand(ev.id)}
                  accessibilityRole="button"
                  style={styles.expandBtn}
                >
                  <Ionicons
                    name={isExpanded ? "chevron-up" : "chevron-down"}
                    size={16}
                    color={Colors.cyanDark}
                  />
                  <Text style={styles.expandText}>
                    {isExpanded
                      ? "Hide Before / After State"
                      : "View Before / After State"}
                  </Text>
                </Pressable>
              ) : null}

              {isExpanded && hasStateDiff ? (
                <View style={styles.diffWrap}>
                  {ev.before_state_json &&
                  Object.keys(ev.before_state_json).length > 0 ? (
                    <View style={styles.diffBox}>
                      <Text style={styles.diffHeading}>Before State</Text>
                      <Text style={styles.diffCode}>
                        {JSON.stringify(ev.before_state_json, null, 2)}
                      </Text>
                    </View>
                  ) : null}
                  {ev.after_state_json &&
                  Object.keys(ev.after_state_json).length > 0 ? (
                    <View style={styles.diffBox}>
                      <Text style={styles.diffHeading}>After State</Text>
                      <Text style={styles.diffCode}>
                        {JSON.stringify(ev.after_state_json, null, 2)}
                      </Text>
                    </View>
                  ) : null}
                </View>
              ) : null}
            </FintechCard>
          );
        })
      )}

      <View style={styles.footerBtns}>
        {draft ? (
          <PrimaryButton
            label="Open Action Status"
            variant="navy"
            icon="pulse-outline"
            onPress={() => router.push(`/draft/${draft.id}/status`)}
          />
        ) : null}
        <PrimaryButton
          label="Open Full Store Activity Log"
          variant="outline"
          icon="list-outline"
          onPress={() => router.push("/(tabs)/activity")}
        />
      </View>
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
  heroFooter: {
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.16)",
    paddingTop: Spacing.sm + 2,
  },
  heroBadge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  heroBadgeText: {
    fontSize: 12,
    fontWeight: "600",
    color: Colors.cyan,
  },
  eventCard: {
    marginBottom: Spacing.sm + 2,
  },
  eventTitleWrap: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    flex: 1,
  },
  eventIndexDot: {
    width: 24,
    height: 24,
    borderRadius: 12,
    backgroundColor: Colors.navy,
    alignItems: "center",
    justifyContent: "center",
  },
  eventIndexText: {
    fontSize: 11,
    fontWeight: "700",
    color: Colors.textOnDark,
  },
  eventType: {
    ...Typography.cardTitle,
    color: Colors.navy,
    flex: 1,
  },
  eventTime: {
    fontSize: 11,
    color: Colors.textMuted,
    marginBottom: Spacing.xs,
  },
  eventSummary: {
    ...Typography.body,
    color: Colors.textPrimary,
    lineHeight: 20,
  },
  expandBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    minHeight: TouchTarget.minHeight,
    marginTop: Spacing.xs,
  },
  expandText: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.cyanDark,
  },
  diffWrap: {
    gap: Spacing.sm,
    marginTop: Spacing.xs,
  },
  diffBox: {
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radii.md,
    padding: Spacing.sm + 2,
  },
  diffHeading: {
    ...Typography.micro,
    color: Colors.navy,
    marginBottom: 4,
  },
  diffCode: {
    fontFamily: "monospace",
    fontSize: 11,
    color: Colors.textSecondary,
    lineHeight: 16,
  },
  footerBtns: {
    gap: Spacing.sm,
    marginTop: Spacing.sm,
  },
});
