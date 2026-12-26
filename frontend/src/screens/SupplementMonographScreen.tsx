import { useQuery } from "@tanstack/react-query";
import React, { useMemo, useState } from "react";
import { FlatList, Modal, Pressable, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { TextInput } from "@/components/primitives/TextInput";

import { ApiError } from "@/api/client";
import { supplementsApi } from "@/api/endpoints";
import { SupplementProduct, SupplementSection, SupplementStore } from "@/api/types";
import { useBleedTop } from "@/components/AppShell";
import { useNavClearance } from "@/components/BottomNav";
import { ChromeButton, LangToggleButton } from "@/components/ScreenChrome";
import { ThemeToggleButton } from "@/components/ThemeToggleButton";
import { AppText, ReadingTextScope } from "@/components/primitives/AppText";
import { Chevron } from "@/components/primitives/Chevron";
import { LoadingState } from "@/components/primitives/LoadingState";
import { ProseText } from "@/components/primitives/ProseText";
import { Screen } from "@/components/primitives/Screen";
import { StoreMark } from "@/components/primitives/SupplementMarks";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { fontFamily } from "@/theme/fonts";
import { useTheme } from "@/theme/ThemeProvider";

/** How many companies the share card lists before folding the rest into
 * "سایر": the point is the shape of the market, not every name. */
const TOP_COMPANIES = 4;

/** The monograph only previews the product list: a drug can carry two or
 * three hundred products, and the full, searchable list reads better in its
 * own sheet than as a long tail on the reading page. */
const PRODUCT_PREVIEW = 5;

/** One monograph, in the store's reading order: what it is, the numbers at a
 * glance, the other names it goes by, who makes it, then every section and a
 * preview of the products the ingredient is tagged to. */
export function SupplementMonographScreen() {
  const store: SupplementStore = useNav((s) => s.params.store) === "herbal" ? "herbal" : "supplement";
  const id = Number(useNav((s) => s.params.id ?? 0));
  const goBack = useNav((s) => s.goBack);
  const { t, isFa, n, row } = useLang();
  const { colors } = useTheme();
  const bleedTop = useBleedTop(true);
  const navClearance = useNavClearance();
  const [productsOpen, setProductsOpen] = useState(false);

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["supplement-monograph", store, id],
    queryFn: () => supplementsApi.monograph(store, id),
    enabled: !!id,
    staleTime: 30 * 60_000,
  });
  const locked = error instanceof ApiError && error.status === 503;

  const products = data?.products ?? [];

  // The payload carries every product, so the company shares are worked out
  // here rather than in another round trip.
  const companies = useMemo(() => {
    const counts = new Map<string, number>();
    for (const product of products) {
      const name = (product.producer || "").trim();
      if (name) counts.set(name, (counts.get(name) ?? 0) + 1);
    }
    const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1]);
    const top = sorted.slice(0, TOP_COMPANIES);
    const rest = sorted.slice(TOP_COMPANIES).reduce((sum, [, count]) => sum + count, 0);
    const total = products.length || 1;
    return {
      rows: top.map(([name, count]) => ({ name, count, share: count / total })),
      rest: rest ? { count: rest, share: rest / total } : null,
    };
  }, [products]);

  if (isLoading || !id) {
    return (
      <Screen padded={false}>
        <View style={{ paddingTop: bleedTop + 8 }}><LoadingState /></View>
      </Screen>
    );
  }
  if (isError || !data) {
    return (
      <Screen padded={false}>
        <View style={{ paddingTop: bleedTop + 8, paddingHorizontal: 20 }}>
          <ChromeButton variant="control" size={34} onPress={goBack} accessibilityLabel={isFa ? "بازگشت" : "Back"}>
            <Chevron back color={colors.ink} />
          </ChromeButton>
          {locked ? (
            <>
              <AppText weight="800" size={15} color={colors.accent} style={{ marginTop: 20 }}>{t("comingSoon")}</AppText>
              <AppText muted weight="600" size={13} style={{ marginTop: 6 }}>{t("lockedFeature")}</AppText>
            </>
          ) : (
            <AppText weight="700" color={colors.denyLabel} style={{ marginTop: 20 }}>{t("loadFailed")}</AppText>
          )}
        </View>
      </Screen>
    );
  }

  const name = isFa ? data.name_fa : data.name_en;
  const summary = data.sections.find((s) => s.key === "summary");
  const sections = data.sections.filter((s) => s.key !== "summary");
  const shelfTitle = isFa ? data.category_title_fa : data.category_title_en;
  const companiesCount = companies.rows.length + (companies.rest ? 1 : 0);
  const preview = products.slice(0, PRODUCT_PREVIEW);

  return (
    <View style={{ flex: 1 }}>
      <Screen padded={false} keyboardShouldPersistTaps="handled">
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

          <View style={{ flexDirection: row, alignItems: "center", gap: 14, marginTop: 18 }}>
            <View
              style={{
                width: 54,
                height: 54,
                borderRadius: 16,
                alignItems: "center",
                justifyContent: "center",
                backgroundColor: colors.softBg,
              }}
            >
              <StoreMark store={store} size={28} />
            </View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <AppText weight="900" size={29} style={{ letterSpacing: -0.6, lineHeight: 38 }} numberOfLines={2}>
                {name}
              </AppText>
              <AppText weight="800" size={10.5} color={colors.brassInk} style={{ marginTop: 4 }}>
                {isFa
                  ? `${shelfTitle} · ${n(data.product_count)} محصول`
                  : `${shelfTitle} · ${n(data.product_count)} products`}
              </AppText>
            </View>
          </View>
        </View>

        <ReadingTextScope>
          <View style={{ paddingHorizontal: 20, paddingTop: 16, paddingBottom: 56 }}>
            {summary ? (
              <Card>
                <CardLabel text={t("storeWhatItIs")} />
                <ProseText text={sectionText(summary, isFa)} color={colors.ink} bulletColor={colors.brassInk} />
              </Card>
            ) : null}

            <Card>
              <CardLabel text={t("storeAtAGlance")} />
              <View style={{ flexDirection: row, flexWrap: "wrap", gap: 1, backgroundColor: colors.border, borderRadius: 14, overflow: "hidden" }}>
                <Fact value={n(data.product_count)} label={t("storeFactProducts")} />
                <Fact value={n(data.sections.length)} label={t("storeFactSections")} />
                <Fact value={n(companiesCount)} label={t("storeFactCompanies")} />
                <Fact value={shelfTitle} label={t("storeFactShelf")} small />
              </View>
            </Card>

            {data.aliases.length > 0 ? (
              <Card>
                <CardLabel text={t("storeAlsoKnownAs")} />
                <View style={{ flexDirection: row, flexWrap: "wrap", gap: 6 }}>
                  {data.aliases.map((alias) => (
                    <View
                      key={alias}
                      style={{
                        borderWidth: 1,
                        borderColor: colors.border,
                        borderRadius: 999,
                        paddingHorizontal: 11,
                        paddingVertical: 5,
                      }}
                    >
                      <AppText weight="700" size={11.5} color={colors.ink}>{alias}</AppText>
                    </View>
                  ))}
                </View>
              </Card>
            ) : null}

            {companies.rows.length > 0 ? (
              <Card>
                <CardLabel
                  text={`${t("storeCompanyShare")} · ${isFa ? `از ${n(data.product_count)} محصول` : `of ${n(data.product_count)} products`}`}
                />
                {companies.rows.map((company) => (
                  <ShareBar key={company.name} label={company.name} share={company.share} />
                ))}
                {companies.rest ? (
                  <ShareBar
                    label={`${t("storeOtherCompanies")} · ${n(companies.rest.count)}`}
                    share={companies.rest.share}
                    muted
                  />
                ) : null}
              </Card>
            ) : null}

            {sections.map((section) => (
              <SectionCard key={section.key} section={section} isFa={isFa} />
            ))}

            <Card>
              <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between", gap: 10 }}>
                <CardLabel text={t("storeProductsTitle")} />
                <View style={{ backgroundColor: colors.softBg, borderRadius: 9, paddingHorizontal: 8, paddingVertical: 4 }}>
                  <AppText weight="800" size={12} color={colors.accent}>{n(data.product_count)}</AppText>
                </View>
              </View>
              {preview.map((product) => (
                <ProductRow key={`${product.kind}-${product.irc_no}`} product={product} />
              ))}
              {products.length === 0 ? (
                <AppText muted weight="600" size={12.5} center style={{ paddingVertical: 16 }}>
                  {t("storeProductsEmpty")}
                </AppText>
              ) : products.length > PRODUCT_PREVIEW ? (
                <Pressable
                  accessibilityRole="button"
                  onPress={() => setProductsOpen(true)}
                  style={{
                    marginTop: 10,
                    height: 40,
                    borderRadius: 12,
                    backgroundColor: colors.softBg,
                    flexDirection: row,
                    alignItems: "center",
                    justifyContent: "center",
                    gap: 6,
                  }}
                >
                  <AppText weight="800" size={12} color={colors.accent}>
                    {t("storeSeeAllProducts")} · {n(data.product_count)}
                  </AppText>
                  <Chevron color={colors.accent} />
                </Pressable>
              ) : null}
            </Card>

            {data.source ? (
              <View style={{ marginTop: 14, paddingTop: 10, borderTopWidth: 1, borderTopColor: colors.border }}>
                <AppText weight="800" size={10.5} muted>{t("storeSourceLabel")}</AppText>
                <AppText muted weight="600" size={10.5} style={{ marginTop: 4, lineHeight: 18 }}>
                  {data.source}
                </AppText>
              </View>
            ) : null}
          </View>
        </ReadingTextScope>
      </Screen>

      {/* The products live far below the reading page; this opens the whole
          searchable list in its own sheet. */}
      {products.length > 0 ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => setProductsOpen(true)}
          style={{
            position: "absolute",
            left: 16,
            right: 16,
            bottom: navClearance + 8,
            height: 52,
            borderRadius: 16,
            backgroundColor: colors.cardBg,
            flexDirection: row,
            alignItems: "center",
            justifyContent: "center",
            gap: 8,
            boxShadow: colors.cardShadow,
          }}
        >
          <AppText weight="800" size={15} color={colors.accent}>⌕</AppText>
          <AppText weight="800" size={13} color={colors.accent}>
            {t("storeSearchProductsCta")} · {n(data.product_count)}
          </AppText>
        </Pressable>
      ) : null}

      <ProductsSheet
        visible={productsOpen}
        onClose={() => setProductsOpen(false)}
        products={products}
        monographName={name}
        store={store}
      />
    </View>
  );
}

