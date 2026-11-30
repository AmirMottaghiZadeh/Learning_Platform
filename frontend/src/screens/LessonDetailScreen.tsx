import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import React, { useMemo, useRef, useState } from "react";
import { ActivityIndicator, Modal, NativeScrollEvent, NativeSyntheticEvent, Pressable, ScrollView, useWindowDimensions, View } from "react-native";
import { TextInput } from "@/components/primitives/TextInput";

import { iranBrandsApi, lessonsApi } from "@/api/endpoints";
import { IranDrugBrand } from "@/api/types";
import { DrugReviewBadge } from "@/components/DrugReviewBadge";
import { DrugChemistryCard } from "@/components/DrugChemistryCard";
import { LessonSection } from "@/api/types";
import { ChromeButton, LangToggleButton } from "@/components/ScreenChrome";
import { Chevron } from "@/components/primitives/Chevron";
import { AppText, ReadingTextScope } from "@/components/primitives/AppText";
import { LoadingState } from "@/components/primitives/LoadingState";
import { useLang } from "@/i18n/LanguageProvider";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { fontFamily } from "@/theme/fonts";
import { toneColors } from "@/theme/tone";
import { useNavClearance } from "@/components/BottomNav";
import { useBleedTop } from "@/components/AppShell";
import { drugName } from "@/utils/drugName";

// The upstream summaries are already structured plain text -- lines starting
// "- " are a bullet list (true for 10 of the 12 clinical fields, e.g. dose,
// contraindications, adverse reactions), and a line often opens with a short
// "label: " before its content (e.g. "مکانیسم اثر: ...", "شایع: ...",
// "نادر: ..."). This recovers both instead of inventing structure the source
// doesn't have.
//
// One bullet often carries several such "issue: ..." items run together
// ("... ۲۰۰ میلی‌گرم دو بار در روز. نارسایی متوسط تا شدید کبدی: منع مصرف
// دارد."). Each issue after the first starts its own line -- inside the same
// bullet, so it reads as one item rather than a new paragraph.
//
// The two fields that are *not* bulleted (mechanism, and most of pregnancy)
// are each one dense, unbroken paragraph; each sentence becomes its own line
// there, again within the one block.
type LessonLine = { label: string | null; text: string };
type LessonBlock = { kind: "bullet" | "paragraph"; lines: LessonLine[] };

// A label is a short, word-based "issue" name immediately followed by a
// colon and its content ("نارسایی خفیف کبدی (کلاس A چایلد-پیو): ..."). Its
// own words run up to 80 characters -- real issue names do ("نارسایی متوسط
// کلیوی ...") and past that what precedes a colon is a whole sentence -- not
// counting a trailing parenthetical qualifier, which can be long ("Chronic
// P-glycoprotein inducers (rifampicin, carbamazepine, ..., St. John's
// wort)"). A standalone number outside parentheses means it's a dose line,
// not a label ("Take 2 tablets: ..."); a digit inside a word ("CYP3A") or a
// parenthesis is fine.
const LABEL_SPLIT = /^([^:：]+)[:：]\s+(.+)$/s;
const MAX_LABEL_WORDS = 80;
const MAX_LABEL_TOTAL = 200;

function parenDepth(text: string): number {
  let depth = 0;
  for (const ch of text) {
    if (ch === "(") depth++;
    else if (ch === ")" && depth > 0) depth--;
  }
  return depth;
}

function splitLabel(line: string): LessonLine {
  const m = line.match(LABEL_SPLIT);
  if (!m) return { label: null, text: line };
  const label = m[1].trim();
  const words = label.replace(/\([^()]*\)/g, " ").trim();
  const isLabel =
    words.length > 0 &&
    words.length <= MAX_LABEL_WORDS &&
    label.length <= MAX_LABEL_TOTAL &&
    parenDepth(label) === 0 &&
    !/(^|\s)\d/.test(words);
  return isLabel ? { label, text: m[2].trim() } : { label: null, text: line };
}

// The whitespace after a sentence end that's followed by a new "issue:"
// label -- the point where a run-together bullet gets a line break.
const ISSUE_BREAK = /(?<=[.!?؟])\s+(?=[^.!?؟:：\n\d]{2,80}[:：]\s)/;

