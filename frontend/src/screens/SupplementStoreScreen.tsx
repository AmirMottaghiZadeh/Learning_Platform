import { useQuery } from "@tanstack/react-query";
import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { TextInput } from "@/components/primitives/TextInput";

import { ApiError } from "@/api/client";
import { supplementsApi } from "@/api/endpoints";
import { SupplementCategory, SupplementMonographListItem, SupplementStore } from "@/api/types";
import { useBleedTop } from "@/components/AppShell";
import { ChromeButton, LangToggleButton } from "@/components/ScreenChrome";
import { ThemeToggleButton } from "@/components/ThemeToggleButton";
import { AppText } from "@/components/primitives/AppText";
import { Chevron } from "@/components/primitives/Chevron";
import { Card } from "@/components/primitives/Card";
import { LoadingState } from "@/components/primitives/LoadingState";
import { Screen } from "@/components/primitives/Screen";
import { ShelfMark, StoreMark } from "@/components/primitives/SupplementMarks";
import { useDebounced } from "@/hooks/useDebounced";
import { useLang } from "@/i18n/LanguageProvider";
import { StringKey } from "@/i18n/strings";
import { useNav } from "@/store/nav";
import { fontFamily } from "@/theme/fonts";
import { useTheme } from "@/theme/ThemeProvider";

/** The two stores are one screen with two words changed: the same search box,
 * the same shelf list, the same monograph row as the drug formulary. */
const COPY: Record<SupplementStore, { title: StringKey; placeholder: StringKey; intro: StringKey }> = {
  supplement: {
    title: "supplementStoreLabel",
    placeholder: "storeSearchPlaceholderSupplement",
    intro: "storeIntroSupplement",
  },
  herbal: {
    title: "herbalStoreLabel",
    placeholder: "storeSearchPlaceholderHerbal",
    intro: "storeIntroHerbal",
  },
};

/** "monographs" / "monograph" -- English counts one out loud. */
function monographUnit(isFa: boolean, count: number): string {
  if (isFa) return "مونوگراف";
  return count === 1 ? "monograph" : "monographs";
}

/** The shelf colours, taken in order from the app's own palette so light and
 * dark mode both stay in the system; each tile is its colour at low alpha. */
function shelfTones(colors: ReturnType<typeof useTheme>["colors"]): string[] {
  return [colors.accent, colors.brassInk, colors.specLabel, colors.headerControlBg, colors.cautLabel, colors.denyLabel];
}

