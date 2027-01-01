import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Pressable, View } from "react-native";
import { TextInput } from "@/components/primitives/TextInput";

import { quizApi } from "@/api/endpoints";
import { McqaGroup } from "@/api/types";
import { ScreenChrome } from "@/components/ScreenChrome";
import { SubscriptionRequired } from "@/components/SubscriptionRequired";
import { AppText } from "@/components/primitives/AppText";
import { Button } from "@/components/primitives/Button";
import { Card } from "@/components/primitives/Card";
import { iconFor, IconImage, IconName } from "@/components/primitives/IconImage";
import { LoadingState } from "@/components/primitives/LoadingState";
import { Screen } from "@/components/primitives/Screen";
import { useLang } from "@/i18n/LanguageProvider";
import { useBackInterceptor } from "@/navigation/back";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { fontFamily } from "@/theme/fonts";
import { TourTarget, useTour } from "@/tour/TourContext";

const COUNTS = [5, 10, 15, 20];

type McqaCategory = {
  code: string;
  name_fa: string;
  name_en: string;
  topics: McqaGroup[];
};

/** The API already lists topics in category-clustered order, so this keeps
 * first-seen order and keeps the MedMCQA chapter counts attached (the shared
 * groupByCategory helper drops them). */
function groupByCategory(groups: McqaGroup[]): McqaCategory[] {
  const byCode = new Map<string, McqaCategory>();
  for (const group of groups) {
    let category = byCode.get(group.category_code);
    if (!category) {
      category = {
        code: group.category_code,
        name_fa: group.category_name_fa,
        name_en: group.category_name_en,
        topics: [],
      };
      byCode.set(group.category_code, category);
    }
    category.topics.push(group);
  }
  return [...byCode.values()];
}

function icon(name: string): IconName {
  return iconFor(name) ?? "edu-quiz";
}

/** The app's quiz box: browse the MedMCQA pharmacology questions by clinical
 * category, study topic and ATC chapter, then start a quiz from that pool. */
