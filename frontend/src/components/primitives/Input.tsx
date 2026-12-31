import React, { useContext, useState } from "react";
import { Platform, Pressable, TextInputProps, View } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";
import { TextInput } from "@/components/primitives/TextInput";

import { useLang } from "@/i18n/LanguageProvider";
import { useAuthEditing } from "@/components/authEditing";
import { useTheme } from "@/theme/ThemeProvider";
import { fontFamily } from "@/theme/fonts";
import { radius } from "@/theme/tokens";
import { SquircleView } from "./SquircleView";
import { CardSurface } from "./Card";
import { AppText } from "./AppText";

type Props = TextInputProps & { label?: string; auth?: boolean };

function EyeIcon({ off, color }: { off: boolean; color: string }) {
  return (
    <Svg width={20} height={20} viewBox="0 0 24 24" fill="none">
      {off ? (
        <>
          <Path
            d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"
            stroke={color}
            strokeWidth={1.8}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <Path d="M1 1l22 22" stroke={color} strokeWidth={1.8} strokeLinecap="round" />
        </>
      ) : (
        <>
          <Path
            d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"
            stroke={color}
            strokeWidth={1.8}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <Circle cx={12} cy={12} r={3} stroke={color} strokeWidth={1.8} />
        </>
      )}
    </Svg>
  );
}

export function Input({ label, auth, secureTextEntry, ...props }: Props) {
  const { colors, isDark, shadows } = useTheme();
  const nested = useContext(CardSurface);
  const { dir, isFa } = useLang();
  const authEditing = useAuthEditing();
  const [focused, setFocused] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const hasEye = !!secureTextEntry;
  const input = (
    <TextInput
      placeholderTextColor={colors.muted}
      accessibilityLabel={label}
      {...props}
      secureTextEntry={secureTextEntry && !revealed}
      onFocus={(event) => { setFocused(true); authEditing?.setEditing(true); props.onFocus?.(event); }}
      onBlur={(event) => { setFocused(false); authEditing?.setEditing(false); props.onBlur?.(event); }}
      style={[
        {
          fontFamily: fontFamily("500"),
          fontSize: 15,
          color: colors.ink,
          textAlign: dir === "rtl" ? "right" : "left",
          writingDirection: dir,
          padding: 0,
        },
        props.style,
        auth && {
          minHeight: 52, width: "100%", backgroundColor: "transparent", borderWidth: 0,
          ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : {}),
        },
        hasEye && { flex: 1, minWidth: 0, width: "auto" },
      ]}
    />
  );
  const field = (
    <SquircleView
      style={[!nested && shadows.surface, {
        minHeight: auth ? 54 : 48,
        borderRadius: radius.input,
        backgroundColor: auth ? (focused ? colors.leitnerActiveBg : isDark ? colors.softBg : colors.appBg)
          : focused ? colors.leitnerActiveBg : nested ? colors.softBg : colors.inputBg,
        paddingHorizontal: 16,
        justifyContent: "center",
      }]}
    >
      {hasEye ? (
        // The eye sits at the left edge of the box in both layouts; direction
        // is pinned on web so the row order is physical, matching native.
        <View
          style={[
            { flexDirection: "row", alignItems: "center", columnGap: 10 },
            Platform.OS === "web" ? ({ direction: "ltr" } as object) : null,
          ]}
        >
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={revealed ? (isFa ? "پنهان کردن رمز عبور" : "Hide password") : isFa ? "نمایش رمز عبور" : "Show password"}
            hitSlop={8}
            onPress={() => setRevealed((v) => !v)}
            style={{ paddingVertical: 8 }}
          >
            <EyeIcon off={revealed} color={colors.muted} />
          </Pressable>
          {input}
        </View>
      ) : (
        input
      )}
    </SquircleView>
  );
  return label ? <View style={{ gap: 5 }}><AppText size={13} weight="700">{label}</AppText>{field}</View> : field;
}