function Card({ children }: { children: React.ReactNode }) {
  const { colors, shadows } = useTheme();
  return (
    <View style={[{ backgroundColor: colors.cardBg, borderRadius: 18, padding: 15, marginBottom: 10 }, shadows.surface]}>
      {children}
    </View>
  );
}

/** The small brass label that opens every card, the way the reference labels
 * each block inside its box. Persian takes no letter-spacing: spacing breaks
 * the joined letters. */
function CardLabel({ text }: { text: string }) {
  const { colors } = useTheme();
  return (
    <AppText weight="800" size={10} color={colors.brassInk} style={{ marginBottom: 8 }}>
      {text}
    </AppText>
  );
}

function Fact({ value, label, small }: { value: string; label: string; small?: boolean }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexGrow: 1, flexBasis: "45%", paddingVertical: 10, paddingHorizontal: 12, backgroundColor: colors.cardBg }}>
      <AppText weight="900" size={small ? 13 : 18} color={colors.accent} style={{ letterSpacing: -0.3 }} numberOfLines={1}>
        {value}
      </AppText>
      <AppText weight="700" size={9.5} muted>{label}</AppText>
    </View>
  );
}

/** One company's slice of the products: its full name and percentage on one
 * line, the bar under them. The name gets the whole width so long producer
 * names ("Nantong Richen Bioengineering Co., Ltd") are never cut off. */
