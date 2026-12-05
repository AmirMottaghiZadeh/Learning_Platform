import React from "react";
import Svg, { Circle, Ellipse, G, Path, Rect } from "react-native-svg";

import { useTheme } from "@/theme/ThemeProvider";

/**
 * The marks follow the app's icon set in assets/icons: a flat, filled
 * silhouette in the deep teal, a second tone in the pale mint, and one coral
 * detail -- never an outline. In the dark theme the two teals swap so the
 * silhouette stays on top of the card.
 */
const MINT_LIGHT = "#CDEBD8";
const MINT_DARK = "#1D3A30";
const CORAL_LIGHT = "#E0795F";
const CORAL_DARK = "#F08A6E";

function useMarks() {
  const { colors, isDark } = useTheme();
  return {
    base: colors.accent,
    inner: isDark ? MINT_DARK : MINT_LIGHT,
    coral: isDark ? CORAL_DARK : CORAL_LIGHT,
  };
}

/** The two stores have their own mark, used beside the page title and on the
 * home tile: a capsule for مکمل‌نامه, a sprig for گیاه‌نامه. */
export function StoreMark({ store, size = 26 }: { store: "supplement" | "herbal"; size?: number }) {
  const { base, inner, coral } = useMarks();
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" aria-hidden focusable={false}>
      {store === "supplement" ? (
        <>
          <G transform="rotate(-45 12 12)">
            <Rect x="4.4" y="8.2" width="15.2" height="7.6" rx="3.8" fill={base} />
            <Path d="M12 8.2h3.8a3.8 3.8 0 1 1 0 7.6H12z" fill={inner} />
          </G>
          <Circle cx="18.6" cy="5.4" r="1.7" fill={coral} />
        </>
      ) : (
        <>
          <Path d="M12 21.4V9.2" stroke={base} strokeWidth="2.2" strokeLinecap="round" />
          <Path d="M12 15.4c-3.7.2-6.5-1.8-7.5-5.6 3.9-.4 6.7 1.4 7.5 5.6Z" fill={base} />
          <Path d="M12 11.6c3.1-.2 5.5-2.1 6.3-5.4-3.5-.3-5.9 1.5-6.3 5.4Z" fill={inner} />
          <Circle cx="16.9" cy="4.6" r="1.7" fill={coral} />
        </>
      )}
    </Svg>
  );
}

/** Every shelf the two stores can show, drawn on its own: the supplement
 * shelves from the snapshot's taxonomy, the herbal shelves from the
 * monograph's uses, and the excipient shelves the dataset also carries. A
 * shelf without a drawing falls back to a leaf rather than an empty tile. */
