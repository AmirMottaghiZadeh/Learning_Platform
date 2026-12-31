import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Keyboard, Platform, ScrollView, View } from "react-native";
import { StatusBar } from "expo-status-bar";

import { AppShell } from "@/components/AppShell";
import { GlassToggles } from "@/components/GlassToggles";
import { HeaderMesh } from "@/components/HeaderMesh";
import { AuthEditingContext } from "@/components/authEditing";
import { AppText } from "@/components/primitives/AppText";
import { IconImage } from "@/components/primitives/IconImage";
import { useLang } from "@/i18n/LanguageProvider";
import { useTheme } from "@/theme/ThemeProvider";

/** The signed-out screens' frame: the brand on the teal header mesh, and a
 * sheet below it holding the form. While a field is focused (the keyboard is
 * up on a phone) the brand header collapses so the sheet fills the visible
 * area above the keyboard and the whole form stays in view. */
export function AuthLayout({ title, subtitle, children, panel = false, compact = false }: { title: string; subtitle: string; children: React.ReactNode; panel?: boolean; compact?: boolean }) {
  const { t } = useLang();
  const { colors, isDark } = useTheme();
  const [inputFocused, setInputFocused] = useState(false);
  const [keyboardOpen, setKeyboardOpen] = useState(false);
  const [viewportShort, setViewportShort] = useState(false);

  // Native: the keyboard tells us when it is up; the focus signal covers the
  // moment before the show event and keeps the sheet steady while moving
  // between fields.
  useEffect(() => {
    if (Platform.OS === "web") return;
    const showEvent = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const hideEvent = Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide";
    const show = Keyboard.addListener(showEvent, () => setKeyboardOpen(true));
    const hide = Keyboard.addListener(hideEvent, () => {
      setKeyboardOpen(false);
      setInputFocused(false);
    });
    return () => {
      show.remove();
      hide.remove();
    };
  }, []);

  // Web on a phone: the soft keyboard shrinks the visual viewport; a shrink
  // over 18% while a field is focused means the keyboard is up.
  useEffect(() => {
    if (Platform.OS !== "web" || typeof window === "undefined") return;
    const vv = window.visualViewport;
    if (!vv || !window.matchMedia?.("(pointer: coarse)").matches) return;
    let baseline = vv.height;
    const check = () => {
      if (vv.height >= baseline) baseline = vv.height;
      setViewportShort(vv.height < baseline * 0.82);
    };
    const reset = () => {
      baseline = vv.height;
      setViewportShort(false);
    };
    vv.addEventListener("resize", check);
    window.addEventListener("orientationchange", reset);
    return () => {
      vv.removeEventListener("resize", check);
      window.removeEventListener("orientationchange", reset);
    };
  }, []);

  const setEditing = useCallback((editing: boolean) => setInputFocused(editing), []);
  const editingCtx = useMemo(() => ({ setEditing }), [setEditing]);
  const collapsed = Platform.OS === "web" ? inputFocused && viewportShort : inputFocused || keyboardOpen;

  const sheet = (
    <View
      style={[
        {
          backgroundColor: colors.appBg,
          width: "100%",
          maxWidth: 580,
          alignSelf: "center",
          paddingHorizontal: 20,
          paddingTop: 24,
          paddingBottom: 24,
        },
        collapsed
          ? { flex: 1 }
          : {
              borderTopLeftRadius: 28,
              borderTopRightRadius: 28,
              maxHeight: compact ? undefined : "84%",
              flexGrow: compact ? 1 : undefined,
              flexShrink: 1,
            },
      ]}
    >
      <ScrollView style={collapsed || compact ? { flex: 1 } : undefined} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
        <AppText accessibilityRole="header" aria-level={1} weight="700" size={21}>
          {title}
        </AppText>
        <AppText muted weight="600" size={13} style={{ marginTop: 4, marginBottom: 20, lineHeight: 21 }}>
          {subtitle}
        </AppText>
        {panel ? <View style={{ padding: 16, borderRadius: 16, backgroundColor: colors.cardBg }}>{children}</View> : children}
      </ScrollView>
    </View>
  );

  return (
    <AuthEditingContext.Provider value={editingCtx}>
      {collapsed ? (
        <AppShell>
          <StatusBar style={isDark ? "light" : "dark"} />
          <View style={{ flex: 1, backgroundColor: colors.appBg }}>{sheet}</View>
        </AppShell>
      ) : (
        <AppShell>
          <HeaderMesh bleedTop>
            <View style={{ flex: 1 }}>
              <GlassToggles />

              <View style={compact
                ? { flexDirection: "row", justifyContent: "center", alignItems: "center", paddingTop: 8, paddingBottom: 16, gap: 8 }
                : { flex: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: 24, paddingVertical: 8 }}>
                <IconImage name="app-logo" size={compact ? 36 : 64} style={{ marginBottom: compact ? 0 : 8 }} />
                <AppText weight="700" size={compact ? 17 : 23} color="#fff" center>{t("appName")}</AppText>
                {!compact ? <AppText size={13} color="rgba(255,255,255,0.85)" center style={{ marginTop: 4 }}>{t("tagline")}</AppText> : null}
              </View>

              {sheet}
            </View>
          </HeaderMesh>
        </AppShell>
      )}
    </AuthEditingContext.Provider>
  );
}
