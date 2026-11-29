/**
 * Screen 10: Merchant Settings (100% Live FastAPI Integration)
 * - Live store profile & backend-enforced Safety Gate policy from GET /api/v1/merchants/default.
 * - Live English/Hindi language toggle via PATCH /api/v1/merchants/{id}/language.
 * - Live backend connectivity check via GET /health using EXPO_PUBLIC_API_BASE_URL only.
 * - Zero temporary mock data and zero private credentials stored in the mobile app.
 */

import React, { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";

import {
  FintechCard,
  LanguageToggle,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
} from "@/components/FintechCard";
import { ErrorState, LoadingState } from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { formatApiError, getApiBaseUrl } from "@/services/apiClient";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, Typography } from "@/theme/tokens";
import { HealthResponse } from "@/types/api";
import { formatInr, humanizeCode } from "@/utils/formatters";

export default function MerchantSettingsScreen() {
  const {
    merchant,
    language,
    loading,
    error,
    refreshMerchant,
    setLanguage,
  } = useMerchant();

  const [healthStatus, setHealthStatus] = useState<"CHECKING" | "ONLINE" | "OFFLINE">("CHECKING");
  const [healthInfo, setHealthInfo] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const checkBackendHealth = useCallback(async () => {
    setHealthStatus("CHECKING");
    setHealthError(null);
    try {
      const res = await pulseApi.getHealth();
      setHealthInfo(res);
      setHealthStatus(res.status === "ok" ? "ONLINE" : "OFFLINE");
    } catch (err: unknown) {
      setHealthInfo(null);
      setHealthStatus("OFFLINE");
      setHealthError(formatApiError(err, "Backend health check failed."));
    }
  }, []);

  useEffect(() => {
    void checkBackendHealth();
  }, [checkBackendHealth]);

  const handleRefreshAll = async () => {
    setRefreshing(true);
    try {
      await Promise.all([refreshMerchant(), checkBackendHealth()]);
    } finally {
      setRefreshing(false);
    }
  };

  if (loading && !merchant) {
    return <LoadingState message="Loading live merchant settings from FastAPI..." />;
  }

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void handleRefreshAll()}
          tintColor={Colors.cyan}
        />
      }
    >
      {error ? (
        <ErrorState message={error} onRetry={() => void refreshMerchant()} />
      ) : null}

      {notice ? (
        <View style={styles.noticeBox}>
          <Ionicons name="checkmark-circle" size={18} color={Colors.success} />
          <Text style={styles.noticeText}>{notice}</Text>
        </View>
      ) : null}

      {/* Store Identity (Live from PostgreSQL via FastAPI) */}
      {merchant ? (
        <FintechCard>
          <SectionHeader
            title={merchant.store_name}
            subtitle={`${merchant.owner_name} · ${merchant.city}`}
          />
          <InfoLine
            label="Business Category"
            value={humanizeCode(merchant.category)}
          />
          <InfoLine
            label="Preferred Language"
            value={merchant.preferred_language === "hi" ? "Hindi (हिन्दी)" : "English"}
            last
          />
        </FintechCard>
      ) : null}

      {/* Language Preference (LIVE FastAPI PATCH) */}
      <FintechCard>
        <View style={styles.rowBetween}>
          <View style={{ flex: 1 }}>
            <Text style={styles.cardHeading}>AI Explanation Language</Text>
            <Text style={styles.cardSub}>
              Saved directly to FastAPI & applied to all Gemini explanations
            </Text>
          </View>
          <LanguageToggle
            language={language}
            onChange={(lang) => {
              void setLanguage(lang);
              setNotice(
                `Updated preferred language to ${
                  lang === "hi" ? "Hindi (हिन्दी)" : "English"
                } on FastAPI.`
              );
            }}
          />
        </View>
      </FintechCard>

      {/* Active Backend-Enforced Safety Gate Policy & Peer Privacy */}
      {merchant ? (
        <FintechCard>
          <View style={styles.rowBetween}>
            <Text style={styles.cardHeading}>Backend Safety Gate Policy</Text>
            <StatusBadge label="Server Enforced" tone="success" />
          </View>
          <Text style={styles.cardSub}>
            These limits are enforced deterministically on the FastAPI backend for every supplier reorder draft and cannot be bypassed from the mobile app.
          </Text>

          <InfoLine
            label="Max Single Supplier Order Cap"
            value={formatInr(merchant.max_single_order_inr, { decimals: 2 })}
          />
          <InfoLine
            label="Minimum Cash Buffer Floor"
            value={formatInr(merchant.min_cash_buffer_inr, { decimals: 2 })}
          />
          <InfoLine
            label="Anonymized Peer Comparison"
            value={merchant.peer_sharing_opt_in ? "Opted In (≥30 Peers)" : "Opted Out"}
            last
          />
        </FintechCard>
      ) : null}

      {/* Live Backend API Connectivity Card (EXPO_PUBLIC_API_BASE_URL only) */}
      <FintechCard>
        <View style={styles.rowBetween}>
          <Text style={styles.cardHeading}>FastAPI Backend Connection</Text>
          <StatusBadge
            label={healthStatus}
            tone={
              healthStatus === "ONLINE"
                ? "success"
                : healthStatus === "OFFLINE"
                ? "danger"
                : "cyan"
            }
          />
        </View>
        <Text style={styles.urlText}>{getApiBaseUrl()}</Text>

        {healthInfo ? (
          <Text style={styles.healthMeta}>
            Service: {healthInfo.service}
            {healthInfo.version ? ` · v${healthInfo.version}` : ""}
          </Text>
        ) : null}

        {healthError ? (
          <Text style={styles.healthErrorText}>{healthError}</Text>
        ) : null}

        <Text style={styles.securityCaption}>
          Security: This mobile app uses ONLY EXPO_PUBLIC_API_BASE_URL. Gemini API keys and Supabase database credentials remain strictly on the Python FastAPI server.
        </Text>
        <PrimaryButton
          label="Test Backend Health (/health)"
          variant="outline"
          icon="pulse-outline"
          onPress={() => void checkBackendHealth()}
        />
      </FintechCard>
    </ScrollView>
  );
}