function ShareBar({ label, share, muted }: { label: string; share: number; muted?: boolean }) {
  const { colors } = useTheme();
  const { isFa, n, row } = useLang();
  return (
    <View style={{ marginTop: 10 }}>
      <View style={{ flexDirection: row, alignItems: "baseline", justifyContent: "space-between", gap: 10 }}>
        <AppText weight="700" size={11.5} style={{ flex: 1 }}>
          {label}
        </AppText>
        <AppText weight="800" size={10.5} muted>
          {`${n(Math.round(share * 100))}٪`}
        </AppText>
      </View>
      <View style={{ height: 7, borderRadius: 4, backgroundColor: colors.trackBg, marginTop: 5, overflow: "hidden" }}>
        <View
          style={{
            width: `${Math.max(4, share * 100)}%`,
            height: 7,
            borderRadius: 4,
            backgroundColor: muted ? colors.muted : colors.accent2,
            // The bar fills from the reading edge: right in Persian.
            alignSelf: isFa ? "flex-end" : "flex-start",
          }}
        />
      </View>
    </View>
  );
}

/** One named section in its own box; warnings take the brass notice card. */
function SectionCard({ section, isFa }: { section: SupplementSection; isFa: boolean }) {
  const { colors, shadows } = useTheme();
  const text = sectionText(section, isFa);
  if (!text.trim()) return null;
  const warn = section.key === "warnings";
  return (
    <View
      style={[
        { backgroundColor: warn ? colors.brassBg : colors.cardBg, borderRadius: 18, padding: 15, marginBottom: 10 },
        shadows.surface,
      ]}
    >
      <AppText weight="800" size={10} color={warn ? colors.cautLabel : colors.brassInk} style={{ marginBottom: 8 }}>
        {isFa ? section.title_fa : section.title_en}
      </AppText>
      <ProseText text={text} color={warn ? colors.cautInk : colors.ink} bulletColor={colors.brassInk} />
    </View>
  );
}

