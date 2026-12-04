import { useQuery } from "@tanstack/react-query";
import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { TextInput } from "@/components/primitives/TextInput";

import { supplementsApi } from "@/api/endpoints";
import { SupplementCategory, SupplementMonographListItem, SupplementStore } from "@/api/types";
import { ScreenChrome } from "@/components/ScreenChrome";
import { AppText } from "@/components/primitives/AppText";
import { Card } from "@/components/primitives/Card";
import { Chevron } from "@/components/primitives/Chevron";
import { LoadingState } from "@/components/primitives/LoadingState";
import { Screen } from "@/components/primitives/Screen";
import { useDebounced } from "@/hooks/useDebounced";
import { useLang } from "@/i18n/LanguageProvider";
import { StringKey } from "@/i18n/strings";
import { useNav } from "@/store/nav";
import { fontFamily } from "@/theme/fonts";
import { useTheme } from "@/theme/ThemeProvider";
import { spacing } from "@/theme/tokens";

/** The two stores are one screen with two words changed: the same search box,
 * the same shelf accordion, the same monograph row as the drug formulary. */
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

export function SupplementStoreScreen({ store }: { store: SupplementStore }) {
  const copy = COPY[store];
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const goBack = useNav((s) => s.goBack);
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

  const total = (shelves ?? []).reduce((sum, shelf) => sum + shelf.count, 0);

  return (
    <Screen refreshing={isRefetching} onRefresh={refetch} keyboardShouldPersistTaps="handled">
      <ScreenChrome title={t(copy.title)} onBack={goBack} />

      <View
        style={{
          flexDirection: row,
          alignItems: "center",
          gap: 8,
          backgroundColor: colors.inputBg,
          boxShadow: colors.cardShadow,
          borderRadius: 14,
          paddingHorizontal: 14,
          paddingVertical: 11,
          marginBottom: spacing.md,
        }}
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
            fontFamily: fontFamily("600"),
            fontSize: 14,
            color: colors.ink,
            textAlign: isFa ? "right" : "left",
            padding: 0,
          }}
        />
        {hitsLoading && searching ? (
          <AppText muted size={12}>
            …
          </AppText>
        ) : q ? (
          <Pressable accessibilityRole="button" onPress={() => setQ("")} hitSlop={10} accessibilityLabel={t("clearSearch")}>
            <AppText muted weight="700" size={17} style={{ lineHeight: 20 }}>
              ×
            </AppText>
          </Pressable>
        ) : null}
      </View>

      {searching ? (
        <SearchResults store={store} hits={hits} loading={hitsLoading} failed={hitsError} />
      ) : isLoading ? (
        <LoadingState />
      ) : isError ? (
        <Card>
          <AppText weight="700" color={colors.denyLabel}>
            {t("loadFailed")}
          </AppText>
        </Card>
      ) : (
        <>
          <View
            style={{
              backgroundColor: colors.accent + "10",
              borderRadius: 16,
              padding: 14,
              marginBottom: spacing.md,
            }}
          >
            <AppText weight="800" size={13.5} style={{ lineHeight: 22 }}>
              {t(copy.intro)}
            </AppText>
            <AppText muted weight="600" size={12} style={{ marginTop: 6 }}>
              {isFa
                ? `${n(total)} مونوگراف در ${n((shelves ?? []).length)} دسته`
                : `${n(total)} monographs in ${n((shelves ?? []).length)} categories`}
            </AppText>
          </View>

          {(shelves ?? []).map((shelf) => (
            <ShelfCard
              key={shelf.key}
              store={store}
              shelf={shelf}
              isOpen={openShelf === shelf.key}
              onToggle={() => setOpenShelf(openShelf === shelf.key ? null : shelf.key)}
            />
          ))}

          <View
            style={[
              { backgroundColor: colors.softBg, borderRadius: 16, padding: 14, marginTop: spacing.xs },
              shadows.raisedSm,
            ]}
          >
            <AppText muted weight="600" size={11.5} style={{ lineHeight: 20 }}>
              {isFa
                ? "محصولات این بخش از فهرست محصولات ثبت‌شده در سامانهٔ سازمان غذا و دارو به مواد مؤثره برچسب خورده‌اند."
                : "Products are tagged to their active ingredients from the products registered with Iran's Food and Drug Administration."}
            </AppText>
          </View>
        </>
      )}
    </Screen>
  );
}

/** One shelf of a store: a card that opens onto the monographs on it -- the
 * same outer-accordion rhythm the formulary's body-system cards use. */
function ShelfCard({
  store,
  shelf,
  isOpen,
  onToggle,
}: {
  store: SupplementStore;
  shelf: SupplementCategory;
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
          boxShadow: colors.cardShadow,
          marginBottom: spacing.md,
          overflow: "hidden",
        },
        shadows.raisedSm,
      ]}
    >
      <Pressable onPress={onToggle} style={{ padding: 16, flexDirection: row, alignItems: "center", gap: 12 }}>
        <View
          style={{
            width: 42,
            height: 42,
            borderRadius: 13,
            backgroundColor: colors.accent + "1a",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <AppText weight="900" size={16} color={colors.accent}>
            {n(shelf.count)}
          </AppText>
        </View>
        <View style={{ flex: 1 }}>
          <AppText weight="900" size={15}>
            {isFa ? shelf.title_fa : shelf.title_en}
          </AppText>
          <AppText muted weight="600" size={12} style={{ marginTop: 2 }}>
            {n(shelf.count)} {monographUnit(isFa, shelf.count)}
          </AppText>
        </View>
        <AppText muted size={13} weight="800">
          {isOpen ? "▲" : "▼"}
        </AppText>
      </Pressable>

      {isOpen ? (
        <View style={{ paddingHorizontal: 12, paddingBottom: 12, gap: 6 }}>
          {isLoading ? (
            <AppText muted weight="600" size={12} style={{ padding: 8 }}>
              …
            </AppText>
          ) : isError ? (
            <AppText weight="700" size={12.5} color={colors.denyLabel} style={{ padding: 8 }}>
              {t("loadFailed")}
            </AppText>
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
                  <AppText weight="800" size={13}>
                    {isFa ? item.name_fa : item.name_en}
                  </AppText>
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
      <AppText weight="700" color={colors.denyLabel} style={{ paddingVertical: 12 }}>
        {t("loadFailed")}
      </AppText>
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
              <AppText weight="800" size={15}>
                {isFa ? hit.name_fa : hit.name_en}
              </AppText>
              <MonographSubtitle item={hit} isFa={isFa} />
            </View>
            <View
              style={{
                backgroundColor: colors.accent + "14",
                borderRadius: 999,
                paddingHorizontal: 10,
                paddingVertical: 4,
                maxWidth: "46%",
              }}
            >
              <AppText weight="700" size={11.5} color={colors.accent} numberOfLines={1}>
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
