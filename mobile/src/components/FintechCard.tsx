/**
 * Reusable Paytm Business Pulse Fintech UI Primitives:
 * FintechCard, HeroCard, SectionHeader, MetricTile, StatusBadge, LanguageToggle.
 */

import React from "react";
import { Pressable, StyleProp, StyleSheet, Text, View, ViewStyle } from "react-native";
import { Ionicons } from "@expo/vector-icons";

import { Colors, Radii, Shadows, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import { LanguageCode } from "@/types/api";

export function FintechCard({
  children,
  style,
  padded = true,
}: {
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
  padded?: boolean;
}) {
  return (
    <View style={[styles.card, padded && styles.cardPadded, style]}>
      {children}
    </View>
  );
}

export function HeroNavyCard({
  children,
  style,
}: {
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
}) {
  return <View style={[styles.heroCard, style]}>{children}</View>;
}

export function SectionHeader({
  title,
  subtitle,
  actionLabel,
  onAction,
}: {
  title: string;
  subtitle?: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <View style={styles.sectionHeader}>
      <View style={{ flex: 1 }}>
        <Text style={styles.sectionTitle}>{title}</Text>
        {subtitle ? <Text style={styles.sectionSubtitle}>{subtitle}</Text> : null}
      </View>
      {actionLabel && onAction ? (
        <Pressable
          onPress={onAction}
          accessibilityRole="button"
          style={styles.sectionActionBtn}
        >
          <Text style={styles.sectionActionText}>{actionLabel}</Text>
          <Ionicons name="chevron-forward" size={14} color={Colors.cyanDark} />
        </Pressable>
      ) : null}
    </View>
  );
}

export function MetricTile({
  label,
  value,
  sublabel,
  accentColor = Colors.navy,
}: {
  label: string;
  value: string;
  sublabel?: string;
  accentColor?: string;
}) {
  return (
    <View style={styles.metricTile}>
      <View style={[styles.metricAccentBar, { backgroundColor: accentColor }]} />
      <Text style={styles.metricLabel} numberOfLines={2}>
        {label}
      </Text>
      <Text style={styles.metricValue} numberOfLines={1} adjustsFontSizeToFit>
        {value}
      </Text>
      {sublabel ? (
        <Text style={styles.metricSublabel} numberOfLines={1}>
          {sublabel}
        </Text>
      ) : null}
    </View>
  );
}

export type BadgeTone = "navy" | "cyan" | "success" | "warning" | "danger" | "neutral";

const TONE_MAP: Record<BadgeTone, { bg: string; fg: string; border: string }> = {
  navy: { bg: "#EBF0FA", fg: Colors.navy, border: "#CBD7F0" },
  cyan: { bg: Colors.cyanSoft, fg: Colors.cyanDark, border: Colors.cyanBorder },
  success: { bg: Colors.successBg, fg: Colors.success, border: Colors.successBorder },
  warning: { bg: Colors.warningBg, fg: Colors.warning, border: Colors.warningBorder },
  danger: { bg: Colors.dangerBg, fg: Colors.danger, border: Colors.dangerBorder },
  neutral: { bg: Colors.surfaceSubtle, fg: Colors.textSecondary, border: Colors.border },
};

export function StatusBadge({
  label,
  tone = "neutral",
}: {
  label: string;
  tone?: BadgeTone;
}) {
  const palette = TONE_MAP[tone];
  return (
    <View
      style={[
        styles.badge,
        { backgroundColor: palette.bg, borderColor: palette.border },
      ]}
    >
      <Text style={[styles.badgeText, { color: palette.fg }]}>{label}</Text>
    </View>
  );
}

export function toneForActionStatus(status: string): BadgeTone {
  switch (status) {
    case "APPROVED":
    case "SENT":
    case "PASS":
    case "HIGH":
    case "COMPLETE":
      return "success";
    case "DRAFT":
    case "EXECUTION_PENDING":
    case "UNDO_REQUESTED":
    case "WARN":
    case "MEDIUM":
    case "MODERATE":
    case "PARTIAL_WITH_GAPS":
      return "warning";
    case "FAILED":
    case "BLOCK":
    case "LOW":
    case "INSUFFICIENT":
    case "INSUFFICIENT_DATA":
      return "danger";
    case "UNDONE":
    case "CANCELLED":
    default:
      return "neutral";
  }
}

export function LanguageToggle({
  language,
  onChange,
}: {
  language: LanguageCode;
  onChange: (lang: LanguageCode) => void;
}) {
  return (
    <View style={styles.langToggle} accessibilityRole="radiogroup">
      {(["en", "hi"] as const).map((code) => {
        const active = language === code;
        return (
          <Pressable
            key={code}
            onPress={() => onChange(code)}
            accessibilityRole="radio"
            accessibilityState={{ selected: active }}
            style={[styles.langBtn, active && styles.langBtnActive]}
          >
            <Text style={[styles.langText, active && styles.langTextActive]}>
              {code === "en" ? "EN" : "हिन्दी"}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function PrimaryButton({
  label,
  onPress,
  disabled = false,
  loading = false,
  variant = "navy",
  icon,
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  loading?: boolean;
  variant?: "navy" | "cyan" | "danger" | "outline";
  icon?: keyof typeof Ionicons.glyphMap;
}) {
  const bg =
    variant === "cyan"
      ? Colors.cyan
      : variant === "danger"
      ? Colors.danger
      : variant === "outline"
      ? Colors.surface
      : Colors.navy;
  const fg = variant === "outline" ? Colors.navy : Colors.textOnDark;

  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || loading}
      accessibilityRole="button"
      style={({ pressed }) => [
        styles.primaryBtn,
        { backgroundColor: bg },
        variant === "outline" && styles.outlineBtn,
        (disabled || loading) && { opacity: 0.45 },
        pressed && !disabled && { opacity: 0.88 },
      ]}
    >
      {icon ? <Ionicons name={icon} size={18} color={fg} /> : null}
      <Text style={[styles.primaryBtnText, { color: fg }]}>
        {loading ? "Please wait..." : label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: Colors.surface,
    borderRadius: Radii.xl,
    borderWidth: 1,
    borderColor: Colors.border,
    marginBottom: Spacing.md,
    ...Shadows.card,
  },
  cardPadded: {
    padding: Spacing.lg,
  },
  heroCard: {
    backgroundColor: Colors.navy,
    borderRadius: Radii.xxl,
    padding: Spacing.xl,
    marginBottom: Spacing.lg,
    ...Shadows.elevated,
  },
  sectionHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginTop: Spacing.sm,
    marginBottom: Spacing.sm,
  },
  sectionTitle: {
    ...Typography.sectionTitle,
    color: Colors.textPrimary,
  },
  sectionSubtitle: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  sectionActionBtn: {
    flexDirection: "row",
    alignItems: "center",
    minHeight: TouchTarget.minHeight,
    paddingLeft: Spacing.md,
  },
  sectionActionText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
    marginRight: 2,
  },
  metricTile: {
    flex: 1,
    backgroundColor: Colors.surface,
    borderRadius: Radii.lg,
    padding: Spacing.md,
    borderWidth: 1,
    borderColor: Colors.border,
  },
  metricAccentBar: {
    width: 24,
    height: 3,
    borderRadius: 2,
    marginBottom: Spacing.sm,
  },
  metricLabel: {
    ...Typography.caption,
    color: Colors.textSecondary,
    marginBottom: 4,
  },
  metricValue: {
    ...Typography.largeAmount,
    fontSize: 18,
    lineHeight: 24,
    color: Colors.textPrimary,
  },
  metricSublabel: {
    ...Typography.micro,
    color: Colors.textMuted,
    marginTop: 4,
  },
  badge: {
    paddingHorizontal: Spacing.sm + 2,
    paddingVertical: 4,
    borderRadius: Radii.sm,
    borderWidth: 1,
    alignSelf: "flex-start",
  },
  badgeText: {
    ...Typography.micro,
  },
  langToggle: {
    flexDirection: "row",
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: 3,
  },
  langBtn: {
    minHeight: 36,
    minWidth: 48,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.sm,
    alignItems: "center",
    justifyContent: "center",
  },
  langBtnActive: {
    backgroundColor: Colors.navy,
  },
  langText: {
    ...Typography.caption,
    color: Colors.textSecondary,
    fontWeight: "700",
  },
  langTextActive: {
    color: Colors.textOnDark,
  },
  primaryBtn: {
    minHeight: TouchTarget.primaryButtonHeight,
    borderRadius: Radii.md,
    paddingHorizontal: Spacing.lg,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: Spacing.sm,
  },
  outlineBtn: {
    borderWidth: 1.5,
    borderColor: Colors.navy,
  },
  primaryBtnText: {
    ...Typography.cardTitle,
    fontWeight: "700",
  },
});
