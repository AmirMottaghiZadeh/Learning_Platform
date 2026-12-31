import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Keyboard, Platform, ScrollView, View } from "react-native";

import { AppShell } from "@/components/AppShell";
import { GlassToggles } from "@/components/GlassToggles";
import { HeaderMesh } from "@/components/HeaderMesh";
import { AuthEditingContext } from "@/components/authEditing";
import { AppText } from "@/components/primitives/AppText";
import { IconImage } from "@/components/primitives/IconImage";
import { useLang } from "@/i18n/LanguageProvider";
import { useTheme } from "@/theme/ThemeProvider";

/** The signed-out screens' frame: the brand on the teal header mesh, and a
 * sheet below it holding the form. While the keyboard is up on a phone the
 * brand header hides and the sheet fills the visible area above the keyboard,
 * so the whole form stays in view. The element tree never changes between the
 * two states -- only styles -- so the focused field and the buttons/links stay
 * mounted and taps keep working. */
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
  // over 18% means the keyboard is up. Do not key off focus here: tapping a
  // button blurs the field first, and restoring the header at that moment
  // would move the button away before the tap lands.
  useEffect(() => {
    if (Platform.OS !== "web" || typeof window === "undefined") return;
    const vv = window.visualViewport;
    if (!window.matchMedia?.("(pointer: coarse)").matches) return;
    const height = () => vv?.height ?? window.innerHeight;
    let baseline = height();
    let restore: ReturnType<typeof setTimeout> | undefined;
    const check = () => {
      const current = height();
      if (current >= baseline) {
        baseline = current;
        // Hold the collapsed sheet briefly while the keyboard animates away
        // so a tap that dismissed it still lands on a stable layout.
        if (restore === undefined) restore = setTimeout(() => {
          restore = undefined;
          setViewportShort(false);
        }, 180);
      } else {
        if (restore !== undefined) {
          clearTimeout(restore);
          restore = undefined;
        }
        setViewportShort(current < baseline * 0.82);
      }
    };
    const reset = () => {
      baseline = height();
      setViewportShort(false);
    };
    if (vv) vv.addEventListener("resize", check);
    window.addEventListener("resize", check);
    window.addEventListener("orientationchange", reset);
    return () => {
      if (restore !== undefined) clearTimeout(restore);
      if (vv) vv.removeEventListener("resize", check);
      window.removeEventListener("resize", check);
      window.removeEventListener("orientationchange", reset);
    };
  }, []);

  const setEditing = useCallback((editing: boolean) => setInputFocused(editing), []);
  const editingCtx = useMemo(() => ({ setEditing }), [setEditing]);
  const collapsed = Platform.OS === "web" ? viewportShort : inputFocused || keyboardOpen;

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
      <AppShell>
        <HeaderMesh
          bleedTop
          backgroundColor={collapsed ? colors.appBg : undefined}
          statusBarStyle={collapsed ? (isDark ? "light" : "dark") : undefined}
        >
          <View style={{ flex: 1 }}>
            <View style={collapsed ? { display: "none" } : { flex: 1 }}>
              <GlassToggles />

              <View style={compact
                ? { flexDirection: "row", justifyContent: "center", alignItems: "center", paddingTop: 8, paddingBottom: 16, gap: 8 }
                : { flex: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: 24, paddingVertical: 8 }}>
                <IconImage name="app-logo" size={compact ? 36 : 64} style={{ marginBottom: compact ? 0 : 8 }} />
                <AppText weight="700" size={compact ? 17 : 23} color="#fff" center>{t("appName")}</AppText>
                {!compact ? <AppText size={13} color="rgba(255,255,255,0.85)" center style={{ marginTop: 4 }}>{t("tagline")}</AppText> : null}
              </View>
            </View>

            {sheet}
          </View>
        </HeaderMesh>
      </AppShell>
    </AuthEditingContext.Provider>
  );
}
