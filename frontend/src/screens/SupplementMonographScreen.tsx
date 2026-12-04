import { useQuery } from "@tanstack/react-query";
import { StatusBar } from "expo-status-bar";
import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { supplementsApi } from "@/api/endpoints";
import { SupplementProduct, SupplementSection, SupplementStore } from "@/api/types";
import { useBleedTop } from "@/components/AppShell";
import { ChromeButton, LangToggleButton } from "@/components/ScreenChrome";
import { ThemeToggleButton } from "@/components/ThemeToggleButton";
import { AppText, ReadingTextScope } from "@/components/primitives/AppText";
import { Botanical } from "@/components/primitives/Botanical";
import { Chevron } from "@/components/primitives/Chevron";
import { LoadingState } from "@/components/primitives/LoadingState";
import { ProseText } from "@/components/primitives/ProseText";
import { Screen } from "@/components/primitives/Screen";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";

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
  const bleedTop = useBleedTop(true);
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
        <StatusBar style="light" />
        <LoadingState />
      </Screen>
    );
  }
  if (isError || !data) {
    return (
      <Screen>
        <View style={{ paddingTop: 8 }}>
          <ChromeButton variant="control" onPress={goBack} accessibilityLabel={isFa ? "بازگشت" : "Back"}>
            <Chevron back color={colors.ink} />
          </ChromeButton>
        </View>
        <AppText weight="700" color={colors.denyLabel} style={{ marginTop: 20 }}>{t("loadFailed")}</AppText>
      </Screen>
    );
  }

  const name = isFa ? data.name_fa : data.name_en;
  const otherName = isFa ? data.name_en : data.name_fa;
  const summary = data.sections.find((s) => s.key === "summary");
  const sections = data.sections.filter((s) => s.key !== "summary");

  return (
    <Screen padded={false}>
      <StatusBar style="light" />

      <View
        style={{
          backgroundColor: colors.headerMesh,
          paddingTop: bleedTop + 8,
          paddingHorizontal: 20,
          paddingBottom: 22,
          borderBottomLeftRadius: 30,
          borderBottomRightRadius: 30,
          overflow: "hidden",
        }}
      >
        <Botanical
          variant="branch"
          size={160}
          color={colors.flipFrontInk}
          opacity={0.22}
          style={{ position: "absolute", ...(isFa ? { left: -44 } : { right: -44 }), top: 92 }}
        />

        <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between" }}>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
            <ChromeButton variant="chip" size={34} onPress={goBack} accessibilityLabel={isFa ? "بازگشت" : "Back"}>
              <Chevron back color={colors.flipFrontInk} />
            </ChromeButton>
            <AppText weight="600" size={11.5} color={colors.flipFrontSub} style={{ letterSpacing: 0.4 }}>
              {isFa ? data.category_title_fa : data.category_title_en}
            </AppText>
          </View>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
            <LangToggleButton variant="chip" size={34} />
            <ThemeToggleButton variant="chip" size={34} />
          </View>
        </View>

        <AppText weight="900" size={33} color={colors.flipFrontInk} style={{ marginTop: 12, lineHeight: 44, letterSpacing: -0.4 }}>
          {name}
        </AppText>
        {otherName && otherName !== name ? (
          <AppText weight="600" size={12.5} color={colors.flipFrontSub} style={{ marginTop: 2, letterSpacing: 0.3 }}>
            {otherName}
          </AppText>
        ) : null}

        <View style={{ flexDirection: row, flexWrap: "wrap", gap: 7, marginTop: 13 }}>
          <HeroChip text={isFa ? data.category_title_fa : data.category_title_en} solid />
          {data.product_count > 0 ? (
            <HeroChip
              text={isFa
                ? `${n(data.product_count)} ${t("storeProductsIranian")}`
                : `${n(data.product_count)} ${t("storeProductsIranian")}`}
            />
          ) : null}
          <HeroChip
            text={isFa
              ? `${n(data.sections.length)} ${t("storeSectionUnit")}`
              : `${n(data.sections.length)} ${t("storeSectionUnit")}`}
          />
        </View>
      </View>

      <ReadingTextScope>
        <View style={{ paddingHorizontal: 20, paddingTop: 18 }}>
          {summary ? (
            <View
              style={[
                {
                  backgroundColor: colors.cardBg,
                  borderRadius: 16,
                  borderWidth: 1,
                  borderColor: colors.border,
                  padding: 15,
                },
                shadows.raisedSm,
              ]}
            >
              <AppText
                weight="900"
                size={44}
                color={colors.brassInk}
                style={{ position: "absolute", top: -8, ...(isFa ? { right: 12 } : { left: 12 }), opacity: 0.45, lineHeight: 52 }}
              >
                «
              </AppText>
              <View style={{ marginTop: 4 }}>
                <ProseText text={sectionText(summary, isFa)} color={colors.proseInk} bulletColor={colors.brassInk} />
              </View>
            </View>
          ) : null}

          {sections.map((section, i) => (
            <SectionBlock
              key={section.key}
              section={section}
              index={i + 1}
              isFa={isFa}
              n={n}
              row={row}
            />
          ))}

          {data.products.length > 0 ? (
            <View style={{ marginTop: 24 }}>
              <SectionHeader index={sections.length + 1} title={t("storeProductsTitle")} n={n} row={row} />
              <View style={{ marginTop: 4 }}>
                {(productsOpen ? data.products : data.products.slice(0, PRODUCTS_PREVIEW)).map((product) => (
                  <ProductRow key={`${product.kind}-${product.irc_no}`} product={product} />
                ))}
              </View>
              {data.products.length > PRODUCTS_PREVIEW ? (
                <Pressable
                  accessibilityRole="button"
                  onPress={() => setProductsOpen((open) => !open)}
                  style={{ alignSelf: "center", paddingVertical: 8, paddingHorizontal: 12 }}
                >
                  <AppText weight="800" size={12.5} color={colors.accent}>
                    {productsOpen
                      ? isFa ? "بستن فهرست" : "Show less"
                      : isFa ? `نمایش همهٔ ${n(data.products.length)} محصول` : `Show all ${n(data.products.length)} products`}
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
          ) : (
            <View style={{ marginTop: 24 }}>
              <SectionHeader index={sections.length + 1} title={t("storeProductsTitle")} n={n} row={row} />
              <AppText muted weight="600" size={12.5} style={{ marginTop: 8, lineHeight: 21 }}>
                {t("storeProductsEmpty")}
              </AppText>
            </View>
          )}

          {data.source ? (
            <View style={{ marginTop: 26, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: 10 }}>
              <AppText weight="800" size={11} muted>{t("storeSourceLabel")}</AppText>
              <AppText muted weight="600" size={11} style={{ marginTop: 4, lineHeight: 19 }}>
                {data.source}
              </AppText>
            </View>
          ) : null}
        </View>
      </ReadingTextScope>
    </Screen>
  );
}

/** A section's heading: a brass index chip and the title on one line, with
 * the app's usual rule underneath. */
function SectionHeader({
  index,
  title,
  n,
  row,
}: {
  index: number;
  title: string;
  n: (value: string | number) => string;
  row: "row" | "row-reverse";
}) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: row, alignItems: "center", gap: 9, marginTop: 20 }}>
      <View
        style={{
          borderWidth: 1,
          borderColor: colors.brassBorder,
          borderRadius: 6,
          paddingHorizontal: 5,
          paddingVertical: 2,
        }}
      >
        <AppText weight="800" size={10} color={colors.brassInk} style={{ letterSpacing: 0.5 }}>
          {n(String(index).padStart(2, "0"))}
        </AppText>
      </View>
      <AppText weight="900" size={15.5} color={colors.accent} style={{ flex: 1 }}>
        {title}
      </AppText>
    </View>
  );
}

