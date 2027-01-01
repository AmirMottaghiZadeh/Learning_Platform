import React from "react";
import { Modal, Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { AppText } from "@/components/primitives/AppText";
import { Button } from "@/components/primitives/Button";
import { Card } from "@/components/primitives/Card";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { spacing } from "@/theme/tokens";
import { PlanLimitNotice, usePlanLimit } from "@/utils/planLimit";

/** Names for the built-in feature keys, used when an older server answer did
 * not carry the localized name in its 402 details. */
const FEATURE_NAMES: Record<string, { fa: string; en: string }> = {
  lessons: { fa: "درس‌نامه‌های دارویی", en: "Drug lessons" },
  uptodate: { fa: "مقالات UpToDate", en: "UpToDate articles" },
  smart_search: { fa: "سرچ هوشمند", en: "Smart search" },
  lexicomp: { fa: "اطلاعات و تداخل‌های Lexicomp", en: "Lexicomp interactions" },
  medscape: { fa: "بیماری‌ها و گایدلاین‌های Medscape", en: "Medscape diseases and guidelines" },
  calculators: { fa: "ماشین‌حساب‌های بالینی", en: "Clinical calculators" },
  quiz: { fa: "آزمون‌ها", en: "Quizzes" },
  stats: { fa: "آمار و برنامه‌ریزی مطالعه", en: "Statistics and study planning" },
  flashcards: { fa: "فلش‌کارت", en: "Flashcards" },
};

function useNoticeCopy(notice: PlanLimitNotice | null) {
  const { isFa, n } = useLang();
  if (!notice) return null;
  const fallback = FEATURE_NAMES[notice.feature];
  const name = isFa
    ? notice.featureNameFa || fallback?.fa || ""
    : notice.featureNameEn || fallback?.en || "";
  const period = notice.period === "day" ? (isFa ? "روزانه" : "daily") : notice.period === "month" ? (isFa ? "ماهانه" : "monthly") : "";
  const hasCount = notice.limit !== null && notice.used !== null;
  const quota = notice.kind === "quota";

  if (isFa) {
    const title = quota ? "به سقف محدودیت این بخش رسیده‌اید" : "این بخش در پلن فعلی شما فعال نیست";
    const subject = name ? `«${name}»` : "این بخش";
    let body: string;
    if (quota) {
      const cap = period ? `سقف ${period} ${subject}` : `سقف ${subject}`;
      body = hasCount
        ? `${cap} پر شده است (${n(notice.used!)} از ${n(notice.limit!)}${notice.unitFa ? ` ${notice.unitFa}` : ""}).`
        : `${cap} پر شده است.`;
      body += notice.subscriptionActive
        ? " برای ادامه، اشتراک خود را تمدید کنید یا به پلن بالاتر ارتقا دهید."
        : " برای ادامه باید اشتراک تهیه کنید یا اشتراک خود را تمدید کنید.";
    } else {
      body = name
        ? `${subject} در پلن رایگان یا اشتراک فعلی شما فعال نیست. برای استفاده از آن باید اشتراک تهیه کنید یا اشتراک خود را تمدید کنید.`
        : "این بخش در پلن رایگان یا اشتراک فعلی شما فعال نیست. برای استفاده از آن باید اشتراک تهیه کنید یا اشتراک خود را تمدید کنید.";
    }
    const action = notice.subscriptionActive
      ? "تمدید یا ارتقای اشتراک"
      : "مشاهدهٔ پلن‌ها، خرید یا تمدید اشتراک";
    return { title, body, action, dismiss: "بستن" };
  }

  const title = quota ? "You have reached a limit" : "This section is not in your current plan";
  let body: string;
  if (quota) {
    const cap = `The ${period ? `${period} ` : ""}allowance for ${name || "this feature"} is used up`;
    const count = hasCount
      ? ` (${n(notice.used!)} of ${n(notice.limit!)}${notice.unitFa ? ` ${notice.unitFa}` : ""}).`
      : ".";
    body = `${cap}${count}`;
    body += notice.subscriptionActive
      ? " Renew your subscription or upgrade to a higher plan to continue."
      : " To continue, subscribe or renew your subscription.";
  } else {
    body = name
      ? `${name} is not included in your free plan or current subscription. Subscribe or renew your subscription to use it.`
      : "This section is not included in your free plan or current subscription. Subscribe or renew your subscription to use it.";
  }
  const action = notice.subscriptionActive ? "Renew or upgrade subscription" : "View plans, subscribe or renew";
  return { title, body, action, dismiss: "Close" };
}

/** One app-wide box for every paid option: any 402 (quota used up or a
 * feature outside the plan) opens it, explains the wall and sends the learner
 * to the plans screen to subscribe, renew or upgrade. */
export function PlanLimitModal() {
  const notice = usePlanLimit((s) => s.notice);
  const dismiss = usePlanLimit((s) => s.dismiss);
  const navigate = useNav((s) => s.navigate);
  const { isFa } = useLang();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const copy = useNoticeCopy(notice);

  if (!notice || !copy) return null;

  const openPlans = () => {
    dismiss();
    if (useNav.getState().screen !== "plans") navigate("plans");
  };

  return (
    <Modal transparent visible animationType="fade" statusBarTranslucent onRequestClose={dismiss}>
      <View style={{ flex: 1 }} accessibilityViewIsModal>
        <Pressable
          style={[StyleSheet.absoluteFill, { backgroundColor: "rgba(4,10,9,0.62)" }]}
          onPress={dismiss}
          accessibilityRole="button"
          accessibilityLabel={copy.dismiss}
        />
        <View
          pointerEvents="box-none"
          style={{
            flex: 1,
            justifyContent: "center",
            paddingTop: insets.top + 16,
            paddingBottom: insets.bottom + 16,
            paddingHorizontal: 20,
          }}
        >
          <View style={{ width: "100%", maxWidth: 420, alignSelf: "center" }}>
            <Card testID="plan-limit-modal" raised style={{ gap: spacing.md }}>
              <View style={{ gap: 8 }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                  <View
                    style={{
                      width: 36,
                      height: 36,
                      borderRadius: 18,
                      alignItems: "center",
                      justifyContent: "center",
                      backgroundColor: `${colors.cautLabel}22`,
                    }}
                  >
                    <AppText weight="900" size={18} color={colors.cautLabel}>
                      !
                    </AppText>
                  </View>
                  <AppText weight="800" size={16} color={colors.accent} style={{ flex: 1 }}>
                    {copy.title}
                  </AppText>
                </View>
                <AppText
                  weight="600"
                  size={13.5}
                  muted
                  style={{ lineHeight: 23, textAlign: isFa ? "right" : "left" }}
                >
                  {copy.body}
                </AppText>
              </View>
              <View style={{ gap: 8 }}>
                <Button label={copy.action} onPress={openPlans} />
                <Button label={copy.dismiss} variant="secondary" onPress={dismiss} />
              </View>
            </Card>
          </View>
        </View>
      </View>
    </Modal>
  );
}
