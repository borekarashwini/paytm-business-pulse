/**
 * Centralized TypeScript API Service for Paytm Business Pulse (Expo / React Native).
 *
 * Connects every mobile screen to the live Python FastAPI backend using EXPO_PUBLIC_API_BASE_URL.
 * Zero financial calculations in the frontend, zero private credentials in the mobile bundle,
 * and zero temporary mock fallbacks.
 */

import { apiRequest } from "@/services/apiClient";
import {
  ActionDraft,
  ActionDraftListResponse,
  ActionStatus,
  AuditHistoryResponse,
  BusinessInsightResponse,
  DashboardResponse,
  GapListResponse,
  GapQuestionsAIResponse,
  GapResolutionResponse,
  GapResponsePayload,
  HealthResponse,
  LanguageCode,
  MerchantProfile,
  MoneyMapResponse,
  RecommendationSummaryAIResponse,
  ReorderCatalogResponse,
  ReorderDraftAIResponse,
  StatisticalAnalysisResponse,
  StatisticalValidationSuiteResponse,
  TransactionDetail,
  WhatWorkedAIResponse,
  WhatWorkedDiDResponse,
} from "@/types/api";

export const pulseApi = {
  // -------------------------------------------------------------------------
  // 1. Health & Connectivity
  // -------------------------------------------------------------------------
  /** GET /health */
  getHealth(): Promise<HealthResponse> {
    return apiRequest<HealthResponse>("/health", { timeoutMs: 8000 });
  },

  /** Alias for GET /health */
  checkHealth(): Promise<HealthResponse> {
    return this.getHealth();
  },

  // -------------------------------------------------------------------------
  // 2. Merchant Profile & Language Preference
  // -------------------------------------------------------------------------
  getDefaultMerchant(): Promise<MerchantProfile> {
    return apiRequest<MerchantProfile>("/api/v1/merchants/default");
  },

  updateMerchantLanguage(
    merchantId: string,
    preferredLanguage: LanguageCode
  ): Promise<MerchantProfile> {
    return apiRequest<MerchantProfile>(`/api/v1/merchants/${merchantId}/language`, {
      method: "PATCH",
      body: { preferred_language: preferredLanguage },
    });
  },

  // -------------------------------------------------------------------------
  // 3. Dashboard & Transaction Details
  // -------------------------------------------------------------------------
  /** GET /api/v1/dashboard */
  getDashboard(windowDays = 30): Promise<DashboardResponse> {
    return apiRequest<DashboardResponse>("/api/v1/dashboard", {
      query: { window_days: windowDays },
    });
  },

  getTransactionDetail(transactionId: string): Promise<TransactionDetail> {
    return apiRequest<TransactionDetail>(
      `/api/v1/dashboard/transactions/${transactionId}`
    );
  },

  // -------------------------------------------------------------------------
  // 4. Money Map, Data Coverage & Smart Gap-Filling
  // -------------------------------------------------------------------------
  /** GET /api/v1/money-map */
  getMoneyMap(
    options:
      | number
      | { windowDays?: number; startDate?: string; endDate?: string } = 30
  ): Promise<MoneyMapResponse> {
    if (typeof options === "number") {
      return apiRequest<MoneyMapResponse>("/api/v1/money-map", {
        query: { window_days: options },
      });
    }
    const query: Record<string, string | number | undefined> = {};
    if (options.startDate && options.endDate) {
      query.start_date = options.startDate;
      query.end_date = options.endDate;
    } else {
      query.window_days = options.windowDays ?? 30;
    }
    return apiRequest<MoneyMapResponse>("/api/v1/money-map", { query });
  },

  /** GET /api/v1/coverage */
  getCoverage(
    status: "OPEN" | "RESOLVED" | "DISMISSED" | "ALL" = "OPEN",
    windowDays = 30
  ): Promise<GapListResponse> {
    return apiRequest<GapListResponse>("/api/v1/coverage", {
      query: { status, window_days: windowDays },
    });
  },

  /** Alias for GET /api/v1/coverage */
  listGaps(
    status: "OPEN" | "RESOLVED" | "DISMISSED" | "ALL" = "OPEN",
    windowDays = 30
  ): Promise<GapListResponse> {
    return this.getCoverage(status, windowDays);
  },

  /** POST /api/v1/gap-prompts/{id}/confirm */
  confirmGapPrompt(
    gapId: string,
    payload: GapResponsePayload,
    windowDays = 30
  ): Promise<GapResolutionResponse> {
    return apiRequest<GapResolutionResponse>(
      `/api/v1/gap-prompts/${gapId}/confirm`,
      {
        method: "POST",
        query: { window_days: windowDays },
        body: payload,
      }
    );
  },

  /** Alias for POST /api/v1/gap-prompts/{id}/confirm */
  respondToGap(
    gapId: string,
    payload: GapResponsePayload,
    windowDays = 30
  ): Promise<GapResolutionResponse> {
    return this.confirmGapPrompt(gapId, payload, windowDays);
  },

  editGapResponse(
    gapId: string,
    payload: GapResponsePayload,
    windowDays = 30
  ): Promise<GapResolutionResponse> {
    return apiRequest<GapResolutionResponse>(
      `/api/v1/money-map/gaps/${gapId}/response`,
      {
        method: "PATCH",
        query: { window_days: windowDays },
        body: payload,
      }
    );
  },

  // -------------------------------------------------------------------------
  // 5. Business Insights & Backend-Only Gemini Explanations
  // -------------------------------------------------------------------------
  /** GET /api/v1/insights */
  getInsights(
    language: LanguageCode = "en",
    focus: "OVERALL" | "CASHFLOW" | "SUPPLIER_SPEND" | "DATA_GAPS" = "OVERALL",
    windowDays = 30
  ): Promise<BusinessInsightResponse> {
    return apiRequest<BusinessInsightResponse>("/api/v1/insights", {
      query: { language, focus, window_days: windowDays },
      timeoutMs: 25000,
    });
  },

  /** Alias for GET /api/v1/insights */
  generateBusinessInsight(
    language: LanguageCode,
    focus: "OVERALL" | "CASHFLOW" | "SUPPLIER_SPEND" | "DATA_GAPS" = "OVERALL",
    windowDays = 30
  ): Promise<BusinessInsightResponse> {
    return this.getInsights(language, focus, windowDays);
  },

  generateGapQuestions(
    language: LanguageCode,
    windowDays = 30
  ): Promise<GapQuestionsAIResponse> {
    return apiRequest<GapQuestionsAIResponse>("/api/v1/ai/gap-questions", {
      method: "POST",
      body: { language, window_days: windowDays },
      timeoutMs: 25000,
    });
  },

  generateWhatWorkedExplanation(
    language: LanguageCode,
    baselineDays = 14,
    postDays = 14
  ): Promise<WhatWorkedAIResponse> {
    return apiRequest<WhatWorkedAIResponse>(
      "/api/v1/ai/what-worked-explanation",
      {
        method: "POST",
        body: { language, baseline_days: baselineDays, post_days: postDays },
        timeoutMs: 25000,
      }
    );
  },

  generateRecommendationSummary(
    language: LanguageCode,
    windowDays = 30
  ): Promise<RecommendationSummaryAIResponse> {
    return apiRequest<RecommendationSummaryAIResponse>(
      "/api/v1/ai/recommendation-summary",
      {
        method: "POST",
        body: { language, window_days: windowDays },
        timeoutMs: 25000,
      }
    );
  },

  generateReorderDraftExplanation(
    language: LanguageCode,
    inventoryItemId?: string
  ): Promise<ReorderDraftAIResponse> {
    return apiRequest<ReorderDraftAIResponse>("/api/v1/ai/reorder-draft", {
      method: "POST",
      body: {
        language,
        ...(inventoryItemId ? { inventory_item_id: inventoryItemId } : {}),
      },
      timeoutMs: 25000,
    });
  },

  // -------------------------------------------------------------------------
  // 6. Supplier Reorder Action Agent, Safety Gate & Audit Trail
  // -------------------------------------------------------------------------
  getReorderCatalog(): Promise<ReorderCatalogResponse> {
    return apiRequest<ReorderCatalogResponse>("/api/v1/actions/catalog");
  },

  /** GET /api/v1/actions */
  getActions(status?: ActionStatus): Promise<ActionDraftListResponse> {
    return apiRequest<ActionDraftListResponse>("/api/v1/actions", {
      query: { status },
    });
  },

  /** Alias for GET /api/v1/actions */
  listActionDrafts(status?: ActionStatus): Promise<ActionDraftListResponse> {
    return this.getActions(status);
  },

  /** POST /api/v1/actions/drafts */
  createActionDraft(payload: {
    inventory_item_id: string;
    quantity?: number;
    unit_price_inr?: number;
    merchant_notes?: string;
  }): Promise<ActionDraft> {
    return apiRequest<ActionDraft>("/api/v1/actions/drafts", {
      method: "POST",
      body: payload,
    });
  },

  /** GET /api/v1/actions/{id} */
  getAction(actionId: string): Promise<ActionDraft> {
    return apiRequest<ActionDraft>(`/api/v1/actions/${actionId}`);
  },

  /** Alias for GET /api/v1/actions/{id} */
  getActionDraft(draftId: string): Promise<ActionDraft> {
    return this.getAction(draftId);
  },

  /** PATCH /api/v1/actions/{id} */
  updateAction(
    actionId: string,
    payload: {
      quantity?: number;
      unit_price_inr?: number;
      merchant_notes?: string;
      edited_by: string;
      edit_reason?: string;
    }
  ): Promise<ActionDraft> {
    return apiRequest<ActionDraft>(`/api/v1/actions/${actionId}`, {
      method: "PATCH",
      body: payload,
    });
  },

  /** Alias for PATCH /api/v1/actions/{id} */
  editActionDraft(
    draftId: string,
    payload: {
      quantity?: number;
      unit_price_inr?: number;
      merchant_notes?: string;
      edited_by: string;
      edit_reason?: string;
    }
  ): Promise<ActionDraft> {
    return this.updateAction(draftId, payload);
  },

  /** POST /api/v1/actions/{id}/approve */
  approveAction(
    actionId: string,
    payload: {
      approved_by: string;
      explicit_confirmation: boolean;
      approval_note?: string;
    }
  ): Promise<ActionDraft> {
    return apiRequest<ActionDraft>(`/api/v1/actions/${actionId}/approve`, {
      method: "POST",
      body: payload,
    });
  },

  /** Alias for POST /api/v1/actions/{id}/approve */
  approveActionDraft(
    draftId: string,
    payload: {
      approved_by: string;
      explicit_confirmation: boolean;
      approval_note?: string;
    }
  ): Promise<ActionDraft> {
    return this.approveAction(draftId, payload);
  },

  /** POST /api/v1/actions/{id}/cancel */
  cancelAction(
    actionId: string,
    payload: { cancelled_by: string; reason: string }
  ): Promise<ActionDraft> {
    return apiRequest<ActionDraft>(`/api/v1/actions/${actionId}/cancel`, {
      method: "POST",
      body: payload,
    });
  },

  /** Alias for POST /api/v1/actions/{id}/cancel */
  cancelActionDraft(
    draftId: string,
    payload: { cancelled_by: string; reason: string }
  ): Promise<ActionDraft> {
    return this.cancelAction(draftId, payload);
  },

  /** POST /api/v1/actions/{id}/execute */
  executeAction(
    actionId: string,
    payload: {
      requested_by: string;
      channel?: "SIMULATED_WHATSAPP" | "SIMULATED_SMS" | "SIMULATED_PORTAL";
      simulate_failure?: boolean;
    }
  ): Promise<ActionDraft> {
    return apiRequest<ActionDraft>(`/api/v1/actions/${actionId}/execute`, {
      method: "POST",
      body: payload,
    });
  },

  /** Alias for POST /api/v1/actions/{id}/execute */
  simulateSupplierSend(
    draftId: string,
    payload: {
      requested_by: string;
      channel?: "SIMULATED_WHATSAPP" | "SIMULATED_SMS" | "SIMULATED_PORTAL";
      simulate_failure?: boolean;
    }
  ): Promise<ActionDraft> {
    return this.executeAction(draftId, payload);
  },

  /** POST /api/v1/actions/{id}/undo */
  undoAction(
    actionId: string,
    payload: { requested_by: string; reason: string }
  ): Promise<ActionDraft> {
    return apiRequest<ActionDraft>(`/api/v1/actions/${actionId}/undo`, {
      method: "POST",
      body: payload,
    });
  },

  /** Alias for POST /api/v1/actions/{id}/undo */
  undoActionDraft(
    draftId: string,
    payload: { requested_by: string; reason: string }
  ): Promise<ActionDraft> {
    return this.undoAction(draftId, payload);
  },

  /** GET /api/v1/actions/{id}/audit */
  getActionAudit(actionId: string, limit = 100): Promise<AuditHistoryResponse> {
    return apiRequest<AuditHistoryResponse>(
      `/api/v1/actions/${actionId}/audit`,
      { query: { limit } }
    );
  },

  /** Alias for GET /api/v1/actions/{id}/audit */
  getDraftAuditHistory(
    draftId: string,
    limit = 100
  ): Promise<AuditHistoryResponse> {
    return this.getActionAudit(draftId, limit);
  },

  getMerchantAuditHistory(limit = 100): Promise<AuditHistoryResponse> {
    return apiRequest<AuditHistoryResponse>("/api/v1/actions/audit-history", {
      query: { limit },
    });
  },

  // -------------------------------------------------------------------------
  // 7. Statistical Analysis & Peer-Controlled "What Worked?"
  // -------------------------------------------------------------------------
  /** GET /api/v1/what-worked */
  getWhatWorked(
    baselineDays = 14,
    postDays = 14
  ): Promise<WhatWorkedDiDResponse> {
    return apiRequest<WhatWorkedDiDResponse>("/api/v1/what-worked", {
      query: { baseline_days: baselineDays, post_days: postDays },
    });
  },

  /** Alias for GET /api/v1/what-worked */
  getWhatWorkedDiD(
    baselineDays = 14,
    postDays = 14
  ): Promise<WhatWorkedDiDResponse> {
    return this.getWhatWorked(baselineDays, postDays);
  },

  getStatisticalOverview(windowDays = 35): Promise<StatisticalAnalysisResponse> {
    return apiRequest<StatisticalAnalysisResponse>("/api/v1/analytics/overview", {
      query: { window_days: windowDays },
    });
  },

  getValidationChecks(): Promise<StatisticalValidationSuiteResponse> {
    return apiRequest<StatisticalValidationSuiteResponse>(
      "/api/v1/analytics/validation-checks"
    );
  },
};