export function McqaSetup({ onStart, pending, error, subscriptionRequired, initialSelection, onSelectionChange }: {
  initialSelection?: { category: string; atc_code: string; count: number };
  onSelectionChange: () => void;
  onStart: (topic: string, chapter: string, count: number) => void;
  pending: boolean;
  error?: string;
  subscriptionRequired?: boolean;
}) {
  const { t, isFa, n, row } = useLang();
  const { colors, shadows } = useTheme();
  const goBack = useNav((s) => s.goBack);
  const initialTopic = String(useNav((s) => s.params.topic ?? ""));
  const [categoryCode, setCategoryCode] = useState<string | null>(null);
  const [topicCode, setTopicCode] = useState<string | null>(initialSelection?.category || initialTopic || null);
  const [chapter, setChapter] = useState(initialSelection?.atc_code ?? "");
  const [count, setCount] = useState(initialSelection?.count ?? 10);
  const [search, setSearch] = useState("");

  const tree = useQuery({ queryKey: ["quiz-mcqa-tree"], queryFn: quizApi.mcqaTree });
  const categories = useMemo(() => groupByCategory(tree.data?.groups ?? []), [tree.data]);
  const topic = categories.flatMap((c) => c.topics).find((g) => g.code === topicCode);
  const category = categories.find((c) => c.code === (categoryCode ?? topic?.category_code));

  const back = () => {
    onSelectionChange();
    if (topicCode) { setCategoryCode(topic?.category_code ?? categoryCode); setTopicCode(null); setChapter(""); }
    else if (categoryCode) { setCategoryCode(null); setSearch(""); }
    else goBack();
  };
  useBackInterceptor(!!category || !!topicCode, back);
  useTour("quiz", !category && !tree.isLoading);

  const q = search.trim().toLowerCase();
  const matches = (fa: string, en: string) => !q || `${fa} ${en}`.toLowerCase().includes(q);
  const visibleCategories = categories.filter(
    (c) => matches(c.name_fa, c.name_en) || c.topics.some((tp) => matches(tp.name_fa, tp.name_en)),
  );
  const visibleTopics = category?.topics.filter((tp) => matches(tp.name_fa, tp.name_en)) ?? [];
  const selectedChapter = topic?.subgroups.find((sub) => sub.code === chapter);
  const available = chapter
    ? selectedChapter?.question_count ?? 0
    : topic?.subgroups.reduce((total, sub) => total + sub.question_count, 0) ?? 0;
  const locked = !!selectedChapter?.locked;

  return (
    <Screen key={topicCode ?? categoryCode ?? "categories"}>
      <ScreenChrome
        title={topic ? (isFa ? topic.name_fa : topic.name_en) : category ? (isFa ? category.name_fa : category.name_en) : t("quizMcqaTitle")}
        onBack={back}
        tour={!category ? "quiz" : undefined}
        help="quiz"
      />
      {!topic && <>
        {!category && <TourTarget id="quiz.stats">
          <View style={[{ backgroundColor: colors.accent, borderRadius: 22, padding: 16, gap: 6 }, shadows.raisedSm]}>
            <AppText weight="700" size={13} color={colors.onAccent}>
              {isFa
                ? "یک دسته را باز کن، فصل دارویی‌ات را انتخاب کن و از سؤال‌های فارماکولوژی آزمون بده."
                : "Open a category, pick an ATC chapter, and quiz yourself on pharmacology questions."}
            </AppText>
            <AppText size={11.5} color={colors.onAccentSub}>{t("quizMcqaSource")}</AppText>
          </View>
        </TourTarget>}
        <TourTarget id="quiz.search" style={{ marginVertical: 16 }}>
          <TextInput
            value={search}
            onChangeText={setSearch}
            accessibilityLabel={t("quizSearchTopicPlaceholder")}
            placeholder={t("quizSearchTopicPlaceholder")}
            placeholderTextColor={colors.muted}
            style={{ backgroundColor: colors.inputBg, color: colors.ink, borderRadius: 13, padding: 13, fontFamily: fontFamily("600"), fontSize: 13, textAlign: isFa ? "right" : "left" }}
          />
        </TourTarget>
      </>}
      {tree.isLoading ? <LoadingState /> : tree.isError ? <Card>
        <AppText color={colors.denyLabel}>{isFa ? "دریافت دسته‌ها انجام نشد." : "Categories could not be loaded."}</AppText>
        <Button label={isFa ? "تلاش دوباره" : "Retry"} onPress={() => { void tree.refetch(); }} />
      </Card> : !topic ? <TourTarget id="quiz.topics">
        <View style={{ flexDirection: category ? "column" : row, flexWrap: category ? "nowrap" : "wrap", gap: 12, width: "100%" }}>
          {!category ? visibleCategories.map((c) => (
            <Pressable
              key={c.code}
              accessibilityRole="button"
              onPress={() => { setCategoryCode(c.code); setSearch(""); }}
              style={[{ width: "47.5%", padding: 14, gap: 8, borderRadius: 20, backgroundColor: colors.cardBg }, shadows.raisedSm]}
            >
              <IconImage name={icon(`cat-${c.code}`)} size={44} />
              <AppText weight="800" size={14.5}>{isFa ? c.name_fa : c.name_en}</AppText>
              <AppText muted size={12}>{n(c.topics.length)} {isFa ? "موضوع" : "topics"}</AppText>
            </Pressable>
          )) : visibleTopics.map((tp) => (
            <Pressable
              key={tp.code}
              accessibilityRole="button"
              onPress={() => { setTopicCode(tp.code); setChapter(""); onSelectionChange(); }}
              style={{ width: "100%", padding: 14, borderRadius: 20, backgroundColor: colors.cardBg, flexDirection: row, alignItems: "center", gap: 12 }}
            >
              <IconImage name={icon(`topic-${tp.code}`)} size={40} />
              <View style={{ flex: 1, gap: 4 }}>
                <AppText weight="800" size={15}>{isFa ? tp.name_fa : tp.name_en}</AppText>
                <AppText muted size={12}>
                  {n(tp.subgroups.reduce((total, sub) => total + sub.question_count, 0))} {isFa ? "سؤال" : "questions"}
                </AppText>
              </View>
              <AppText weight="800" size={12} color={colors.accent}>{isFa ? "انتخاب" : "Select"}</AppText>
            </Pressable>
          ))}
        </View>
        {(category ? visibleTopics : visibleCategories).length === 0 && <Card>
          <AppText muted center>{isFa ? "دسته یا موضوعی پیدا نشد." : "No categories or topics found."}</AppText>
        </Card>}
      </TourTarget> : <Card style={{ gap: 16 }}>
        <AppText muted size={13}>{isFa ? "فصل دارویی و تعداد سؤال را انتخاب کن." : "Choose an ATC chapter and the number of questions."}</AppText>
        <View style={{ flexDirection: row, flexWrap: "wrap", gap: 8 }}>
          <Chip label={t("quizAllChapters")} active={!chapter} onPress={() => { setChapter(""); onSelectionChange(); }} />
          {topic.subgroups.map((sub) => (
            <Chip
              key={sub.code}
              label={`${isFa ? sub.name_fa : sub.name_en} · ${n(sub.question_count)}${sub.locked ? ` · ${t("quizLockedChapter")}` : ""}`}
              active={chapter === sub.code}
              disabled={sub.locked}
              onPress={() => { setChapter(sub.code); onSelectionChange(); }}
            />
          ))}
        </View>
        <AppText weight="800">{t("quizCountLabel")}</AppText>
        <View style={{ flexDirection: row, gap: 8 }}>
          {COUNTS.map((value) => (
            <Chip key={value} label={n(value)} active={count === value} disabled={value > available} onPress={() => { setCount(value); onSelectionChange(); }} />
          ))}
        </View>
        <AppText muted>
          {n(available)} {isFa ? "سؤال در این انتخاب" : "questions in this selection"} · ~{n(Math.max(1, Math.round(count * 0.5)))} {t("quizEstimatedMinutes")}
        </AppText>
        {locked && <AppText color={colors.denyLabel}>{isFa ? "این فصل بخشی از یک پلن است که نداری." : "This chapter is part of a plan you do not have."}</AppText>}
        {available < count && !locked && <AppText color={colors.denyLabel}>{t("quizInsufficientData")}</AppText>}
        {subscriptionRequired ? <SubscriptionRequired /> : error ? <AppText color={colors.denyLabel}>{error}</AppText> : null}
        <Button
          label={`${t("quizStartBtn")} · ${n(count)}`}
          loading={pending}
          disabled={locked || available < count || subscriptionRequired}
          onPress={() => onStart(topic.code, chapter, count)}
        />
      </Card>}
    </Screen>
  );
}

function Chip({ label, active, disabled, onPress }: { label: string; active: boolean; disabled?: boolean; onPress: () => void }) {
  const { colors } = useTheme();
  return <Pressable accessibilityRole="button" accessibilityState={{ selected: active, disabled }} disabled={disabled} onPress={onPress}
    style={{ paddingVertical: 10, paddingHorizontal: 14, borderRadius: 12, opacity: disabled ? 0.45 : 1, backgroundColor: active ? colors.accent : colors.softBg }}>
    <AppText weight="700" size={12} color={active ? colors.onAccent : colors.ink}>{label}</AppText>
  </Pressable>;
}
