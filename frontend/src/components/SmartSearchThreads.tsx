import { useInfiniteQuery } from "@tanstack/react-query";
import React from "react";
import { Modal, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import Svg, { Path } from "react-native-svg";

import { aiLabApi, LabConversation } from "@/api/aiLab";
import { AppText } from "@/components/primitives/AppText";
import { ChromeButton } from "@/components/ScreenChrome";
import { useLang } from "@/i18n/LanguageProvider";
import { useTheme } from "@/theme/ThemeProvider";
import { layout, radius, spacing } from "@/theme/tokens";
import { useReducedMotion } from "@/utils/useReducedMotion";

/** The account's chat threads. Each one answers from its own turns only. */
export function SmartSearchThreads({ userId, visible, currentId, onClose, onOpen, onNew }: {
  userId: number | null; visible: boolean; currentId: string | null;
  onClose: () => void; onOpen: (conversation: LabConversation) => void; onNew: () => void;
}) {
  const { colors, isDark } = useTheme();
  const { isFa, n } = useLang();
  const { height } = useWindowDimensions();
  const reducedMotion = useReducedMotion();
  const threads = useInfiniteQuery({
    queryKey: ["smart-search-threads", userId],
    queryFn: ({ pageParam }) => aiLabApi.conversations(pageParam ?? undefined),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 0,
    enabled: visible && userId !== null,
    gcTime: 0,
    retry: false,
  });
  const conversations = Array.from(new Map(threads.data?.pages.flatMap((page) =>
    page.results.map((thread) => [thread.id, thread] as const))).values());
  const locale = isFa ? "fa-IR" : "en";
  const formatDate = new Intl.DateTimeFormat(locale, { dateStyle: "medium" });

  return <Modal visible={visible} transparent animationType={reducedMotion ? "none" : "slide"} onRequestClose={onClose}>
    <View style={{ flex: 1, justifyContent: "flex-end", alignItems: "center" }}>
      <Pressable accessible={false} focusable={false} onPress={onClose}
        style={[StyleSheet.absoluteFill, { backgroundColor: isDark ? "rgba(8,14,11,0.55)" : "rgba(22,39,32,0.25)" }]} />
      <SafeAreaView edges={["bottom", "left", "right"]} accessibilityViewIsModal onAccessibilityEscape={onClose}
        style={{ direction: "ltr", width: "100%", maxWidth: layout.appMaxWidth + 100, height: Math.min(560, height * 0.76),
          backgroundColor: colors.cardBg, boxShadow: colors.cardShadow, overflow: "hidden",
          borderTopLeftRadius: radius.shell, borderTopRightRadius: radius.shell }}>
        <View style={{ height: 4, width: 36, alignSelf: "center", borderRadius: radius.chip,
          marginTop: spacing.sm, marginBottom: spacing.md, backgroundColor: colors.trackBg }} />
        <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: spacing.lg, gap: spacing.md }}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <AppText accessibilityRole="header" aria-level={2} size={18} weight="800">
              {isFa ? "گفت‌وگوهای من" : "My chats"}
            </AppText>
            <AppText size={12} muted>
              {isFa ? "هر گفت‌وگو فقط از سؤال‌های خودش پاسخ می‌دهد." : "Each chat answers from its own questions only."}
            </AppText>
          </View>
          <ChromeButton onPress={onClose} accessibilityLabel={isFa ? "بستن گفت‌وگوها" : "Close chats"}>
            <Svg width={18} height={18} viewBox="0 0 24 24" fill="none" stroke={colors.ink} strokeWidth={1.8} aria-hidden>
              <Path d="m6 6 12 12M6 18 18 6" strokeLinecap="round" />
            </Svg>
          </ChromeButton>
        </View>
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg }}>
          <Pressable accessibilityRole="button" testID="smart-search-new-chat" onPress={onNew}
            style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: spacing.sm, minHeight: 52,
              marginTop: spacing.md, paddingHorizontal: spacing.md, borderRadius: radius.input,
              backgroundColor: pressed ? colors.leitnerActiveBg : colors.softBg })}>
            <Svg width={18} height={18} viewBox="0 0 24 24" fill="none" stroke={colors.accent} strokeWidth={1.9} aria-hidden>
              <Path d="M12 5v14M5 12h14" strokeLinecap="round" />
            </Svg>
            <AppText size={14} weight="800" color={colors.accent}>{isFa ? "چت جدید" : "New chat"}</AppText>
          </Pressable>
          {threads.isPending ? <AppText accessibilityLiveRegion="polite" size={13} muted style={{ paddingVertical: spacing.lg }}>
            {isFa ? "در حال دریافت گفت‌وگوها…" : "Loading chats…"}
          </AppText> : threads.isError ? <Pressable accessibilityRole="button" onPress={() => void threads.refetch()}
            style={{ minHeight: 44, justifyContent: "center" }}>
            <AppText size={13} color={colors.denyLabel}>
              {isFa ? "گفت‌وگوها بارگذاری نشد. دوباره تلاش کنید" : "Could not load chats. Try again"}
            </AppText>
          </Pressable> : !conversations.length ? <AppText size={13} muted style={{ paddingVertical: spacing.lg }}>
            {isFa ? "هنوز گفت‌وگویی ندارید. اولین سؤال را بپرسید." : "No chats yet. Ask your first question."}
          </AppText> : null}
          {conversations.map((conversation) => {
            const current = conversation.id === currentId;
            return <Pressable key={conversation.id} testID="smart-search-thread" accessibilityRole="button"
              accessibilityState={{ selected: current }} onPress={() => onOpen(conversation)}
              style={({ pressed }) => ({ minHeight: 56, justifyContent: "center", gap: 2, paddingVertical: spacing.sm,
                paddingHorizontal: spacing.xs, borderRadius: radius.input,
                backgroundColor: pressed ? colors.leitnerActiveBg : current ? colors.softBg : "transparent",
                borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.sheetLine })}>
              <AppText size={14} weight={current ? "800" : "700"} numberOfLines={2}>
                {conversation.title || (isFa ? "گفت‌وگوی بی‌عنوان" : "Untitled chat")}
              </AppText>
              <AppText size={12} muted>
                {formatDate.format(new Date(conversation.updated_at))} · {n(conversation.message_count)}{" "}
                {isFa ? "پرسش" : "questions"}
              </AppText>
            </Pressable>;
          })}
          {threads.hasNextPage ? <Pressable accessibilityRole="button" disabled={threads.isFetchingNextPage}
            onPress={() => void threads.fetchNextPage()} style={{ minHeight: 44, justifyContent: "center" }}>
            <AppText size={13} color={colors.accent}>{isFa ? "گفت‌وگوهای بیشتر" : "More chats"}</AppText>
          </Pressable> : null}
        </ScrollView>
      </SafeAreaView>
    </View>
  </Modal>;
}
