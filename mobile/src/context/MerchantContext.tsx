/**
 * Shared Merchant Profile & Language Context (100% live FastAPI integration, zero mock data).
 */

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

import { formatApiError } from "@/services/apiClient";
import { pulseApi } from "@/services/pulseApi";
import { LanguageCode, MerchantProfile } from "@/types/api";

interface MerchantContextValue {
  merchant: MerchantProfile | null;
  language: LanguageCode;
  loading: boolean;
  error: string | null;
  refreshMerchant: () => Promise<void>;
  setLanguage: (lang: LanguageCode) => Promise<void>;
}

const MerchantContext = createContext<MerchantContextValue | null>(null);

export function MerchantProvider({ children }: { children: React.ReactNode }) {
  const [merchant, setMerchant] = useState<MerchantProfile | null>(null);
  const [language, setLanguageState] = useState<LanguageCode>("en");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refreshMerchant = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const profile = await pulseApi.getDefaultMerchant();
      setMerchant(profile);
      setLanguageState(profile.preferred_language);
    } catch (err: unknown) {
      setError(formatApiError(err, "Failed to load merchant profile."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshMerchant();
  }, [refreshMerchant]);

  const setLanguage = useCallback(
    async (nextLang: LanguageCode) => {
      setLanguageState(nextLang);
      if (!merchant) return;
      try {
        const updated = await pulseApi.updateMerchantLanguage(merchant.id, nextLang);
        setMerchant(updated);
      } catch (err: unknown) {
        setError(formatApiError(err, "Could not sync language preference to backend."));
      }
    },
    [merchant]
  );

  return (
    <MerchantContext.Provider
      value={{
        merchant,
        language,
        loading,
        error,
        refreshMerchant,
        setLanguage,
      }}
    >
      {children}
    </MerchantContext.Provider>
  );
}

export function useMerchant(): MerchantContextValue {
  const ctx = useContext(MerchantContext);
  if (!ctx) {
    throw new Error("useMerchant must be used inside MerchantProvider.");
  }
  return ctx;
}
