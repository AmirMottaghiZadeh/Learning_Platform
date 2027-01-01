import { useQuery } from "@tanstack/react-query";
import React, { useCallback, useEffect, useState } from "react";
import { AppState, Modal, Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { billingApi } from "@/api/endpoints";
import { MyEntitlement } from "@/api/types";
import { AppText } from "@/components/primitives/AppText";
import { Button } from "@/components/primitives/Button";
import { Card } from "@/components/primitives/Card";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useAuth } from "@/store/auth";
import { useTheme } from "@/theme/ThemeProvider";
import { spacing } from "@/theme/tokens";
import { useTourContext } from "@/tour/TourContext";

/** How many days before the end the app reminds the learner to renew. */
const WARN_DAYS = 3;

/** The plan that lasts longest: a permanent one first, then by end date. */
function mainPlan(entitlements: MyEntitlement[]): MyEntitlement | null {
  const plans = entitlements.filter((e) => e.plan_kind === "plan");
  if (!plans.length) return null;
  return [...plans].sort((a, b) => {
    if (a.ends_at === null) return -1;
    if (b.ends_at === null) return 1;
    return Date.parse(b.ends_at) - Date.parse(a.ends_at);
  })[0];
}

/** The plan expiry notice: on every app open, and when the app comes back
 * to the foreground, a plan within three days of its end (or one that has
 * just ended) is shown with a button straight to the plans screen. */
export function SubscriptionExpiryModal() {
  const { colors } = useTheme();
  const { isFa, n } = useLang();
  const insets = useSafeAreaInsets();
  const navigate = useNav((s) => s.navigate);
  const screen = useNav((s) => s.screen);
  const user = useAuth((s) => s.user);
  const status = useAuth((s) => s.status);
  const tour = useTourContext();
  const [dismissed, setDismissed] = useState(false);

  const eligible =
    status === "signedIn" &&
    !!user &&
    !user.is_guest &&
    user.profile.is_onboarded &&
    !(user.has_password === false);
  const { data, refetch } = useQuery({
    queryKey: ["billing-me"],
    queryFn: billingApi.me,
    enabled: eligible,
    staleTime: 0,
    refetchOnMount: "always",
  });

  // Each return to the foreground counts as a new open of the app.
  useEffect(() => {
    if (!eligible) return;
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        setDismissed(false);
        void refetch();
      }
    });
    return () => sub.remove();
  }, [eligible, refetch]);

  const dismiss = useCallback(() => setDismissed(true), []);
  const openPlans = () => {
    setDismissed(true);
    if (useNav.getState().screen !== "plans") navigate("plans");
  };

  if (!eligible || !data || dismissed || screen === "plans") return null;
  // A guided tour covers the screen; remind once it is over.
  if (tour && tour.active) return null;
  // A renewal already in the queue will start when the current plan ends;
  // warning the learner to buy again would be wrong.
  if ((data.scheduled ?? []).some((item) => item.plan_kind === "plan")) return null;

  const current = mainPlan(data.entitlements);
  const ending = current && current.days_left !== null && current.days_left <= WARN_DAYS ? current : null;
  const expired = !ending ? data.expired ?? null : null;
  if (!ending && !expired) return null;

  const planName = ending?.plan_name_fa ?? expired?.plan_name_fa ?? "";
  const days = ending?.days_left ?? 0;
  const title = ending
    ? days <= 0
      ? isFa ? "امروز آخرین روز اشتراک شماست" : "Your subscription ends today"
      : isFa ? `${n(days)} روز تا پایان اشتراک باقی است` : `${days} day${days === 1 ? "" : "s"} left in your subscription`
    : isFa ? "اشتراک شما به پایان رسید" : "Your subscription has ended";
  const body = ending
    ? planName
      ? isFa
        ? `اشتراک «${planName}» تا ${n(Math.max(0, days))} روز دیگر تمام می‌شود. برای قطع نشدن دسترسی، همین حالا آن را تمدید کنید.`
        : `Your ${planName} plan ends in ${Math.max(0, days)} day${Math.max(0, days) === 1 ? "" : "s"}. Renew now to keep your access.`
      : isFa
        ? "برای قطع نشدن دسترسی، اشتراک خود را تمدید کنید."
        : "Renew your subscription to keep your access."
    : planName
      ? isFa
        ? `اشتراک «${planName}» به پایان رسیده است. برای ادامهٔ دسترسی، پلن را تازه کنید یا اشتراک بخرید.`
        : `Your ${planName} subscription has ended. Renew or buy a plan to continue.`
      : isFa
        ? "اشتراک شما به پایان رسیده است. برای ادامهٔ دسترسی، پلن را تازه کنید یا اشتراک بخرید."
        : "Your subscription has ended. Renew or buy a plan to continue.";
  const action = ending
    ? isFa ? "تمدید یا خرید پلن" : "Renew or buy a plan"
    : isFa ? "خرید پلن" : "Buy a plan";

  return (
    <Modal transparent visible animationType="fade" statusBarTranslucent onRequestClose={dismiss}>
      <View style={{ flex: 1 }} accessibilityViewIsModal>
        <Pressable
          style={[StyleSheet.absoluteFill, { backgroundColor: "rgba(4,10,9,0.62)" }]}
          onPress={dismiss}
          accessibilityRole="button"
          accessibilityLabel={isFa ? "بستن" : "Close"}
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
            <Card testID="subscription-expiry-modal" raised style={{ gap: spacing.md }}>
              <View style={{ gap: 8 }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                  <View
                    style={{
                      width: 36,
                      height: 36,
                      borderRadius: 18,
                      alignItems: "center",
                      justifyContent: "center",
                      backgroundColor: `${colors.accent}22`,
                    }}
                  >
                    <AppText weight="900" size={18} color={colors.accent}>
                      ⏳
                    </AppText>
                  </View>
                  <AppText weight="800" size={16} color={colors.accent} style={{ flex: 1 }}>
                    {title}
                  </AppText>
                </View>
                <AppText
                  weight="600"
                  size={13.5}
                  muted
                  style={{ lineHeight: 23, textAlign: isFa ? "right" : "left" }}
                >
                  {body}
                </AppText>
              </View>
              <View style={{ gap: 8 }}>
                <Button label={action} onPress={openPlans} />
                <Button label={isFa ? "بستن" : "Close"} variant="secondary" onPress={dismiss} />
              </View>
            </Card>
          </View>
        </View>
      </View>
    </Modal>
  );
}
