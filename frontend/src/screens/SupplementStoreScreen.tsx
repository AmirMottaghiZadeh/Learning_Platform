import { useQuery } from "@tanstack/react-query";
import { StatusBar } from "expo-status-bar";
import React, { useState } from "react";
import { Pressable, View } from "react-native";
import Svg, { Circle, Path, Rect } from "react-native-svg";
import { TextInput } from "@/components/primitives/TextInput";

import { supplementsApi } from "@/api/endpoints";
import { SupplementCategory, SupplementMonographListItem, SupplementStore } from "@/api/types";
import { useBleedTop } from "@/components/AppShell";
import { ChromeButton, LangToggleButton } from "@/components/ScreenChrome";
import { ThemeToggleButton } from "@/components/ThemeToggleButton";
import { AppText } from "@/components/primitives/AppText";
import { Botanical } from "@/components/primitives/Botanical";
import { Chevron } from "@/components/primitives/Chevron";
import { LoadingState } from "@/components/primitives/LoadingState";
import { Screen } from "@/components/primitives/Screen";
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

/** One line glyph per shelf, drawn at the row's own colour. Shelves the app
 * has no drawing for fall back to a leaf -- every shelf is a plant or a
 * nutrient, so a leaf never reads as wrong. */
function ShelfGlyph({ shelf, color }: { shelf: string; color: string }) {
  const stroke = { stroke: color, strokeWidth: 1.7, fill: "none", strokeLinecap: "round", strokeLinejoin: "round" } as const;
  return (
    <Svg width={20} height={20} viewBox="0 0 24 24">
      {shelf === "vitamin" ? (
        <>
          <Circle cx="12" cy="12" r="4" {...stroke} />
          <Path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2" {...stroke} />
        </>
      ) : shelf === "mineral" ? (
        <Path d="M12 3l7 4v6c0 4-3 7-7 8-4-1-7-4-7-8V7l7-4Z" {...stroke} />
      ) : shelf === "amino_acid" ? (
        <Path d="M4 14c3-6 5-8 8-8s5 2 8 8M6 18c2-3 4-4 6-4s4 1 6 4" {...stroke} />
      ) : shelf === "fatty_acid" ? (
        <>
          <Path d="M7 20c0-6 3-11 10-14 0 8-4 13-10 14Z" {...stroke} />
          <Path d="M7 20c2-4 4-6 7-8" {...stroke} />
        </>
      ) : shelf === "enzyme" ? (
        <>
          <Path d="M6 4v6a6 6 0 0 0 12 0V4" {...stroke} />
          <Path d="M12 16v4" {...stroke} />
        </>
      ) : shelf === "probiotic" ? (
        <>
          <Rect x="4" y="7" width="16" height="10" rx="5" {...stroke} />
          <Path d="M12 7v10" {...stroke} />
        </>
      ) : (
        <>
          <Path d="M12 21c0-7 3-12 8-15 0 9-4 14-8 15Z" {...stroke} />
          <Path d="M12 21c0-5-2-9-6-11 0 6 3 10 6 11Z" {...stroke} />
        </>
      )}
    </Svg>
  );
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

  const { data: shelves, isLoading, isError, refetch, isRefetching } = useQuery({
    queryKey: ["supplement-categories", store],
    queryFn: () => supplementsApi.categories(store),
    staleTime: 10 * 60_000,
  });
  const { data: hits, isFetching: hitsLoading, isError: hitsError } = useQuery({
    queryKey: ["supplement-search", store, query],
    queryFn: () => supplementsApi.monographs(store, { q: query }),
    enabled: searching,
    staleTime: 0,
  });

  const title = t(copy.title);
  // Where the word that takes the brass begins; -1 leaves the title whole.
  const titleTailIndex = isFa ? title.indexOf("نامه") : -1;
  const total = (shelves ?? []).reduce((sum, shelf) => sum + shelf.count, 0);
  const featured = (shelves ?? []).reduce<SupplementCategory | null>(
    (best, shelf) => (best === null || shelf.count > best.count ? shelf : best),
    null,
  );

  return (
    <Screen padded={false} refreshing={isRefetching} onRefresh={refetch} keyboardShouldPersistTaps="handled">
      <StatusBar style="light" />

      {/* The store's own green band: the app's header colour, the botanical
          behind it, and the search card riding the seam. */}
      <View
        style={{
          backgroundColor: colors.headerMesh,
          paddingTop: bleedTop + 8,
          paddingHorizontal: 20,
          paddingBottom: 30,
          borderBottomLeftRadius: 30,
          borderBottomRightRadius: 30,
          overflow: "hidden",
        }}
      >
        <Botanical
          variant="sprig"
          size={190}
          color={colors.flipFrontInk}
          opacity={0.18}
          style={{ position: "absolute", ...(isFa ? { left: -46 } : { right: -46 }), top: 54 }}
        />

        <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between" }}>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
            <ChromeButton variant="chip" size={34} onPress={goBack} accessibilityLabel={isFa ? "بازگشت" : "Back"}>
              <Chevron back color={colors.flipFrontInk} />
            </ChromeButton>
            <AppText weight="600" size={11.5} color={colors.flipFrontSub} style={{ letterSpacing: 0.4 }}>
              {t(copy.title)}
            </AppText>
          </View>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
            <LangToggleButton variant="chip" size={34} />
            <ThemeToggleButton variant="chip" size={34} />
          </View>
        </View>

        {/* «مکمل‌نامه»: the second word carries the brass. English titles
            have no such split and stay in one colour. */}
        <AppText weight="900" size={30} color={colors.flipFrontInk} style={{ marginTop: 10, letterSpacing: -0.3 }}>
          {titleTailIndex > 0 ? (
            <>
              {title.slice(0, titleTailIndex)}
              <AppText weight="900" size={30} color={colors.brassOnAccent}>{title.slice(titleTailIndex)}</AppText>
            </>
          ) : (
            title
          )}
        </AppText>
        <AppText weight="500" size={12.5} color={colors.flipFrontSub} style={{ marginTop: 6, lineHeight: 20 }}>
          {t(copy.intro)}
        </AppText>
      </View>

      <View
        style={[
          {
            marginTop: -24,
            marginHorizontal: 20,
            height: 50,
            borderRadius: 16,
            backgroundColor: colors.cardBg,
            flexDirection: row,
            alignItems: "center",
            gap: 10,
            paddingHorizontal: 14,
            zIndex: 3,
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
            fontSize: 13.5,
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

      <View style={{ paddingHorizontal: 20, marginTop: 18 }}>
        {searching ? (
          <SearchResults store={store} hits={hits} loading={hitsLoading} failed={hitsError} />
        ) : isLoading ? (
          <LoadingState />
        ) : isError ? (
          <AppText weight="700" color={colors.denyLabel}>{t("loadFailed")}</AppText>
        ) : (
          <>
            <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between" }}>
              <AppText weight="800" size={10.5} color={colors.brassInk} style={{ letterSpacing: 1.6 }}>
                {t("storeShelvesKicker")}
              </AppText>
              <AppText weight="600" size={11.5} muted>
                {isFa
                  ? `${n(total)} مونوگراف · ${n((shelves ?? []).length)} دسته`
                  : `${n(total)} monographs · ${n((shelves ?? []).length)} categories`}
              </AppText>
            </View>

            <View style={{ marginTop: 10 }}>
              {(shelves ?? []).map((shelf, i) => (
                <ShelfCard
                  key={shelf.key}
                  store={store}
                  shelf={shelf}
                  tone={SHELF_TONES[i % SHELF_TONES.length](colors)}
                  isOpen={openShelf === shelf.key}
                  onToggle={() => setOpenShelf(openShelf === shelf.key ? null : shelf.key)}
                />
              ))}
            </View>

            {featured ? (
              <>
                <View style={{ flexDirection: row, alignItems: "center", gap: 10, marginTop: 14, marginBottom: 10 }}>
                  <View style={{ flex: 1, height: 1, backgroundColor: colors.border }} />
                  <AppText weight="800" size={10.5} color={colors.brassInk} style={{ letterSpacing: 1.4 }}>
                    {t("storeFeaturedShelf")}
                  </AppText>
                  <View style={{ flex: 1, height: 1, backgroundColor: colors.border }} />
                </View>
                <Pressable
                  accessibilityRole="button"
                  onPress={() => setOpenShelf(featured.key)}
                  style={({ pressed }) => ({
                    opacity: pressed ? 0.8 : 1,
                    flexDirection: row,
                    alignItems: "center",
                    gap: 12,
                    padding: 13,
                    borderRadius: 18,
                    backgroundColor: colors.brassBg,
                    borderWidth: 1,
                    borderStyle: "dashed",
                    borderColor: colors.brassBorder,
                  })}
                >
                  <View
                    style={{
                      width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center",
                      backgroundColor: colors.cardBg, borderWidth: 1, borderColor: colors.brassBorder,
                    }}
                  >
                    <ShelfGlyph shelf={featured.key} color={colors.brassInk} />
                  </View>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <AppText weight="800" size={14.5}>{isFa ? featured.title_fa : featured.title_en}</AppText>
                    <AppText weight="600" size={11.5} muted style={{ marginTop: 1 }}>
                      {n(featured.count)} {monographUnit(isFa, featured.count)}
                    </AppText>
                  </View>
                  <View
                    style={{
                      backgroundColor: colors.brassBg, borderWidth: 1, borderColor: colors.brassBorder,
                      borderRadius: 10, paddingHorizontal: 9, paddingVertical: 5,
                    }}
                  >
                    <AppText weight="800" size={12} color={colors.brassInk}>{n(featured.count)}</AppText>
                  </View>
                </Pressable>
              </>
            ) : null}
          </>
        )}
      </View>
    </Screen>
  );
}

/** The spine colours, one per shelf in order, drawn from the app's own
 * palette so light and dark mode both stay in the system. */
const SHELF_TONES: ((colors: ReturnType<typeof useTheme>["colors"]) => string)[] = [
  (c) => c.accent,
  (c) => c.cautLabel,
  (c) => c.specLabel,
  (c) => c.headerControlBg,
  (c) => c.brassInk,
];

/** One shelf of a store: a card that opens onto the monographs on it -- the
 * same outer-accordion rhythm the formulary's body-system cards use. */
function ShelfCard({
  store,
  shelf,
  tone,
  isOpen,
  onToggle,
}: {
  store: SupplementStore;
  shelf: SupplementCategory;
  tone: string;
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
    <View
      style={[
        {
          backgroundColor: colors.cardBg,
          borderRadius: 18,
          marginBottom: 9,
          overflow: "hidden",
          boxShadow: colors.cardShadow,
          // The shelf's colour, as the card's own starting edge.
          ...(isFa ? { borderRightWidth: 5, borderRightColor: tone } : { borderLeftWidth: 5, borderLeftColor: tone }),
        },
        shadows.raisedSm,
      ]}
    >
      <Pressable
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityState={{ expanded: isOpen }}
        style={{ paddingVertical: 13, paddingHorizontal: 14, flexDirection: row, alignItems: "center", gap: 12 }}
      >
        <View
          style={{
            width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center",
            backgroundColor: colors.softBg, borderWidth: 1, borderColor: colors.border, borderStyle: "dashed",
          }}
        >
          <ShelfGlyph shelf={shelf.key} color={tone} />
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <AppText weight="800" size={14.5}>{isFa ? shelf.title_fa : shelf.title_en}</AppText>
          <AppText weight="600" size={11.5} muted style={{ marginTop: 1 }}>
            {n(shelf.count)} {monographUnit(isFa, shelf.count)}
          </AppText>
        </View>
        <View
          style={{
            backgroundColor: colors.softBg, borderWidth: 1, borderColor: colors.border,
            borderRadius: 10, paddingHorizontal: 9, paddingVertical: 5,
          }}
        >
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
        <View
          key={hit.id}
          style={[
            { backgroundColor: colors.cardBg, borderRadius: 16, boxShadow: colors.cardShadow },
            shadows.raisedSm,
          ]}
        >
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
                backgroundColor: colors.brassBg, borderWidth: 1, borderColor: colors.brassBorder,
                borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, maxWidth: "46%",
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
