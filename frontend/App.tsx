import { PersistQueryClientProvider } from "@tanstack/react-query-persist-client";
import { StatusBar } from "expo-status-bar";
import React, { useEffect } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { CACHE_BUSTER, CACHE_MAX_AGE, queryClient, queryPersister } from "@/api/queryClient";
import { UpdatePrompt } from "@/components/UpdatePrompt";
import { PlanLimitModal } from "@/components/PlanLimitModal";
import { SubscriptionExpiryModal } from "@/components/SubscriptionExpiryModal";
import { LoadingState } from "@/components/primitives/LoadingState";
import { LanguageProvider, useLang } from "@/i18n/LanguageProvider";
import { Navigator } from "@/navigation/Navigator";
import { useOfflineBoot } from "@/offline/boot";
import { registerServiceWorker } from "@/offline/serviceWorker";
import { initializeInstall } from "@/pwa/install";
import { useAuth } from "@/store/auth";
import { ThemeProvider, useTheme } from "@/theme/ThemeProvider";
import { useAppFonts } from "@/theme/fonts";
import { TypographyProvider, useTypography } from "@/theme/TypographyProvider";
import { TourProvider } from "@/tour/TourContext";
import { TourOverlay } from "@/tour/TourOverlay";
import { useActivity } from "@/activity/useActivity";
import { ActivityCapture } from "@/activity/ActivityCapture";
import { useSupportNotifications } from "@/notifications/useSupportNotifications";
import { SupportAlerts } from "@/components/SupportAlerts";

registerServiceWorker();
initializeInstall();

/** Status bar text dark on the light theme, light on the dark one -- "auto"
 * would follow the phone's dark mode, not the app's theme. */
function ThemedStatusBar() {
  const { isDark } = useTheme();
  return <StatusBar style={isDark ? "light" : "dark"} />;
}

function Gate() {
  const [fontsLoaded] = useAppFonts();
  const themeReady = useTheme().ready;
  const langReady = useLang().ready;
  const typographyReady = useTypography().ready;
  const hydrate = useAuth((s) => s.hydrate);

  useEffect(() => {
    hydrate();
  }, [hydrate]);
  // Offline UpToDate/Lexicomp packages: resume downloads, renew licenses.
  useOfflineBoot();
  useActivity();
  useSupportNotifications();

  if (!fontsLoaded || !themeReady || !langReady || !typographyReady) return <LoadingState />;
  return (
    <TourProvider>
      <ActivityCapture>
      <Navigator />
      {/* Any paid option hitting its plan or period limit (HTTP 402). */}
      <PlanLimitModal />
      {/* A subscription near its end (or ended): a reminder on every app open. */}
      <SubscriptionExpiryModal />
      {/* The section's guided tour, over everything but system dialogs. */}
      <TourOverlay />
      <SupportAlerts />
      {/* A newer published version: offered, or required, on opening. */}
      <UpdatePrompt />
      </ActivityCapture>
    </TourProvider>
  );
}

export default function App() {
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <LanguageProvider>
          <TypographyProvider>
          {/* Answers already fetched survive closing the app: restored from
              device storage on start, shown at once, refreshed in the
              background only when stale (see api/queryClient). */}
          <PersistQueryClientProvider
            client={queryClient}
            persistOptions={{ persister: queryPersister, maxAge: CACHE_MAX_AGE, buster: CACHE_BUSTER }}
          >
            <ThemedStatusBar />
            <Gate />
          </PersistQueryClientProvider>
          </TypographyProvider>
        </LanguageProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
