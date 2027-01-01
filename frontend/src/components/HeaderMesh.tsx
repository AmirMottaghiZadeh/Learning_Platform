import React from "react";
import { View } from "react-native";
import { StatusBar } from "expo-status-bar";

import { useBleedTop } from "@/components/AppShell";
import { useTheme } from "@/theme/ThemeProvider";

export function HeaderMesh({ children, bleedTop = false, testID, backgroundColor, statusBarStyle }: {
  children: React.ReactNode;
  bleedTop?: boolean;
  testID?: string;
  backgroundColor?: string;
  statusBarStyle?: "auto" | "inverted" | "light" | "dark";
}) {
  const { colors } = useTheme();
  const top = useBleedTop(bleedTop);

  return (
    <View testID={testID} style={{ flex: 1, paddingTop: top, backgroundColor: backgroundColor ?? colors.headerMesh }}>
      {bleedTop ? <StatusBar style={statusBarStyle ?? "light"} /> : null}
      {children}
    </View>
  );
}
