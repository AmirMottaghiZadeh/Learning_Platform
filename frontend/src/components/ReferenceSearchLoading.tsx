import React, { useEffect, useRef, useState } from "react";
import { Animated, Easing, Platform, View } from "react-native";
import { AppText } from "@/components/primitives/AppText";
import { useLang } from "@/i18n/LanguageProvider";
import { useTheme } from "@/theme/ThemeProvider";

import { useReducedMotion } from "@/utils/useReducedMotion";

function useLoadingPulse() {
  const pulse = useRef(new Animated.Value(0)).current;
  const reducedMotion = useReducedMotion();
  useEffect(() => {
    if (reducedMotion) { pulse.setValue(0.5); return; }
    pulse.setValue(0);
    const animation = Animated.loop(Animated.timing(pulse, {
      toValue: 1, duration: 1800, easing: Easing.linear, useNativeDriver: Platform.OS !== "web",
      isInteraction: false,
    }));
    animation.start();
    return () => animation.stop();
  }, [pulse, reducedMotion]);
  return { pulse, reducedMotion };
}

/** Reserve the final answer's place even while source results arrive below it. */
export function ReferenceAnswerSkeleton() {
  const { colors } = useTheme();
  const { pulse, reducedMotion } = useLoadingPulse();
  return <View testID="reference-answer-skeleton" aria-hidden importantForAccessibility="no-hide-descendants">
    <Animated.View importantForAccessibility="no-hide-descendants" aria-hidden
      style={{ gap: 12, paddingVertical: 6, alignItems: "stretch", opacity: reducedMotion ? 0.5
        : pulse.interpolate({ inputRange: [0, 0.5, 1], outputRange: [0.35, 0.7, 0.35] }) }}>
      {(["100%", "94%", "100%", "64%"] as const).map((width, index) => <View key={index}
        style={{ width, height: 9, borderRadius: 5, backgroundColor: colors.trackBg }} />)}
    </Animated.View>
  </View>;
}

/** Source results load independently from the final Persian answer above them. */
const STEP_LABELS: [string, string][] = [
  ["فهم سؤال", "Reading the question"],
  ["جست‌وجو در منابع", "Searching the sources"],
  ["نوشتن پاسخ", "Writing the answer"],
];

function stepOf(stage?: string) {
  if (stage === "answering" || stage === "verification") return 2;
  if (stage === "retrieving") return 1;
  return 0;
}

function stageLabel(stage: string | undefined, hasResults: boolean, isFa: boolean) {
  if (stage === "queued" || stage === "admitting") return isFa ? "در صف جست‌وجو…" : "Waiting for a search slot…";
  if (stage === "starting") return isFa ? "در حال آماده‌سازی جست‌وجو…" : "Preparing the search…";
  if (stage === "planning") return isFa ? "در حال فهم سؤال…" : "Reading your question…";
  if (stage === "answering") return isFa ? "در حال نوشتن پاسخ…" : "Writing your answer…";
  if (stage === "verification") return isFa ? "در حال بررسی استنادها…" : "Checking the citations…";
  if (hasResults) return isFa ? "در حال بررسی منابع بیشتر…" : "Checking more sources…";
  return isFa ? "در حال یافتن بخش‌های مرتبط…" : "Finding relevant passages…";
}

function useElapsed(startedAt?: number) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!startedAt) return;
    const tick = () => setSeconds(Math.max(0, Math.round((Date.now() - startedAt) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [startedAt]);
  return seconds;
}

export function ReferenceSearchLoading({ hasResults = false, stage, startedAt }: { hasResults?: boolean; stage?: string; startedAt?: number }) {
  const { colors } = useTheme();
  const { row, isFa } = useLang();
  const { pulse, reducedMotion } = useLoadingPulse();
  const seconds = useElapsed(startedAt);
  const step = stepOf(stage);
  const label = stageLabel(stage, hasResults, isFa);
  return <View testID="reference-streaming-loading" accessible accessibilityRole="progressbar"
    accessibilityLabel={label} accessibilityState={{ busy: true }} aria-busy
    style={{ paddingVertical: 10, gap: 6 }}>
    <View style={{ flexDirection: row, alignItems: "center", gap: 10 }}>
      <View style={{ flexDirection: row, alignItems: "center", gap: 4 }}>
        {[0, 1, 2].map((dot) => <Animated.View key={dot} style={{
          width: 6, height: 6, borderRadius: 3, backgroundColor: colors.accent,
          opacity: dot < step ? 1 : reducedMotion ? 0.7 : pulse.interpolate({
            inputRange: [0, 0.2 + dot * 0.15, 0.5 + dot * 0.15, 1],
            outputRange: dot === step ? [0.25, 1, 0.25, 0.25] : [0.25, 0.25, 0.25, 0.25],
          }),
        }} />)}
      </View>
      <AppText size={13} color={colors.accent} accessibilityLiveRegion="polite">{label}</AppText>
      {seconds >= 8 ? <AppText size={12} muted>{isFa ? `${seconds} ثانیه` : `${seconds}s`}</AppText> : null}
    </View>
    <View style={{ flexDirection: row, alignItems: "center", gap: 12, paddingStart: 2 }}>
      {STEP_LABELS.map(([fa, en], index) => <AppText key={fa} size={11} muted={index !== step}
        color={index === step ? colors.accent : undefined} weight={index === step ? "700" : undefined}>
        {isFa ? fa : en}
      </AppText>)}
    </View>
    {seconds >= 20 ? <AppText size={11} muted>
      {isFa ? "جست‌وجو در منابع کامل ادامه دارد؛ معمولاً ۲۰ تا ۴۰ ثانیه طول می‌کشد."
        : "The full search is still running; it usually takes 20-40 seconds."}
    </AppText> : null}
  </View>;
}
