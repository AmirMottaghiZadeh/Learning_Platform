import { useQuery } from "@tanstack/react-query";
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { supplementsApi } from "@/api/endpoints";
import { SupplementProduct, SupplementSection, SupplementStore } from "@/api/types";
import { ScreenChrome } from "@/components/ScreenChrome";
import { AppText, ReadingTextScope } from "@/components/primitives/AppText";
import { Card } from "@/components/primitives/Card";
import { LoadingState } from "@/components/primitives/LoadingState";
import { ProseText } from "@/components/primitives/ProseText";
import { Screen } from "@/components/primitives/Screen";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { spacing } from "@/theme/tokens";

/** How many of a monograph's products show before "show all": a popular
 * ingredient can be mapped to hundreds, and the monograph is the page's
 * subject, not its product list. */
const PRODUCTS_PREVIEW = 5;

/** One monograph, read the way a drug lesson is read: the summary as a lead
 * card, then each named section under its heading, then the products the
 * ingredient is tagged to. */
export function SupplementMonographScreen() {
  const store: SupplementStore = useNav((s) => s.params.store) === "herbal" ? "herbal" : "supplement";
  const id = Number(useNav((s) => s.params.id ?? 0));
  const goBack = useNav((s) => s.goBack);
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const [productsOpen, setProductsOpen] = useState(false);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["supplement-monograph", store, id],
    queryFn: () => supplementsApi.monograph(store, id),
    enabled: !!id,
    staleTime: 30 * 60_000,
  });

  const storeLabel = t(store === "herbal" ? "herbalStoreLabel" : "supplementStoreLabel");

  if (isLoading || !id) {
    return (
      <Screen>
        <ScreenChrome title={storeLabel} onBack={goBack} />
        <LoadingState />
      </Screen>
    );
  }
  if (isError || !data) {
    return (
      <Screen>
        <ScreenChrome title={storeLabel} onBack={goBack} />
        <Card>
          <AppText weight="700" color={colors.denyLabel}>
            {t("loadFailed")}
          </AppText>
        </Card>
      </Screen>
    );
  }

  const name = isFa ? data.name_fa : data.name_en;
  const otherName = isFa ? data.name_en : data.name_fa;
  const summary = data.sections.find((s) => s.key === "summary");
  const sections = data.sections.filter((s) => s.key !== "summary");

  return (
    <Screen>
      <ScreenChrome title={storeLabel} onBack={goBack} />

      <ReadingTextScope>
        <AppText weight="900" size={26} style={{ lineHeight: 38 }}>
          {name}
        </AppText>
        {otherName && otherName !== name ? (
          <AppText weight="700" size={13} muted style={{ marginTop: 4 }}>
            {otherName}
          </AppText>
        ) : null}

        <View style={{ flexDirection: row, flexWrap: "wrap", gap: 6, marginTop: 13 }}>
          <Chip
            bg={colors.accent + "14"}
            fg={colors.accent}
            text={isFa ? data.category_title_fa : data.category_title_en}
          />
          {data.product_count > 0 ? (
            <Chip
              bg={colors.softBg}
              fg={colors.muted}
              text={isFa ? `${n(data.product_count)} محصول` : `${n(data.product_count)} products`}
            />
          ) : null}
        </View>

        {summary ? (
          <Card soft style={{ marginTop: 18 }}>
            <AppText weight="900" size={14} color={colors.accent}>
              {isFa ? summary.title_fa : summary.title_en}
            </AppText>
            <View style={{ marginTop: 8 }}>
              <ProseText text={sectionText(summary, isFa)} color={colors.proseInk} />
            </View>
          </Card>
        ) : null}

        {sections.map((section) => (
          <View key={section.key} style={{ marginTop: 22 }}>
            <AppText weight="900" size={17}>
              {isFa ? section.title_fa : section.title_en}
            </AppText>
            <View style={{ marginTop: 10 }}>
              <ProseText text={sectionText(section, isFa)} color={colors.proseInk} />
            </View>
          </View>
        ))}

        {data.products.length > 0 ? (
          <View style={{ marginTop: 26 }}>
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ expanded: productsOpen }}
              onPress={() => setProductsOpen((open) => !open)}
              style={{ flexDirection: row, alignItems: "center", gap: 8 }}
            >
              <AppText weight="900" size={17} style={{ flex: 1 }}>
                {t("storeProductsTitle")}
              </AppText>
              <AppText muted weight="800" size={12}>
                {n(data.product_count)}
              </AppText>
              <AppText muted size={13} weight="800">
                {productsOpen ? "▲" : "▼"}
              </AppText>
            </Pressable>
            <View style={{ gap: 6, marginTop: 10 }}>
              {(productsOpen ? data.products : data.products.slice(0, PRODUCTS_PREVIEW)).map((product) => (
                <ProductRow key={`${product.kind}-${product.irc_no}`} product={product} />
              ))}
              {data.products.length > PRODUCTS_PREVIEW ? (
                <Pressable
                  accessibilityRole="button"
                  onPress={() => setProductsOpen((open) => !open)}
                  style={{ alignSelf: "center", paddingVertical: 8, paddingHorizontal: 12 }}
                >
                  <AppText weight="800" size={12.5} color={colors.accent}>
                    {productsOpen
                      ? isFa
                        ? "بستن فهرست"
                        : "Show less"
                      : isFa
                        ? `نمایش همهٔ ${n(data.products.length)} محصول`
                        : `Show all ${n(data.products.length)} products`}
                  </AppText>
                </Pressable>
              ) : null}
              {data.product_count > data.products.length ? (
                <AppText muted weight="600" size={11} center style={{ paddingTop: 2 }}>
                  {isFa
                    ? `${n(data.products.length)} مورد نخست از ${n(data.product_count)} محصول برچسب‌خورده`
                    : `The first ${n(data.products.length)} of ${n(data.product_count)} tagged products`}
                </AppText>
              ) : null}
            </View>
          </View>
        ) : (
          <View style={{ marginTop: 26 }}>
            <AppText weight="900" size={17}>
              {t("storeProductsTitle")}
            </AppText>
            <AppText muted weight="600" size={12.5} style={{ marginTop: 8, lineHeight: 21 }}>
              {t("storeProductsEmpty")}
            </AppText>
          </View>
        )}

        {data.source ? (
          <View
            style={[
              { marginTop: 28, borderTopWidth: 1, borderTopColor: colors.sheetLine, paddingTop: 12 },
              shadows.raisedSm,
            ]}
          >
            <AppText weight="800" size={11.5} color={colors.muted}>
              {t("storeSourceLabel")}
            </AppText>
            <AppText muted weight="600" size={11.5} style={{ marginTop: 4, lineHeight: 20 }}>
              {data.source}
            </AppText>
          </View>
        ) : null}
      </ReadingTextScope>
    </Screen>
  );
}

