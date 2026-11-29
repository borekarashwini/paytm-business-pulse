/**
 * Pure Native React Native Fintech Charts (zero web-only libraries or DOM dependencies).
 * Renders visual proportions strictly from backend-computed values (no business calculations).
 */

import React from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";

import { Colors, Radii, Spacing, Typography } from "@/theme/tokens";
import {
  DecimalValue,
  HealthScoreComponent,
  PeriodFinancialSummary,
  WeeklyComparisonRow,
} from "@/types/api";
import {
  formatInr,
  formatInrCompact,
  formatPercent,
  formatShortDate,
  parseDisplayNumber,
} from "@/utils/formatters";

/**
 * 1. Stacked Horizontal Collection Mix Bar (Paytm UPI vs Other UPI vs Cash)
 * Uses backend-computed share percentages for display (zero client-side math).
 */
export function CollectionMixChart({
  paytmUpi,
  otherUpi,
  cash,
  paytmUpiSharePct,
  otherUpiSharePct,
  cashSharePct,
}: {
  paytmUpi: DecimalValue;
  otherUpi: DecimalValue;
  cash: DecimalValue;
  paytmUpiSharePct?: DecimalValue | null;
  otherUpiSharePct?: DecimalValue | null;
  cashSharePct?: DecimalValue | null;
}) {
  const pVal = Math.max(0, parseDisplayNumber(paytmUpi));
  const oVal = Math.max(0, parseDisplayNumber(otherUpi));
  const cVal = Math.max(0, parseDisplayNumber(cash));
  const hasAny = pVal > 0 || oVal > 0 || cVal > 0;

  const pFlex = hasAny ? Math.max(0.05, pVal) : 1;
  const oFlex = hasAny ? Math.max(0.05, oVal) : 1;
  const cFlex = hasAny ? Math.max(0.05, cVal) : 1;

  return (
    <View>
      <View style={styles.stackedTrack}>
        <View style={[styles.stackedSeg, { flex: pFlex, backgroundColor: Colors.chartPaytmUpi }]} />
        <View style={[styles.stackedSeg, { flex: oFlex, backgroundColor: Colors.chartOtherUpi }]} />
        <View style={[styles.stackedSeg, { flex: cFlex, backgroundColor: Colors.chartCash }]} />
      </View>

      <View style={styles.legendRow}>
        <LegendItem
          color={Colors.chartPaytmUpi}
          label="Paytm UPI"
          value={formatInr(paytmUpi)}
          share={
            paytmUpiSharePct !== undefined && paytmUpiSharePct !== null
              ? formatPercent(paytmUpiSharePct)
              : undefined
          }
        />
        <LegendItem
          color={Colors.chartOtherUpi}
          label="Other UPI"
          value={formatInr(otherUpi)}
          share={
            otherUpiSharePct !== undefined && otherUpiSharePct !== null
              ? formatPercent(otherUpiSharePct)
              : undefined
          }
        />
        <LegendItem
          color={Colors.chartCash}
          label="Cash"
          value={formatInr(cash)}
          share={
            cashSharePct !== undefined && cashSharePct !== null
              ? formatPercent(cashSharePct)
              : undefined
          }
        />
      </View>
    </View>
  );
}

function LegendItem({
  color,
  label,
  value,
  share,
}: {
  color: string;
  label: string;
  value: string;
  share?: string;
}) {
  return (
    <View style={styles.legendItem}>
      <View style={styles.legendLabelRow}>
        <View style={[styles.legendDot, { backgroundColor: color }]} />
        <Text style={styles.legendLabel}>{label}</Text>
      </View>
      <Text style={styles.legendValue} numberOfLines={1} adjustsFontSizeToFit>
        {value}
      </Text>
      {share ? <Text style={styles.legendShare}>{share} share</Text> : null}
    </View>
  );
}

/**
 * 2. Scrollable Grouped Bar Chart for Daily / Weekly Collections vs Supplier Spend
 * Supports tapping any period column to inspect backend-computed details.
 */
