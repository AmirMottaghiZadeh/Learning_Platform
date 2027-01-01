import { useQuery } from "@tanstack/react-query";
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, View } from "react-native";
import { TextInput } from "@/components/primitives/TextInput";
import Svg, { Path } from "react-native-svg";
import { aiLabApi, LAB_MODEL, LabAnswerBlock, LabCitation, LabConversation, LabConversationTurn, LabJob, ResourceKind } from "@/api/aiLab";
import { ApiError } from "@/api/client";
import { searchWalletApi } from "@/api/searchWallet";
import { ChromeButton, LangToggleButton } from "@/components/ScreenChrome";
import { ThemeToggleButton } from "@/components/ThemeToggleButton";
import { AppText } from "@/components/primitives/AppText";
import { useNavClearance } from "@/components/BottomNav";
import { LabTurn, useAiLab } from "@/store/aiLab";
import { useAuth } from "@/store/auth";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { useLang } from "@/i18n/LanguageProvider";
import { fontFamily } from "@/theme/fonts";
import { SearchFeedback } from "@/components/SearchFeedback";
import { SmartSearchWallet } from "@/components/SmartSearchWallet";
import { ReferenceMediaCards } from "@/components/ReferenceMediaCards";
import { referenceMediaId } from "@/api/referenceMedia";
import { Chevron } from "@/components/primitives/Chevron";
import { ReferenceAnswerSkeleton, ReferenceSearchLoading } from "@/components/ReferenceSearchLoading";
import { ReferenceAnswerText } from "@/components/ReferenceAnswerText";
import { SmartSearchThreads } from "@/components/SmartSearchThreads";
import { SubscriptionRequired } from "@/components/SubscriptionRequired";
import { isSubscriptionRequired } from "@/utils/subscription";
import { reportPlanLimitError } from "@/utils/planLimit";
import { useBackInterceptor } from "@/navigation/back";
import { answerFollowOffset } from "@/utils/referenceAnswer";
import { referenceFailure as failure } from "@/utils/referenceFailure";
import { cancelReferenceTiming, noteReferenceRender, startReferenceTiming } from "@/api/referenceTiming";
import { pickClinicalSearchSuggestions } from "@/data/clinicalSearchSuggestions";
import { radius as radii, spacing } from "@/theme/tokens";

// Remembers the reading position of each chat while the screen is unmounted
// for article navigation, so Back returns to the exact spot in the answer.
const answerScrollPositions = new Map<string, number>();

function savedTurn(turn: LabConversationTurn): LabTurn {
  const running = ["admitting", "queued", "running"].includes(turn.status);
  return { id: `thread:${turn.job_id}`, jobId: turn.job_id, question: turn.question, model: LAB_MODEL,
    status: running ? "running" : turn.status === "complete" && turn.result?.parts ? "complete" : "failed",
    stage: running ? turn.status : undefined, result: turn.result?.parts ? turn.result : undefined,
    error: turn.error };
}

const resourceNames: Record<ResourceKind, [string, string]> = {
  article: ["مقاله", "Article"], guideline: ["گایدلاین", "Guideline"],
  guideline_directory: ["فهرست گایدلاین‌های انجمن‌های علمی", "Society guideline links"],
  table: ["جدول", "Table"], image: ["تصویر", "Image"], algorithm: ["الگوریتم", "Algorithm"],
};