/** A section's text in the current language -- or, for the herbal monographs
 * which are Persian only, the Persian text rather than an empty block. */
function sectionText(section: SupplementSection, isFa: boolean): string {
  return (isFa ? section.text_fa : section.text_en) || (isFa ? section.text_en : section.text_fa);
}

function ProductRow({ product }: { product: SupplementProduct }) {
  const { isFa, row } = useLang();
  const { colors } = useTheme();
  const name = isFa ? product.name_fa : product.name_en;
  const other = isFa ? product.name_en : product.name_fa;
  return (
    <View
      style={{
        backgroundColor: colors.softBg,
        borderRadius: 12,
        paddingHorizontal: 12,
        paddingVertical: 10,
        flexDirection: row,
        alignItems: "center",
        gap: 10,
      }}
    >
      <View style={{ flex: 1, minWidth: 0 }}>
        <AppText weight="800" size={12.5}>
          {name}
        </AppText>
        {other && other !== name ? (
          <AppText muted weight="600" size={10.5} style={{ marginTop: 2 }}>
            {other}
          </AppText>
        ) : null}
      </View>
      {product.producer ? (
        <AppText muted weight="600" size={10.5} numberOfLines={1} style={{ flexShrink: 1, maxWidth: "46%" }}>
          {product.producer}
        </AppText>
      ) : null}
    </View>
  );
}

function Chip({ bg, fg, text }: { bg: string; fg: string; text: string }) {
  return (
    <View style={{ backgroundColor: bg, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 5 }}>
      <AppText weight="900" size={11} color={fg}>
        {text}
      </AppText>
    </View>
  );
}
