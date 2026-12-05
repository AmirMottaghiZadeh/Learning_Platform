import React from "react";
import Svg, { Circle, Path } from "react-native-svg";

/** The drawing kept for every mark: one stroke weight, round joins, no fill,
 * so a shelf icon reads as part of the same family as the app's other line
 * art. */
const S = {
  fill: "none",
  strokeWidth: 1.7,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

/** The two stores have their own mark, used beside the page title and on the
 * home tile: a capsule for مکمل‌نامه, a sprig for گیاه‌نامه. */
export function StoreMark({ store, size = 26, color }: { store: "supplement" | "herbal"; size?: number; color: string }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" aria-hidden focusable={false}>
      {store === "supplement" ? (
        <Path
          d="M5.5 14.5 14.5 5.5a3.5 3.5 0 0 1 5 5l-9 9a3.5 3.5 0 0 1-5-5ZM10 10l4 4"
          stroke={color}
          {...S}
        />
      ) : (
        <>
          <Path d="M12 21V9" stroke={color} {...S} />
          <Path d="M12 15c-4 0-6.5-2-7-6 4-.3 6.5 1.7 7 6Z" stroke={color} {...S} />
          <Path d="M12 11c3.5 0 6-2 6.5-5.5-3.7-.3-6 1.5-6.5 5.5Z" stroke={color} {...S} />
        </>
      )}
    </Svg>
  );
}

/** Every shelf the two stores can show, drawn on its own: the supplement
 * shelves from the snapshot's taxonomy, the herbal shelves from the
 * monograph's uses, and the excipient shelves the dataset also carries. A
 * shelf without a drawing falls back to a leaf rather than an empty tile. */