// A period inside parentheses is an abbreviation ("(e.g. ...)", "(... St.
// John's wort)"), not the end of a sentence: a piece that leaves a "(" open
// is joined with the next one, so the line break -- and a label's bold --
// never cuts through a parenthesis.
function joinOpenParens(pieces: string[]): string[] {
  const out: string[] = [];
  for (const piece of pieces) {
    const prev = out[out.length - 1];
    if (prev !== undefined && parenDepth(prev) > 0) out[out.length - 1] = `${prev} ${piece}`;
    else out.push(piece);
  }
  return out;
}

// Splits after a sentence-ending mark only when it's followed by whitespace
// (and then more text) -- a decimal like "0.4" never has a space right
// after its period, so it's never mistaken for a sentence break.
function splitSentences(text: string): string[] {
  return joinOpenParens(
    text
      .split(/(?<=[.!?؟])\s+(?=\S)/)
      .map((s) => s.trim())
      .filter(Boolean),
  );
}

function splitIssues(text: string): string[] {
  return joinOpenParens(
    text
      .split(ISSUE_BREAK)
      .map((s) => s.trim())
      .filter(Boolean),
  );
}

function parseLessonText(text: string): LessonBlock[] {
  const blocks: LessonBlock[] = [];
  let paraLines: string[] = [];
  const flushParagraph = () => {
    if (paraLines.length === 0) return;
    const body = paraLines.join(" ");
    const sentences = splitSentences(body);
    blocks.push({ kind: "paragraph", lines: (sentences.length > 0 ? sentences : [body]).map(splitLabel) });
    paraLines = [];
  };
  // The source occasionally splits one bullet across two at a period inside
  // parentheses ("- ... St" / "- John's Wort): ..."): a bullet left with an
  // open "(" takes the next one in.
  let openBullet: { block: LessonBlock; raw: string } | null = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const bullet = line.match(/^-\s+(.*)$/);
    if (bullet) {
      flushParagraph();
      if (openBullet && parenDepth(openBullet.raw) > 0) {
        openBullet.raw = `${openBullet.raw} ${bullet[1]}`;
        openBullet.block.lines = splitIssues(openBullet.raw).map(splitLabel);
        continue;
      }
      const block: LessonBlock = { kind: "bullet", lines: splitIssues(bullet[1]).map(splitLabel) };
      blocks.push(block);
      openBullet = { block, raw: bullet[1] };
    } else {
      openBullet = null;
      paraLines.push(line);
    }
  }
  flushParagraph();
  return blocks;
}

function LessonBody({ text, color }: { text: string; color: string }) {
  const { colors } = useTheme();
  const { row } = useLang();
  const blocks = useMemo(() => parseLessonText(text), [text]);

  return (
    <View style={{ gap: 10 }}>
      {blocks.map((b, i) => {
        const isBullet = b.kind === "bullet";
        const size = isBullet ? 14.5 : 15;
        // Every line of a block lives in one text node, separated by "\n":
        // a new line, never the gap between blocks.
        const body = (
          <AppText
            size={size}
            weight="500"
            color={color}
            style={{ flex: isBullet ? 1 : undefined, lineHeight: isBullet ? 24 : 28 }}
          >
            {b.lines.map((line, j) => (
              <React.Fragment key={j}>
                {j > 0 ? "\n" : null}
                {line.label ? (
                  <AppText weight="800" size={size} color={colors.ink}>
                    {line.label}:{" "}
                  </AppText>
                ) : null}
                {line.text}
              </React.Fragment>
            ))}
          </AppText>
        );
        if (!isBullet) return <React.Fragment key={i}>{body}</React.Fragment>;
        return (
          <View key={i} style={{ flexDirection: row, gap: 8 }}>
            <AppText weight="700" size={size} color={colors.accent}>
              •
            </AppText>
            {body}
          </View>
        );
      })}
    </View>
  );
}

/** A section's text in the current language -- or, if this section was only
 * summarised in the other one, that text rather than an empty card. */
function sectionText(b: LessonSection, isFa: boolean): string {
  return (isFa ? b.text_fa : b.text_en) || (isFa ? b.text_en : b.text_fa);
}