export function SupplementStoreScreen({ store }: { store: SupplementStore }) {
  const copy = COPY[store];
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const bleedTop = useBleedTop(true);
  const goBack = useNav((s) => s.goBack);
  const navigate = useNav((s) => s.navigate);
  const initialQuery = useNav((s) => s.params.query);
  const [q, setQ] = useState(typeof initialQuery === "string" ? initialQuery : "");
  const query = useDebounced(q.trim(), 250);
  const searching = query.length >= 2;
  const [openShelf, setOpenShelf] = useState<string | null>(null);

  const { data: shelves, isLoading, isError, error, refetch, isRefetching } = useQuery({
    queryKey: ["supplement-categories", store],
    queryFn: () => supplementsApi.categories(store),
    staleTime: 10 * 60_000,
  });
  const locked = error instanceof ApiError && error.status === 503;
  const { data: hits, isFetching: hitsLoading, isError: hitsError } = useQuery({
    queryKey: ["supplement-search", store, query],
    queryFn: () => supplementsApi.monographs(store, { q: query }),
    enabled: searching && !locked,
    staleTime: 0,
  });

  const tones = shelfTones(colors);
  const total = (shelves ?? []).reduce((sum, shelf) => sum + shelf.count, 0);
  const largest = (shelves ?? []).reduce((max, shelf) => Math.max(max, shelf.count), 0);

  return (
    <Screen padded={false} refreshing={isRefetching} onRefresh={refetch} keyboardShouldPersistTaps="handled">
      <View style={{ paddingTop: bleedTop + 8, paddingHorizontal: 20 }}>
        <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between" }}>
          <ChromeButton variant="control" size={34} onPress={goBack} accessibilityLabel={isFa ? "بازگشت" : "Back"}>
            <Chevron back color={colors.ink} />
          </ChromeButton>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
            <LangToggleButton variant="soft" size={34} />
            <ThemeToggleButton variant="soft" size={34} />
          </View>
        </View>

        {/* The store's own mark, beside the title it belongs to. */}
        <View style={{ flexDirection: row, alignItems: "center", gap: 14, marginTop: 18 }}>
          <View
            style={{
              width: 54,
              height: 54,
              borderRadius: 16,
              alignItems: "center",
              justifyContent: "center",
              backgroundColor: colors.accent + "10",
            }}
          >
            <StoreMark store={store} size={28} />
          </View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <AppText weight="900" size={29} style={{ letterSpacing: -0.6, lineHeight: 38 }}>
              {t(copy.title)}
            </AppText>
            <AppText weight="800" size={10.5} color={colors.brassInk} style={{ marginTop: 4 }}>
              {isFa
                ? `${n(total)} مونوگراف · ${n((shelves ?? []).length)} قفسه`
                : `${n(total)} monographs · ${n((shelves ?? []).length)} categories`}
            </AppText>
          </View>
        </View>
      </View>

      <View
        style={[
          {
            marginTop: 16,
            marginHorizontal: 20,
            height: 48,
            borderRadius: 16,
            backgroundColor: colors.cardBg,
            flexDirection: row,
            alignItems: "center",
            gap: 10,
            paddingHorizontal: 14,
          },
          shadows.surface,
        ]}
      >
        <AppText weight="800" size={16} color={q ? colors.accent : colors.muted} style={{ lineHeight: 20 }}>
          ⌕
        </AppText>
        <TextInput
          value={q}
          onChangeText={setQ}
          accessibilityLabel={t(copy.placeholder)}
          placeholder={t(copy.placeholder)}
          placeholderTextColor={colors.muted}
          autoCorrect={false}
          autoCapitalize="none"
          returnKeyType="search"
          style={{
            flex: 1,
            fontFamily: fontFamily("500"),
            fontSize: 13,
            color: colors.ink,
            textAlign: isFa ? "right" : "left",
            padding: 0,
          }}
        />
        {hitsLoading && searching ? (
          <AppText muted size={12}>…</AppText>
        ) : q ? (
          <Pressable accessibilityRole="button" onPress={() => setQ("")} hitSlop={10} accessibilityLabel={t("clearSearch")}>
            <AppText muted weight="700" size={17} style={{ lineHeight: 20 }}>×</AppText>
          </Pressable>
        ) : null}
      </View>

      <View style={{ paddingHorizontal: 20, paddingTop: 18 }}>
        {searching && !locked ? (
          <SearchResults store={store} hits={hits} loading={hitsLoading} failed={hitsError} />
        ) : isLoading ? (
          <LoadingState />
        ) : locked ? (
          <Card>
            <AppText weight="800" size={15} color={colors.accent}>{t("comingSoon")}</AppText>
            <AppText muted weight="600" size={13} style={{ marginTop: 6 }}>{t("lockedFeature")}</AppText>
          </Card>
        ) : isError ? (
          <AppText weight="700" color={colors.denyLabel}>{t("loadFailed")}</AppText>
        ) : (
          <>
            <AppText weight="800" size={10.5} color={colors.brassInk} style={{ marginBottom: 8 }}>
              {t("storeShelvesKicker")}
            </AppText>
            {(shelves ?? []).map((shelf, i) => (
              <ShelfCard
                key={shelf.key}
                store={store}
                shelf={shelf}
                tone={tones[i % tones.length]}
                share={largest ? shelf.count / largest : 0}
                isOpen={openShelf === shelf.key}
                onToggle={() => setOpenShelf(openShelf === shelf.key ? null : shelf.key)}
              />
            ))}
            <AppText muted weight="600" size={11} style={{ marginTop: 4, lineHeight: 19 }}>
              {t(copy.intro)}
            </AppText>
          </>
        )}
      </View>
    </Screen>
  );
}

/** One shelf of a store: a card that opens onto the monographs on it -- the
 * same outer-accordion rhythm the formulary's body-system cards use. The bar
 * under the name is the shelf's share of the largest shelf, so the store's
 * shape reads before anything is opened. */
