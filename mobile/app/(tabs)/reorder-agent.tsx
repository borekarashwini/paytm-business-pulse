/**
 * Screen 5: Supplier Reorder Agent Hub
 * Covers:
 * 1. AI Recommendation Overview (Gemini language-only summary from POST /api/v1/ai/recommendation-summary)
 * 2. Supplier Selection (live PostgreSQL suppliers from GET /api/v1/actions/catalog)
 * 3. Product & Quantity List (live SKUs filtered by supplier, with backend-suggested quantities)
 * 4. Estimated Order Total (strictly backend-computed Decimal totals)
 * 5. Spending Limit Indicator (merchant max_single_order_inr vs order total)
 * 6. Recommendation Explanation (verified rationale + on-demand Gemini explanation via POST /api/v1/ai/reorder-draft)
 * + Live Drafts Queue with links to Draft Details, Edit, Approve, Cancel, Action Status, and Audit History.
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
import { useFocusEffect, useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";

import {
  FintechCard,
  HeroNavyCard,
  LanguageToggle,
  PrimaryButton,
  SectionHeader,
  StatusBadge,
  toneForActionStatus,
} from "@/components/FintechCard";
import {
  RecommendationExplanationCard,
  SpendingLimitIndicator,
} from "@/components/ReorderAgentWidgets";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  SimulationBanner,
} from "@/components/StateViews";
import { useMerchant } from "@/context/MerchantContext";
import { pulseApi } from "@/services/pulseApi";
import { Colors, Radii, Spacing, TouchTarget, Typography } from "@/theme/tokens";
import {
  ActionDraft,
  ActionStatus,
  CatalogSkuItem,
  RecommendationSummaryAIResponse,
  ReorderCatalogResponse,
  ReorderDraftAIResponse,
} from "@/types/api";
import {
  formatDateTime,
  formatInr,
  formatPercent,
  humanizeCode,
} from "@/utils/formatters";

const STATUS_FILTERS: Array<"ALL" | ActionStatus> = [
  "ALL",
  "DRAFT",
  "APPROVED",
  "SENT",
  "FAILED",
  "UNDONE",
  "CANCELLED",
];

export default function SupplierReorderAgentScreen() {
  const router = useRouter();
  const { language, setLanguage } = useMerchant();

  const [selectedSupplierId, setSelectedSupplierId] = useState<string>("ALL");
  const [statusFilter, setStatusFilter] = useState<"ALL" | ActionStatus>("ALL");

  const [catalog, setCatalog] = useState<ReorderCatalogResponse | null>(null);
  const [drafts, setDrafts] = useState<ActionDraft[]>([]);
  const [aiOverview, setAiOverview] =
    useState<RecommendationSummaryAIResponse | null>(null);
  const [expandedSkuId, setExpandedSkuId] = useState<string | null>(null);
  const [skuAiExplanations, setSkuAiExplanations] = useState<
    Record<string, ReorderDraftAIResponse>
  >({});
  const [loadingExplainId, setLoadingExplainId] = useState<string | null>(null);

  const hasLoadedRef = useRef(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [creatingSkuId, setCreatingSkuId] = useState<string | null>(null);
  const [bannerMsg, setBannerMsg] = useState<{
    tone: "success" | "danger";
    text: string;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAgentData = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);
      try {
        const [catalogRes, draftsRes, aiRes] = await Promise.all([
          pulseApi.getReorderCatalog(),
          pulseApi.listActionDrafts(
            statusFilter === "ALL" ? undefined : statusFilter
          ),
          pulseApi.generateRecommendationSummary(language, 30).catch(() => null),
        ]);
        setCatalog(catalogRes);
        setDrafts(draftsRes.drafts);
        if (aiRes) setAiOverview(aiRes);
        hasLoadedRef.current = true;
      } catch (err: unknown) {
        setError(
          err instanceof Error ? err.message : "Failed to load Reorder Agent."
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [statusFilter, language]
  );

  useFocusEffect(
    useCallback(() => {
      void loadAgentData(hasLoadedRef.current);
    }, [loadAgentData])
  );

  const handleToggleExplanation = async (sku: CatalogSkuItem) => {
    if (expandedSkuId === sku.inventory_item_id) {
      setExpandedSkuId(null);
      return;
    }
    setExpandedSkuId(sku.inventory_item_id);
    if (skuAiExplanations[sku.inventory_item_id]) return;

    setLoadingExplainId(sku.inventory_item_id);
    try {
      const res = await pulseApi.generateReorderDraftExplanation(
        language,
        sku.inventory_item_id
      );
      setSkuAiExplanations((prev) => ({
        ...prev,
        [sku.inventory_item_id]: res,
      }));
    } catch {
      // Deterministic rationale remains displayed cleanly even if AI explanation fails
    } finally {
      setLoadingExplainId(null);
    }
  };

  const handleCreateDraft = async (sku: CatalogSkuItem) => {
    setCreatingSkuId(sku.inventory_item_id);
    setBannerMsg(null);
    try {
      const created = await pulseApi.createActionDraft({
        inventory_item_id: sku.inventory_item_id,
      });
      setBannerMsg({
        tone: "success",
        text: `Draft created for ${created.product} (${created.quantity} ${created.unit_label}, ${formatInr(created.total_estimated_cost_inr, { decimals: 2 })}). Explicit merchant approval is required before any simulated dispatch.`,
      });
      await loadAgentData(true);
      router.push(`/draft/${created.id}`);
    } catch (err: unknown) {
      setBannerMsg({
        tone: "danger",
        text: err instanceof Error ? err.message : "Could not create draft.",
      });
    } finally {
      setCreatingSkuId(null);
    }
  };

  if (loading && !catalog) {
    return <LoadingState message="Loading Supplier Reorder Agent & Safety Gate..." />;
  }

  if (error && !catalog) {
    return (
      <ScrollView contentContainerStyle={styles.container}>
        <ErrorState message={error} onRetry={() => void loadAgentData(false)} />
      </ScrollView>
    );
  }

  const visibleSkus = (catalog?.items ?? []).filter((item) =>
    selectedSupplierId === "ALL" ? true : item.supplier_id === selectedSupplierId
  );

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadAgentData(true)}
          tintColor={Colors.cyan}
        />
      }
    >
      <SimulationBanner />

      {bannerMsg ? (
        <View
          style={[
            styles.feedbackBanner,
            bannerMsg.tone === "danger"
              ? styles.feedbackError
              : styles.feedbackSuccess,
          ]}
        >
          <Ionicons
            name={bannerMsg.tone === "danger" ? "alert-circle" : "checkmark-circle"}
            size={18}
            color={bannerMsg.tone === "danger" ? Colors.danger : Colors.success}
          />
          <Text style={styles.feedbackText}>{bannerMsg.text}</Text>
        </View>
      ) : null}

      {error ? (
        <ErrorState message={error} onRetry={() => void loadAgentData(true)} />
      ) : null}

      {/* 1. AI Recommendation Overview & Merchant Spending Limits */}
      <HeroNavyCard>
        <View style={styles.rowBetween}>
          <Text style={styles.heroEyebrow}>AI Recommendation Overview</Text>
          <LanguageToggle
            language={language}
            onChange={(lang) => {
              setSkuAiExplanations({});
              void setLanguage(lang);
            }}
          />
        </View>

        <Text style={styles.heroSummary}>
          {aiOverview?.executive_summary ||
            "Review low-stock Kirana items below. All order totals and spending limit checks are calculated deterministically by FastAPI; nothing sends without your explicit approval."}
        </Text>

        {catalog ? (
          <View style={styles.limitHeaderStrip}>
            <View style={styles.limitHeaderCell}>
              <Text style={styles.heroMetaLabel}>Single-Order Cap</Text>
              <Text style={styles.heroMetaVal}>
                {formatInr(catalog.max_single_order_inr)}
              </Text>
            </View>
            <View style={styles.heroSep} />
            <View style={styles.limitHeaderCell}>
              <Text style={styles.heroMetaLabel}>Min Cash Buffer</Text>
              <Text style={styles.heroMetaVal}>
                {formatInr(catalog.min_cash_buffer_inr)}
              </Text>
            </View>
            <View style={styles.heroSep} />
            <View style={styles.limitHeaderCell}>
              <Text style={styles.heroMetaLabel}>Data Coverage</Text>
              <Text style={styles.heroMetaVal}>
                {formatPercent(catalog.data_coverage_pct)}
              </Text>
            </View>
          </View>
        ) : null}
      </HeroNavyCard>

      {/* 2. Supplier Selection */}
      {catalog ? (
        <>
          <SectionHeader
            title="Supplier Selection"
            subtitle="Filter products by active & verified wholesale supplier"
          />
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={styles.supplierRow}
          >
            <Pressable
              onPress={() => setSelectedSupplierId("ALL")}
              accessibilityRole="button"
              accessibilityState={{ selected: selectedSupplierId === "ALL" }}
              style={[
                styles.supplierCard,
                selectedSupplierId === "ALL" && styles.supplierCardActive,
              ]}
            >
              <Text
                style={[
                  styles.supplierCardTitle,
                  selectedSupplierId === "ALL" && { color: Colors.textOnDark },
                ]}
              >
                All Suppliers
              </Text>
              <Text
                style={[
                  styles.supplierCardMeta,
                  selectedSupplierId === "ALL" && { color: "#B9D4EC" },
                ]}
              >
                {catalog.suppliers.length} suppliers · {catalog.items.length} SKUs
              </Text>
            </Pressable>

            {catalog.suppliers.map((sup) => {
              const active = selectedSupplierId === sup.id;
              return (
                <Pressable
                  key={sup.id}
                  onPress={() => setSelectedSupplierId(sup.id)}
                  accessibilityRole="button"
                  accessibilityState={{ selected: active }}
                  style={[
                    styles.supplierCard,
                    active && styles.supplierCardActive,
                  ]}
                >
                  <View style={styles.rowBetween}>
                    <Text
                      style={[
                        styles.supplierCardTitle,
                        active && { color: Colors.textOnDark },
                      ]}
                      numberOfLines={1}
                    >
                      {sup.name}
                    </Text>
                  </View>
                  <Text
                    style={[
                      styles.supplierCardMeta,
                      active && { color: "#B9D4EC" },
                    ]}
                  >
                    {sup.is_verified ? "Verified" : "Unverified"} ·{" "}
                    {sup.is_active ? "Active" : "Inactive"} · {sup.lead_time_days}d lead
                  </Text>
                  <Text
                    style={[
                      styles.supplierCardLow,
                      active && { color: "#6EE7B7" },
                    ]}
                  >
                    {sup.low_stock_count} low-stock / {sup.sku_count} SKU(s)
                  </Text>
                </Pressable>
              );
            })}
          </ScrollView>

          {/* 3, 4, 5, 6: Product & Quantity List + Estimated Total + Spending Limit + Explanation */}
          <SectionHeader
            title="Products & Suggested Quantities"
            subtitle="Backend-computed totals · Safety Gate validates every draft"
          />
          {visibleSkus.length === 0 ? (
            <EmptyState
              icon="cube-outline"
              title="No products for this supplier"
              message="Select All Suppliers to view your full Kirana inventory catalog."
              actionLabel="Show All Suppliers"
              onAction={() => setSelectedSupplierId("ALL")}
            />
          ) : (
            visibleSkus.map((sku) => {
              const isCreating = creatingSkuId === sku.inventory_item_id;
              const isExpanded = expandedSkuId === sku.inventory_item_id;
              const aiExplain = skuAiExplanations[sku.inventory_item_id] ?? null;

              return (
                <FintechCard key={sku.inventory_item_id}>
                  <View style={styles.rowBetween}>
                    <View style={{ flex: 1, paddingRight: Spacing.sm }}>
                      <Text style={styles.skuTitle}>{sku.name}</Text>
                      <Text style={styles.skuSubtitle}>
                        {sku.supplier_name} · {sku.sku_code}
                      </Text>
                    </View>
                    <StatusBadge
                      label={
                        !sku.supplier_is_active
                          ? "Supplier Inactive"
                          : !sku.supplier_is_verified
                          ? "Unverified Supplier"
                          : sku.is_low_stock
                          ? "Low Stock"
                          : "Healthy Stock"
                      }
                      tone={
                        !sku.supplier_is_active || !sku.supplier_is_verified
                          ? "danger"
                          : sku.is_low_stock
                          ? "warning"
                          : "success"
                      }
                    />
                  </View>

                  {/* Product & Quantity + Estimated Order Total Strip */}
                  <View style={styles.skuStatsGrid}>
                    <View style={styles.skuStatBox}>
                      <Text style={styles.microLabel}>On Hand / Reorder Pt</Text>
                      <Text style={styles.skuStatVal}>
                        {sku.current_stock} / {sku.reorder_point} {sku.unit_label}
                      </Text>
                    </View>
                    <View style={styles.skuStatBox}>
                      <Text style={styles.microLabel}>Suggested Quantity</Text>
                      <Text style={styles.skuStatVal}>
                        {sku.suggested_quantity} {sku.unit_label}
                      </Text>
                    </View>
                    <View style={styles.skuStatBox}>
                      <Text style={styles.microLabel}>Unit Price</Text>
                      <Text style={styles.skuStatVal}>
                        {formatInr(sku.unit_cost_inr, { decimals: 2 })}
                      </Text>
                    </View>
                    <View style={styles.skuStatBox}>
                      <Text style={styles.microLabel}>Estimated Order Total</Text>
                      <Text style={[styles.skuStatVal, { color: Colors.navy }]}>
                        {formatInr(sku.suggested_order_total_inr, { decimals: 2 })}
                      </Text>
                    </View>
                  </View>

                  {/* 5. Spending Limit Indicator */}
                  <SpendingLimitIndicator
                    orderTotalInr={sku.suggested_order_total_inr}
                    maxSingleOrderInr={catalog.max_single_order_inr}
                    usagePct={sku.spending_limit_usage_pct}
                    withinLimit={sku.within_spending_limit}
                  />

                  {/* 6. Recommendation Explanation Toggle */}
                  <Pressable
                    onPress={() => void handleToggleExplanation(sku)}
                    accessibilityRole="button"
                    style={styles.explainToggleBtn}
                  >
                    <Ionicons
                      name={isExpanded ? "chevron-up" : "sparkles-outline"}
                      size={15}
                      color={Colors.cyanDark}
                    />
                    <Text style={styles.explainToggleText}>
                      {isExpanded
                        ? "Hide Recommendation Explanation"
                        : loadingExplainId === sku.inventory_item_id
                        ? "Loading AI explanation..."
                        : "Why is this recommended? (AI + Verified Math)"}
                    </Text>
                  </Pressable>

                  {isExpanded ? (
                    <View style={{ marginBottom: Spacing.md }}>
                      <RecommendationExplanationCard
                        deterministicReason={sku.recommendation_reason}
                        aiDraft={aiExplain}
                      />
                    </View>
                  ) : null}

                  {/* Primary Action: Open Active Draft OR Create Safety-Gated Draft */}
                  {sku.has_active_pending_draft && sku.active_draft_id ? (
                    <PrimaryButton
                      label={`Open Active ${humanizeCode(sku.active_draft_status || "DRAFT")} Draft`}
                      variant="outline"
                      icon="document-text-outline"
                      onPress={() => router.push(`/draft/${sku.active_draft_id}`)}
                    />
                  ) : (
                    <PrimaryButton
                      label={
                        isCreating
                          ? "Creating Draft..."
                          : "Create Safety-Gated Reorder Draft"
                      }
                      variant="navy"
                      icon="add-circle-outline"
                      loading={isCreating}
                      onPress={() => void handleCreateDraft(sku)}
                    />
                  )}
                </FintechCard>
              );
            })
          )}
        </>
      ) : null}

      {/* Drafts Queue & Lifecycle Navigation */}
      <SectionHeader
        title="Active & Historical Drafts"
        subtitle="Approve, Edit, Cancel, Send (Approved Only), Undo & Audit"
        actionLabel="All Audit Logs"
        onAction={() => router.push("/(tabs)/activity")}
      />

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.filterRow}
      >
        {STATUS_FILTERS.map((st) => {
          const active = statusFilter === st;
          return (
            <Pressable
              key={st}
              onPress={() => setStatusFilter(st)}
              accessibilityRole="button"
              accessibilityState={{ selected: active }}
              style={[styles.filterBtn, active && styles.filterBtnActive]}
            >
              <Text style={[styles.filterText, active && styles.filterTextActive]}>
                {st === "ALL" ? "All" : humanizeCode(st)}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>

      {drafts.length === 0 ? (
        <EmptyState
          icon="document-text-outline"
          title="No reorder drafts in this state"
          message="Create a draft from any product above to run deterministic Safety Gate checks and explicit merchant approval."
        />
      ) : (
        drafts.map((draft) => (
          <FintechCard key={draft.id}>
            <Pressable
              onPress={() => router.push(`/draft/${draft.id}`)}
              accessibilityRole="button"
            >
              <View style={styles.draftTopRow}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.draftProduct}>{draft.product}</Text>
                  <Text style={styles.draftSupplier}>{draft.supplier_name}</Text>
                </View>
                <StatusBadge
                  label={humanizeCode(draft.status)}
                  tone={toneForActionStatus(draft.status)}
                />
              </View>

              <View style={styles.draftMetricsRow}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.microLabel}>Estimated Total</Text>
                  <Text style={styles.draftCost}>
                    {formatInr(draft.total_estimated_cost_inr, { decimals: 2 })}
                  </Text>
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={styles.microLabel}>Quantity</Text>
                  <Text style={styles.draftQty}>
                    {draft.quantity} {draft.unit_label}
                  </Text>
                </View>
              </View>

              <View style={styles.badgePair}>
                <StatusBadge
                  label={`Safety: ${draft.safety_status}`}
                  tone={toneForActionStatus(draft.safety_status)}
                />
                <StatusBadge
                  label={`Confidence: ${draft.confidence}`}
                  tone={toneForActionStatus(draft.confidence)}
                />
              </View>

              <Text style={styles.timestampText}>
                Created {formatDateTime(draft.created_at)} · Rev {draft.revision_number}
              </Text>
            </Pressable>

            {/* Quick Navigation Row per Draft */}
            <View style={styles.quickNavRow}>
              <Pressable
                onPress={() => router.push(`/draft/${draft.id}`)}
                accessibilityRole="button"
                style={styles.quickNavBtn}
              >
                <Text style={styles.quickNavText}>Details</Text>
              </Pressable>
              <Pressable
                onPress={() => router.push(`/draft/${draft.id}/status`)}
                accessibilityRole="button"
                style={styles.quickNavBtn}
              >
                <Text style={styles.quickNavText}>Status</Text>
              </Pressable>
              <Pressable
                onPress={() => router.push(`/draft/${draft.id}/audit`)}
                accessibilityRole="button"
                style={styles.quickNavBtn}
              >
                <Text style={styles.quickNavText}>Audit</Text>
              </Pressable>
            </View>
          </FintechCard>
        ))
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
  feedbackBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
    padding: Spacing.md,
    borderRadius: Radii.md,
    marginBottom: Spacing.md,
    borderWidth: 1,
  },
  feedbackSuccess: {
    backgroundColor: Colors.successBg,
    borderColor: Colors.successBorder,
  },
  feedbackError: {
    backgroundColor: Colors.dangerBg,
    borderColor: Colors.dangerBorder,
  },
  feedbackText: {
    ...Typography.bodyMedium,
    color: Colors.textPrimary,
    flex: 1,
  },
  rowBetween: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: Spacing.sm,
  },
  heroEyebrow: {
    ...Typography.caption,
    color: Colors.cyan,
    fontWeight: "700",
  },
  heroSummary: {
    ...Typography.body,
    color: Colors.textOnDark,
    lineHeight: 21,
    marginTop: Spacing.sm,
  },
  limitHeaderStrip: {
    flexDirection: "row",
    alignItems: "center",
    marginTop: Spacing.md,
    paddingTop: Spacing.md,
    borderTopWidth: 1,
    borderTopColor: "rgba(255,255,255,0.14)",
  },
  limitHeaderCell: {
    flex: 1,
  },
  heroSep: {
    width: 1,
    height: 28,
    backgroundColor: "rgba(255,255,255,0.14)",
    marginHorizontal: Spacing.sm,
  },
  heroMetaLabel: {
    fontSize: 11,
    color: "#9FC6E8",
  },
  heroMetaVal: {
    ...Typography.cardTitle,
    color: Colors.textOnDark,
    marginTop: 2,
  },
  supplierRow: {
    gap: Spacing.sm,
    paddingBottom: Spacing.md,
  },
  supplierCard: {
    minWidth: 170,
    maxWidth: 220,
    backgroundColor: Colors.surface,
    borderRadius: Radii.lg,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
  },
  supplierCardActive: {
    backgroundColor: Colors.navy,
    borderColor: Colors.navy,
  },
  supplierCardTitle: {
    ...Typography.cardTitle,
    fontSize: 14,
    color: Colors.textPrimary,
  },
  supplierCardMeta: {
    fontSize: 11,
    color: Colors.textMuted,
    marginTop: 3,
  },
  supplierCardLow: {
    fontSize: 11,
    fontWeight: "700",
    color: Colors.cyanDark,
    marginTop: 4,
  },
  skuTitle: {
    ...Typography.sectionTitle,
    color: Colors.textPrimary,
  },
  skuSubtitle: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  skuStatsGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.sm,
    marginVertical: Spacing.md,
  },
  skuStatBox: {
    width: "47%",
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    padding: Spacing.sm + 2,
    borderWidth: 1,
    borderColor: Colors.divider,
  },
  microLabel: {
    fontSize: 11,
    color: Colors.textMuted,
  },
  skuStatVal: {
    ...Typography.bodyMedium,
    fontWeight: "700",
    color: Colors.textPrimary,
    marginTop: 2,
  },
  explainToggleBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    minHeight: TouchTarget.minHeight,
    paddingVertical: Spacing.xs,
    marginTop: Spacing.xs,
    marginBottom: Spacing.xs,
  },
  explainToggleText: {
    ...Typography.caption,
    color: Colors.cyanDark,
    fontWeight: "700",
  },
  filterRow: {
    gap: Spacing.sm,
    paddingBottom: Spacing.md,
  },
  filterBtn: {
    minHeight: TouchTarget.minHeight,
    paddingHorizontal: Spacing.md,
    borderRadius: Radii.md,
    backgroundColor: Colors.surface,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  filterBtnActive: {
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
  draftTopRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "flex-start",
    gap: Spacing.sm,
    marginBottom: Spacing.md,
  },
  draftProduct: {
    ...Typography.sectionTitle,
    color: Colors.textPrimary,
  },
  draftSupplier: {
    ...Typography.caption,
    color: Colors.textMuted,
    marginTop: 2,
  },
  draftMetricsRow: {
    flexDirection: "row",
    gap: Spacing.md,
    paddingVertical: Spacing.sm,
    borderTopWidth: 1,
    borderBottomWidth: 1,
    borderColor: Colors.divider,
    marginBottom: Spacing.md,
  },
  draftCost: {
    ...Typography.largeAmount,
    fontSize: 19,
    color: Colors.navy,
    marginTop: 2,
  },
  draftQty: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
    marginTop: 4,
  },
  badgePair: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  timestampText: {
    ...Typography.micro,
    color: Colors.textMuted,
    marginTop: Spacing.sm,
  },
  quickNavRow: {
    flexDirection: "row",
    gap: Spacing.sm,
    marginTop: Spacing.md,
    paddingTop: Spacing.md,
    borderTopWidth: 1,
    borderTopColor: Colors.divider,
  },
  quickNavBtn: {
    flex: 1,
    minHeight: TouchTarget.minHeight,
    borderRadius: Radii.md,
    backgroundColor: Colors.surfaceSubtle,
    borderWidth: 1,
    borderColor: Colors.border,
    alignItems: "center",
    justifyContent: "center",
  },
  quickNavText: {
    ...Typography.caption,
    color: Colors.navy,
    fontWeight: "700",
  },
});
