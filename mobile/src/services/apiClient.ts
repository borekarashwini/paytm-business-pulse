/**
 * Centralized TypeScript HTTP client for Paytm Business Pulse (Expo / React Native).
 *
 * Security & Architecture Rules:
 * - Reads ONLY EXPO_PUBLIC_API_BASE_URL from the Expo environment.
 * - Never embeds or transmits private backend credentials (GEMINI_API_KEY, DATABASE_URL, etc.).
 * - Handles request timeouts, network failures, FastAPI/Pydantic validation errors, and empty responses.
 */

const DEFAULT_LOCAL_BASE_URL = "http://localhost:8000";
const DEFAULT_REQUEST_TIMEOUT_MS = 15000;

export function getApiBaseUrl(): string {
  const configured = process.env.EXPO_PUBLIC_API_BASE_URL?.trim();
  if (!configured) {
    return DEFAULT_LOCAL_BASE_URL;
  }
  return configured.replace(/\/+$/, "");
}

export interface ApiErrorDetail {
  field?: string | null;
  reason: string;
}

export type ApiErrorCode =
  | "REQUEST_TIMEOUT"
  | "NETWORK_ERROR"
  | "VALIDATION_ERROR"
  | "EMPTY_RESPONSE"
  | "INVALID_JSON"
  | string;

export class ApiError extends Error {
  public readonly status: number;
  public readonly errorCode: ApiErrorCode;
  public readonly details: ApiErrorDetail[];

  constructor(
    message: string,
    status: number,
    errorCode: ApiErrorCode = "API_ERROR",
    details: ApiErrorDetail[] = []
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = errorCode;
    this.details = details;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

export function formatApiError(
  error: unknown,
  fallback = "Unable to complete the request. Please try again."
): string {
  if (error instanceof ApiError) {
    if (error.details.length > 0) {
      const first = error.details[0];
      const fieldPrefix = first.field ? `${first.field}: ` : "";
      if (!error.message.includes(first.reason)) {
        return `${error.message} (${fieldPrefix}${first.reason})`;
      }
    }
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  timeoutMs?: number;
  allowEmpty?: boolean;
}

interface FastApiValidationItem {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

interface ParsedErrorEnvelope {
  message?: string;
  detail?: string | FastApiValidationItem[];
  error_code?: string;
  details?: ApiErrorDetail[];
}

function buildUrl(
  path: string,
  query?: Record<string, string | number | boolean | undefined | null>
): string {
  const base = getApiBaseUrl();
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  if (!query) {
    return `${base}${normalizedPath}`;
  }
  const params = new URLSearchParams();
  for (const [key, val] of Object.entries(query)) {
    if (val !== undefined && val !== null && val !== "") {
      params.append(key, String(val));
    }
  }
  const qs = params.toString();
  return qs ? `${base}${normalizedPath}?${qs}` : `${base}${normalizedPath}`;
}

function parseErrorPayload(
  status: number,
  parsed: unknown
): { message: string; errorCode: ApiErrorCode; details: ApiErrorDetail[] } {
  const errObj = (parsed && typeof parsed === "object" ? parsed : {}) as ParsedErrorEnvelope;

  // Handle standard FastAPI / Pydantic 422 validation error arrays
  if (Array.isArray(errObj.detail)) {
    const details: ApiErrorDetail[] = errObj.detail.map((item) => {
      const fieldPath = Array.isArray(item.loc)
        ? item.loc.filter((part) => part !== "body" && part !== "query").join(".")
        : null;
      return {
        field: fieldPath || null,
        reason: item.msg || "Invalid value",
      };
    });
    const first = details[0];
    const summary = first
      ? `Validation error${first.field ? ` on ${first.field}` : ""}: ${first.reason}`
      : "Server validation failed. Please review your input.";
    return {
      message: summary,
      errorCode: "VALIDATION_ERROR",
      details,
    };
  }

  // Handle custom Paytm Business Pulse structured error envelope
  const details = Array.isArray(errObj.details) ? errObj.details : [];
  const rawMessage =
    (typeof errObj.message === "string" && errObj.message) ||
    (typeof errObj.detail === "string" && errObj.detail) ||
    (status === 422
      ? "Server validation failed. Please check the entered values."
      : `Backend request failed with HTTP ${status}.`);

  const errorCode =
    errObj.error_code || (status === 422 ? "VALIDATION_ERROR" : `HTTP_${status}`);

  return { message: rawMessage, errorCode, details };
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const timeoutMs = options.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  const url = buildUrl(path, options.query);
  try {
    const response = await fetch(url, {
      method: options.method ?? "GET",
      headers: {
        Accept: "application/json",
        ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
    });

    // Handle 204 No Content cleanly
    if (response.status === 204) {
      if (options.allowEmpty) {
        return undefined as T;
      }
      throw new ApiError(
        "The server returned an empty response where data was expected.",
        204,
        "EMPTY_RESPONSE"
      );
    }

    const rawText = await response.text();
    const trimmed = rawText.trim();

    let parsed: unknown = null;
    if (trimmed.length > 0) {
      try {
        parsed = JSON.parse(trimmed);
      } catch {
        if (!response.ok) {
          throw new ApiError(
            `Backend returned HTTP ${response.status} with an unreadable response.`,
            response.status,
            `HTTP_${response.status}`
          );
        }
        throw new ApiError(
          "Backend returned a non-JSON response. Verify EXPO_PUBLIC_API_BASE_URL points to FastAPI.",
          response.status,
          "INVALID_JSON"
        );
      }
    }

    if (!response.ok) {
      const { message, errorCode, details } = parseErrorPayload(response.status, parsed);
      throw new ApiError(message, response.status, errorCode, details);
    }

    if (parsed === null || trimmed.length === 0) {
      if (options.allowEmpty) {
        return null as T;
      }
      throw new ApiError(
        "The server returned an empty response. Pull to refresh or retry.",
        response.status,
        "EMPTY_RESPONSE"
      );
    }

    return parsed as T;
  } catch (err: unknown) {
    if (err instanceof ApiError) {
      throw err;
    }
    if (err instanceof Error && err.name === "AbortError") {
      throw new ApiError(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s. Check your network and retry.`,
        408,
        "REQUEST_TIMEOUT"
      );
    }
    throw new ApiError(
      `Could not reach Paytm Business Pulse backend at ${getApiBaseUrl()}. Verify FastAPI is running and EXPO_PUBLIC_API_BASE_URL is set correctly.`,
      0,
      "NETWORK_ERROR"
    );
  } finally {
    clearTimeout(timeoutId);
  }
}
