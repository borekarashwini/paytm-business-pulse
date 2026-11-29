/**
 * Reusable Loading, Error, Empty, and Simulation Banner views for every mobile screen.
 */

import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";

import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";

export function LoadingState({ message = "Loading verified store data..." }: { message?: string }) {
  return (
    <View style={styles.centerBox} accessibilityRole="progressbar">
      <ActivityIndicator size="large" color={Colors.cyan} />
      <Text style={styles.loadingText}>{message}</Text>
    </View>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <View style={styles.stateCard}>
      <View style={[styles.iconBadge, { backgroundColor: Colors.dangerBg }]}>
        <Ionicons name="cloud-offline-outline" size={26} color={Colors.danger} />
      </View>
      <Text style={styles.stateTitle}>{title}</Text>
      <Text style={styles.stateMessage}>{message}</Text>
      {onRetry ? (
        <Pressable
          onPress={onRetry}
          accessibilityRole="button"
          accessibilityLabel="Retry loading"
          style={({ pressed }) => [styles.retryBtn, pressed && { opacity: 0.85 }]}
        >
          <Ionicons name="refresh" size={16} color={Colors.textOnDark} />
          <Text style={styles.retryBtnText}>Retry</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

export function EmptyState({
  icon = "checkmark-circle-outline",
  title,
  message,
  actionLabel,
  onAction,
}: {
  icon?: keyof typeof Ionicons.glyphMap;
  title: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <View style={styles.stateCard}>
      <View style={[styles.iconBadge, { backgroundColor: Colors.cyanSoft }]}>
        <Ionicons name={icon} size={28} color={Colors.navy} />
      </View>
      <Text style={styles.stateTitle}>{title}</Text>
      <Text style={styles.stateMessage}>{message}</Text>
      {actionLabel && onAction ? (
        <Pressable
          onPress={onAction}
          accessibilityRole="button"
          style={({ pressed }) => [styles.retryBtn, pressed && { opacity: 0.85 }]}
        >
          <Text style={styles.retryBtnText}>{actionLabel}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

export function SimulationBanner({ compact = false }: { compact?: boolean }) {
  return (
    <View style={[styles.simBanner, compact && styles.simBannerCompact]}>
      <Ionicons name="shield-checkmark-outline" size={18} color={Colors.navy} />
      <Text style={styles.simBannerText}>
        Hackathon Simulation Mode: Supplier requests are simulated locally. No real external order or UPI debit is sent.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  centerBox: {
    flex: 1,
    minHeight: 260,
    alignItems: "center",
    justifyContent: "center",
    padding: Spacing.xxl,
    gap: Spacing.md,
  },
  loadingText: {
    ...Typography.bodyMedium,
    color: Colors.textSecondary,
    textAlign: "center",
  },
  stateCard: {
    backgroundColor: Colors.surface,
    borderRadius: Radii.xl,
    padding: Spacing.xxl,
    marginVertical: Spacing.md,
    alignItems: "center",
    borderWidth: 1,
    borderColor: Colors.border,
  },
  iconBadge: {
    width: 54,
    height: 54,
    borderRadius: 27,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: Spacing.md,
  },
  stateTitle: {
    ...Typography.sectionTitle,
    color: Colors.textPrimary,
    textAlign: "center",
    marginBottom: Spacing.xs,
  },
  stateMessage: {
    ...Typography.body,
    color: Colors.textSecondary,
    textAlign: "center",
    marginBottom: Spacing.lg,
  },
  retryBtn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: Spacing.sm,
    minHeight: TouchTarget.minHeight,
    paddingHorizontal: Spacing.xl,
    borderRadius: Radii.md,
    backgroundColor: Colors.navy,
  },
  retryBtnText: {
    ...Typography.cardTitle,
    color: Colors.textOnDark,
  },
});
