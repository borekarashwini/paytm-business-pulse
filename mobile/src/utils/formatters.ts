/**
 * Reusable Indian Rupee (₹) and date/status display formatters.
 * NOTE: Strictly display formatting only — zero financial arithmetic is done in the mobile app.
 */

import { DecimalValue } from "@/types/api";

export function parseDisplayNumber(value: DecimalValue | null | undefined): number {
  if (value === null || value === undefined || value === "") {
    return 0;
  }
  const num = typeof value === "number" ? value : Number(value);
  return Number.isFinite(num) ? num : 0;
}

/**
 * Format an exact INR value using Indian digit grouping (e.g. ₹1,42,580 or ₹1,42,580.50).
 */
export function formatInr(
  value: DecimalValue | null | undefined,
  options?: { decimals?: number; showSign?: boolean; fallback?: string }
): string {
  if (value === null || value === undefined || value === "") {
    return options?.fallback ?? "Unavailable";
  }
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) {
    return options?.fallback ?? "Unavailable";
  }

  const decimals = options?.decimals ?? 0;
  const absVal = Math.abs(num);
  const formatted = new Intl.NumberFormat("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(absVal);

  const prefix = num < 0 ? "-₹" : options?.showSign && num > 0 ? "+₹" : "₹";
  return `${prefix}${formatted}`;
}

/**
 * Compact INR display for tight chart axes (e.g. ₹12.4k, ₹1.8L).
 */
export function formatInrCompact(value: DecimalValue | null | undefined): string {
  const num = parseDisplayNumber(value);
  const abs = Math.abs(num);
  const sign = num < 0 ? "-" : "";
  if (abs >= 100000) {
    return `${sign}₹${(abs / 100000).toFixed(1)}L`;
  }
  if (abs >= 1000) {
    return `${sign}₹${(abs / 1000).toFixed(1)}k`;
  }
  return `${sign}₹${Math.round(abs)}`;
}

export function formatPercent(
  value: DecimalValue | null | undefined,
  options?: { showSign?: boolean; decimals?: number }
): string {
  if (value === null || value === undefined || value === "") {
    return "—";
  }
  const num = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(num)) {
    return "—";
  }
  const decimals = options?.decimals ?? 1;
  const sign = options?.showSign && num > 0 ? "+" : "";
  return `${sign}${num.toFixed(decimals)}%`;
}

export function formatShortDate(isoDate: string | null | undefined): string {
  if (!isoDate) return "—";
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) return isoDate;
  return parsed.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
  });
}

export function formatDateTime(isoDateTime: string | null | undefined): string {
  if (!isoDateTime) return "—";
  const parsed = new Date(isoDateTime);
  if (Number.isNaN(parsed.getTime())) return isoDateTime;
  return parsed.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function humanizeCode(code: string): string {
  return code
    .toLowerCase()
    .split("_")
    .map((part) => (part ? part[0].toUpperCase() + part.slice(1) : ""))
    .join(" ");
}
