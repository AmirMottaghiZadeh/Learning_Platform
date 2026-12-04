import React from "react";
import { StyleProp, ViewStyle } from "react-native";
import Svg, { Circle, Path } from "react-native-svg";

/** The line-drawn botanical that sits behind the two stores' green header:
 * a sprig for the store index, a ringed branch for a single monograph. It is
 * decoration only -- hidden from screen readers, and drawn in the header's
 * own ink at low opacity so it never competes with the text. */
export function Botanical({
  variant,
  size = 180,
  color,
  opacity = 0.22,
  style,
}: {
  variant: "sprig" | "branch";
  size?: number;
  color: string;
  opacity?: number;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <Svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="none"
      stroke={color}
      strokeWidth={1.1}
      strokeLinecap="round"
      strokeLinejoin="round"
      opacity={opacity}
      style={style as never}
      aria-hidden
      focusable={false}
    >
      {variant === "sprig" ? (
        <>
          <Path d="M50 94V30" />
          <Path d="M50 64c-15 0-25-8-27-23 15-1 25 7 27 23Z" />
          <Path d="M50 50c13 0 23-7 25-21-14-1-23 6-25 21Z" />
          <Path d="M50 34c0-10 4-16 13-19 1 10-4 16-13 19Z" />
          <Circle cx="50" cy="20" r="3.2" />
        </>
      ) : (
        <>
          <Circle cx="50" cy="50" r="34" strokeDasharray="2 4" />
          <Circle cx="50" cy="50" r="26" />
          <Path d="M50 76V42" />
          <Path d="M50 62c-10 0-17-6-19-17 10-1 17 5 19 17Z" />
          <Path d="M50 54c9 0 16-5 17-15-9-1-16 5-17 15Z" />
        </>
      )}
    </Svg>
  );
}