/** A section's text in the current language -- or, for the herbal monographs
 * which are Persian only, the Persian text rather than an empty block. */
function sectionText(section: SupplementSection, isFa: boolean): string {
  return (isFa ? section.text_fa : section.text_en) || (isFa ? section.text_en : section.text_fa);
}

/** Every product of the monograph, in a sheet over the reading page: the
 * first rows are what the card already shows, the rest needs a search. */
function ProductsSheet({
  visible,
  onClose,
  products,
  monographName,
  store,
}: {
  visible: boolean;
  onClose: () => void;
  products: SupplementProduct[];
  monographName: string;
  store: SupplementStore;
}) {
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const insets = useSafeAreaInsets();
  const [query, setQuery] = useState("");

  const shown = useMemo(() => {
    const match = query.trim().toLowerCase();
    if (!match) return products;
    return products.filter((p) =>
      [p.name_fa, p.name_en, p.producer].some((value) => (value || "").toLowerCase().includes(match)),
    );
  }, [products, query]);

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose}>
      {/* The modal renders outside #root, which the app pins to ltr so every
          row mirrors through flexDirection itself; pin it again here or the
          page's inherited rtl would mirror the mirrored rows back. */}
      <View style={{ flex: 1, backgroundColor: colors.appBg, paddingTop: insets.top, direction: "ltr" }}>
        <View
          style={{
            flexDirection: row,
            alignItems: "center",
            gap: 10,
            paddingHorizontal: 20,
            paddingVertical: 12,
          }}
        >
          <ChromeButton variant="control" size={34} onPress={onClose} accessibilityLabel={t("legalClose")}>
            <Chevron back color={colors.ink} />
          </ChromeButton>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8, flex: 1, minWidth: 0 }}>
            <StoreMark store={store} size={18} />
            <AppText weight="800" size={11} color={colors.brassInk} numberOfLines={1}>
              {monographName}
            </AppText>
          </View>
        </View>

        <View style={{ paddingHorizontal: 20 }}>
          <AppText weight="900" size={26} style={{ letterSpacing: -0.6, lineHeight: 34 }}>
            {isFa ? `${n(products.length)} محصول با این ماده` : `${n(products.length)} products with it`}
          </AppText>

          <View
            style={{
              marginTop: 12,
              height: 46,
              borderRadius: 14,
              backgroundColor: colors.cardBg,
              flexDirection: row,
              alignItems: "center",
              gap: 9,
              paddingHorizontal: 13,
              boxShadow: colors.cardShadow,
            }}
          >
            <AppText weight="800" size={15} color={query ? colors.accent : colors.muted}>⌕</AppText>
            <TextInput
              value={query}
              onChangeText={setQuery}
              accessibilityLabel={t("storeProductSearchPlaceholder")}
              placeholder={t("storeProductSearchPlaceholder")}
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
            {query ? (
              <Pressable accessibilityRole="button" onPress={() => setQuery("")} hitSlop={10} accessibilityLabel={t("clearSearch")}>
                <AppText muted weight="700" size={16} style={{ lineHeight: 20 }}>×</AppText>
              </Pressable>
            ) : null}
          </View>

          <AppText muted weight="600" size={10.5} style={{ marginTop: 8 }}>
            {query
              ? isFa
                ? `${n(shown.length)} از ${n(products.length)} محصول`
                : `${n(shown.length)} of ${n(products.length)} products`
              : isFa
                ? `${n(products.length)} محصول`
                : `${n(products.length)} products`}
          </AppText>
        </View>

        {/* The list is one more shadowed box, the way the reading page wraps
            every block; it scrolls inside its own card. */}
        <View
          style={{
            flex: 1,
            marginHorizontal: 20,
            marginTop: 12,
            backgroundColor: colors.cardBg,
            borderRadius: 18,
            overflow: "hidden",
            marginBottom: insets.bottom + 16,
            ...shadows.surface,
          }}
        >
          <FlatList
            data={shown}
            keyExtractor={(item) => `${item.kind}-${item.irc_no}`}
            renderItem={({ item }) => <ProductRow product={item} />}
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={{ paddingHorizontal: 14, paddingTop: 4, paddingBottom: 10 }}
            ListEmptyComponent={
              <AppText muted weight="600" size={13} center style={{ paddingVertical: 32 }}>
                {isFa ? "محصولی با این نام یا شرکت نیست." : "No product by that name or company."}
              </AppText>
            }
          />
        </View>
      </View>
    </Modal>
  );
}

function ProductRow({ product }: { product: SupplementProduct }) {
  const { isFa, row } = useLang();
  const { colors } = useTheme();
  const name = isFa ? product.name_fa : product.name_en;
  const other = isFa ? product.name_en : product.name_fa;
  return (
    <View
      style={{
        flexDirection: row,
        alignItems: "center",
        gap: 10,
        paddingVertical: 10,
        borderBottomWidth: 1,
        borderStyle: "dashed",
        borderColor: colors.border,
      }}
    >
      <View style={{ flex: 1, minWidth: 0 }}>
        <AppText weight="700" size={12.5}>{name}</AppText>
        {other && other !== name ? (
          <AppText muted weight="600" size={10} style={{ marginTop: 2 }}>{other}</AppText>
        ) : null}
      </View>
      {product.producer ? (
        <AppText muted weight="600" size={10} numberOfLines={2} style={{ flexShrink: 1, maxWidth: "44%", textAlign: isFa ? "left" : "right" }}>
          {product.producer}
        </AppText>
      ) : null}
    </View>
  );
}