function InfoLine({
  label,
  value,
  last = false,
}: {
  label: string;
  value: string;
  last?: boolean;
}) {
  return (
    <View style={[styles.infoLine, !last && styles.infoBorder]}>
      <Text style={styles.infoLabel}>{label}</Text>
      <Text style={styles.infoVal}>{value}</Text>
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
  noticeBox: {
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
  noticeText: {
    ...Typography.caption,
    color: Colors.textPrimary,
    flex: 1,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
    marginBottom: Spacing.xs,
  },
  cardHeading: {
    ...Typography.sectionTitle,
    color: Colors.navy,
  },
  cardSub: {
    ...Typography.caption,
    color: Colors.textSecondary,
    marginBottom: Spacing.md,
    lineHeight: 18,
  },
  infoLine: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 9,
    gap: Spacing.sm,
  },
  infoBorder: {
    borderBottomWidth: 1,
    borderBottomColor: Colors.divider,
  },
  infoLabel: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  infoVal: {
    ...Typography.caption,
    color: Colors.textPrimary,
    fontWeight: "700",
    textAlign: "right",
  },
  urlText: {
    ...Typography.bodyMedium,
    color: Colors.navy,
    backgroundColor: Colors.surfaceSubtle,
    padding: Spacing.md,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    marginVertical: Spacing.sm,
  },
  healthMeta: {
    ...Typography.caption,
    color: Colors.success,
    fontWeight: "600",
    marginBottom: Spacing.sm,
  },
  healthErrorText: {
    ...Typography.caption,
    color: Colors.danger,
    marginBottom: Spacing.sm,
    lineHeight: 18,
  },
  securityCaption: {
    ...Typography.caption,
    color: Colors.textSecondary,
    marginBottom: Spacing.md,
    lineHeight: 18,
  },
});
