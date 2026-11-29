/**
 * Screen 9: Activity and Audit Log
 * Displays the immutable, chronological audit trail from GET /api/v1/actions/audit-history.
 * Historical audit rows are never deleted; compensating undo events appear cleanly in sequence.
 */

import React, { useCallback, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import { FintechCard, StatusBadge } from "@/components/FintechCard";
import { EmptyState, ErrorState, LoadingState } from "@/components/StateViews";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, Typography } from "@/theme/tokens";
import { AuditLogItem } from "@/types/api";
import { formatDateTime, humanizeCode } from "@/utils/formatters";

const ACTORS = ["ALL", "MERCHANT", "AGENT", "SAFETY_GATE", "SYSTEM"] as const;

export default function ActivityAuditLogScreen() {
  const router = useRouter();
  const [actorFilter, setActorFilter] = useState<(typeof ACTORS)[number]>("ALL");
  const [events, setEvents] = useState<AuditLogItem[]>([]);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAudit = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await pulseApi.getMerchantAuditHistory(150);
      // Display newest first for mobile activity feed scanning
      setEvents([...res.events].reverse());
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load audit log.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      void loadAudit(false);
    }, [loadAudit])
  );

  const filtered =
    actorFilter === "ALL"
      ? events
      : events.filter((e) => e.actor === actorFilter);

  if (loading && events.length === 0) {
    return <LoadingState message="Loading immutable audit history..." />;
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
      <View style={styles.headerNotice}>
        <Ionicons name="lock-closed-outline" size={18} color={Colors.navy} />
        <Text style={styles.headerNoticeText}>
          Append-only Audit Trail: Every gap confirmation, Safety Gate check, approval, simulated send, and compensating undo is permanently logged.
        </Text>
      </View>

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.filterRow}
      >
        {ACTORS.map((actor) => {
          const active = actorFilter === actor;
          return (
            <Pressable
              key={actor}
              onPress={() => setActorFilter(actor)}
              accessibilityRole="button"
              style={[styles.filterPill, active && styles.filterPillActive]}
            >
              <Text style={[styles.filterText, active && styles.filterTextActive]}>
                {actor === "ALL" ? "All Events" : humanizeCode(actor)}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>

      {error ? (
        <ErrorState message={error} onRetry={() => void loadAudit(false)} />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon="list-outline"
          title="No audit events yet"
          message="Actions such as Smart Gap-Filling confirmations, reorder approvals, and Safety Gate blocks will appear here chronologically."
        />
      ) : (
        filtered.map((item) => {
          const expanded = expandedId === item.id;
          const actorTone =
            item.actor === "SAFETY_GATE"
              ? "danger"
              : item.actor === "MERCHANT"
              ? "success"
              : item.actor === "AGENT"
              ? "cyan"
              : "neutral";

          return (
            <FintechCard key={item.id}>
              <Pressable
                onPress={() => setExpandedId(expanded ? null : item.id)}
                accessibilityRole="button"
              >
                <View style={styles.topRow}>
                  <StatusBadge label={item.actor} tone={actorTone} />
                  <Text style={styles.timeText}>{formatDateTime(item.created_at)}</Text>
                </View>

                <Text style={styles.eventTitle}>{humanizeCode(item.event_type)}</Text>
                <Text style={styles.summaryText}>{item.summary}</Text>

                <View style={styles.footerRow}>
                  <Text style={styles.expandHint}>
                    {expanded ? "Hide state snapshot" : "Inspect before/after state"}
                  </Text>
                  {item.entity_type === "REORDER_PROPOSAL" && item.entity_id ? (
                    <Pressable
                      onPress={() => router.push(`/draft/${item.entity_id}`)}
                      style={styles.jumpBtn}
                    >
                      <Text style={styles.jumpBtnText}>Open Draft</Text>
                      <Ionicons name="chevron-forward" size={14} color={Colors.cyanDark} />
                    </Pressable>
                  ) : null}
                </View>
              </Pressable>

              {expanded ? (
                <View style={styles.snapshotBox}>
                  <Text style={styles.snapshotHeading}>Entity: {item.entity_type}</Text>
                  {item.before_state_json ? (
                    <Text style={styles.snapshotCode}>
                      Before: {JSON.stringify(item.before_state_json, null, 2)}
                    </Text>
                  ) : null}
                  {item.after_state_json ? (
                    <Text style={styles.snapshotCode}>
                      After: {JSON.stringify(item.after_state_json, null, 2)}
                    </Text>
                  ) : null}
                </View>
              ) : null}
            </FintechCard>
          );
        })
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
  headerNotice: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    backgroundColor: Colors.cyanSoft,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  headerNoticeText: {
    ...Typography.caption,
    color: Colors.navy,
    flex: 1,
  },
  filterRow: {
    gap: Spacing.sm,
    paddingBottom: Spacing.md,
  },
  filterPill: {
    minHeight: 40,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.full,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  filterPillActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  filterText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    fontWeight: "700",
  },
  filterTextActive: {
    color: Colors.textOnDark,
  },
  topRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: Spacing.xs,
  },
  timeText: {
    ...Typography.micro,
    color: Colors.textMuted,
  },
  eventTitle: {
    ...Typography.cardTitle,
    color: Colors.navy,
    marginBottom: 4,
  },
  summaryText: {
    ...Typography.body,
    color: Colors.textSecondary,
  },
  footerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: Spacing.sm,
  },
  expandHint: {
    ...Typography.micro,
    color: Colors.textMuted,
  },
  jumpBtn: {
    flexDirection: "row",
    alignItems: "center",
    minHeight: 36,
    paddingLeft: Spacing.sm,
  },
  jumpBtnText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
  },
  snapshotBox: {
    marginTop: Spacing.md,
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    padding: Spacing.md,
    borderWidth: 1,
    borderColor: Colors.border,
    gap: Spacing.sm,
  },
  snapshotHeading: {
    ...Typography.micro,
    color: Colors.navy,
  },
  snapshotCode: {
    fontSize: 11,
    color: Colors.textSecondary,
  },
});