export function ShelfMark({ shelf, size = 20, color }: { shelf: string; size?: number; color: string }) {
  const p = { stroke: color, ...S };
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" aria-hidden focusable={false}>
      {shelf === "vitamin" ? (
        <>
          <Circle cx="12" cy="12" r="3.6" {...p} />
          <Path d="M12 2.8v2.6m0 13.2v2.6M2.8 12h2.6m13.2 0h2.6M5.5 5.5l1.8 1.8m9.4 9.4 1.8 1.8M18.5 5.5l-1.8 1.8m-9.4 9.4-1.8 1.8" {...p} />
        </>
      ) : shelf === "mineral" ? (
        <>
          <Path d="M12 3 5 8.5 12 21l7-12.5L12 3Z" {...p} />
          <Path d="M5 8.5h14M12 3v18" {...p} />
        </>
      ) : shelf === "amino_acid" ? (
        <>
          <Circle cx="8.8" cy="12" r="4" {...p} />
          <Circle cx="15.2" cy="12" r="4" {...p} />
        </>
      ) : shelf === "fatty_acid" || shelf === "carrier_oil" ? (
        <>
          <Path d="M12 3.2c3.6 4.6 6 7.2 6 10.2a6 6 0 0 1-12 0c0-3 2.4-5.6 6-10.2Z" {...p} />
          <Path d="M9.6 15.2c.5 1 1.4 1.6 2.6 1.6" {...p} />
        </>
      ) : shelf === "enzyme" ? (
        <>
          <Path d="M9.2 3.2v6.2L4.6 17.7A2 2 0 0 0 6.4 21h11.2a2 2 0 0 0 1.8-3.3L14.8 9.4V3.2" {...p} />
          <Path d="M7.4 3.2h9.2M6.6 15.2h10.8" {...p} />
        </>
      ) : shelf === "probiotic" ? (
        <>
          <Circle cx="12" cy="12" r="4.6" {...p} />
          <Path d="M9.4 10.2h.01M14.6 13.8h.01M14.2 9.6h.01M12 7.4V4.6M12 19.4v-2.8M7.4 12H4.6M19.4 12h-2.8" {...p} />
        </>
      ) : shelf === "calm" ? (
        <>
          <Path d="M20 14.4A8.2 8.2 0 1 1 9.6 4a6.6 6.6 0 0 0 10.4 10.4Z" {...p} />
          <Path d="M16.4 17.2v2.6M15.1 18.5h2.6" {...p} />
        </>
      ) : shelf === "cardiovascular" ? (
        <Path d="M12 20.4S4.4 15.6 4.4 10.2A4.2 4.2 0 0 1 12 7.4a4.2 4.2 0 0 1 7.6 2.8c0 5.4-7.6 10.2-7.6 10.2Z" {...p} />
      ) : shelf === "glycemic" ? (
        <>
          <Path d="M12 3c3.4 4.4 5.6 6.9 5.6 9.7a5.6 5.6 0 0 1-11.2 0C6.4 9.9 8.6 7.4 12 3Z" {...p} />
          <Path d="M9 13.4l1.9-2 1.7 1.5 2.1-2.6" {...p} />
        </>
      ) : shelf === "digestive" ? (
        <Path d="M10.2 3.2v5.4a5 5 0 0 0 5 5 4 4 0 0 1 4 4 4.4 4.4 0 0 1-4.4 4.4 6 6 0 0 1-6-6V3.2M7.8 3.2h4.8" {...p} />
      ) : shelf === "liver" ? (
        <>
          <Path d="M4 11.4C6.4 7 12 5.4 16.4 7c2.6 1 3.2 4 1.2 6.2-2.8 3-9.4 3.4-11.8 1.4-1-.8-1.6-1.8-1.8-3.2Z" {...p} />
          <Path d="M10 9c1.4 2.2 2.8 3.7 4.4 4.8" {...p} />
        </>
      ) : shelf === "immune" ? (
        <>
          <Path d="M12 3 5 7v5.2c0 4 2.9 7 7 8.8 4.1-1.8 7-4.8 7-8.8V7l-7-4Z" {...p} />
          <Path d="m9 12 2.2 2.2L15.2 10" {...p} />
        </>
      ) : shelf === "respiratory" ? (
        <>
          <Path d="M12 3.4v9.2" {...p} />
          <Path d="M9.4 8.4c-3 0-5 2.6-5 5.6 0 2.8 1 4.8 2.8 4.8 1.6 0 2.2-1.8 2.2-4V8.4ZM14.6 8.4c3 0 5 2.6 5 5.6 0 2.8-1 4.8-2.8 4.8-1.6 0-2.2-1.8-2.2-4V8.4Z" {...p} />
        </>
      ) : shelf === "urinary" ? (
        <>
          <Path d="M9.2 5c3-1.8 5.8 1 5.8 5s-2.2 9-5.2 9-4.4-3-4.4-6 1-6.2 3.8-8Z" {...p} />
          <Path d="M8 9.6c1.4.4 2.4 1.4 2.8 2.8" {...p} />
        </>
      ) : shelf === "weight" ? (
        <Path d="M5 20h14M12 5.4v10.2m-3.6-3.6L12 15.6l3.6-3.6" {...p} />
      ) : shelf === "skin" ? (
        <Path d="m12 3.6 8 3.8-8 3.8-8-3.8 8-3.8Zm-8 8 8 3.8 8-3.8M4 15.8l8 3.8 8-3.8" {...p} />
      ) : shelf === "women" ? (
        <>
          <Circle cx="12" cy="9.4" r="5" {...p} />
          <Path d="M12 14.4v6.2M9.2 18h5.6" {...p} />
        </>
      ) : shelf === "men" ? (
        <>
          <Circle cx="10" cy="14" r="4.8" {...p} />
          <Path d="m13.6 10.4 6-6M14.4 4.4H20v5.6" {...p} />
        </>
      ) : shelf === "bones" ? (
        <Path d="M8.4 4.2a2.2 2.2 0 0 1 3.1 3.1l1.4 1.4 1.4-1.4a2.2 2.2 0 1 1 3.1 3.1l-1.4 1.4 1.4 1.4a2.2 2.2 0 1 1-3.1 3.1l-1.4-1.4-1.4 1.4a2.2 2.2 0 1 1-3.1-3.1l1.4-1.4-1.4-1.4a2.2 2.2 0 0 1 0-3.1Z" {...p} />
      ) : shelf === "eye" ? (
        <>
          <Path d="M2.8 12S6.6 6.2 12 6.2 21.2 12 21.2 12 17.4 17.8 12 17.8 2.8 12 2.8 12Z" {...p} />
          <Circle cx="12" cy="12" r="2.8" {...p} />
        </>
      ) : shelf === "energy" ? (
        <Path d="M13.2 2.8 6 13.2h5l-1.2 8 7.2-10.4h-5l1.2-8Z" {...p} />
      ) : shelf === "antioxidant" ? (
        <>
          <Circle cx="12" cy="12" r="2.2" {...p} />
          <Path d="M12 3.4c3.9 0 7 3.9 7 8.6s-3.1 8.6-7 8.6-7-3.9-7-8.6 3.1-8.6 7-8.6Z" {...p} />
          <Path d="M5.8 7.6c2-2.6 6.6-3.2 9.6-1.2" {...p} />
        </>
      ) : shelf === "flavor" ? (
        <>
          <Circle cx="12" cy="12" r="2.4" {...p} />
          <Path d="M12 9.6c0-3 1.4-5 3.4-6 .8 2.4-.2 4.8-3.4 6ZM12 14.4c0 3-1.4 5-3.4 6-.8-2.4.2-4.8 3.4-6ZM9.6 12c-3 0-5-1.4-6-3.4 2.4-.8 4.8.2 6 3.4ZM14.4 12c3 0 5 1.4 6 3.4-2.4.8-4.8-.2-6-3.4Z" {...p} />
        </>
      ) : shelf === "excipient" ? (
        <Path d="M3.4 7.6 12 3.4l8.6 4.2v8.8L12 20.6l-8.6-4.2V7.6Zm0 0L12 11.8l8.6-4.2M12 11.8v8.8" {...p} />
      ) : shelf === "other" || shelf === "other_supplement" ? (
        <>
          <Circle cx="12" cy="12" r="8.4" {...p} />
          <Path d="M8 12h.01M12 12h.01M16 12h.01" {...p} />
        </>
      ) : (
        <>
          <Path d="M12 21c0-7 3-12 8-15 0 9-4 14-8 15Z" {...p} />
          <Path d="M12 21c0-5-2-9-6-11 0 6 3 10 6 11Z" {...p} />
        </>
      )}
    </Svg>
  );
}
