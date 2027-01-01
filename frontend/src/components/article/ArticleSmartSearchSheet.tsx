import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Animated,
  Easing,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
  useWindowDimensions,
} from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import Svg, { Path } from "react-native-svg";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { aiLabApi, LAB_MODEL, LabAnswerBlock, LabCitation, LabJob } from "@/api/aiLab";
import { ApiError } from "@/api/client";
import { AppText } from "@/components/primitives/AppText";
import { TextInput } from "@/components/primitives/TextInput";
import { ReferenceAnswerText } from "@/components/ReferenceAnswerText";
import { ReferenceAnswerSkeleton } from "@/components/ReferenceSearchLoading";
import { SearchFeedback } from "@/components/SearchFeedback";
import { SmartSearchWallet } from "@/components/SmartSearchWallet";
import { SubscriptionRequired } from "@/components/SubscriptionRequired";
import { pickClinicalSearchSuggestions } from "@/data/clinicalSearchSuggestions";
import { useLang } from "@/i18n/LanguageProvider";
import { useTheme } from "@/theme/ThemeProvider";
import { fontFamily } from "@/theme/fonts";
import { radius as radii } from "@/theme/tokens";
import { referenceFailure as failure } from "@/utils/referenceFailure";
import { reportPlanLimitError } from "@/utils/planLimit";
import { isSubscriptionRequired } from "@/utils/subscription";
import { useReducedMotion } from "@/utils/useReducedMotion";

type SheetTurn = LabJob & { id: string; question: string; jobId?: string };

const SPARKLE = "M12 3.2c.6 5 3.8 8.2 8.8 8.8-5 .6-8.2 3.8-8.8 8.8-.6-5-3.8-8.2-8.8-8.8 5-.6 8.2-3.8 8.8-8.8Z";

function SparkleIcon({ size, color }: { size: number; color: string }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={1.7}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <Path d={SPARKLE} />
    </Svg>
  );
}

/** A sparkle inside a rounded-square frame with a breathing ring: the AI mark. */
function PulseSparkle({ size, color, ringColor }: { size: number; color: string; ringColor: string }) {
  const pulse = useRef(new Animated.Value(0)).current;
  const reduced = useReducedMotion();
  useEffect(() => {
    if (reduced) { pulse.setValue(0.5); return; }
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(pulse, { toValue: 1, duration: 1400, easing: Easing.inOut(Easing.quad), useNativeDriver: Platform.OS !== "web" }),
      Animated.timing(pulse, { toValue: 0, duration: 1400, easing: Easing.inOut(Easing.quad), useNativeDriver: Platform.OS !== "web" }),
    ]));
    loop.start();
    return () => { loop.stop(); pulse.stopAnimation(); };
  }, [pulse, reduced]);
  const ringOpacity = pulse.interpolate({ inputRange: [0, 1], outputRange: reduced ? [0.35, 0.35] : [0.12, 0.55] });
  const ringScale = pulse.interpolate({ inputRange: [0, 1], outputRange: reduced ? [1, 1] : [0.94, 1.08] });
  const iconOpacity = pulse.interpolate({ inputRange: [0, 1], outputRange: reduced ? [1, 1] : [0.84, 1] });
  const iconSize = Math.max(14, Math.round(size * 0.56));
  return (
    <View style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}>
      <Animated.View pointerEvents="none" style={{
        position: "absolute", top: -4, left: -4, right: -4, bottom: -4, borderRadius: 18,
        borderWidth: 1.5, borderColor: ringColor, opacity: ringOpacity, transform: [{ scale: ringScale }],
      }} />
      <Animated.View style={{ opacity: iconOpacity }}>
        <SparkleIcon size={iconSize} color={color} />
      </Animated.View>
    </View>
  );
}

/** The article's AI sub-window: slides down from the top over the reader.
 *  Everything is answered inside the article's pinned topic scope. */