/** One named section. Warnings get the brass "notice" card; everything else
 * is plain paper, the way a lesson reads. */
function SectionBlock({
  section,
  index,
  isFa,
  n,
  row,
}: {
  section: SupplementSection;
  index: number;
  isFa: boolean;
  n: (value: string | number) => string;
  row: "row" | "row-reverse";
}) {
  const { colors } = useTheme();
  const text = sectionText(section, isFa);
  if (!text.trim()) return null;

  if (section.key === "warnings") {
    return (
      <View style={{ marginTop: 20 }}>
        <View
          style={{
            backgroundColor: colors.brassBg,
            borderWidth: 1,
            borderColor: colors.brassBorder,
            borderRadius: 14,
            padding: 12,
          }}
        >
          <AppText weight="800" size={12.5} color={colors.brassInk} style={{ marginBottom: 3 }}>
            {isFa ? section.title_fa : section.title_en}
          </AppText>
          <ProseText text={text} color={colors.cautInk} bulletColor={colors.brassInk} />
        </View>
      </View>
    );
  }

  return (
    <View>
      <SectionHeader index={index} title={isFa ? section.title_fa : section.title_en} n={n} row={row} />
      <View style={{ marginTop: 8 }}>
        <ProseText text={text} color={colors.proseInk} bulletColor={colors.brassInk} />
      </View>
    </View>
  );
}

/** A section's text in the current language -- or, for the herbal monographs
 * which are Persian only, the Persian text rather than an empty block. */
function sectionText(section: SupplementSection, isFa: boolean): string {
  return (isFa ? section.text_fa : section.text_en) || (isFa ? section.text_en : section.text_fa);
}

function HeroChip({ text, solid }: { text: string; solid?: boolean }) {
  const { colors } = useTheme();
  return (
    <View
      style={{
        backgroundColor: solid ? colors.brassOnAccent : "rgba(255,255,255,0.14)",
        borderWidth: 1,
        borderColor: solid ? "transparent" : "rgba(255,255,255,0.30)",
        borderRadius: 999,
        paddingHorizontal: 11,
        paddingVertical: 5,
      }}
    >
      <AppText weight="700" size={11} color={solid ? colors.headerMesh : colors.flipFrontInk}>
        {text}
      </AppText>
    </View>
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
        paddingVertical: 9,
        borderBottomWidth: 1,
        borderStyle: "dashed",
        borderColor: colors.border,
      }}
    >
      <View style={{ flex: 1, minWidth: 0 }}>
        <AppText weight="700" size={12.5}>{name}</AppText>
        {other && other !== name ? (
          <AppText muted weight="600" size={10.5} style={{ marginTop: 2 }}>{other}</AppText>
        ) : null}
      </View>
      {product.producer ? (
        <AppText muted weight="600" size={10} numberOfLines={1} style={{ flexShrink: 1, maxWidth: "46%" }}>
          {product.producer}
        </AppText>
      ) : null}
    </View>
  );
}
