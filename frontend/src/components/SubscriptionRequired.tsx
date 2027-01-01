import React from "react";
import { View } from "react-native";

import { AppText } from "@/components/primitives/AppText";
import { Button } from "@/components/primitives/Button";
import { Card } from "@/components/primitives/Card";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { spacing } from "@/theme/tokens";

/** Shown in place of gated content: the section stays open, explains why it
 * is unavailable and offers the plans screen. Shared by every paid section so
 * missing/expired subscriptions get one consistent message and action. */
export function SubscriptionRequired({ testID = "subscription-required" }: { testID?: string }) {
  const { isFa } = useLang();
  const { colors } = useTheme();
  const navigate = useNav((s) => s.navigate);
  return (
    <Card testID={testID} style={{ gap: spacing.md, marginVertical: spacing.sm }}>
      <View style={{ gap: 6 }}>
        <AppText weight="800" size={16} color={colors.accent}>
          {isFa ? "برای استفاده از این بخش باید اشتراک تهیه کنید" : "A subscription is required to use this section"}
        </AppText>
        <AppText muted weight="600" size={13} style={{ lineHeight: 22 }}>
          {isFa
            ? "اشتراک فعالی برای حساب شما ثبت نشده یا اشتراک‌تان به پایان رسیده است. برای ادامه یکی از پلن‌ها را تهیه کنید."
            : "You do not have an active subscription, or your subscription has ended. Choose a plan to continue."}
        </AppText>
      </View>
      <Button
        label={isFa ? "مشاهدهٔ پلن‌ها و خرید اشتراک" : "View plans and subscribe"}
        onPress={() => navigate("plans")}
      />
    </Card>
  );
}