function otherSourcesText(b: LessonSection, isFa: boolean): string {
  return ((isFa ? b.other_sources_fa : b.other_sources_en) || "").trim()
    || ((isFa ? b.other_sources_en : b.other_sources_fa) || "").trim();
}

export function LessonDetailScreen() {
  const navClearance = useNavClearance();
  const bleedTop = useBleedTop(true);
  const { isFa, n, row } = useLang();
  const { colors } = useTheme();
  const goBack = useNav((s) => s.goBack);
  const navigate = useNav((s) => s.navigate);
  const code = String(useNav((s) => s.params.code ?? ""));
  const slug = String(useNav((s) => s.params.slug ?? ""));
  const queryClient = useQueryClient();

  const [progressPct, setProgressPct] = useState(4);
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const marked = useRef(false);

  // The chapter (names only, usually already cached by the list screen) is
  // just for the header; the lesson itself is this one drug's own fetch.
  const { data } = useQuery({
    queryKey: ["chapter", code],
    queryFn: () => lessonsApi.chapter(code),
    enabled: !!code,
  });
  const drugSlug = slug || data?.drugs[0]?.slug || "";
  const { data: drug, isLoading } = useQuery({
    queryKey: ["lesson-drug", drugSlug],
    queryFn: () => lessonsApi.drug(drugSlug),
    enabled: !!drugSlug,
  });

  const [brandsOpen, setBrandsOpen] = useState(false);
  const { data: marketBrands, isLoading: brandsLoading } = useQuery({
    queryKey: ["iran-brands-drug", drug?.slug],
    queryFn: () => iranBrandsApi.byDrug(drug!.slug),
    enabled: !!drug?.slug,
    staleTime: 10 * 60_000,
  });

  const markRead = useMutation({
    mutationFn: () => lessonsApi.saveProgress(code, { drug_slug: drugSlug, scroll_pct: 100 }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["chapter", code] });
      queryClient.invalidateQueries({ queryKey: ["lesson-groups"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    },
  });

  const blocks: LessonSection[] = useMemo(() => {
    const list = drug?.lesson_sections ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return list;
    return list.filter(
      (b) =>
        (isFa ? b.title_fa : b.title_en).toLowerCase().includes(q) ||
        sectionText(b, isFa).toLowerCase().includes(q) ||
        otherSourcesText(b, isFa).toLowerCase().includes(q),
    );
  }, [drug, query, isFa]);

  const onScroll = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
    const max = contentSize.height - layoutMeasurement.height;
    const pct = max > 0 ? Math.min(100, Math.round((contentOffset.y / max) * 100)) : 100;
    setProgressPct(Math.max(4, pct));
    if (pct > 92 && !marked.current && drugSlug) {
      marked.current = true;
      markRead.mutate();
    }
  };

  if (isLoading || !drugSlug) return <LoadingState />;

  const hasBoxed = (drug?.lesson_sections ?? []).some((s) => s.field === "boxed_warning");
  const hasAbuse = (drug?.lesson_sections ?? []).some((s) => s.field === "abuse");
  const mins = Math.max(
    3,
    Math.round((drug?.lesson_sections.reduce((a, b) => a + sectionText(b, isFa).length + otherSourcesText(b, isFa).length, 0) ?? 0) / 620),
  );

  return (
    <View style={{ flex: 1, backgroundColor: colors.cardBg }}>
      <View style={{ paddingHorizontal: 20, paddingTop: 18 + bleedTop }}>
        <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between" }}>
          <View style={{ flexDirection: row, alignItems: "center", gap: 10 }}>
            <ChromeButton onPress={goBack} size={30}>
              <Chevron back color={colors.ink} />
            </ChromeButton>
            <AppText weight="800" size={12} muted>
              {data ? (isFa ? data.name_fa : data.name_en) : code}
            </AppText>
          </View>
          <View style={{ flexDirection: row, alignItems: "center", gap: 8 }}>
            <ChromeButton onPress={() => setSearchOpen((v) => !v)} size={30}>
              <AppText size={14} color={colors.muted}>
                ⌕
              </AppText>
            </ChromeButton>
            <LangToggleButton />
          </View>
        </View>

        <View style={{ height: 3, backgroundColor: colors.trackBg, borderRadius: 2, marginTop: 13 }}>
          <View style={{ width: `${progressPct}%`, height: 3, backgroundColor: colors.accent, borderRadius: 2 }} />
        </View>

        {searchOpen ? (
          <View
            style={{
              flexDirection: row,
              alignItems: "center",
              gap: 9,
              backgroundColor: colors.softBg,
              borderRadius: 13,
              paddingHorizontal: 12,
              paddingVertical: 8,
              marginTop: 12,
            }}
          >
            <AppText muted>⌕</AppText>
            <TextInput
              value={query}
              onChangeText={setQuery}
              placeholder={isFa ? "جست‌وجو در فصل…" : "Search this chapter…"}
              placeholderTextColor={colors.muted}
              autoFocus
              style={{
                flex: 1,
                fontFamily: fontFamily("600"),
                fontSize: 13,
                color: colors.ink,
                textAlign: isFa ? "right" : "left",
                padding: 0,
              }}
            />
          </View>
        ) : null}
      </View>

      <ScrollView
        style={{ flex: 1 }}
        onScroll={onScroll}
        scrollEventThrottle={64}
        contentContainerStyle={{
          paddingHorizontal: 22,
          paddingTop: 20,
          paddingBottom: navClearance + 24,
        }}
        showsVerticalScrollIndicator={false}
      >
        <AppText weight="900" size={26} style={{ lineHeight: 38 }}>
          {drugName(drug, isFa)}
        </AppText>
        <AppText weight="700" size={13} muted style={{ marginTop: 4 }}>
          {[...(drug?.pharm_classes ?? []), ...(drug?.atc_codes ?? []).map((a) => a.code)].join(" · ")}
        </AppText>

        <View style={{ flexDirection: row, flexWrap: "wrap", gap: 6, marginTop: 13 }}>
          <DrugReviewBadge reviewed={drug?.is_reviewed === true} />
          {hasBoxed ? (
            <Badge bg={colors.boxedBorder} fg={colors.cardBg} text={isFa ? "جعبه‌سیاه" : "Boxed"} />
          ) : null}
          {hasAbuse ? (
            <Badge bg={colors.specBg} fg={colors.specLabel} text={isFa ? "کنترل‌شده" : "Controlled"} border={colors.specBorder} />
          ) : null}
          <Badge
            bg={colors.softBg}
            fg={colors.muted}
            border={colors.trackBg}
            text={isFa ? `${n(mins)} دقیقه` : `${mins} min`}
          />
        </View>

        <DrugChemistryCard chemistry={drug?.chemistry} name={drugName(drug, isFa)} />

        {blocks.length === 0 ? (
          <AppText muted weight="600" size={13} style={{ marginTop: 24 }}>
            {isFa ? "چیزی پیدا نشد." : "Nothing found."}
          </AppText>
        ) : (
          blocks.map((b) => {
            const tc = toneColors(b.tone, colors);
            const isBox = b.tone !== "info";
            return (
              <View
                key={b.key}
                style={[
                  { marginTop: 20 },
                  isBox && {
                    backgroundColor: tc.bg,
                    borderRadius: 14,
                    padding: 14,
                  },
                ]}
              >
                <ReadingTextScope>
                  <AppText weight="900" size={isBox ? 14 : 18} color={isBox ? tc.label : colors.ink}>
                    {isFa ? b.title_fa : b.title_en}
                  </AppText>
                  {sectionText(b, isFa) ? <View style={{ marginTop: 10 }}>
                    <LessonBody text={sectionText(b, isFa)} color={colors.proseInk} />
                  </View> : null}
                  {otherSourcesText(b, isFa) ? (
                    <View style={{ marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: isBox ? tc.border : colors.sheetLine }}>
                      <AppText weight="800" size={12.5} color={colors.accent}>
                        {isFa ? "اطلاعات سایر منابع" : "Information from other sources"}
                      </AppText>
                      <View style={{ marginTop: 8 }}><LessonBody text={otherSourcesText(b, isFa)} color={colors.proseInk} /></View>
                    </View>
                  ) : null}
                </ReadingTextScope>
              </View>
            );
          })
        )}

        {drug ? (
          <Pressable
            accessibilityRole="button"
            onPress={() => setBrandsOpen(true)}
            style={{
              marginTop: 24,
              backgroundColor: colors.softBg,
              borderWidth: 1,
              borderColor: colors.border,
              borderRadius: 16,
              padding: 14,
            }}
          >
            <View style={{ flexDirection: row, alignItems: "center", justifyContent: "space-between", gap: 10 }}>
              <AppText weight="800" size={14}>
                {isFa ? "برندهای دارویی ایران" : "Iranian drug brands"}
              </AppText>
              {brandsLoading ? (
                <ActivityIndicator size="small" color={colors.accent} />
              ) : (
                <View
                  style={{
                    backgroundColor: colors.accent + "1A",
                    borderRadius: 8,
                    paddingHorizontal: 9,
                    paddingVertical: 4,
                  }}
                >
                  <AppText weight="800" size={11} color={colors.accent}>
                    {isFa ? `${n(marketBrands?.count ?? 0)} برند` : `${n(marketBrands?.count ?? 0)} brands`}
                  </AppText>
                </View>
              )}
            </View>
            <AppText muted weight="600" size={11.5} style={{ marginTop: 5, lineHeight: 19 }}>
              {isFa
                ? `سه مورد از برندهای ${drugName(drug, true)} در بازار ایران:`
                : `Three brands of ${drugName(drug, false)} on the Iranian market:`}
            </AppText>
            {(marketBrands?.results ?? []).slice(0, 3).map((b) => (
              <View
                key={b.id}
                style={{
                  marginTop: 6,
                  backgroundColor: colors.cardBg,
                  borderRadius: 11,
                  paddingHorizontal: 11,
                  paddingVertical: 9,
                  flexDirection: row,
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 10,
                }}
              >
                <View style={{ flex: 1, minWidth: 0 }}>
                  <AppText weight="800" size={12.5}>
                    {b.brand || b.brand_name}
                  </AppText>
                  {b.form ? (
                    <AppText muted weight="600" size={10.5} style={{ marginTop: 2, lineHeight: 17 }}>
                      {b.form}
                    </AppText>
                  ) : null}
                </View>
                {b.company ? (
                  <AppText muted weight="600" size={10.5} numberOfLines={1} style={{ flexShrink: 1, maxWidth: "48%" }}>
                    {b.company}
                  </AppText>
                ) : null}
              </View>
            ))}
            <View
              style={{
                flexDirection: row,
                alignItems: "center",
                justifyContent: "space-between",
                marginTop: 9,
                paddingTop: 9,
                borderTopWidth: 1,
                borderTopColor: colors.border,
              }}
            >
              <AppText muted weight="600" size={11}>
                {(marketBrands?.count ?? 0) > 3
                  ? isFa
                    ? `و ${n((marketBrands?.count ?? 0) - 3)} مورد دیگر`
                    : `and ${n((marketBrands?.count ?? 0) - 3)} more`
                  : isFa
                    ? "فهرست کامل برندها"
                    : "The full brand list"}
              </AppText>
              <View style={{ flexDirection: row, alignItems: "center", gap: 3 }}>
                <AppText weight="800" size={12.5} color={colors.accent}>
                  {isFa ? "مشاهدهٔ همه" : "View all"}
                </AppText>
                <Chevron color={colors.accent} />
              </View>
            </View>
          </Pressable>
        ) : null}

        <Pressable
          onPress={() => drug && navigate("quiz", { ingredientSlug: drug.slug })}
          style={{
            marginTop: 28,
            backgroundColor: colors.accent + "12",
            borderRadius: 16,
            padding: 16,
          }}
        >
          <AppText weight="800" size={14}>
            {isFa ? `خودآزمایی ${drugName(drug, true)}` : `Self-test: ${drugName(drug, false)}`}
          </AppText>
          <AppText muted weight="600" size={12} style={{ marginTop: 4 }}>
            {isFa
              ? "بر اساس اندیکاسیون، عوارض جانبی، هشدار، منع مطلق و دوز همین دارو"
              : "Covers this drug's indications, adverse reactions, warnings, contraindications and dosing"}
          </AppText>
          <AppText weight="900" size={13} color={colors.accent} style={{ marginTop: 10 }}>
            {isFa ? "شروع آزمون" : "Start quiz"}
          </AppText>
        </Pressable>
      </ScrollView>

      <BrandsSheet
        visible={brandsOpen}
        onClose={() => setBrandsOpen(false)}
        brands={marketBrands?.results ?? []}
        drugLabel={drug ? drugName(drug, isFa) : ""}
      />
    </View>
  );
}

