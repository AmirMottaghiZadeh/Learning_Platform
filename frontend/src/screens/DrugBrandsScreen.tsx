import { useInfiniteQuery } from "@tanstack/react-query";
import React, { useMemo, useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";

import { iranBrandsApi } from "@/api/endpoints";
import { IranDrugBrand } from "@/api/types";
import { ScreenChrome } from "@/components/ScreenChrome";
import { AppText } from "@/components/primitives/AppText";
import { Card } from "@/components/primitives/Card";
import { IconImage } from "@/components/primitives/IconImage";
import { TextInput } from "@/components/primitives/TextInput";
import { Screen } from "@/components/primitives/Screen";
import { useDebounced } from "@/hooks/useDebounced";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { fontFamily } from "@/theme/fonts";
import { spacing } from "@/theme/tokens";

const PAGE = 40;

/** Iranian market brands, from the IFDA stock list: search by brand, generic
 * name or supplier; the whole list is browsable page by page. */
export function DrugBrandsScreen() {
  const { isFa, row, n } = useLang();
  const { colors } = useTheme();
  const goBack = useNav((s) => s.goBack);
  const initialQuery = useNav((s) => s.params.query);
  const [q, setQ] = useState(typeof initialQuery === "string" ? initialQuery : "");
  const query = useDebounced(q.trim(), 250);

  const { data, isLoading, isError, refetch, isRefetching, fetchNextPage, hasNextPage, isFetchingNextPage } =
    useInfiniteQuery({
      queryKey: ["iran-brands", query],
      queryFn: ({ pageParam, signal }) =>
        iranBrandsApi.list({ search: query, page: pageParam, pageSize: PAGE, signal }),
      initialPageParam: 1,
      getNextPageParam: (last, pages) =>
        pages.flatMap((p) => p.results).length < last.count ? pages.length + 1 : undefined,
      staleTime: 5 * 60_000,
    });

  const rows = useMemo(() => data?.pages.flatMap((p) => p.results) ?? [], [data]);
  const total = data?.pages[0]?.count ?? 0;

  return (
    <Screen refreshing={isRefetching} onRefresh={refetch} keyboardShouldPersistTaps="handled">
      <ScreenChrome title={isFa ? "برندهای دارویی ایران" : "Iranian drug brands"} onBack={goBack} />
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
          accessibilityLabel={isFa ? "جست‌وجوی برند یا نام ژنریک" : "Search brand or generic name"}
          placeholder={isFa ? "جست‌وجوی برند، نام ژنریک یا شرکت…" : "Search brand, generic name or supplier…"}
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
        {q ? (
          <Pressable accessibilityRole="button" onPress={() => setQ("")} hitSlop={10} accessibilityLabel="clear">
            <AppText muted weight="700" size={17} style={{ lineHeight: 20 }}>
              ×
            </AppText>
          </Pressable>
        ) : null}
      </View>

      {isLoading ? (
        <View style={{ paddingVertical: 48, alignItems: "center" }}>
          <ActivityIndicator color={colors.accent} />
        </View>
      ) : isError ? (
        <Card>
          <AppText weight="700" color={colors.denyLabel}>
            {isFa ? "بارگذاری ناموفق بود." : "Could not load the list."}
          </AppText>
        </Card>
      ) : rows.length === 0 ? (
        <Card>
          <AppText muted weight="600" size={13} style={{ lineHeight: 22 }}>
            {isFa ? "برندی با این عبارت پیدا نشد." : "No brand matches this search."}
          </AppText>
        </Card>
      ) : (
        <>
          <AppText muted weight="700" size={12} style={{ marginBottom: 10 }}>
            {isFa ? `${n(total)} برند` : `${n(total)} brands`}
          </AppText>
          {rows.map((brand, i) => (
            <BrandRow key={`${brand.id}-${i}`} brand={brand} zebra={i % 2 === 1} />
          ))}
          {hasNextPage ? (
            <Pressable
              accessibilityRole="button"
              onPress={() => fetchNextPage()}
              disabled={isFetchingNextPage}
              style={{ alignItems: "center", paddingVertical: 16 }}
            >
              {isFetchingNextPage ? (
                <ActivityIndicator color={colors.accent} />
              ) : (
                <AppText weight="800" size={13} color={colors.accent}>
                  {isFa ? "برندهای بیشتر" : "More brands"}
                </AppText>
              )}
            </Pressable>
          ) : null}
        </>
      )}
    </Screen>
  );
}

function BrandRow({ brand, zebra }: { brand: IranDrugBrand; zebra: boolean }) {
  const { isFa, row } = useLang();
  const { colors } = useTheme();
  return (
    <Card
      style={{
        marginBottom: 8,
        backgroundColor: zebra ? colors.softBg : colors.cardBg,
        paddingVertical: 12,
        paddingHorizontal: 14,
      }}
    >
      <View style={{ flexDirection: row, alignItems: "flex-start", gap: 10 }}>
        <IconImage name="spec-general" size={18} style={{ marginTop: 2 }} />
        <View style={{ flex: 1 }}>
          <AppText weight="800" size={15} style={{ lineHeight: 22 }}>
            {brand.brand || brand.brand_name}
          </AppText>
          {brand.form ? (
            <AppText muted weight="600" size={12} style={{ marginTop: 2, lineHeight: 19 }}>
              {brand.form}
            </AppText>
          ) : null}
          <AppText size={12.5} color={colors.ink} style={{ marginTop: 6, lineHeight: 20 }}>
            {isFa ? "ژنریک: " : "Generic: "}
            {brand.generic || brand.generic_name}
          </AppText>
          <AppText muted weight="600" size={12} style={{ marginTop: 2, lineHeight: 19 }}>
            {isFa ? "شرکت تأمین‌کننده: " : "Supplier: "}
            {brand.company}
          </AppText>
        </View>
      </View>
    </Card>
  );
}
