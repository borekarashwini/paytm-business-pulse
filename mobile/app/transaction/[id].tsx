/**
 * Transaction Details Screen (Pushed from Dashboard Recent Business Activity)
 * Fetches verified ledger record directly from GET /api/v1/dashboard/transactions/{id}.
 */

import React, { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import { FintechCard, HeroNavyCard, StatusBadge } from "@/components/FintechCard";
import { ErrorState, LoadingState } from "@/components/StateViews";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, Typography } from "@/theme/tokens";
import { TransactionDetail } from "@/types/api";
import { formatDateTime, formatInr, humanizeCode } from "@/utils/formatters";

export default function TransactionDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [tx, setTx] = useState<TransactionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadTransaction = useCallback(
    async (isRefresh = false) => {
      if (!id) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const res = await pulseApi.getTransactionDetail(id);
        setTx(res);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load transaction details.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [id]
  );

  useEffect(() => {
    void loadTransaction(false);
  }, [loadTransaction]);

  if (loading && !tx) {
    return <LoadingState message="Loading verified transaction record..." />;
  }

  if (error && !tx) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadTransaction(false)} />
      </ScrollView>
    );
  }

  if (!tx) return null;

  const isInflow = tx.direction === "INFLOW";

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadTransaction(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      <HeroNavyCard>
        <View style={styles.topRow}>
          <StatusBadge
            label={isInflow ? "INFLOW" : "OUTFLOW"}
            tone={isInflow ? "success" : "warning"}
          />
          <StatusBadge
            label={tx.confidence_level}
            tone={tx.confidence_level === "CONFIRMED" ? "cyan" : "warning"}
          />
        </View>
        <Text style={styles.heroAmount}>
          {isInflow ? "+" : "-"}
          {formatInr(tx.amount_inr, { decimals: 2 })}
        </Text>
        <Text style={styles.heroCounterparty}>
          {tx.counterparty || humanizeCode(tx.category)}
        </Text>
        <Text style={styles.heroTime}>{formatDateTime(tx.occurred_at)}</Text>
      </HeroNavyCard>

      {tx.source === "SEEDED" ? (
        <View style={styles.demoNotice}>
          <Ionicons name="flask-outline" size={16} color={Colors.navy} />
          <Text style={styles.demoNoticeText}>
            Illustrative demo data — seeded Kirana ledger record from Supabase PostgreSQL.
          </Text>
        </View>
      ) : null}

      <FintechCard>
        <Text style={styles.cardHeading}>Verified Ledger Metadata</Text>
        <DetailLine label="Entry Type" value={humanizeCode(tx.entry_type)} />
        <DetailLine label="Payment Channel" value={humanizeCode(tx.channel)} />
        <DetailLine label="Category" value={humanizeCode(tx.category)} />
        <DetailLine
          label="Source Classification"
          value={humanizeCode(tx.source_classification)}
        />
        <DetailLine label="Confidence Level" value={humanizeCode(tx.confidence_level)} />
        <DetailLine label="Verification Status" value={tx.is_verified ? "Verified" : "Unverified"} />
        <DetailLine label="External Reference" value={tx.external_ref || "Not provided"} />
        <DetailLine label="Record ID" value={tx.id} last />
      </FintechCard>

      {tx.notes ? (
        <FintechCard>
          <Text style={styles.cardHeading}>Ledger Notes</Text>
          <Text style={styles.notesText}>{tx.notes}</Text>
        </FintechCard>
      ) : null}
    </ScrollView>
  );
}

function DetailLine({
  label,
  value,
  last = false,
}: {
  label: string;
  value: string;
  last?: boolean;
}) {
  return (
    <View style={[styles.detailRow, !last && styles.detailBorder]}>
      <Text style={styles.detailLabel}>{label}</Text>
      <Text style={styles.detailVal} selectable>
        {value}
      </Text>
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
    justifyContent: "space-between",
    marginBottom: Spacing.md,
  },
  heroAmount: {
    ...Typography.heroAmount,
    color: Colors.textOnDark,
    marginBottom: 4,
  },
  heroCounterparty: {
    ...Typography.sectionTitle,
    color: Colors.textOnDark,
  },
  heroTime: {
    ...Typography.caption,
    color: Colors.textOnDarkMuted,
    marginTop: 4,
  },
  demoNotice: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    backgroundColor: Colors.cyanSoft,
    borderColor: Colors.cyanBorder,
    borderWidth: 1,
    borderRadius: Radii.md,
    padding: Spacing.md,
    marginBottom: Spacing.md,
  },
  demoNoticeText: {
    ...Typography.caption,
    color: Colors.navy,
    flex: 1,
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.navy,
    marginBottom: Spacing.sm,
  },
  detailRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 9,
    gap: Spacing.sm,
  },
  detailBorder: {
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  detailLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  detailVal: {
    ...Typography.caption,
    color: Colors.textPrimary,
    fontWeight: "700",
    flex: 1,
    textAlign: "right",
  },
  notesText: {
    ...Typography.body,
    color: Colors.textSecondary,
  },
});