function ShelfCard({
  store,
  shelf,
  tone,
  share,
  isOpen,
  onToggle,
}: {
  store: SupplementStore;
  shelf: SupplementCategory;
  tone: string;
  share: number;
  isOpen: boolean;
  onToggle: () => void;
}) {
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const navigate = useNav((s) => s.navigate);

  // Fetched the first time the shelf is opened, then cached: the store's
  // whole contents would be a needless payload while it's still closed.
  const { data: items, isLoading, isError } = useQuery({
    queryKey: ["supplement-shelf", store, shelf.key],
    queryFn: () => supplementsApi.monographs(store, { category: shelf.key }),
    enabled: isOpen,
    staleTime: 10 * 60_000,
  });

  return (
    <View style={[{ backgroundColor: colors.cardBg, borderRadius: 16, marginBottom: 9, overflow: "hidden" }, shadows.surface]}>
      <Pressable
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityState={{ expanded: isOpen }}
        style={{ paddingVertical: 12, paddingHorizontal: 14, flexDirection: row, alignItems: "center", gap: 12 }}
      >
        <View
          style={{
            width: 38,
            height: 38,
            borderRadius: 12,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: colors.accent + "10",
          }}
        >
          <ShelfMark shelf={shelf.key} size={27} />
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText weight="800" size={14}>{isFa ? shelf.title_fa : shelf.title_en}</AppText>
          <AppText weight="600" size={10.5} muted style={{ marginTop: 1 }}>
            {n(shelf.count)} {monographUnit(isFa, shelf.count)}
          </AppText>
          <View style={{ height: 4, borderRadius: 2, backgroundColor: colors.trackBg, marginTop: 7, overflow: "hidden" }}>
            <View
              style={{
                width: `${Math.max(6, share * 100)}%`,
                height: 4,
                borderRadius: 2,
                backgroundColor: tone,
                // The bar grows from the reading edge: right in Persian.
                alignSelf: isFa ? "flex-end" : "flex-start",
              }}
            />
          </View>
        </View>
        <View style={{ backgroundColor: colors.softBg, borderRadius: 9, paddingHorizontal: 8, paddingVertical: 4 }}>
          <AppText weight="800" size={12} color={colors.accent}>{n(shelf.count)}</AppText>
        </View>
        <AppText muted size={12} weight="800">{isOpen ? "▲" : "▼"}</AppText>
      </Pressable>

      {isOpen ? (
        <View style={{ paddingHorizontal: 12, paddingBottom: 12, gap: 6 }}>
          {isLoading ? (
            <AppText muted weight="600" size={12} style={{ padding: 8 }}>…</AppText>
          ) : isError ? (
            <AppText weight="700" size={12.5} color={colors.denyLabel} style={{ padding: 8 }}>{t("loadFailed")}</AppText>
          ) : (
            (items ?? []).map((item) => (
              <Pressable
                key={item.id}
                accessibilityRole="button"
                onPress={() => navigate("supplementMonograph", { store, id: item.id })}
                style={{
                  backgroundColor: colors.softBg,
                  borderRadius: 12,
                  padding: 11,
                  flexDirection: row,
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <View style={{ flex: 1, minWidth: 0 }}>
                  <AppText weight="800" size={13}>{isFa ? item.name_fa : item.name_en}</AppText>
                  <MonographSubtitle item={item} isFa={isFa} />
                </View>
                <Chevron />
              </Pressable>
            ))
          )}
        </View>
      ) : null}
    </View>
  );
}

/** The other-language name, when the monograph has one. */
function MonographSubtitle({ item, isFa }: { item: SupplementMonographListItem; isFa: boolean }) {
  const secondary = isFa ? item.name_en : item.name_fa;
  if (!secondary || secondary === (isFa ? item.name_fa : item.name_en)) return null;
  return (
    <AppText muted weight="600" size={11.5} style={{ marginTop: 1 }}>
      {secondary}
    </AppText>
  );
}

/** The search's answers in place of the shelves while a query is typed --
 * every match in the store, whatever shelf it sits on. */
function SearchResults({
  store,
  hits,
  loading,
  failed,
}: {
  store: SupplementStore;
  hits: SupplementMonographListItem[] | undefined;
  loading: boolean;
  failed: boolean;
}) {
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const navigate = useNav((s) => s.navigate);

  if (loading && !hits) return <LoadingState />;
  if (failed) {
    return (
      <AppText weight="700" color={colors.denyLabel} style={{ paddingVertical: 12 }}>{t("loadFailed")}</AppText>
    );
  }
  if (!hits || hits.length === 0) {
    return (
      <AppText muted weight="600" size={13} center style={{ paddingVertical: 24 }}>
        {t("storeSearchEmpty")}
      </AppText>
    );
  }

  return (
    <View style={{ gap: 8 }}>
      {hits.map((hit) => (
        <View key={hit.id} style={[{ backgroundColor: colors.cardBg, borderRadius: 16 }, shadows.surface]}>
          <Pressable
            accessibilityRole="button"
            onPress={() => navigate("supplementMonograph", { store, id: hit.id })}
            style={{ flexDirection: row, alignItems: "center", gap: 10, padding: 14 }}
          >
            <View style={{ flex: 1, minWidth: 0 }}>
              <AppText weight="800" size={15}>{isFa ? hit.name_fa : hit.name_en}</AppText>
              <MonographSubtitle item={hit} isFa={isFa} />
            </View>
            <View
              style={{
                backgroundColor: colors.brassBg,
                borderRadius: 999,
                paddingHorizontal: 10,
                paddingVertical: 4,
                maxWidth: "46%",
              }}
            >
              <AppText weight="700" size={11.5} color={colors.brassInk} numberOfLines={1}>
                {isFa ? hit.category_title_fa : hit.category_title_en}
              </AppText>
            </View>
            <Chevron />
          </Pressable>
        </View>
      ))}
      {hits.length >= 60 ? (
        <AppText muted weight="600" size={11.5} center style={{ paddingVertical: 8 }}>
          {isFa ? "نتیجه‌های بیشتری هست؛ نام دقیق‌تری بنویس." : "There are more matches — type a more exact name."}
        </AppText>
      ) : null}
    </View>
  );
}