/** The Iranian brands of this drug, in a sheet over the lesson. */
function BrandsSheet({
  visible,
  onClose,
  brands,
  drugLabel,
}: {
  visible: boolean;
  onClose: () => void;
  brands: IranDrugBrand[];
  drugLabel: string;
}) {
  const { isFa, row, n } = useLang();
  const { colors } = useTheme();
  const height = useWindowDimensions().height;
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <View style={{ flex: 1, justifyContent: "flex-end", alignItems: "center" }}>
        <Pressable accessible={false} focusable={false} onPress={onClose}
          style={{ position: "absolute", top: 0, right: 0, bottom: 0, left: 0, backgroundColor: "rgba(22,39,32,0.25)" }} />
        <View
          accessibilityViewIsModal
          onAccessibilityEscape={onClose}
          style={{
            width: "100%",
            maxWidth: 560,
            height: Math.min(620, height * 0.82),
            backgroundColor: colors.cardBg,
            borderTopLeftRadius: 22,
            borderTopRightRadius: 22,
            overflow: "hidden",
          }}
        >
          <View style={{ height: 4, width: 36, alignSelf: "center", borderRadius: 2, marginTop: 10, marginBottom: 12, backgroundColor: colors.trackBg }} />
          <View style={{ flexDirection: row, alignItems: "center", paddingHorizontal: 20, gap: 12 }}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <AppText weight="900" size={15}>
                {isFa ? "برندهای دارویی ایران" : "Iranian drug brands"}
              </AppText>
              <AppText muted weight="600" size={12} style={{ marginTop: 3 }} numberOfLines={1}>
                {drugLabel} · {isFa ? `${n(brands.length)} برند` : `${n(brands.length)} brands`}
              </AppText>
            </View>
            <Pressable accessibilityRole="button" onPress={onClose} hitSlop={10}>
              <AppText weight="700" size={18} muted style={{ lineHeight: 22 }}>
                ×
              </AppText>
            </Pressable>
          </View>
          <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 32 }} keyboardShouldPersistTaps="handled">
            {brands.length === 0 ? (
              <AppText muted weight="600" size={13} style={{ lineHeight: 22 }}>
                {isFa ? "برای این دارو برندی در بازار ایران ثبت نشده است." : "No Iranian brand is listed for this drug."}
              </AppText>
            ) : (
              brands.map((brand) => (
                <View key={brand.id} style={{ backgroundColor: colors.softBg, borderRadius: 14, padding: 12, marginBottom: 8 }}>
                  <AppText weight="800" size={14} style={{ lineHeight: 22 }}>
                    {brand.brand || brand.brand_name}
                  </AppText>
                  {brand.form ? (
                    <AppText muted weight="600" size={12} style={{ marginTop: 2, lineHeight: 19 }}>
                      {brand.form}
                    </AppText>
                  ) : null}
                  <View style={{ marginTop: 6, gap: 3 }}>
                    <AppText size={12.5} style={{ lineHeight: 20 }}>
                      {isFa ? "نام ژنریک: " : "Generic: "}
                      {brand.generic || brand.generic_name}
                    </AppText>
                    <AppText size={12.5} style={{ lineHeight: 20 }}>
                      {isFa ? "شرکت تأمین‌کننده: " : "Supplier: "}
                      {brand.company}
                    </AppText>
                  </View>
                </View>
              ))
            )}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

function Badge({ bg, fg, text, border }: { bg: string; fg: string; text: string; border?: string }) {
  return (
    <View
      style={{
        backgroundColor: bg,
        borderRadius: 8,
        paddingHorizontal: 10,
        paddingVertical: 5,
      }}
    >
      <AppText weight="900" size={11} color={fg}>
        {text}
      </AppText>
    </View>
  );
}
