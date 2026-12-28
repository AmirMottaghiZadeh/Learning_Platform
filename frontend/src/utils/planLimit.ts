import { create } from "zustand";

/** A plan-limit answer from the API (HTTP 402). `quota` means the period's
 * allowance is used up; `premium` means the current plan does not include the
 * feature at all (or the subscription has ended). */
export type PlanLimitKind = "quota" | "premium";

export type PlanLimitNotice = {
  kind: PlanLimitKind;
  feature: string;
  featureNameFa: string;
  featureNameEn: string;
  unitFa: string;
  limit: number | null;
  used: number | null;
  period: string;
  subscriptionActive: boolean;
};

type PlanLimitState = {
  notice: PlanLimitNotice | null;
  show: (notice: PlanLimitNotice) => void;
  dismiss: () => void;
};

const sameNotice = (a: PlanLimitNotice, b: PlanLimitNotice) =>
  a.kind === b.kind &&
  a.feature === b.feature &&
  a.limit === b.limit &&
  a.used === b.used &&
  a.period === b.period &&
  a.subscriptionActive === b.subscriptionActive;

export const usePlanLimit = create<PlanLimitState>((set, get) => ({
  notice: null,
  show: (notice) => {
    // A screen load can fire several requests at once; show one box for the
    // same wall instead of restacking it for every request.
    const current = get().notice;
    if (current && sameNotice(current, notice)) return;
    set({ notice });
  },
  dismiss: () => set({ notice: null }),
}));

const text = (value: unknown): string => (typeof value === "string" ? value : value == null ? "" : String(value));
const integer = (value: unknown): number | null => {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? Math.trunc(number) : null;
};
const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];

/** Features whose 402 never opens the global plan-limit box. Statistics and
 * study planning are called from the home screen and profile on every app
 * open; the warning there was noise for learners who only use the free
 * parts, while their own screens still show the subscription notice. */
const SILENT_FEATURES = new Set(["stats"]);

export function reportPlanLimitError(error: { code?: string; details?: unknown } | null | undefined): void {
  if (!error) return;
  reportPlanLimit(402, { code: error.code, details: error.details });
}

/** Read a failed API body; a 402 with QUOTA_EXCEEDED or PREMIUM_REQUIRED opens
 * the global plan-limit box. Every API transport calls this, so any option
 * that hits a limit gets the same explanation without per-screen wiring. */
export function reportPlanLimit(status: number, body: unknown): void {
  if (status !== 402 || !body || typeof body !== "object") return;
  const payload = body as { code?: unknown; details?: unknown };
  const code = text(payload.code);
  if (code !== "QUOTA_EXCEEDED" && code !== "PREMIUM_REQUIRED") return;
  const raw = payload.details && typeof payload.details === "object" ? (payload.details as Record<string, unknown>) : {};
  const names = strings(raw.features);
  const feature = text(raw.feature) || names[0] || "";
  if (SILENT_FEATURES.has(feature)) return;
  usePlanLimit.getState().show({
    kind: code === "QUOTA_EXCEEDED" ? "quota" : "premium",
    feature,
    featureNameFa: text(raw.feature_name_fa),
    featureNameEn: text(raw.feature_name_en),
    unitFa: text(raw.unit_fa),
    limit: integer(raw.limit),
    used: integer(raw.used),
    period: text(raw.period),
    subscriptionActive: raw.subscription_active === true,
  });
}
