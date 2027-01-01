import { create } from "zustand";
import type { LabJob, LabModel } from "@/api/aiLab";
import { useAuth } from "@/store/auth";

export type LabTurn = LabJob & { id: string; question: string; model: LabModel; jobId?: string };

/** Memory only, account scoped. Never persist prompts or model responses to disk. */
export const useAiLab = create<{
  owner: number | null; turns: LabTurn[]; draft: string;
  conversationId: string | null;
  /** Set when this thread is a smart search opened from a clinical article:
   *  every question in it is answered from that article's topic scope. */
  scopeArticleId: string | null; scopeArticleTitle: string;
  /** The article-reader request already submitted for this scoped thread. */
  scopeRequestKey: string | null;
  reset: (owner: number | null) => void;
  patch: (id: string, values: Partial<LabTurn>) => void;
}>((set) => ({
  owner: null, turns: [], draft: "", conversationId: null,
  scopeArticleId: null, scopeArticleTitle: "", scopeRequestKey: null,
  reset: (owner) => set({ owner, turns: [], draft: "", conversationId: null,
    scopeArticleId: null, scopeArticleTitle: "", scopeRequestKey: null }),
  patch: (id, values) => set((s) => ({ turns: s.turns.map((t) => t.id === id ? { ...t, ...values } : t) })),
}));

useAuth.subscribe((state, previous) => {
  if (state.status === "signedOut" || state.user?.id !== previous.user?.id) {
    useAiLab.getState().reset(state.status === "signedOut" ? null : state.user?.id ?? null);
  }
});