export function AiLabScreen() {
  const { colors } = useTheme();
  const { row, isFa, t } = useLang();
  const { navigate, goBack } = useNav();
  const scopeArticleId = useNav((s) => s.params.scopeArticleId) as string | undefined;
  const scopeArticleTitle = useNav((s) => s.params.scopeArticleTitle) as string | undefined;
  const scopeQuestion = useNav((s) => s.params.scopeQuestion) as string | undefined;
  const scopeRequestKey = useNav((s) => s.params.scopeRequestKey) as string | undefined;
  const scoped = !!scopeArticleId;
  const userId = useAuth((s) => s.user?.id ?? null);
  const state = useAiLab();
  const clearance = useNavClearance();
  const scroll = useRef<ScrollView>(null);
  const followResults = useRef(true);
  const [followingAnswer, setFollowingAnswer] = useState(true);
  const turnPositions = useRef<Record<string, number>>({});
  const answerPositions = useRef<Record<string, number>>({});
  const answerHeights = useRef<Record<string, number>>({});
  const viewport = useRef({ height: 0, y: 0 });
  const followFrame = useRef<number | null>(null);
  const autoScrollUntil = useRef(0);
  const sending = useRef(false);
  const [requestError, setRequestError] = useState("");
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [cancellingJob, setCancellingJob] = useState<string | null>(null);
  const [suggestions] = useState(() => pickClinicalSearchSuggestions());
  const questionInput = useRef<TextInput>(null);
  const [threadsOpen, setThreadsOpen] = useState(false);
  const [openingThread, setOpeningThread] = useState(false);
  const viewRequest = useRef(0);
  useEffect(() => () => { viewRequest.current++; }, [userId]);
  const lastVisible = useRef({ id: "" });
  const [recovering, setRecovering] = useState(true);
  const status = useQuery({ queryKey: ["ai-lab-status", userId], queryFn: aiLabApi.status, retry: false, staleTime: 0 });
  const credits=useQuery({queryKey:["ai-search-wallet",userId],queryFn:searchWalletApi.summary,enabled:userId!==null,retry:false,staleTime:10000});
  const creditBlocked=credits.data?.can_search===false;
  const turns = state.owner === userId ? state.turns : [];
  const conversationId = state.owner === userId ? state.conversationId : null;
  const active = turns.find((t) => t.status === "running");
  const scrollKey = `${userId ?? "anon"}:${turns[0]?.id ?? "new"}`;
  const pendingScroll = useRef<number | null>(null);
  const contentHeight = useRef(0);
  const restoredScrollKey = useRef<string | null>(null);
  const applyPendingScroll = useCallback(() => {
    const target = pendingScroll.current;
    if (target == null) return;
    if (contentHeight.current > 0 && contentHeight.current < target + viewport.current.height) return;
    pendingScroll.current = null;
    requestAnimationFrame(() => scroll.current?.scrollTo({ y: target, animated: false }));
  }, []);
  if (restoredScrollKey.current !== scrollKey) {
    restoredScrollKey.current = scrollKey;
    const saved = answerScrollPositions.get(scrollKey);
    pendingScroll.current = saved ?? null;
    if (saved !== undefined) followResults.current = false;
  }
  useEffect(() => {
    if (pendingScroll.current == null) return;
    setFollowingAnswer(false);
    const first = requestAnimationFrame(() => applyPendingScroll());
    const second = requestAnimationFrame(() => applyPendingScroll());
    const timer = setTimeout(() => {
      const target = pendingScroll.current;
      if (target != null) {
        pendingScroll.current = null;
        scroll.current?.scrollTo({ y: target, animated: false });
      }
    }, 400);
    return () => { cancelAnimationFrame(first); cancelAnimationFrame(second); clearTimeout(timer); };
  }, [scrollKey, applyPendingScroll]);
  useEffect(() => () => {
    if (pendingScroll.current == null && viewport.current.y > 0) {
      answerScrollPositions.set(scrollKey, viewport.current.y);
    }
  }, [scrollKey]);
  // When the visible search began, so the waiting state can show real elapsed
  // time instead of an indeterminate spinner for half a minute.
  const activeStarted = useRef<{ id: string; at: number } | null>(null);
  if (active && activeStarted.current?.id !== active.id) activeStarted.current = { id: active.id, at: Date.now() };
  const latest = turns[turns.length - 1];
  const latestRef = useRef(latest);
  latestRef.current = latest;
  const scheduleFollow = useCallback(() => {
    if (!followResults.current || followFrame.current !== null) return;
    followFrame.current = requestAnimationFrame(() => {
      followFrame.current = null;
      const turn = latestRef.current;
      if (!turn || !followResults.current || !viewport.current.height) return;
      const top = (turnPositions.current[turn.id] ?? 0) + (answerPositions.current[turn.id] ?? 0);
      const y = answerFollowOffset(top, answerHeights.current[turn.id] ?? 0, viewport.current.height);
      autoScrollUntil.current = Date.now() + 200;
      scroll.current?.scrollTo({ y, animated: false });
    });
  }, []);
  const pauseFollow = useCallback(() => {
    if (latestRef.current?.status !== "running") return;
    followResults.current = false;
    setFollowingAnswer(false);
  }, []);
  useEffect(() => () => { if (followFrame.current !== null) cancelAnimationFrame(followFrame.current); }, []);
  useEffect(() => {
    if (!latest) return;
    const previous = lastVisible.current;
    lastVisible.current = { id: latest.id };
    if (latest.status === "running" && previous.id !== latest.id) {
      followResults.current = true;
      setFollowingAnswer(true);
    }
    scheduleFollow();
  }, [latest?.id, latest?.status, latest?.answer_drafts, scheduleFollow]);
  useEffect(() => { if (useAiLab.getState().owner !== userId) useAiLab.getState().reset(userId); }, [userId]);
  useLayoutEffect(() => {
    if (!latest) return;
    let second = 0;
    const first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => noteReferenceRender(latest.id, {
        status: latest.status, titles: !!latest.findings?.some((finding) => finding.citation.title)
          || !!latest.result?.parts.some((part) => part.items.some((item) => item.title)),
        citation: !!latest.findings?.length || !!latest.result?.parts.some((part) => part.items.length > 0),
        answerComplete: !!latest.result?.parts.length && latest.result.parts.every((part) => part.status === "answered" && part.items.length > 0),
      }));
    });
    return () => { cancelAnimationFrame(first); if (second) cancelAnimationFrame(second); };
  }, [latest?.id, latest?.revision, latest?.status, latest?.result, latest?.findings, latest?.workflow]);
  const restore = useCallback(async () => {
    if (scoped) {
      // An article-scoped thread never restores the global AI lab job or a
      // global conversation; its questions stay inside the article's scope.
      const scopeState = useAiLab.getState();
      if (scopeState.owner === userId && scopeState.scopeArticleId === scopeArticleId) {
        if ((scopeArticleTitle ?? "") && scopeState.scopeArticleTitle !== (scopeArticleTitle ?? "")) {
          useAiLab.setState({ scopeArticleTitle: scopeArticleTitle ?? "" });
        }
        return null;
      }
      useAiLab.setState({
        owner: userId, turns: [], draft: "", conversationId: null,
        scopeArticleId: scopeArticleId ?? null, scopeArticleTitle: scopeArticleTitle ?? "",
        scopeRequestKey: null,
      });
      return null;
    }
    if (useAiLab.getState().scopeArticleId) useAiLab.getState().reset(userId);
    const attempt = viewRequest.current;
    const current = () => attempt === viewRequest.current && useAuth.getState().user?.id === userId
      && useAiLab.getState().owner === userId;
    const job = await aiLabApi.active();
    if (!job || job.model !== LAB_MODEL || !current()) return null;
    const threadId = job.conversation_id ?? null;
    const state = useAiLab.getState();
    if (state.turns.some((turn) => turn.jobId === job.job_id) && state.conversationId === threadId) return job;
    // Restore the job together with its own sibling turns, including after an
    // app restart or a lost admission response. Keep a newer terminal result.
    const detail = threadId ? await aiLabApi.conversation(threadId) : null;
    if (!current()) return null;
    const loaded = detail?.turns.map(savedTurn) ?? [];
    const index = loaded.findIndex((turn) => turn.jobId === job.job_id);
    const recovered: LabTurn = { ...job, id: `thread:${job.job_id}`, jobId: job.job_id };
    if (index < 0) loaded.push(recovered);
    else if (loaded[index].status === "running") loaded[index] = recovered;
    useAiLab.setState({ turns: loaded, conversationId: threadId, draft: "" });
    return job;
  }, [userId, scoped, scopeArticleId, scopeArticleTitle]);
  useEffect(() => {
    let stopped = false;
    setRecovering(true);
    void restore().catch(() => { /* The next send can retry recovery; no duplicate is admitted by the server. */ })
      .finally(() => { if (!stopped) setRecovering(false); });
    return () => { stopped = true; };
  }, [restore]);
  useEffect(() => {
    if (!active?.jobId) return;
    const controller = new AbortController();
    let sequence: number | undefined;
    let streaming = true;
    const current = () => !controller.signal.aborted && useAuth.getState().user?.id === userId && useAiLab.getState().owner === userId;
    const applyJob = (job: LabJob) => {
      useAiLab.getState().patch(active.id, job);
      if (job.status === "failed") reportPlanLimitError(job.error);
    };
    const follow = async () => {
      while (current()) {
        try {
          if (streaming) await aiLabApi.stream(active.jobId!, sequence, controller.signal, (event) => {
            if (!current()) return;
            if (event.type !== "snapshot" && sequence !== undefined && event.sequence <= sequence) return;
            sequence = event.sequence;
            const turn = useAiLab.getState().turns.find((t) => t.id === active.id);
            if (!turn) return;
            if (event.type === "snapshot" || event.type === "complete") applyJob(event.job);
            else if (event.type === "progress") useAiLab.getState().patch(active.id, { stage: event.stage });
            else if (event.type === "sources") {
              const findings = new Map((turn.findings ?? []).map((item) => [item.id, item]));
              for (const item of event.findings) findings.set(item.id, item);
              useAiLab.getState().patch(active.id, { findings: [...findings.values()] });
            } else if (event.type === "answer_block") {
              const key = String(event.part_index);
              const blocks = turn.answer_blocks_draft?.[key] ?? [];
              useAiLab.getState().patch(active.id, {
                answer_drafts: { ...turn.answer_drafts, [key]: "" },
                answer_blocks_draft: { ...turn.answer_blocks_draft,
                  [key]: [...blocks, { block: event.block, citations: event.citations }] },
              });
            } else if (event.type === "answer_delta" || event.type === "answer_reset") {
              const key = String(event.part_index);
              useAiLab.getState().patch(active.id, {
                answer_drafts: { ...turn.answer_drafts,
                  [key]: event.type === "answer_reset" ? "" : (turn.answer_drafts?.[key] ?? "") + event.text },
                ...(event.type === "answer_reset"
                  ? { answer_blocks_draft: { ...turn.answer_blocks_draft, [key]: [] } } : {}),
              });
            }
          });
          if (!current()) return;
          // Poll is also the recovery path when a stream ends without a final
          // event. It never resubmits the original, paid question.
          const response = await aiLabApi.result(active.jobId!);
          if (!current()) return;
          applyJob(response);
          if (response.status !== "running") return;
        } catch (error) {
          if (!current()) return;
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
            useAiLab.getState().patch(active.id, { status: "failed", error: { code: "EXPERIMENT_EXPIRED" } });
            return;
          }
          streaming = !(error instanceof ApiError && error.code === "STREAM_UNAVAILABLE");
          try {
            const response = await aiLabApi.result(active.jobId!);
            if (!current()) return;
            applyJob(response);
            if (response.status !== "running") return;
          } catch { /* Retry the same job after a temporary transport outage. */ }
        }
        await new Promise<void>((resolve) => {
          const done = () => { clearTimeout(timer); controller.signal.removeEventListener("abort", done); resolve(); };
          const timer = setTimeout(done, 1000);
          controller.signal.addEventListener("abort", done, { once: true });
        });
      }
    };
    void follow();
    return () => controller.abort();
  }, [active?.jobId, userId]);

  const send = async (question = state.draft) => {
    const q = question.trim();
    if (!q || active || openingThread || recovering || sending.current) return;
    if(creditBlocked){setRequestError(failure("AI_CREDIT_INSUFFICIENT", undefined, isFa));return;}
    sending.current = true; setRequestError(""); setSubscriptionRequired(false);
    const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    startReferenceTiming(id);
    useAiLab.setState((s) => ({ turns: [...s.turns, { id, question: q, model: LAB_MODEL, status: "running", stage: "starting" }], draft: "" }));
    try {
      const scopeArticle = useAiLab.getState().owner === userId ? useAiLab.getState().scopeArticleId : null;
      const job = await aiLabApi.ask(q, [], id, conversationId, scopeArticle);
      if (useAuth.getState().user?.id === userId && useAiLab.getState().owner === userId) {
        useAiLab.getState().patch(id, { jobId: job.job_id });
        // The first message of a new chat creates its thread; every later
        // message continues it, and the server reads that thread's history.
        if (job.conversation_id && !useAiLab.getState().conversationId) {
          useAiLab.setState({ conversationId: job.conversation_id });
        }
      }
    } catch (error) {
      if (!(error instanceof ApiError) || error.code === "AI_LAB_BUSY") {
        try {
          const previous = await restore();
          if (previous) {
            cancelReferenceTiming(id);
            useAiLab.setState((s) => ({ turns: s.turns.filter((t) => t.id !== id), draft: previous.question === q ? "" : q }));
            setRequestError(isFa ? "جست‌وجوی قبلی بازیابی شد؛ نتیجه در همین گفت‌وگو نمایش داده می‌شود." : "The previous search was recovered and will appear here.");
            return;
          }
        } catch { /* Keep the submitted question available for retry. */ }
      }
      if (useAiLab.getState().owner === userId) useAiLab.getState().patch(id, { status: "failed", error: { code: error instanceof ApiError ? error.code : "REQUEST_FAILED" } });
      if (isSubscriptionRequired(error)) {
        setSubscriptionRequired(true);
      } else {
        setRequestError(error instanceof ApiError && [402, 429].includes(error.status) ? failure(error.code, error.status, isFa)
          : isFa ? "ارسال سؤال انجام نشد؛ سؤال در گفت‌وگو باقی مانده است." : "Could not submit the question. You can retry it here.");
      }
    } finally { sending.current = false; }
  };

  // A question submitted from the article reader arrives as a parameter and
  // is sent once into its article-scoped thread (retries use the turn itself).
  useEffect(() => {
    if (!scoped || !scopeQuestion || !scopeRequestKey) return;
    if (state.scopeRequestKey === scopeRequestKey) return;
    if (useAiLab.getState().scopeArticleId !== scopeArticleId) return;
    if (recovering || openingThread || active || sending.current) return;
    if (!status.data?.enabled) return;
    if (scopeQuestion.trim().length < 3) return;
    useAiLab.setState({ scopeRequestKey });
    void send(scopeQuestion);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scoped, scopeQuestion, scopeRequestKey, scopeArticleId, state.scopeRequestKey,
      state.scopeArticleId, recovering, openingThread, active, status.data?.enabled]);

  const stopSearch = async () => {
    if (!active?.jobId || cancellingJob) return;
    setCancellingJob(active.jobId);
    try {
      await aiLabApi.cancel(active.jobId);
    } catch {
      setCancellingJob(null);
      setRequestError(isFa ? "توقف جست‌وجو انجام نشد؛ دوباره تلاش کنید." : "Could not stop the search. Try again.");
    }
  };
  useEffect(() => {
    if (!active) setCancellingJob(null);
  }, [active?.id]);

  const open = (citation: LabCitation) => {
    const { screen, params } = citation.target;
    if (screen === "uptodateArticle") {
      if (pendingScroll.current == null) answerScrollPositions.set(scrollKey, viewport.current.y);
      navigate("uptodateArticle", params);
    }
  };

  useBackInterceptor(threadsOpen, () => setThreadsOpen(false));

  const sectionName = (citation: LabCitation) => citation.section_path?.join(" › ") || citation.section;

  // A new chat starts with no thread: the server then creates one on the first
  // message, so nothing from the previous topic reaches the model.
  const startNewChat = () => {
    setThreadsOpen(false);
    if (recovering || sending.current || active) {
      setRequestError(isFa ? "جست‌وجوی در جریان تمام شود، بعد چت تازه باز کنید." : "Let the running search finish before starting a new chat.");
      return;
    }
    viewRequest.current++;
    setOpeningThread(false);
    setRequestError("");
    useAiLab.setState({ turns: [], draft: "", conversationId: null });
    followResults.current = true;
    setFollowingAnswer(true);
    scroll.current?.scrollTo({ y: 0, animated: false });
  };

  const openThread = async (conversation: LabConversation) => {
    setThreadsOpen(false);
    if (recovering || sending.current || active) {
      setRequestError(isFa ? "جست‌وجوی در جریان تمام شود، بعد گفت‌وگوی دیگری باز کنید." : "Let the running search finish before opening another chat.");
      return;
    }
    const attempt = ++viewRequest.current;
    const current = () => viewRequest.current === attempt && useAuth.getState().user?.id === userId;
    setOpeningThread(true);
    setRequestError("");
    try {
      const detail = await aiLabApi.conversation(conversation.id);
      if (!current()) return;
      useAiLab.setState({ turns: detail.turns.map(savedTurn), conversationId: detail.id, draft: "" });
      followResults.current = false;
      setFollowingAnswer(false);
      scroll.current?.scrollTo({ y: 0, animated: false });
    } catch {
      if (current()) setRequestError(isFa ? "این گفت‌وگو باز نشد؛ دوباره تلاش کنید." : "Could not open this chat. Try again.");
    } finally {
      if (current()) setOpeningThread(false);
    }
  };
  const citationExcerpt = (citation: LabCitation, limit = 150) => {
    const text = (citation.quote || citation.summary_fa || "").replace(/\s+/g, " ").trim();
    if (!text) return "";
    return text.length > limit ? `${text.slice(0, limit).trimEnd()}…` : text;
  };

  const sourceLink = (citation: LabCitation, number: number) => {
    const title = citation.title || sectionName(citation) || "UpToDate";
    return (
      <Pressable key={citation.source_id} testID="reference-inline-citation" accessibilityRole="link" onPress={() => open(citation)}
        hitSlop={{ top: 6, bottom: 6, left: 2, right: 2 }}
        accessibilityLabel={`${isFa ? "منبع" : "Source"} ${number} · ${citation.title}${sectionName(citation) ? ` · ${sectionName(citation)}` : ""}`}
        style={({ pressed }) => ({ minHeight: 34, maxWidth: "100%", paddingVertical: 5, paddingHorizontal: 8,
          flexDirection: row, alignItems: "center", gap: 8, borderRadius: 999,
          borderWidth: 1, borderColor: colors.border, backgroundColor: colors.cardBg, opacity: pressed ? 0.72 : 1 })}>
        <View style={{ minWidth: 22, height: 22, paddingHorizontal: 5, borderRadius: 11, alignItems: "center",
          justifyContent: "center", backgroundColor: colors.accent }}>
          <AppText size={10} weight="800" color={colors.onAccent} style={{ writingDirection: "ltr" }}>{number}</AppText>
        </View>
        <AppText size={11} color={colors.accent} weight="700" numberOfLines={1}
          style={{ flexShrink: 1, writingDirection: "ltr", textAlign: "left" }}>{title}</AppText>
        <AppText size={12} color={colors.accent} weight="700" style={{ writingDirection: "ltr" }}>↗</AppText>
      </Pressable>
    );
  };

  // One renderer for both streamed blocks and the final answer so the reader
  // sees the same cited cards while the answer is still being written.
  const answerBlockView = (block: LabAnswerBlock, linked: { citation: LabCitation; number: number }[], key: string | number) => {
    const trimmed = block.text_fa.trim();
    const isHeading = !block.source_ids.length && /^\*\*[^*\n]+\*\*:?\s*$/.test(trimmed);
    if (isHeading) {
      return <View key={key} style={{ marginTop: 8, paddingBottom: 2 }}>
        <ReferenceAnswerText text={trimmed} />
      </View>;
    }
    const links = linked.map(({ citation, number }) => sourceLink(citation, number));
    const excerpts = block.quotes?.length
      ? block.quotes
      : linked.slice(0, 2).map(({ citation }) => citationExcerpt(citation, 180)).filter(Boolean);
    return <View key={key} style={{ gap: 10, padding: spacing.md, borderRadius: 16,
      backgroundColor: colors.softBg, borderWidth: 1, borderColor: colors.border }}>
      <ReferenceAnswerText text={block.text_fa} />
      {excerpts.length ? <View testID="reference-answer-quotes" style={{ gap: 6, paddingVertical: 9, paddingHorizontal: 11,
        borderRadius: 10, backgroundColor: colors.leitnerActiveBg,
        ...(isFa ? { borderRightWidth: 3, borderRightColor: colors.accent2 }
          : { borderLeftWidth: 3, borderLeftColor: colors.accent2 }) }}>
        {excerpts.map((quote, quoteIndex) => (
          <AppText key={quoteIndex} size={11} muted selectable style={{ writingDirection: "ltr", textAlign: "left", lineHeight: 17 }}>“{quote}”</AppText>
        ))}
      </View> : null}
      {links.length ? <View style={{ flexDirection: row, flexWrap: "wrap", alignItems: "center", gap: 8 }}>
        {links}
      </View> : null}
    </View>;
  };

  return <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, backgroundColor: colors.appBg, paddingBottom: clearance }}>
    <SmartSearchThreads userId={userId} visible={threadsOpen} currentId={conversationId}
      onClose={() => setThreadsOpen(false)} onOpen={(conversation) => void openThread(conversation)} onNew={startNewChat} />
    <View style={{ backgroundColor: colors.cardBg, borderBottomWidth: 1, borderBottomColor: colors.border }}>
      <View style={{ paddingHorizontal: spacing.lg, paddingVertical: spacing.sm, flexDirection: row, alignItems: "center", gap: spacing.sm }}>
        <ChromeButton onPress={goBack} accessibilityLabel={isFa ? "بازگشت" : "Back"}><Chevron back color={colors.ink} /></ChromeButton>
        <AppText accessibilityRole="header" aria-level={1} weight="700" size={17} style={{ flex: 1 }}>{t("resourceLookupSmart")}</AppText>
        <ThemeToggleButton variant="soft" /><LangToggleButton />
      </View>
      {scoped ? <View style={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.sm }}>
        <View style={{ flexDirection: row, alignItems: "center", gap: 8, borderRadius: 12,
          backgroundColor: colors.softBg, borderWidth: 1, borderColor: colors.border,
          paddingHorizontal: 10, paddingVertical: 7 }}>
          <Svg width={15} height={15} viewBox="0 0 24 24" fill="none" stroke={colors.accent} strokeWidth={1.8}
            strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <Path d="M10.2 3.4 12.1 8.4 17.1 10.3 12.1 12.2 10.2 17.2 8.3 12.2 3.3 10.3 8.3 8.4Z" />
            <Path d="M18.2 2.8v3.4M16.5 4.5h3.4" />
          </Svg>
          <View style={{ flex: 1, minWidth: 0 }}>
            <AppText size={10} color={colors.accent} weight="700" numberOfLines={1}>{t("articleSmartSearchScope")}</AppText>
            <AppText size={12} color={colors.ink} weight="600" numberOfLines={1}
              style={{ writingDirection: "ltr", textAlign: "left" }}>
              {state.scopeArticleTitle || scopeArticleTitle || ""}
            </AppText>
          </View>
        </View>
      </View> : null}
      <View style={{ paddingHorizontal: spacing.lg }}>
        <SmartSearchWallet compact refreshKey={`${latest?.jobId ?? ""}:${latest?.status ?? ""}`} running={!!active} />
        <View style={{ flexDirection: row, flexWrap: "wrap", alignItems: "center", gap: spacing.md }}>
          {!scoped ? <Pressable testID="smart-search-threads-open" accessibilityRole="button" onPress={() => setThreadsOpen(true)}
            style={{ minHeight: 44, flexDirection: row, alignItems: "center", gap: spacing.sm }}>
            <Svg width={17} height={17} viewBox="0 0 24 24" fill="none" stroke={colors.accent} strokeWidth={1.7} aria-hidden>
              <Path d="M21 12a8 8 0 0 1-8 8H7l-4 3v-6.5A8 8 0 0 1 11 4h2a8 8 0 0 1 8 8Z" strokeLinecap="round" strokeLinejoin="round" />
            </Svg>
            <AppText size={13} color={colors.accent} weight="700">{isFa ? "گفت‌وگوها" : "Chats"}</AppText>
          </Pressable> : null}
          <Pressable testID="smart-search-new-chat" accessibilityRole="button" onPress={startNewChat}
            style={{ minHeight: 44, flexDirection: row, alignItems: "center", gap: spacing.sm }}>
            <Svg width={17} height={17} viewBox="0 0 24 24" fill="none" stroke={colors.accent} strokeWidth={1.7} aria-hidden>
              <Path d="M12 5v14M5 12h14" strokeLinecap="round" />
            </Svg>
            <AppText size={13} color={colors.accent} weight="700">{isFa ? "چت جدید" : "New chat"}</AppText>
          </Pressable>
        </View>
      </View>
    </View>
    <ScrollView ref={scroll} scrollEventThrottle={100}
      {...(Platform.OS === "web" ? { onWheel: pauseFollow } : {})}
      onScrollBeginDrag={pauseFollow}
      onLayout={({ nativeEvent }) => { viewport.current.height = nativeEvent.layout.height; scheduleFollow(); }}
      onScroll={({ nativeEvent }) => {
        const previousY = viewport.current.y;
        const nextY = nativeEvent.contentOffset.y;
        viewport.current.y = nextY;
        if (pendingScroll.current == null) answerScrollPositions.set(scrollKey, nextY);
        if (Date.now() > autoScrollUntil.current && nextY < previousY - 12) pauseFollow();
      }}
      onContentSizeChange={(_width, height) => {
        contentHeight.current = height;
        applyPendingScroll();
        if (latestRef.current?.status === "running") scheduleFollow();
      }} contentContainerStyle={{ width: "100%", maxWidth: 780, alignSelf: "center", padding: spacing.lg, gap: spacing.lg, flexGrow: 1 }}>
      {!turns.length ? <View style={{ gap: spacing.md, paddingTop: spacing.sm }}>
        <View style={{ gap: 8 }}>
          <AppText weight="700" size={22}>{isFa ? "پرسش شما، متن اصلی منبع" : "Your question, the original source"}</AppText>
          <AppText size={14} muted>{isFa ? "پرسش بالینی‌تان را بنویسید و پاسخ را کنار منبع بخوانید." : "Ask your clinical question and read the answer alongside its source."}</AppText>
        </View>
        <AppText size={13} muted>{isFa ? "پرسش‌های پیشنهادی" : "Suggested questions"}</AppText>
        <View style={{ backgroundColor: colors.cardBg, boxShadow: colors.cardShadow, borderRadius: radii.card, paddingHorizontal: spacing.lg }}>
        {suggestions.map((item, index) => <Pressable key={item.id} testID={`reference-suggestion-${item.id}`} accessibilityRole="button"
          accessibilityHint={isFa ? "فقط متن سؤال را وارد کادر می‌کند؛ برای ارسال، جست‌وجو را بزنید." : "Fills the question field. Press Search to submit."}
          onPress={() => { useAiLab.setState({ draft: isFa ? item.fa : item.en }); questionInput.current?.focus(); }}
          style={{ minHeight: 52, paddingVertical: 8, flexDirection: row, alignItems: "center", gap: 10,
            borderBottomWidth: index < suggestions.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
          <AppText size={14} style={{ flex: 1 }}>{isFa ? item.fa : item.en}</AppText>
          <Svg width={17} height={17} viewBox="0 0 24 24" fill="none" stroke={colors.muted} strokeWidth={1.7} accessibilityElementsHidden>
            <Path d={isFa ? "M20 12H4m6-6-6 6 6 6" : "M4 12h16m-6-6 6 6-6 6"} strokeLinecap="round" strokeLinejoin="round" />
          </Svg>
        </Pressable>)}
        </View>
        <AppText size={12} muted>{isFa ? "با انتخاب پیشنهاد، فقط کادر سؤال پر می‌شود." : "Selecting a suggestion only fills the question field."}</AppText>
      </View> : null}
      {status.isError ? (isSubscriptionRequired(status.error) ? <SubscriptionRequired /> : <AppText size={13} muted>{isFa ? "دریافت وضعیت سرچ هوشمند ممکن نشد. " : "Could not check search availability. "}<AppText color={colors.accent} onPress={() => void status.refetch()}>{isFa ? "تلاش دوباره" : "Retry"}</AppText></AppText>) : null}
      {status.data && !status.data.enabled ? <AppText size={14} muted>{failure("AI_LAB_DISABLED", undefined, isFa)}</AppText> : null}
      {turns.map((turn) => {
        const draft = Object.values(turn.answer_drafts ?? {}).join("\n\n");
        const draftBlocks = Object.values(turn.answer_blocks_draft ?? {}).flat();
        const draftCitations = new Map<string, LabCitation>();
        for (const entry of draftBlocks) {
          for (const citation of entry.citations) {
            if (!draftCitations.has(citation.source_id)) draftCitations.set(citation.source_id, citation);
          }
        }
        const draftNumbers = new Map<string, number>();
        let draftNumber = 0;
        for (const entry of draftBlocks) {
          for (const sourceId of entry.block.source_ids) {
            if (!draftNumbers.has(sourceId)) draftNumbers.set(sourceId, ++draftNumber);
          }
        }
        const citations = turn.result?.parts.flatMap((part) => [
          ...part.items,
          ...(part.related_items ?? []).filter((item) => item.media?.length),
          // Checked original paragraphs the writer did not cite stay visible as
          // sources: an article that was read must not disappear because one
          // sentence failed the automatic check.
          ...(part.related_items ?? []).filter((item) => !item.media?.length).slice(0, 12),
        ])
          ?? (turn.status === "running" ? (turn.findings ?? []).map((finding) => finding.citation) : []);
        const resourcesOnly = !!turn.result?.parts.length && turn.result.parts.every((p) => p.result_type === "resources");
        const mediaOnly = resourcesOnly && turn.result!.parts.every((p) =>
          p.status === "answered" && p.items.length > 0 && p.items.every((item) => item.media?.length));
        const articles = new Map<string, LabCitation>();
        for (const citation of citations) {
          if (citation.resource_kind && turn.status === "complete") continue;
          const articleId = String(citation.target.params.id);
          if (!articles.has(articleId)) articles.set(articleId, citation);
        }
        const hasSources = articles.size > 0;
        const mediaSources = new Map<string, { item: NonNullable<LabCitation["media"]>[number]; citation: LabCitation }>();
        for (const citation of citations) {
          for (const item of citation.media ?? []) {
            const id = referenceMediaId(item);
            if (!mediaSources.has(id)) mediaSources.set(id, { item, citation });
          }
        }
        return <View testID={turn.status === "complete" ? "reference-final-answer" : "reference-pending-answer"} key={turn.id} onLayout={(event) => { turnPositions.current[turn.id] = event.nativeEvent.layout.y; scheduleFollow(); }} style={{ gap: 12 }}>
        <View style={{backgroundColor:colors.leitnerActiveBg,borderRadius:14,padding:12,maxWidth:"92%",alignSelf:isFa ? "flex-end" : "flex-start"}}><AppText color={colors.ink} weight="500" size={15}>{turn.question}</AppText></View>
        {mediaSources.size ? <View testID="reference-primary-media" style={{padding:16,borderRadius:18,backgroundColor:colors.cardBg}}>
          <ReferenceMediaCards items={[...mediaSources.values()].map(({ item }) => item)} onOpenSource={(item) => {
            const source = mediaSources.get(referenceMediaId(item));
            if (source) open(source.citation);
          }} />
        </View> : null}
        {!mediaOnly ? <View testID="reference-answer-summary" onLayout={(event) => {
          answerPositions.current[turn.id] = event.nativeEvent.layout.y;
          answerHeights.current[turn.id] = event.nativeEvent.layout.height;
          scheduleFollow();
        }}
          style={{ backgroundColor: colors.cardBg, boxShadow: colors.cardShadow, borderRadius: radii.card, padding: spacing.lg, gap: 14 }}>
          <AppText weight="700" size={15}>{resourcesOnly ? (isFa ? "منابع درخواستی" : "Requested resources") : (isFa ? "پاسخ فارسی" : "Answer in Persian")}</AppText>
          {turn.status === "running" && !draft && !draftBlocks.length ? <ReferenceAnswerSkeleton /> : null}
          {turn.status === "running" && (draftBlocks.length > 0 || draft) ? <View style={{ gap: 10 }}>
            {draftBlocks.length > 0 ? <AppText size={12} muted>{isFa ? "پاسخ در حال تکمیل" : "Answer in progress"}</AppText> : null}
            {draftBlocks.map((entry, index) => answerBlockView(
              entry.block,
              [...new Set(entry.block.source_ids)].map((sourceId) => {
                const citation = draftCitations.get(sourceId);
                return citation ? { citation, number: draftNumbers.get(sourceId) ?? 0 } : null;
              }).filter(Boolean) as { citation: LabCitation; number: number }[],
              `draft-${index}`))}
            {draft ? <View style={{ gap: 6 }}>
              {!draftBlocks.length ? <AppText size={12} muted>{isFa ? "پیش‌نویس در حال بررسی" : "Draft under review"}</AppText> : null}
              <ReferenceAnswerText text={draft} testID="reference-answer-draft" />
            </View> : null}
          </View> : null}
          {turn.status === "failed" ? <AppText size={14} color={colors.denyLabel}>{failure(turn.error?.code, turn.error?.provider_status, isFa)}</AppText> : null}
          {turn.result?.parts.length === 0 ? <AppText size={14} muted>{isFa ? "در محدودهٔ منابع انتخاب‌شده پاسخی پیدا نشد." : "No answer was found in the selected references."}</AppText> : null}
          {turn.result?.parts.map((part, i) => {
            if (part.result_type === "resources") return <View key={i} testID="reference-resource-results" style={{ gap: 8 }}>
              {part.items.filter((item) => !item.media?.length).map((item) =>
                <Pressable key={item.source_id} accessibilityRole="link" onPress={() => open(item)}
                  style={({ pressed }) => ({ flexDirection: row, alignItems: "center", gap: 12, minHeight: 48,
                    padding: spacing.md, borderRadius: radii.card, backgroundColor: colors.softBg, opacity: pressed ? 0.75 : 1 })}>
                  <View style={{ flex: 1, gap: 4 }}>
                    <AppText size={12} color={colors.accent}>{resourceNames[item.resource_kind ?? "article"][isFa ? 0 : 1]} · UpToDate</AppText>
                    <AppText weight="700" size={14} style={{ writingDirection: "ltr", textAlign: "left" }}>{item.section || item.title}</AppText>
                    {item.section ? <AppText size={12} muted style={{ writingDirection: "ltr" }}>{item.title}</AppText> : null}
                  </View>
                  <Chevron />
                </Pressable>)}
              {part.missing_resources?.map((missing, index) => {
                const label = resourceNames[missing.kind][isFa ? 0 : 1];
                return <AppText key={index} size={13} muted>{missing.query
                  ? isFa ? `${label} مرتبط با «${missing.query}» در منابع بررسی‌شده پیدا نشد.` : `No matching ${label.toLowerCase()} for “${missing.query}” was found in the searched references.`
                  : isFa ? `موضوع ${label} موردنظر را مشخص کنید.` : `Specify the topic of the requested ${label.toLowerCase()}.`}</AppText>;
              })}
            </View>;
            const summary = part.overview_fa || [...new Set(part.items.map((item) => item.summary_fa))].join("\n\n");
            return <View key={i} style={{ gap: 10 }}>
              {turn.result!.parts.length > 1 ? <AppText weight="700" size={14}>{part.question_fa}</AppText> : null}
              {part.answer_blocks?.length ? <View testID="reference-answer-text" style={{ gap: 10 }}>
                {part.answer_blocks.map((block, index) => {
                  const linked = [...new Set(block.source_ids)]
                    .map((sourceId) => {
                      const position = part.items.findIndex(({ source_id }) => source_id === sourceId);
                      return position < 0 ? null : { citation: part.items[position], number: position + 1 };
                    })
                    .filter(Boolean) as { citation: LabCitation; number: number }[];
                  return answerBlockView(block, linked, index);
                })}
              </View> : summary ? <View style={{ gap: 8 }}>
                <ReferenceAnswerText testID="reference-answer-text" text={summary} />
                <View style={{ flexDirection: row, flexWrap: "wrap", alignItems: "center", gap: 8 }}>
                  {part.items.map((item, index) => sourceLink(item, index + 1))}
                </View>
              </View> : null}
              {part.retrieval?.limited && !part.retrieval.early_stopped ? <AppText size={12} muted>{isFa ? "پوشش منابع در این جست‌وجو کامل نیست." : "This search covered a limited set of references."}</AppText> : null}
              {part.status === "partial" ? <AppText size={13} muted>{part.clarification_fa || (isFa ? "منابع فقط بخشی از سؤال را پوشش می‌دهند." : "The sources cover only part of the question.")}</AppText> : null}
              {part.status === "needs_clarification" ? <AppText size={14}>{part.clarification_fa}</AppText> : null}
              {part.status === "not_found" ? <AppText size={14} muted>{isFa ? part.clarification_fa || "متن کافی برای پاسخ مستند پیدا نشد." : "There was insufficient evidence for a sourced answer."}</AppText> : null}
            </View>;
          })}
        </View> : null}
        {hasSources ? <View testID="reference-source-results" style={{ gap: 12 }}>
          <AppText weight="800" size={13}>{isFa ? turn.status === "running" ? "منابع در حال بررسی" : "منابع اصلی" : turn.status === "running" ? "Sources under review" : "Sources"}</AppText>
          <View style={{ borderRadius: radii.card, backgroundColor: colors.cardBg }}>
            {[...articles.values()].map((citation, index) => (
              <Pressable key={String(citation.target.params.id)} testID="reference-source" accessibilityRole="button" onPress={() => open(citation)}
                style={({ pressed }) => ({
                  flexDirection: row, alignItems: "center", gap: 12, minHeight: 60, padding: spacing.md,
                  borderTopWidth: index ? 1 : 0, borderTopColor: colors.border, opacity: pressed ? 0.75 : 1,
                })}>
                <View style={{ flex: 1, gap: 3 }}>
                  <AppText size={13} color={colors.accent} style={{ writingDirection: "ltr", textAlign: "left" }}>
                    {citation.section ? `UpToDate · ${citation.section}` : "UpToDate"}
                  </AppText>
                  <AppText weight="700" size={14} style={{ writingDirection: "ltr", textAlign: "left" }}>{citation.title}</AppText>
                </View>
                <Chevron />
              </Pressable>
            ))}
          </View>
        </View> : null}
        {turn.status === "complete" && turn.result && turn.jobId ? <SearchFeedback jobId={turn.jobId} available={!!turn.feedback_available} /> : null}
        {turn.status === "running" && turn.findings_limited ? <AppText size={12} muted>{isFa ? "بررسی منابع ادامه دارد. نتیجهٔ نهایی پس از تکمیل جست‌وجو نمایش داده می‌شود." : "Review is continuing. Final results will appear when the search is complete."}</AppText> : null}
        {turn.result?.warnings.length ? <AppText muted size={12}>{isFa ? "برخی منابع یا توضیح‌ها قابل تأیید نبودند." : "Some passages or explanations could not be verified."}</AppText> : null}
        {turn.status === "failed" ? <Pressable disabled={!!active} onPress={() => void send(turn.question)} style={{ minHeight: 44, justifyContent: "center" }}><AppText size={13} muted>{isFa ? "تلاش دوباره" : "Retry"}</AppText></Pressable> : null}
      </View>; })}
    </ScrollView>
    {active && !followingAnswer ? <Pressable testID="reference-follow-answer" accessibilityRole="button"
      onPress={() => { followResults.current = true; setFollowingAnswer(true); scheduleFollow(); }}
      style={{ minHeight: 44, paddingHorizontal: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.cardBg }}>
      <AppText size={13} weight="700" color={colors.accent}>{isFa ? "دنبال‌کردن پاسخ" : "Follow the answer"}</AppText>
    </Pressable> : null}
    {subscriptionRequired ? <View style={{ paddingHorizontal: 20 }}><SubscriptionRequired /></View> : null}
    {requestError ? <AppText size={12} color={colors.denyLabel} style={{ paddingHorizontal: 20 }}>{requestError}</AppText> : null}
    {openingThread ? <AppText accessibilityLiveRegion="polite" size={13} muted style={{ paddingHorizontal: 16 }}>{isFa ? "در حال باز کردن گفت‌وگو…" : "Opening chat…"}</AppText> : null}
    {recovering ? <AppText size={13} muted style={{ paddingHorizontal: 16 }}>{isFa ? "بررسی درخواست قبلی…" : "Recovering the previous search…"}</AppText> : null}
    {active ? <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between", gap: spacing.sm,
      paddingHorizontal: spacing.lg, backgroundColor: colors.cardBg, borderTopWidth: 1, borderTopColor: colors.border }}>
      <View style={{ flex: 1 }}><ReferenceSearchLoading hasResults={!!active.findings?.length} stage={active.stage}
        startedAt={activeStarted.current?.id === active.id ? activeStarted.current.at : undefined} /></View>
      {active.jobId && active.cancellable ? <Pressable accessibilityRole="button" disabled={!!cancellingJob}
        onPress={() => void stopSearch()} style={{ minHeight: 44, paddingHorizontal: 4, justifyContent: "center" }}>
        <AppText size={13} color={colors.denyLabel}>{cancellingJob ? (isFa ? "در حال توقف…" : "Stopping…") : (isFa ? "توقف جست‌وجو" : "Stop search")}</AppText>
      </Pressable> : null}
    </View> : null}
    <View style={{ paddingHorizontal: 16, paddingVertical: 8, gap: 8, flexDirection: row, alignItems: "flex-end", backgroundColor: colors.cardBg, borderTopWidth: 1, borderTopColor: colors.border }}>
      <TextInput ref={questionInput} testID="reference-question" value={state.draft} onChangeText={(draft) => useAiLab.setState({ draft })} multiline editable={!active && !openingThread}
        accessibilityLabel={isFa ? "پرسش برای سرچ هوشمند" : "Question for smart search"} placeholder={isFa ? "سؤال خود را بنویسید…" : "Write your question…"} placeholderTextColor={colors.muted}
        style={{ flex: 1, minHeight: 48, maxHeight: 120, padding: 12, borderRadius: radii.input, backgroundColor: colors.softBg,
          fontFamily: fontFamily("500"), fontSize: 14, color: colors.ink, textAlign: isFa ? "right" : "left" }} />
      <Pressable testID="reference-send" accessibilityRole="button" onPress={() => void send()} disabled={openingThread || recovering || !!active || creditBlocked || credits.isLoading || !status.data?.enabled || !state.draft.trim()}
        style={{ minHeight: 48, width: 48, alignItems: "center", justifyContent: "center", borderRadius: radii.btn, backgroundColor: colors.accent,
          opacity: openingThread || recovering || active || creditBlocked || credits.isLoading || !status.data?.enabled || !state.draft.trim() ? 0.5 : 1 }}
        accessibilityLabel={isFa ? "جست‌وجو" : "Search"}>
        {active ? <AppText color={colors.onAccent}>…</AppText> : <Svg width={20} height={20} viewBox="0 0 24 24" fill="none" stroke={colors.onAccent} strokeWidth={1.7} accessibilityElementsHidden><Path d={isFa ? "m21 11-18-8 8 18 2-8 8-2zM13 13 3 3" : "m3 11 18-8-8 18-2-8-8-2zM11 13l10-10"} strokeLinecap="round" strokeLinejoin="round" /></Svg>}
      </Pressable>
    </View>
  </KeyboardAvoidingView>;
}