export function ShelfMark({ shelf, size = 20 }: { shelf: string; size?: number }) {
  const { base, inner, coral } = useMarks();
  const ray = { stroke: inner, strokeWidth: 2, strokeLinecap: "round" as const };

  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" aria-hidden focusable={false}>
      {shelf === "vitamin" ? (
        <>
          <Circle cx="12" cy="12" r="5" fill={base} />
          <Path d="M12 2.4v2.6m0 14v2.6M2.4 12h2.6m14 0h2.6M5.3 5.3l1.9 1.9m9.6 9.6 1.9 1.9M18.7 5.3l-1.9 1.9m-9.6 9.6-1.9 1.9" {...ray} strokeWidth="2.4" />
          <Circle cx="12" cy="12" r="1.9" fill={coral} />
        </>
      ) : shelf === "mineral" ? (
        <>
          <Path d="M7.6 3.8h8.8l3.8 5.4L12 20.8 1.8 9.2 7.6 3.8Z" fill={base} />
          <Path d="M7.6 3.8h8.8l3.8 5.4H1.8L7.6 3.8Z" fill={inner} />
          <Path d="M12 9.2l2.5 3.3H9.5L12 9.2Z" fill={coral} />
        </>
      ) : shelf === "amino_acid" ? (
        <>
          <Circle cx="9" cy="12" r="5.2" fill={base} />
          <Circle cx="15.2" cy="12" r="5.2" fill={inner} />
          <Circle cx="12.1" cy="12" r="1.3" fill={coral} />
        </>
      ) : shelf === "fatty_acid" || shelf === "carrier_oil" ? (
        <>
          <Path d="M12 2.8c3.9 4.9 6.2 7.6 6.2 10.6a6.2 6.2 0 0 1-12.4 0C5.8 10.4 8.1 7.7 12 2.8Z" fill={base} />
          <Path d="M9.4 14.4c.4 1.7 1.6 2.7 3.2 2.9" stroke={inner} strokeWidth="2" fill="none" strokeLinecap="round" />
          <Circle cx="15.4" cy="16.2" r="1.3" fill={coral} />
        </>
      ) : shelf === "enzyme" ? (
        <>
          <Path d="M9.4 3.2h5.2v5.6l4 7.4A2.6 2.6 0 0 1 16.3 20H7.7a2.6 2.6 0 0 1-2.3-3.8l4-7.4V3.2Z" fill={base} />
          <Path d="M7.1 14.2h9.8l1.7 2.6A2.6 2.6 0 0 1 16.3 20H7.7a2.6 2.6 0 0 1-2.3-3.6l1.7-2.2Z" fill={inner} />
          <Circle cx="10.4" cy="16.8" r="1.1" fill={coral} />
        </>
      ) : shelf === "probiotic" ? (
        <>
          <Circle cx="12" cy="12" r="6.8" fill={base} />
          <Circle cx="9.9" cy="9.9" r="1.6" fill={inner} />
          <Circle cx="14.2" cy="13.9" r="1.6" fill={inner} />
          <Circle cx="14.6" cy="9.2" r="1.5" fill={coral} />
        </>
      ) : shelf === "calm" ? (
        <>
          <Path d="M20.4 14.6A8.6 8.6 0 1 1 9.4 3.6a6.9 6.9 0 0 0 11 11Z" fill={base} />
          <Path d="M17.4 5.2l.7 1.9 1.9.7-1.9.7-.7 1.9-.7-1.9-1.9-.7 1.9-.7.7-1.9Z" fill={coral} />
        </>
      ) : shelf === "cardiovascular" ? (
        <>
          <Path d="M12 20.8S3.8 15.6 3.8 9.9A4.6 4.6 0 0 1 12 6.6a4.6 4.6 0 0 1 8.2 3.3c0 5.7-8.2 10.9-8.2 10.9Z" fill={base} />
          <Path d="M6.2 11.8h2.9l1.6-2.6 2.2 4.9 1.8-3.1h3" stroke={inner} strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          <Path d="M16.3 15.4c.9 1.4 1.4 2.2 1.4 3a1.4 1.4 0 0 1-2.8 0c0-.8.5-1.6 1.4-3Z" fill={coral} />
        </>
      ) : shelf === "glycemic" ? (
        <>
          <Path d="M12 2.8c3.7 4.7 5.9 7.3 5.9 10.2a5.9 5.9 0 0 1-11.8 0C6.1 10.1 8.3 7.5 12 2.8Z" fill={base} />
          <Path d="M8.7 13.6l2-2.2 1.8 1.6 2.4-3" stroke={inner} strokeWidth="1.9" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          <Circle cx="15.2" cy="16.4" r="1.1" fill={coral} />
        </>
      ) : shelf === "digestive" ? (
        <>
          <Path d="M10.4 3.2h3.2v5.2c0 1.5.9 2.8 2.2 3.4a5 5 0 0 1-1.9 9.6 6.4 6.4 0 0 1-6.4-6.4V3.2Z" fill={base} />
          <Path d="M10.4 8.8c.2 3.3 2.1 5.3 4.5 6.2" stroke={inner} strokeWidth="1.9" fill="none" strokeLinecap="round" />
          <Circle cx="15.4" cy="15.6" r="1.1" fill={coral} />
        </>
      ) : shelf === "liver" ? (
        <>
          <Path d="M3.4 11.4C5.8 6.4 12.4 4.6 17 6.4c2.9 1.1 3.4 4.4 1.2 6.6-3 3-10 3.4-12.6 1.2-1-.9-1.7-1.8-2.2-2.8Z" fill={base} />
          <Path d="M9.8 8.8c1.6 2.4 3.2 4 5 5.2" stroke={inner} strokeWidth="1.9" fill="none" strokeLinecap="round" />
          <Circle cx="15.8" cy="14.6" r="1.1" fill={coral} />
        </>
      ) : shelf === "immune" ? (
        <>
          <Path d="M12 2.8 19.4 6.6v5.6c0 4.6-3.1 7.9-7.4 9.4-4.3-1.5-7.4-4.8-7.4-9.4V6.6L12 2.8Z" fill={base} />
          <Path d="m8.6 11.9 2.4 2.4 4.6-4.8" stroke={inner} strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </>
      ) : shelf === "respiratory" ? (
        <>
          <Path d="M12 3v9.4" stroke={base} strokeWidth="2.2" strokeLinecap="round" />
          <Path d="M9.4 8.6c-3.2 0-5.4 2.6-5.4 6 0 3 1.2 5.2 3 5.2 1.8 0 2.4-2 2.4-4.2V8.6Z" fill={base} />
          <Path d="M14.6 8.6c3.2 0 5.4 2.6 5.4 6 0 3-1.2 5.2-3 5.2-1.8 0-2.4-2-2.4-4.2V8.6Z" fill={inner} />
          <Circle cx="12" cy="5.2" r="1.1" fill={coral} />
        </>
      ) : shelf === "urinary" ? (
        <>
          <Path d="M9.4 4.6c3.2-1.7 6.2 1.2 6.2 5.6s-2.4 9.4-5.6 9.4S5.6 16.4 5.6 13.2c0-3.4 1.2-6.9 3.8-8.6Z" fill={base} />
          <Path d="M8.2 9.4c1.5.5 2.5 1.5 2.9 3" stroke={inner} strokeWidth="2" fill="none" strokeLinecap="round" />
          <Circle cx="11.8" cy="15.4" r="1.1" fill={coral} />
        </>
      ) : shelf === "weight" ? (
        <>
          <Path d="M12 3.2v10.2m-4.2-4 4.2 4.2 4.2-4.2" stroke={base} strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          <Rect x="4.4" y="17.4" width="15.2" height="3.4" rx="1.7" fill={inner} />
          <Circle cx="18" cy="6" r="1.4" fill={coral} />
        </>
      ) : shelf === "skin" ? (
        <>
          <Path d="M12 3.2 20.8 7.3 12 11.4 3.2 7.3 12 3.2Z" fill={base} />
          <Path d="M3.2 11.9 12 16l8.8-4.1M3.2 16.3 12 20.4l8.8-4.1" stroke={inner} strokeWidth="2.3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </>
      ) : shelf === "women" ? (
        <>
          <Circle cx="12" cy="8.8" r="5.4" fill={base} />
          <Rect x="10.7" y="13.6" width="2.6" height="7" rx="1.3" fill={base} />
          <Rect x="8.7" y="16.9" width="6.6" height="2.6" rx="1.3" fill={coral} />
        </>
      ) : shelf === "men" ? (
        <>
          <Circle cx="10" cy="14" r="5" fill={base} />
          <Path d="m13.6 10.4 5.8-5.8M14.6 4.4h5.2v5.2" stroke={base} strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          <Circle cx="10" cy="14" r="1.4" fill={coral} />
        </>
      ) : shelf === "bones" ? (
        <>
          <Path d="M8 3.7a2.6 2.6 0 0 1 3.7 3.7l1.6 1.6 1.6-1.6a2.6 2.6 0 1 1 3.7 3.7l-1.6 1.6 1.6 1.6a2.6 2.6 0 1 1-3.7 3.7l-1.6-1.6-1.6 1.6a2.6 2.6 0 1 1-3.7-3.7l1.6-1.6-1.6-1.6A2.6 2.6 0 0 1 8 3.7Z" fill={base} />
          <Path d="M12 9.2v5.6" stroke={inner} strokeWidth="2" strokeLinecap="round" />
        </>
      ) : shelf === "eye" ? (
        <>
          <Path d="M2.6 12S6.6 6.4 12 6.4 21.4 12 21.4 12 17.4 17.6 12 17.6 2.6 12 2.6 12Z" fill={base} />
          <Circle cx="12" cy="12" r="3.3" fill={inner} />
          <Circle cx="12" cy="12" r="1.4" fill={base} />
        </>
      ) : shelf === "energy" ? (
        <>
          <Path d="M13.4 2.6 5.8 13.4h5.2L9.8 21.4l7.6-10.8h-5.2l1.2-8Z" fill={base} />
          <Circle cx="17.6" cy="4.6" r="1.3" fill={coral} />
        </>
      ) : shelf === "antioxidant" ? (
        <>
          <Ellipse cx="12" cy="12" rx="8.2" ry="4.6" stroke={base} strokeWidth="2" fill="none" transform="rotate(-24 12 12)" />
          <Circle cx="12" cy="12" r="2.6" fill={base} />
          <Circle cx="12" cy="12" r="1.1" fill={inner} />
          <Circle cx="18.2" cy="8.6" r="1.3" fill={coral} />
        </>
      ) : shelf === "flavor" ? (
        <>
          <Path d="M12 10.6c0-3.4 1.4-5.4 3.4-6.4.9 2.6-.1 5.2-3.4 6.4Zm0 2.8c0 3.4-1.4 5.4-3.4 6.4-.9-2.6.1-5.2 3.4-6.4Zm-2.8-1.4c-3.4 0-5.4-1.4-6.4-3.4 2.6-.9 5.2.1 6.4 3.4Zm5.6 0c3.4 0 5.4 1.4 6.4 3.4-2.6.9-5.2-.1-6.4-3.4Z" fill={base} />
          <Circle cx="12" cy="12" r="1.9" fill={coral} />
        </>
      ) : shelf === "excipient" ? (
        <>
          <Path d="M3.2 7.6 12 3.2l8.8 4.4v8.8L12 20.8l-8.8-4.4Z" fill={base} />
          <Path d="M3.2 7.6 12 12l8.8-4.4" stroke={inner} strokeWidth="2.1" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          <Path d="M12 12v8.8" stroke={inner} strokeWidth="2.1" strokeLinecap="round" />
        </>
      ) : shelf === "other" || shelf === "other_supplement" ? (
        <>
          <Circle cx="12" cy="12" r="8.8" fill={base} />
          <Circle cx="8.2" cy="12" r="1.4" fill={inner} />
          <Circle cx="12" cy="12" r="1.4" fill={inner} />
          <Circle cx="15.8" cy="12" r="1.4" fill={coral} />
        </>
      ) : (
        <>
          <Path d="M12 20.8c0-6.8 2.9-11.6 7.8-14.6.2 8.8-3.6 13.4-7.8 14.6Z" fill={base} />
          <Path d="M12 20.8c0-4.9-2-8.7-5.8-10.7-.1 6.4 2.6 9.8 5.8 10.7Z" fill={inner} />
        </>
      )}
    </Svg>
  );
}