export function ArticleSmartSearchSheet({
  visible,
  articleId,
  articleTitle,
  onClose,
  onOpenCitation,
}: {
  visible: boolean;
  articleId: string;
  articleTitle: string;
  onClose: () => void;
  onOpenCitation: (citation: LabCitation) => void;
}) {
  const { colors } = useTheme();
  const { row, isFa, t } = useLang();
  const insets = useSafeAreaInsets();
  const { height: screenHeight } = useWindowDimensions();
  const [mounted, setMounted] = useState(visible);
  const slide = useRef(new Animated.Value(visible ? 1 : 0)).current;

  useEffect(() => {
    if (visible) {
      setMounted(true);
      Animated.timing(slide, { toValue: 1, duration: 300, easing: Easing.out(Easing.cubic), useNativeDriver: Platform.OS !== "web" }).start();
    } else if (mounted) {
      Animated.timing(slide, { toValue: 0, duration: 220, easing: Easing.in(Easing.cubic), useNativeDriver: Platform.OS !== "web" })
        .start(({ finished }) => { if (finished) setMounted(false); });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible]);
  const translateY = slide.interpolate({ inputRange: [0, 1], outputRange: [-(screenHeight || 800), 0] });

  const [turns, setTurns] = useState<SheetTurn[]>([]);
  const [draft, setDraft] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [requestError, setRequestError] = useState("");
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [focused, setFocused] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const sending = useRef(false);
  const inputRef = useRef<TextInput>(null);
  const scroll = useRef<ScrollView>(null);
  const suggestions = useMemo(() => pickClinicalSearchSuggestions(3), []);
  const active = turns.find((turn) => turn.status === "running");

  useEffect(() => {
    setTurns([]); setDraft(""); setConversationId(null); setRequestError(""); setSubscriptionRequired(false);
  }, [articleId]);
  useEffect(() => { if (!active) setCancelling(false); }, [active?.id]);

  const updateTurn = useCallback((id: string, updater: (turn: SheetTurn) => SheetTurn) => {
    setTurns((previous) => previous.map((turn) => turn.id === id ? updater(turn) : turn));
  }, []);

  useEffect(() => {
    if (!active?.jobId) return;
    const jobId = active.jobId;
    const turnId = active.id;
    const controller = new AbortController();
    let sequence: number | undefined;
    let streaming = true;
    const applyJob = (job: LabJob) => {
      updateTurn(turnId, (turn) => ({ ...turn, ...job }));
      if (job.status === "failed") reportPlanLimitError(job.error);
    };
    const follow = async () => {
      while (!controller.signal.aborted) {
        try {
          if (streaming) await aiLabApi.stream(jobId, sequence, controller.signal, (event) => {
            if (controller.signal.aborted) return;
            if (event.type !== "snapshot" && sequence !== undefined && event.sequence <= sequence) return;
            sequence = event.sequence;
            if (event.type === "snapshot" || event.type === "complete") applyJob(event.job);
            else if (event.type === "progress") updateTurn(turnId, (turn) => ({ ...turn, stage: event.stage }));
            else if (event.type === "sources") {
              updateTurn(turnId, (turn) => {
                const findings = new Map((turn.findings ?? []).map((item) => [item.id, item]));
                for (const item of event.findings) findings.set(item.id, item);
                return { ...turn, findings: [...findings.values()] };
              });
            } else if (event.type === "answer_block") {
              updateTurn(turnId, (turn) => {
                const key = String(event.part_index);
                const blocks = turn.answer_blocks_draft?.[key] ?? [];
                return { ...turn,
                  answer_drafts: { ...turn.answer_drafts, [key]: "" },
                  answer_blocks_draft: { ...turn.answer_blocks_draft,
                    [key]: [...blocks, { block: event.block, citations: event.citations }] } };
              });
            } else if (event.type === "answer_delta" || event.type === "answer_reset") {
              updateTurn(turnId, (turn) => {
                const key = String(event.part_index);
                return { ...turn,
                  answer_drafts: { ...turn.answer_drafts,
                    [key]: event.type === "answer_reset" ? "" : (turn.answer_drafts?.[key] ?? "") + event.text },
                  ...(event.type === "answer_reset"
                    ? { answer_blocks_draft: { ...turn.answer_blocks_draft, [key]: [] } } : {}) };
              });
            }
          });
          if (controller.signal.aborted) return;
          const response = await aiLabApi.result(jobId);
          if (controller.signal.aborted) return;
          applyJob(response);
          if (response.status !== "running") return;
        } catch (error) {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
            updateTurn(turnId, (turn) => ({ ...turn, status: "failed", error: { code: "EXPERIMENT_EXPIRED" } }));
            return;
          }
          streaming = !(error instanceof ApiError && error.code === "STREAM_UNAVAILABLE");
          try {
            const response = await aiLabApi.result(jobId);
            if (controller.signal.aborted) return;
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
  }, [active?.jobId, active?.id, updateTurn]);

  const scrollToEnd = () => {
    requestAnimationFrame(() => scroll.current?.scrollToEnd({ animated: true }));
  };

  const send = async (question = draft) => {
    const q = question.trim();
    if (q.length < 3 || active || sending.current) return;
    sending.current = true;
    setRequestError(""); setSubscriptionRequired(false);
    const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    setTurns((previous) => [...previous, { id, question: q, model: LAB_MODEL, status: "running", stage: "starting" }]);
    setDraft("");
    scrollToEnd();
    try {
      const job = await aiLabApi.ask(q, [], id, conversationId, articleId);
      updateTurn(id, (turn) => ({ ...turn, jobId: job.job_id }));
      if (job.conversation_id && !conversationId) setConversationId(job.conversation_id);
    } catch (error) {
      updateTurn(id, (turn) => ({ ...turn, status: "failed",
        error: { code: error instanceof ApiError ? error.code : "REQUEST_FAILED" } }));
      if (isSubscriptionRequired(error)) setSubscriptionRequired(true);
      else setRequestError(error instanceof ApiError && [402, 429].includes(error.status)
        ? failure(error.code, error.status, isFa)
        : isFa ? "ارسال سؤال انجام نشد؛ دوباره تلاش کنید." : "Could not submit the question. Try again.");
    } finally {
      sending.current = false;
      scrollToEnd();
    }
  };

  const stopSearch = async () => {
    if (!active?.jobId || cancelling) return;
    setCancelling(true);
    try { await aiLabApi.cancel(active.jobId); }
    catch {
      setCancelling(false);
      setRequestError(isFa ? "توقف جست‌وجو انجام نشد؛ دوباره تلاش کنید." : "Could not stop the search. Try again.");
    }
  };

  const citationChip = (citation: LabCitation, number: number) => (
    <Pressable
      key={`${citation.source_id}-${number}`}
      onPress={() => onOpenCitation(citation)}
      accessibilityRole="link"
      accessibilityLabel={`${isFa ? "منبع" : "Source"} ${number} · ${citation.title}`}
      style={({ pressed }) => ({
        minHeight: 32, maxWidth: "100%", paddingVertical: 4, paddingHorizontal: 8,
        flexDirection: row, alignItems: "center", gap: 6, borderRadius: 999,
        borderWidth: 1, borderColor: colors.border, backgroundColor: colors.cardBg, opacity: pressed ? 0.75 : 1,
      })}
    >
      <View style={{ minWidth: 20, height: 20, paddingHorizontal: 5, borderRadius: 10,
        alignItems: "center", justifyContent: "center", backgroundColor: colors.accent }}>
        <AppText size={10} weight="800" color={colors.onAccent} style={{ writingDirection: "ltr" }}>{number}</AppText>
      </View>
      <AppText size={11} color={colors.accent} weight="700" numberOfLines={1}
        style={{ flexShrink: 1, writingDirection: "ltr", textAlign: "left" }}>
        {citation.section || citation.title}
      </AppText>
    </Pressable>
  );

  const renderBlock = (block: LabAnswerBlock, linked: { citation: LabCitation; number: number }[], key: string | number) => {
    const trimmed = block.text_fa.trim();
    const isHeading = !block.source_ids.length && /^\*\*[^*\n]+\*\*:?\s*$/.test(trimmed);
    if (isHeading) return <ReferenceAnswerText key={key} text={trimmed} />;
    const quotes = block.quotes?.length ? block.quotes
      : linked.slice(0, 2).map(({ citation }) => (citation.quote || "").replace(/\s+/g, " ").trim()).filter(Boolean);
    return (
      <View key={key} style={{ gap: 8, padding: 12, borderRadius: 14,
        backgroundColor: colors.softBg, borderWidth: 1, borderColor: colors.border }}>
        <ReferenceAnswerText text={block.text_fa} />
        {quotes.length ? (
          <View style={{ gap: 5, paddingVertical: 8, paddingHorizontal: 10, borderRadius: 10,
            backgroundColor: colors.leitnerActiveBg,
            ...(isFa ? { borderRightWidth: 3, borderRightColor: colors.accent2 }
              : { borderLeftWidth: 3, borderLeftColor: colors.accent2 }) }}>
            {quotes.map((quote, index) => (
              <AppText key={index} size={11} muted selectable
                style={{ writingDirection: "ltr", textAlign: "left", lineHeight: 17 }}>
                “{quote.length > 180 ? `${quote.slice(0, 180).trimEnd()}…` : quote}”
              </AppText>
            ))}
          </View>
        ) : null}
        {linked.length ? (
          <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            {linked.map(({ citation, number }) => citationChip(citation, number))}
          </View>
        ) : null}
      </View>
    );
  };

  const onAccent = colors.onAccent;
  const latestTurn = turns[turns.length - 1];

  return (
    <Modal visible={mounted} transparent animationType="none" onRequestClose={onClose} statusBarTranslucent>
      <View style={{ flex: 1 }}>
        <Pressable
          style={[StyleSheet.absoluteFill, { backgroundColor: "rgba(4,10,9,0.55)" }]}
          onPress={onClose}
          accessibilityRole="button"
          accessibilityLabel={t("articleSmartSearchClose")}
        />
        <Animated.View
          style={{
            position: "absolute", top: 0, left: 0, right: 0,
            bottom: Math.max(26, insets.bottom + 10),
            borderBottomLeftRadius: 26, borderBottomRightRadius: 26,
            overflow: "hidden", backgroundColor: colors.appBg,
            shadowColor: "#000", shadowOpacity: 0.3, shadowRadius: 24, shadowOffset: { width: 0, height: 12 }, elevation: 16,
            transform: [{ translateY }],
          }}
        >
          <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
            <LinearGradient colors={[colors.accent, colors.accent2]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }}
              style={{ paddingBottom: 12, flexShrink: 0 }}>
              <View style={{ flexDirection: row, alignItems: "center", gap: 10, paddingHorizontal: 16, paddingTop: insets.top + 6 }}>
                <View style={{ width: 40, height: 40, borderRadius: 13, alignItems: "center", justifyContent: "center",
                  backgroundColor: `${onAccent}2E`, borderWidth: 1, borderColor: `${onAccent}55` }}>
                  <PulseSparkle size={24} color={onAccent} ringColor={onAccent} />
                </View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                    <AppText weight="800" size={15} color={onAccent}>{t("articleSmartSearch")}</AppText>
                    <View style={{ borderRadius: 999, paddingHorizontal: 7, paddingVertical: 1,
                      backgroundColor: `${onAccent}33`, borderWidth: 1, borderColor: `${onAccent}55` }}>
                      <AppText size={9} weight="800" color={onAccent} style={{ writingDirection: "ltr" }}>AI</AppText>
                    </View>
                  </View>
                  <AppText size={10.5} color={onAccent} style={{ opacity: 0.86, marginTop: 1 }} numberOfLines={1}>
                    {t("articleSmartSearchSubtitle")}
                  </AppText>
                </View>
                <Pressable
                  onPress={onClose}
                  accessibilityRole="button"
                  accessibilityLabel={t("articleSmartSearchClose")}
                  hitSlop={6}
                  style={({ pressed }) => ({
                    width: 38, height: 38, borderRadius: 12, alignItems: "center", justifyContent: "center",
                    backgroundColor: `${onAccent}2A`, opacity: pressed ? 0.75 : 1,
                  })}
                >
                  <AppText weight="800" size={15} color={onAccent}>✕</AppText>
                </Pressable>
              </View>
              <View style={{ marginHorizontal: 16, marginTop: 8, flexDirection: row, alignItems: "center", gap: 6,
                borderRadius: 999, paddingHorizontal: 10, paddingVertical: 6,
                backgroundColor: `${onAccent}26`, borderWidth: 1, borderColor: `${onAccent}44` }}>
                <SparkleIcon size={12} color={onAccent} />
                <AppText size={10.5} weight="700" color={onAccent} style={{ flex: 1 }} numberOfLines={1}>
                  {t("articleSmartSearchScope")}
                </AppText>
              </View>
            </LinearGradient>

            <View style={{ paddingHorizontal: 16, paddingTop: 6, backgroundColor: colors.appBg }}>
              <SmartSearchWallet
                compact
                refreshKey={`${latestTurn?.jobId ?? ""}:${latestTurn?.status ?? ""}`}
                running={!!active}
              />
            </View>

            <ScrollView
              ref={scroll}
              style={{ flex: 1, backgroundColor: colors.appBg }}
              contentContainerStyle={{ padding: 16, gap: 12, flexGrow: 1, width: "100%", maxWidth: 780, alignSelf: "center" }}
              onContentSizeChange={() => { if (active) scroll.current?.scrollToEnd({ animated: false }); }}
              keyboardShouldPersistTaps="handled"
            >
              {!turns.length ? (
                <>
                  <View style={{ alignItems: "center", paddingTop: 16, paddingHorizontal: 8, gap: 6 }}>
                    <View style={{ width: 54, height: 54, borderRadius: 17, alignItems: "center", justifyContent: "center",
                      backgroundColor: colors.softBg, borderWidth: 1, borderColor: colors.border }}>
                      <PulseSparkle size={30} color={colors.accent} ringColor={colors.accent} />
                    </View>
                    <AppText weight="800" size={14.5} style={{ textAlign: "center", marginTop: 4 }}>
                      {t("articleSmartSearchHero")}
                    </AppText>
                    <AppText size={11.5} muted style={{ textAlign: "center", lineHeight: 20, maxWidth: 280 }}>
                      {t("articleSmartSearchHeroSub")}
                    </AppText>
                    {articleTitle ? (
                      <AppText size={10.5} muted numberOfLines={1}
                        style={{ writingDirection: "ltr", textAlign: "center", marginTop: 2, maxWidth: 300 }}>
                        {articleTitle}
                      </AppText>
                    ) : null}
                  </View>
                  <View style={{ gap: 7, marginTop: 6 }}>
                    {suggestions.map((item) => (
                      <Pressable
                        key={item.id}
                        accessibilityRole="button"
                        accessibilityHint={isFa ? "فقط متن سؤال را در کادر می‌نویسد." : "Fills the question field."}
                        onPress={() => { setDraft(isFa ? item.fa : item.en); inputRef.current?.focus(); }}
                        style={({ pressed }) => ({
                          flexDirection: row, alignItems: "center", gap: 9, borderWidth: 1, borderColor: colors.border,
                          backgroundColor: colors.cardBg, borderRadius: 14, paddingVertical: 10, paddingHorizontal: 11,
                          opacity: pressed ? 0.75 : 1,
                        })}
                      >
                        <SparkleIcon size={15} color={colors.accent} />
                        <AppText size={12} weight="600" style={{ flex: 1 }}>{isFa ? item.fa : item.en}</AppText>
                        <Svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke={colors.muted} strokeWidth={1.8}
                          strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                          <Path d={isFa ? "M20 12H4m6-6-6 6 6 6" : "M4 12h16m-6-6 6 6-6 6"} />
                        </Svg>
                      </Pressable>
                    ))}
                  </View>
                </>
              ) : null}

              {turns.map((turn) => {
                const draftBlocks = Object.values(turn.answer_blocks_draft ?? {}).flat();
                const draftText = Object.values(turn.answer_drafts ?? {}).join("\n\n");
                const draftCitations = new Map<string, LabCitation>();
                for (const entry of draftBlocks) {
                  for (const citation of entry.citations) {
                    if (!draftCitations.has(citation.source_id)) draftCitations.set(citation.source_id, citation);
                  }
                }
                const partItems = turn.result?.parts.flatMap((part) => part.items) ?? [];
                const sources = [...new Map(partItems.map((item) => [item.source_id, item])).values()];
                return (
                  <View key={turn.id} style={{ gap: 10 }}>
                    <View style={{ backgroundColor: colors.leitnerActiveBg, borderRadius: 14, padding: 12,
                      maxWidth: "92%", alignSelf: isFa ? "flex-end" : "flex-start" }}>
                      <AppText color={colors.ink} weight="600" size={14}>{turn.question}</AppText>
                    </View>
                    <View style={{ backgroundColor: colors.cardBg, boxShadow: colors.cardShadow,
                      borderRadius: radii.card, padding: 14, gap: 12 }}>
                      <View style={{ flexDirection: row, alignItems: "center", gap: 6 }}>
                        <SparkleIcon size={13} color={colors.accent} />
                        <AppText weight="800" size={12} color={colors.accent}>{t("articleSmartSearchAnswer")}</AppText>
                        {turn.status === "running" ? (
                          <AppText size={11} muted>
                            {draftText || draftBlocks.length
                              ? (isFa ? "در حال تکمیل…" : "Writing…")
                              : (isFa ? "در حال بررسی منابع…" : "Reviewing sources…")}
                          </AppText>
                        ) : null}
                      </View>
                      {turn.status === "running" && !draftText && !draftBlocks.length ? <ReferenceAnswerSkeleton /> : null}
                      {turn.status === "running" && draftBlocks.length ? (
                        <View style={{ gap: 8 }}>
                          {draftBlocks.map((entry, index) => {
                            const unique = [...new Set(entry.block.source_ids)];
                            return renderBlock(entry.block, unique.map((sourceId, position) => {
                              const citation = draftCitations.get(sourceId);
                              return citation ? { citation, number: position + 1 } : null;
                            }).filter(Boolean) as { citation: LabCitation; number: number }[], `draft-${index}`);
                          })}
                        </View>
                      ) : null}
                      {turn.status === "running" && !draftBlocks.length && draftText ? <ReferenceAnswerText text={draftText} /> : null}
                      {turn.status === "failed" ? (
                        <AppText size={13} color={colors.denyLabel}>
                          {failure(turn.error?.code, turn.error?.provider_status, isFa)}
                        </AppText>
                      ) : null}
                      {turn.result?.parts.length === 0 ? (
                        <AppText size={13} muted>
                          {isFa ? "در محدودهٔ این مقاله و منابع مرتبط پاسخی پیدا نشد." : "No answer was found in this article and its related topics."}
                        </AppText>
                      ) : null}
                      {turn.result?.parts.map((part, index) => {
                        const blocks = part.answer_blocks ?? [];
                        const summary = part.overview_fa || [...new Set(part.items.map((item) => item.summary_fa))].join("\n\n");
                        return (
                          <View key={index} style={{ gap: 8 }}>
                            {turn.result!.parts.length > 1 ? <AppText weight="700" size={13}>{part.question_fa}</AppText> : null}
                            {blocks.length ? blocks.map((block, blockIndex) => {
                              const linked = [...new Set(block.source_ids)].map((sourceId) => {
                                const position = part.items.findIndex((item) => item.source_id === sourceId);
                                return position < 0 ? null : { citation: part.items[position], number: position + 1 };
                              }).filter(Boolean) as { citation: LabCitation; number: number }[];
                              return renderBlock(block, linked, blockIndex);
                            }) : summary ? <ReferenceAnswerText text={summary} /> : null}
                            {part.status === "partial" ? (
                              <AppText size={12} muted>
                                {part.clarification_fa || (isFa ? "منابع فقط بخشی از سؤال را پوشش می‌دهند." : "The sources cover only part of the question.")}
                              </AppText>
                            ) : null}
                            {part.status === "needs_clarification" ? <AppText size={13}>{part.clarification_fa}</AppText> : null}
                            {part.status === "not_found" ? (
                              <AppText size={13} muted>
                                {part.clarification_fa || (isFa ? "شواهد کافی در این مقاله و منابع مرتبط پیدا نشد." : "There was insufficient evidence in this article and its related topics.")}
                              </AppText>
                            ) : null}
                          </View>
                        );
                      })}
                      {turn.status === "failed" ? (
                        <Pressable disabled={!!active} onPress={() => void send(turn.question)}
                          accessibilityRole="button" style={{ minHeight: 40, justifyContent: "center", alignSelf: "flex-start" }}>
                          <AppText size={12} color={colors.accent} weight="700">{isFa ? "تلاش دوباره" : "Retry"}</AppText>
                        </Pressable>
                      ) : null}
                    </View>
                    {sources.length ? (
                      <View style={{ borderRadius: radii.card, backgroundColor: colors.cardBg, overflow: "hidden" }}>
                        {sources.map((citation, index) => (
                          <Pressable
                            key={citation.source_id}
                            onPress={() => onOpenCitation(citation)}
                            accessibilityRole="link"
                            style={({ pressed }) => ({
                              flexDirection: row, alignItems: "center", gap: 10, minHeight: 52, padding: 12,
                              borderTopWidth: index ? 1 : 0, borderTopColor: colors.border, opacity: pressed ? 0.75 : 1,
                            })}
                          >
                            <View style={{ flex: 1, gap: 2 }}>
                              <AppText size={11.5} color={colors.accent} style={{ writingDirection: "ltr", textAlign: "left" }}>
                                {citation.section ? `UpToDate · ${citation.section}` : "UpToDate"}
                              </AppText>
                              <AppText weight="700" size={13} numberOfLines={2} style={{ writingDirection: "ltr", textAlign: "left" }}>
                                {citation.title}
                              </AppText>
                            </View>
                            <Svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke={colors.muted} strokeWidth={1.8}
                              strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                              <Path d={isFa ? "M20 12H4m6-6-6 6 6 6" : "M4 12h16m-6-6 6 6-6 6"} />
                            </Svg>
                          </Pressable>
                        ))}
                      </View>
                    ) : null}
                    {turn.status === "complete" && turn.result && turn.jobId ? (
                      <SearchFeedback jobId={turn.jobId} available={!!turn.feedback_available} />
                    ) : null}
                  </View>
                );
              })}
            </ScrollView>

            {subscriptionRequired ? (
              <View style={{ paddingHorizontal: 12, paddingTop: 6, backgroundColor: colors.cardBg }}>
                <SubscriptionRequired />
              </View>
            ) : null}
            <View style={{ backgroundColor: colors.cardBg, borderTopWidth: 1, borderTopColor: colors.border,
              paddingHorizontal: 12, paddingTop: 8, paddingBottom: Math.max(10, insets.bottom + 4), flexShrink: 0 }}>
              {requestError ? (
                <AppText size={12} color={colors.denyLabel} style={{ marginBottom: 6 }}>{requestError}</AppText>
              ) : null}
              <View style={{
                borderRadius: 16, backgroundColor: colors.inputBg, borderWidth: 1.5,
                borderColor: focused ? colors.accent : colors.border,
                paddingHorizontal: 12, paddingTop: 10, paddingBottom: 8, gap: 6,
                ...(focused ? { boxShadow: `0 0 0 3px ${colors.accent}22` } : null),
              }}>
                <TextInput
                  ref={inputRef}
                  testID="article-smart-search-question"
                  value={draft}
                  onChangeText={setDraft}
                  multiline
                  editable={!active}
                  maxLength={600}
                  onFocus={() => setFocused(true)}
                  onBlur={() => setFocused(false)}
                  placeholder={t("articleSmartSearchHint")}
                  placeholderTextColor={colors.muted}
                  accessibilityLabel={t("articleSmartSearchInputLabel")}
                  style={{
                    minHeight: 56, maxHeight: 132, padding: 0, fontFamily: fontFamily("500"),
                    fontSize: 14, lineHeight: 22, color: colors.ink, textAlign: isFa ? "right" : "left",
                    ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : null),
                  }}
                />
                <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
                  <AppText size={10} color={colors.muted} style={{ flex: 1 }} numberOfLines={1}>
                    {t("articleSmartSearchAiHint")}
                  </AppText>
                  {active?.jobId && active.cancellable ? (
                    <Pressable onPress={() => void stopSearch()} disabled={cancelling} accessibilityRole="button"
                      style={{ minHeight: 32, paddingHorizontal: 6, justifyContent: "center" }}>
                      <AppText size={12} color={colors.denyLabel}>
                        {cancelling ? (isFa ? "در حال توقف…" : "Stopping…") : (isFa ? "توقف" : "Stop")}
                      </AppText>
                    </Pressable>
                  ) : null}
                  <Pressable
                    testID="article-smart-search-send"
                    onPress={() => void send()}
                    disabled={draft.trim().length < 3 || !!active}
                    accessibilityRole="button"
                    accessibilityLabel={t("articleSmartSearchSend")}
                    style={({ pressed }) => ({
                      width: 44, height: 44, borderRadius: 13, alignItems: "center", justifyContent: "center",
                      backgroundColor: colors.accent,
                      opacity: draft.trim().length < 3 || active ? 0.4 : pressed ? 0.8 : 1,
                    })}
                  >
                    {active ? <AppText color={onAccent} weight="800">…</AppText> : (
                      <Svg width={19} height={19} viewBox="0 0 24 24" fill="none" stroke={onAccent}
                        strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                        <Path d={isFa ? "M20 12H5m6-6-6 6 6 6" : "M4 12h15m-6-6 6 6-6 6"} />
                      </Svg>
                    )}
                  </Pressable>
                </View>
              </View>
            </View>
          </KeyboardAvoidingView>
        </Animated.View>
      </View>
    </Modal>
  );
}