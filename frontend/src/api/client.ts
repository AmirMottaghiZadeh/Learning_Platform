import axios, { AxiosRequestConfig } from "axios";
import { deviceHeaders } from "./device";
import { fetch as expoFetch } from "expo/fetch";
import { reportPlanLimit } from "@/utils/planLimit";

export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1";

export type ApiErrorBody = {
  code?: string;
  message?: string;
  detail?: string;
  details?: unknown;
};

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message ?? body.detail ?? "Request failed.");
    this.name = "ApiError";
    this.status = status;
    this.code = body.code ?? "API_ERROR";
    this.details = body.details ?? body;
  }
}

// Render's free tier spins the backend down after ~15 minutes idle; the next
// request pays a cold-start cost (plus Neon's own compute waking up) that can
// run well past what a "normal" API call should ever take. 15s wasn't enough
// headroom for that first request.
export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 45000,
  headers: { "Content-Type": "application/json" },
});

type RetryableConfig = AxiosRequestConfig & {
  authRetry?: boolean;
  retryCount?: number;
  skipAuth?: boolean;
};

type AuthController = {
  getAccessToken: () => string | null;
  refreshAccessToken: () => Promise<string>;
  onAuthFailed: () => void | Promise<void>;
};

let auth: AuthController | null = null;
let refreshPromise: Promise<string> | null = null;

export function configureAuth(controller: AuthController | null) {
  auth = controller;
  refreshPromise = null;
}

/** GET-only stream transport; shares refresh state with the regular API. */
export async function authenticatedStream(path: string, signal: AbortSignal) {
  const controller = auth;
  const headers: Record<string, string> = { ...await deviceHeaders(), Accept: "application/x-ndjson" };
  const request = () => {
    const token = controller?.getAccessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    return expoFetch(`${API_BASE_URL.replace(/\/$/, "")}${path}`, { headers, signal });
  };
  let response = await request();
  if (response.status === 401 && controller && controller === auth) {
    try {
      refreshPromise ??= controller.refreshAccessToken();
      await refreshPromise;
      refreshPromise = null;
    } catch (error) {
      refreshPromise = null;
      await controller.onAuthFailed();
      throw error;
    }
    if (controller !== auth || signal.aborted) throw new Error("Stream cancelled");
    response = await request();
    if (response.status === 401) await controller.onAuthFailed();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    reportPlanLimit(response.status, body);
    throw new ApiError(response.status, body);
  }
  return response;
}

apiClient.interceptors.request.use(async (request) => {
  for (const [key, value] of Object.entries(await deviceHeaders())) request.headers.set(key, value);
  const token = auth?.getAccessToken();
  if (token && !(request as RetryableConfig).skipAuth) {
    request.headers.set("Authorization", `Bearer ${token}`);
  }
  return request;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const request = error.config as RetryableConfig | undefined;
    if (axios.isCancel(error) || request?.signal?.aborted) throw error;

    // A locked feature answers 503; retry a GET once in case it was a blip.
    const retryCount = request?.retryCount ?? 0;
    if (
      request?.method?.toLowerCase() === "get" &&
      error.response?.status === 503 &&
      retryCount < 1
    ) {
      request.retryCount = retryCount + 1;
      return apiClient.request(request);
    }

    if (
      request &&
      error.response?.status === 401 &&
      !request.authRetry &&
      !request.skipAuth &&
      auth
    ) {
      request.authRetry = true;
      let token: string;
      try {
        refreshPromise ??= auth.refreshAccessToken();
        token = await refreshPromise;
      } catch (refreshError) {
        // Clear before onAuthFailed(), not in a finally after it: onAuthFailed
        // (signOut) can itself trigger another request that 401s and re-enters
        // this interceptor while refreshPromise is still the rejected promise
        // from this attempt -- it must not reuse it.
        refreshPromise = null;
        await auth.onAuthFailed();
        throw refreshError;
      }
      refreshPromise = null;
      request.headers = { ...request.headers, Authorization: `Bearer ${token}` };
      return apiClient.request(request);
    }

    if (request?.authRetry && error.response?.status === 401 && auth) {
      await auth.onAuthFailed();
    }

    if (error.response) {
      const body = error.response.data ?? {};
      reportPlanLimit(error.response.status, body);
      throw new ApiError(error.response.status, body);
    }
    throw error;
  },
);

export function unwrapList<T>(payload: unknown): T[] {
  if (Array.isArray(payload)) return payload as T[];
  if (payload && typeof payload === "object" && "results" in payload) {
    return ((payload as { results?: T[] }).results ?? []) as T[];
  }
  return [];
}
