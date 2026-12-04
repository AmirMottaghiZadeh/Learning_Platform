import React, { useMemo } from "react";
import { View } from "react-native";

import { AppText } from "@/components/primitives/AppText";
import { useLang } from "@/i18n/LanguageProvider";
import { useTheme } from "@/theme/ThemeProvider";
import { parseLessonText } from "@/utils/lessonText";

/** One section's plain text, drawn the way the app draws long reading
 * content: bulleted lines as bullets, a line that opens on "label:" with
 * that label bold. Shared by the drug lessons and the supplement/herbal
 * monographs, so a monograph reads exactly like a drug lesson. */
export function ProseText({ text, color, bulletColor }: { text: string; color: string; bulletColor?: string }) {
  const { colors } = useTheme();
  const { row } = useLang();
  const blocks = useMemo(() => parseLessonText(text), [text]);

  return (
    <View style={{ gap: 10 }}>
      {blocks.map((b, i) => {
        const isBullet = b.kind === "bullet";
        const size = isBullet ? 14.5 : 15;
        // Every line of a block lives in one text node, separated by "\n":
        // a new line, never the gap between blocks.
        const body = (
          <AppText
            size={size}
            weight="500"
            color={color}
            style={{ flex: isBullet ? 1 : undefined, lineHeight: isBullet ? 24 : 28 }}
          >
            {b.lines.map((line, j) => (
              <React.Fragment key={j}>
                {j > 0 ? "\n" : null}
                {line.label ? (
                  <AppText weight="800" size={size} color={colors.ink}>
                    {line.label}:{" "}
                  </AppText>
                ) : null}
                {line.text}
              </React.Fragment>
            ))}
          </AppText>
        );
        if (!isBullet) return <React.Fragment key={i}>{body}</React.Fragment>;
        return (
          <View key={i} style={{ flexDirection: row, gap: 8 }}>
            <AppText weight="700" size={size} color={bulletColor ?? colors.accent}>
              •
            </AppText>
            {body}
          </View>
        );
      })}
    </View>
  );
}
