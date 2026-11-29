/**
 * Paytm Business Pulse Design System Tokens
 * Premium Indian Fintech Palette: Paytm Navy Blue, Paytm Cyan, Pure White & Slate Neutrals.
 */

export const Colors = {
  // Brand Core
  navy: "#002970",
  navyDeep: "#001A49",
  navyMuted: "#1E428A",
  cyan: "#00BAF2",
  cyanDark: "#0095C8",
  cyanSoft: "#E6F8FE",
  cyanBorder: "#B5EAFC",

  // Surfaces & Canvas
  background: "#F4F7FB",
  surface: "#FFFFFF",
  surfaceSubtle: "#F8FAFC",
  border: "#E2E8F0",
  divider: "#EEF2F7",

  // Typography
  textPrimary: "#0F172A",
  textSecondary: "#475569",
  textMuted: "#64748B",
  textOnDark: "#FFFFFF",
  textOnDarkMuted: "#CBD5E1",

  // Semantic Fintech States
  success: "#0D9F6E",
  successBg: "#ECFDF5",
  successBorder: "#A7F3D0",

  warning: "#D97706",
  warningBg: "#FFFBEB",
  warningBorder: "#FDE68A",

  danger: "#DC2626",
  dangerBg: "#FEF2F2",
  dangerBorder: "#FECACA",

  info: "#0284C7",
  infoBg: "#F0F9FF",
  infoBorder: "#BAE6FD",

  // Chart Series Colors
  chartPaytmUpi: "#00BAF2",
  chartOtherUpi: "#002970",
  chartCash: "#0D9F6E",
  chartOutflow: "#F59E0B",
  chartPeer: "#94A3B8",
} as const;

export const Spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 24,
  xxxl: 32,
} as const;

export const Radii = {
  sm: 8,
  md: 12,
  lg: 16,
  xl: 20,
  xxl: 24,
  full: 999,
} as const;

export const Typography = {
  heroAmount: {
    fontSize: 32,
    lineHeight: 38,
    fontWeight: "800" as const,
    letterSpacing: -0.6,
  },
  largeAmount: {
    fontSize: 22,
    lineHeight: 28,
    fontWeight: "700" as const,
    letterSpacing: -0.3,
  },
  screenTitle: {
    fontSize: 20,
    lineHeight: 26,
    fontWeight: "700" as const,
    letterSpacing: -0.2,
  },
  sectionTitle: {
    fontSize: 16,
    lineHeight: 22,
    fontWeight: "700" as const,
  },
  cardTitle: {
    fontSize: 15,
    lineHeight: 20,
    fontWeight: "600" as const,
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
    fontWeight: "400" as const,
  },
  bodyMedium: {
    fontSize: 14,
    lineHeight: 20,
    fontWeight: "500" as const,
  },
  caption: {
    fontSize: 12,
    lineHeight: 16,
    fontWeight: "500" as const,
  },
  micro: {
    fontSize: 11,
    lineHeight: 14,
    fontWeight: "600" as const,
    letterSpacing: 0.3,
  },
};

export const Shadows = {
  card: {
    shadowColor: "#002970",
    shadowOffset: { width: 0, height: 3 },
    shadowOpacity: 0.06,
    shadowRadius: 10,
    elevation: 2,
  },
  elevated: {
    shadowColor: "#001A49",
    shadowOffset: { width: 0, height: 6 },
    shadowOpacity: 0.14,
    shadowRadius: 14,
    elevation: 4,
  },
} as const;

export const TouchTarget = {
  minHeight: 44,
  primaryButtonHeight: 50,
} as const;