export function CashflowTrendBarChart({
  periods,
  selectedLabel,
  onSelectPeriod,
}: {
  periods: PeriodFinancialSummary[];
  selectedLabel?: string | null;
  onSelectPeriod?: (period: PeriodFinancialSummary) => void;
}) {
  const recent = periods.slice(-14);
  const maxVal = recent.reduce((acc, row) => {
    const c = parseDisplayNumber(row.total_collections_inr);
    const s = parseDisplayNumber(row.supplier_expenditure_inr);
    return Math.max(acc, c, s, 1);
  }, 1);

  if (recent.length === 0) {
    return (
      <Text style={styles.emptyChartText}>
        No period summary bars available for this date range.
      </Text>
    );
  }

  return (
    <View>
      <View style={styles.chartHeaderLegend}>
        <View style={styles.inlineLegend}>
          <View style={[styles.legendDot, { backgroundColor: Colors.cyan }]} />
          <Text style={styles.captionText}>Collections</Text>
        </View>
        <View style={styles.inlineLegend}>
          <View style={[styles.legendDot, { backgroundColor: Colors.navy }]} />
          <Text style={styles.captionText}>Supplier Spend</Text>
        </View>
        <View style={styles.inlineLegend}>
          <View style={[styles.legendDot, { backgroundColor: Colors.warning }]} />
          <Text style={styles.captionText}>Missing Cash</Text>
        </View>
      </View>

      <ScrollView horizontal showsHorizontalScrollIndicator={false}>
        <View style={styles.barChartRow}>
          {recent.map((row) => {
            const collVal = parseDisplayNumber(row.total_collections_inr);
            const supVal = parseDisplayNumber(row.supplier_expenditure_inr);
            const collHeight = Math.max(8, Math.round((collVal / maxVal) * 116));
            const supHeight = Math.max(6, Math.round((supVal / maxVal) * 116));
            const isSelected = selectedLabel === row.period_label;
            const shortLabel = row.period_label.startsWith("Week of ")
              ? formatShortDate(row.period_start)
              : formatShortDate(row.period_start);

            return (
              <Pressable
                key={row.period_label}
                onPress={() => onSelectPeriod?.(row)}
                accessibilityRole="button"
                accessibilityLabel={`Inspect ${row.period_label}`}
                style={[
                  styles.barGroup,
                  isSelected && styles.barGroupSelected,
                ]}
              >
                <Text style={[styles.barTopVal, isSelected && { color: Colors.navy }]}>
                  {formatInrCompact(collVal)}
                </Text>
                <View style={styles.barsArea}>
                  <View
                    style={[
                      styles.bar,
                      {
                        height: collHeight,
                        backgroundColor: row.cash_entry_missing
                          ? Colors.warning
                          : Colors.cyan,
                      },
                    ]}
                  />
                  <View
                    style={[
                      styles.bar,
                      {
                        height: supHeight,
                        backgroundColor: Colors.navy,
                      },
                    ]}
                  />
                </View>
                <Text
                  style={[styles.barXAxis, isSelected && { color: Colors.navy, fontWeight: "700" }]}
                  numberOfLines={1}
                >
                  {shortLabel}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </ScrollView>
    </View>
  );
}

/**
 * 3. Data Coverage Progress Bar
 */
export function CoverageProgressBar({
  label,
  pct,
}: {
  label: string;
  pct: DecimalValue;
}) {
  const num = Math.max(0, Math.min(100, parseDisplayNumber(pct)));
  const fillColor =
    num >= 95 ? Colors.success : num >= 75 ? Colors.cyan : Colors.warning;

  return (
    <View style={styles.progressWrap}>
      <View style={styles.progressHeader}>
        <Text style={styles.progressLabel}>{label}</Text>
        <Text style={[styles.progressPct, { color: fillColor }]}>
          {num.toFixed(1)}%
        </Text>
      </View>
      <View style={styles.progressTrack}>
        <View
          style={[
            styles.progressFill,
            { width: `${num}%`, backgroundColor: fillColor },
          ]}
        />
      </View>
    </View>
  );
}

/**
 * 4. Peer-Controlled DiD Visual Comparison (Your Store vs Similar Merchants per ₹100)
 * Renders:
 *  a) Grouped Before vs After horizontal bars for Your Store and Similar Merchants (using backend deltas).
 *  b) 95% Confidence Interval range plot against the ₹0.00 (No Effect) reference line.
 * Strictly visual layout scaling from verified backend outputs (zero client-side statistical math).
 */
export function DiDComparisonChart({
  merchantBaseline,
  merchantPost,
  merchantChange,
  peerBaseline,
  peerPost,
  peerChange,
  didEffect,
  ciLower,
  ciUpper,
  causalEstablished,
}: {
  merchantBaseline: DecimalValue | null;
  merchantPost: DecimalValue | null;
  merchantChange?: DecimalValue | null;
  peerBaseline: DecimalValue | null;
  peerPost: DecimalValue | null;
  peerChange?: DecimalValue | null;
  didEffect?: DecimalValue | null;
  ciLower?: DecimalValue | null;
  ciUpper?: DecimalValue | null;
  causalEstablished?: boolean;
}) {
  const mBase = parseDisplayNumber(merchantBaseline);
  const mPost = parseDisplayNumber(merchantPost);
  const pBase = parseDisplayNumber(peerBaseline);
  const pPost = parseDisplayNumber(peerPost);
  const maxRef = Math.max(mBase, mPost, pBase, pPost, 1);

  const renderGroup = (
    title: string,
    beforeVal: DecimalValue | null,
    afterVal: DecimalValue | null,
    deltaVal: DecimalValue | null | undefined,
    beforeColor: string,
    afterColor: string,
    withheldNote?: string
  ) => {
    const bNum = parseDisplayNumber(beforeVal);
    const aNum = parseDisplayNumber(afterVal);
    const bPct = beforeVal === null ? 0 : Math.max(8, Math.min(100, (bNum / maxRef) * 100));
    const aPct = afterVal === null ? 0 : Math.max(8, Math.min(100, (aNum / maxRef) * 100));
    const dNum = deltaVal !== null && deltaVal !== undefined ? parseDisplayNumber(deltaVal) : null;
    const deltaColor =
      dNum === null
        ? Colors.textMuted
        : dNum < 0
        ? Colors.success
        : dNum > 0
        ? Colors.danger
        : Colors.textSecondary;

    return (
      <View style={styles.didGroupBox}>
        <View style={styles.didLabelRow}>
          <Text style={styles.didGroupTitle}>{title}</Text>
          {deltaVal !== null && deltaVal !== undefined ? (
            <Text style={[styles.didDeltaText, { color: deltaColor }]}>
              Change: {formatInr(deltaVal, { decimals: 2, showSign: true })}
            </Text>
          ) : withheldNote ? (
            <Text style={styles.didWithheldText}>{withheldNote}</Text>
          ) : null}
        </View>

        <View style={styles.didBarRow}>
          <Text style={styles.didPeriodTag}>Before</Text>
          <View style={[styles.progressTrack, { flex: 1 }]}>
            <View
              style={[
                styles.progressFill,
                { width: `${bPct}%`, backgroundColor: beforeColor },
              ]}
            />
          </View>
          <Text style={styles.didValFixed}>
            {beforeVal !== null ? formatInr(beforeVal, { decimals: 2 }) : "—"}
          </Text>
        </View>

        <View style={styles.didBarRow}>
          <Text style={styles.didPeriodTag}>After</Text>
          <View style={[styles.progressTrack, { flex: 1 }]}>
            <View
              style={[
                styles.progressFill,
                { width: `${aPct}%`, backgroundColor: afterColor },
              ]}
            />
          </View>
          <Text style={styles.didValFixed}>
            {afterVal !== null ? formatInr(afterVal, { decimals: 2 }) : "—"}
          </Text>
        </View>
      </View>
    );
  };

  // Visual range plot for the 95% confidence interval vs ₹0.00
  const hasCi =
    didEffect !== undefined &&
    didEffect !== null &&
    ciLower !== undefined &&
    ciLower !== null &&
    ciUpper !== undefined &&
    ciUpper !== null;

  let zeroPosPct = 50;
  let ciLeftPct = 30;
  let ciWidthPct = 40;
  let pointPct = 50;

  if (hasCi) {
    const low = parseDisplayNumber(ciLower);
    const high = parseDisplayNumber(ciUpper);
    const est = parseDisplayNumber(didEffect);
    const bound = Math.max(Math.abs(low), Math.abs(high), Math.abs(est), 2) * 1.15;
    const toPct = (v: number) => Math.max(2, Math.min(98, ((v + bound) / (2 * bound)) * 100));
    zeroPosPct = toPct(0);
    ciLeftPct = toPct(low);
    const ciRightPct = toPct(high);
    ciWidthPct = Math.max(4, ciRightPct - ciLeftPct);
    pointPct = toPct(est);
  }

  return (
    <View style={{ gap: Spacing.md }}>
      <Text style={styles.captionText}>
        Supplier spend per ₹100 collected — lower after the action means stronger cost efficiency.
      </Text>

      {renderGroup(
        "Your Store",
        merchantBaseline,
        merchantPost,
        merchantChange,
        Colors.navyMuted,
        Colors.cyan
      )}

      {renderGroup(
        "Similar Merchants (No Action)",
        peerBaseline,
        peerPost,
        peerChange,
        Colors.chartPeer,
        Colors.textSecondary,
        peerBaseline === null ? "Withheld (<30 peers)" : undefined
      )}

      {hasCi ? (
        <View style={styles.ciPlotWrap}>
          <View style={styles.didLabelRow}>
            <Text style={styles.didGroupTitle}>95% Confidence Interval vs ₹0.00</Text>
            <Text
              style={[
                styles.didDeltaText,
                { color: causalEstablished ? Colors.success : Colors.warning },
              ]}
            >
              {causalEstablished ? "Strictly Below ₹0" : "Crosses ₹0 / Inconclusive"}
            </Text>
          </View>

          <View style={styles.ciTrackArea}>
            <View style={styles.ciAxisLine} />
            <View style={[styles.ciZeroLine, { left: `${zeroPosPct}%` }]} />
            <View
              style={[
                styles.ciRangeBar,
                {
                  left: `${ciLeftPct}%`,
                  width: `${ciWidthPct}%`,
                  backgroundColor: causalEstablished ? Colors.success : Colors.warning,
                },
              ]}
            />
            <View
              style={[
                styles.ciPointDot,
                {
                  left: `${pointPct}%`,
                  backgroundColor: Colors.navy,
                },
              ]}
            />
          </View>

          <View style={styles.ciAxisLabels}>
            <Text style={styles.ciAxisText}>← Better (Lower Spend)</Text>
            <Text style={styles.ciZeroLabel}>₹0.00</Text>
            <Text style={styles.ciAxisText}>Higher Spend →</Text>
          </View>
        </View>
      ) : null}
    </View>
  );
}

/**
 * 5. Weekly Collections Bar Chart (Paytm Navy + Cyan Highlight on Latest Week)
 */
export function WeeklyCollectionsBarChart({
  weeks,
}: {
  weeks: WeeklyComparisonRow[];
}) {
  const recent = weeks.slice(-6);
  const maxVal = recent.reduce(
    (acc, w) => Math.max(acc, parseDisplayNumber(w.total_collections_inr), 1),
    1
  );

  if (recent.length === 0) {
    return (
      <Text style={styles.emptyChartText}>
        No weekly collections data available yet.
      </Text>
    );
  }

  return (
    <View style={styles.weeklyChartRow}>
      {recent.map((week, idx) => {
        const val = parseDisplayNumber(week.total_collections_inr);
        const height = Math.max(14, Math.round((val / maxVal) * 110));
        const isLatest = idx === recent.length - 1;
        const wowNum =
          week.wow_collections_pct_change !== null
            ? parseDisplayNumber(week.wow_collections_pct_change)
            : null;

        return (
          <View key={week.week_start} style={styles.weeklyCol}>
            <Text style={[styles.weeklyAmount, isLatest && { color: Colors.navy }]}>
              {formatInrCompact(val)}
            </Text>
            <View style={styles.weeklyBarTrack}>
              <View
                style={[
                  styles.weeklyBarFill,
                  {
                    height,
                    backgroundColor: isLatest ? Colors.cyan : Colors.navy,
                  },
                ]}
              />
            </View>
            <Text style={styles.weeklyDate}>{formatShortDate(week.week_start)}</Text>
            {wowNum !== null ? (
              <Text
                style={[
                  styles.weeklyWow,
                  { color: wowNum >= 0 ? Colors.success : Colors.danger },
                ]}
              >
                {formatPercent(wowNum, { showSign: true, decimals: 0 })}
              </Text>
            ) : (
              <Text style={styles.weeklyWow}>—</Text>
            )}
          </View>
        );
      })}
    </View>
  );
}

/**
 * 6. Deterministic Business Health Score Pillar Breakdown Bars
 */
export function BusinessHealthPillarBars({
  components,
}: {
  components: HealthScoreComponent[];
}) {
  return (
    <View style={{ gap: Spacing.md }}>
      {components.map((comp) => {
        const pct = Math.max(0, Math.min(100, (comp.score / comp.max_score) * 100));
        const color =
          comp.status === "STRONG"
            ? Colors.success
            : comp.status === "MODERATE"
            ? Colors.cyan
            : Colors.warning;

        return (
          <View key={comp.rule_code} style={{ gap: 4 }}>
            <View style={styles.didLabelRow}>
              <Text style={styles.pillarName}>{comp.rule_name}</Text>
              <Text style={[styles.pillarScore, { color }]}>
                {comp.score}/{comp.max_score} pts
              </Text>
            </View>
            <View style={styles.progressTrack}>
              <View
                style={[
                  styles.progressFill,
                  { width: `${pct}%`, backgroundColor: color },
                ]}
              />
            </View>
            <Text style={styles.pillarSub}>
              {comp.actual_metric} • {comp.formula_summary}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  stackedTrack: {
    flexDirection: "row",
    height: 14,
    borderRadius: Radii.full,
    overflow: "hidden",
    backgroundColor: Colors.divider,
    gap: 2,
    marginBottom: Spacing.md,
  },
  stackedSeg: {
    height: "100%",
  },
  legendRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    gap: Spacing.sm,
  },
  legendItem: {
    flex: 1,
  },
  legendLabelRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    marginBottom: 2,
  },
  legendDot: {
    width: 9,
    height: 9,
    borderRadius: 5,
  },
  legendLabel: {
    ...Typography.caption,
    color: Colors.textSecondary,
  },
  legendValue: {
    ...Typography.cardTitle,
    color: Colors.textPrimary,
    fontSize: 14,
  },
  legendShare: {
    fontSize: 11,
    color: Colors.textMuted,
    marginTop: 2,
  },
  chartHeaderLegend: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: Spacing.md,
    marginBottom: Spacing.md,
  },
  inlineLegend: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
  },
  captionText: {
    ...Typography.caption,
    color: Colors.textMuted,
  },
  emptyChartText: {
    ...Typography.body,
    color: Colors.textMuted,
    paddingVertical: Spacing.lg,
    textAlign: "center",
  },
  barChartRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: Spacing.sm,
    paddingTop: Spacing.sm,
    paddingBottom: Spacing.xs,
  },
  barGroup: {
    alignItems: "center",
    width: 56,
    paddingVertical: 6,
    paddingHorizontal: 4,
    borderRadius: Radii.md,
  },
  barGroupSelected: {
    backgroundColor: Colors.cyanSoft,
    borderWidth: 1,
    borderColor: Colors.cyanBorder,
  },
  barTopVal: {
    fontSize: 10,
    fontWeight: "600",
    color: Colors.textMuted,
    marginBottom: 4,
  },
  barsArea: {
    height: 120,
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 4,
  },
  bar: {
    width: 15,
    borderTopLeftRadius: 5,
    borderTopRightRadius: 5,
  },
  barXAxis: {
    fontSize: 11,
    fontWeight: "600",
    color: Colors.textSecondary,
    marginTop: 6,
  },
  progressWrap: {
    marginBottom: Spacing.sm,
  },
  progressHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    marginBottom: 6,
  },
  progressLabel: {
    ...Typography.caption,
    color: Colors.textSecondary,
  },
  progressPct: {
    ...Typography.caption,
    fontWeight: "700",
  },
  progressTrack: {
    height: 10,
    borderRadius: Radii.full,
    backgroundColor: Colors.divider,
    overflow: "hidden",
  },
  progressFill: {
    height: "100%",
    borderRadius: Radii.full,
  },
  didRow: {
    gap: 6,
  },
  didGroupBox: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  didGroupTitle: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  didDeltaText: {
    ...Typography.caption,
    fontWeight: "700",
  },
  didWithheldText: {
    fontSize: 11,
    fontWeight: "600",
    color: Colors.textMuted,
  },
  didBarRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: Spacing.sm,
  },
  didPeriodTag: {
    width: 44,
    fontSize: 11,
    fontWeight: "600",
    color: Colors.textSecondary,
  },
  didValFixed: {
    width: 60,
    textAlign: "right",
    fontSize: 12,
    fontWeight: "700",
    color: Colors.navy,
  },
  ciPlotWrap: {
    backgroundColor: Colors.surfaceSubtle,
    borderRadius: Radii.md,
    borderWidth: 1,
    borderColor: Colors.border,
    padding: Spacing.md,
    gap: Spacing.sm,
  },
  ciTrackArea: {
    height: 30,
    justifyContent: "center",
    position: "relative",
  },
  ciAxisLine: {
    height: 2,
    backgroundColor: Colors.border,
    width: "100%",
  },
  ciZeroLine: {
    position: "absolute",
    top: 2,
    bottom: 2,
    width: 2,
    backgroundColor: Colors.textPrimary,
    marginLeft: -1,
  },
  ciRangeBar: {
    position: "absolute",
    height: 8,
    borderRadius: Radii.full,
    opacity: 0.75,
  },
  ciPointDot: {
    position: "absolute",
    width: 12,
    height: 12,
    borderRadius: 6,
    marginLeft: -6,
    borderWidth: 2,
    borderColor: Colors.surface,
  },
  ciAxisLabels: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  ciAxisText: {
    fontSize: 10,
    color: Colors.textMuted,
    fontWeight: "600",
  },
  ciZeroLabel: {
    fontSize: 10,
    color: Colors.textPrimary,
    fontWeight: "700",
  },
  didLabelRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: Spacing.sm,
  },
  didLabel: {
    ...Typography.caption,
    color: Colors.textPrimary,
    flex: 1,
  },
  didValue: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.navy,
  },
  weeklyChartRow: {
    flexDirection: "row",
    alignItems: "flex-end",
    justifyContent: "space-between",
    gap: Spacing.xs,
    paddingTop: Spacing.sm,
  },
  weeklyCol: {
    flex: 1,
    alignItems: "center",
  },
  weeklyAmount: {
    fontSize: 10,
    fontWeight: "700",
    color: Colors.textSecondary,
    marginBottom: 4,
  },
  weeklyBarTrack: {
    height: 114,
    justifyContent: "flex-end",
    alignItems: "center",
    width: "100%",
  },
  weeklyBarFill: {
    width: 24,
    borderTopLeftRadius: 7,
    borderTopRightRadius: 7,
  },
  weeklyDate: {
    fontSize: 10,
    fontWeight: "600",
    color: Colors.textPrimary,
    marginTop: 6,
  },
  weeklyWow: {
    fontSize: 10,
    fontWeight: "700",
    color: Colors.textMuted,
    marginTop: 1,
  },
  pillarName: {
    ...Typography.caption,
    fontWeight: "700",
    color: Colors.textPrimary,
  },
  pillarScore: {
    ...Typography.caption,
    fontWeight: "800",
  },
  pillarSub: {
    fontSize: 11,
    lineHeight: 15,
    color: Colors.textMuted,
  },
});
