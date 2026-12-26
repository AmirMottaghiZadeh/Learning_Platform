import { ApiError } from "@/api/client";

/** The server says the learner's plan does not include this feature (or it expired). */
export function isSubscriptionRequired(error: unknown): boolean {
  return error instanceof ApiError && error.status === 402 && error.code === "PREMIUM_REQUIRED";
}

/** The learner has the feature but exhausted this period's allowance. */
export function isQuotaExceeded(error: unknown): boolean {
  return error instanceof ApiError && error.status === 402 && error.code === "QUOTA_EXCEEDED";
}
