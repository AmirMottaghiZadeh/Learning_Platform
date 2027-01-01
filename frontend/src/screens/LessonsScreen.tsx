import { useQuery } from "@tanstack/react-query";
import { LinearGradient } from "expo-linear-gradient";
import React, { useMemo, useState } from "react";
import { Pressable, View } from "react-native";
import { TextInput } from "@/components/primitives/TextInput";

import { iranBrandsApi, lessonsApi } from "@/api/endpoints";
import { DrugReviewBadge } from "@/components/DrugReviewBadge";
import { ScreenChrome } from "@/components/ScreenChrome";
import { Chevron } from "@/components/primitives/Chevron";
import { AppText } from "@/components/primitives/AppText";
import { Card } from "@/components/primitives/Card";
import { IconImage, iconFor } from "@/components/primitives/IconImage";
import { LoadingState } from "@/components/primitives/LoadingState";
import { Screen } from "@/components/primitives/Screen";
import { useDebounced } from "@/hooks/useDebounced";
import { useLang } from "@/i18n/LanguageProvider";
import { SubscriptionRequired } from "@/components/SubscriptionRequired";
import { isSubscriptionRequired } from "@/utils/subscription";
import { useNav } from "@/store/nav";
import { useTheme } from "@/theme/ThemeProvider";
import { TourTarget, useTour } from "@/tour/TourContext";
import { LessonDrugSearchResult, LessonGroup } from "@/api/types";
import { fontFamily } from "@/theme/fonts";
import { spacing } from "@/theme/tokens";
import { LessonCategory, groupByCategory } from "@/utils/lessonCategories";

export function LessonsScreen() {
  const { t, isFa, n, row } = useLang();
  const { colors } = useTheme();
  const [openCategory, setOpenCategory] = useState<string | null>(null);
  const [openTopic, setOpenTopic] = useState<string | null>(null);
  const initialQuery = useNav((s) => s.params.query);
  const navigate = useNav((s) => s.navigate);
  const [q, setQ] = useState(typeof initialQuery === "string" ? initialQuery : "");
  const query = useDebounced(q.trim(), 250);
  const searching = query.length >= 2;

  const { data, isLoading, isError, refetch, isRefetching } = useQuery({
    queryKey: ["lesson-groups"],
    queryFn: lessonsApi.groups,
  });
  const { data: hits, isFetching: hitsLoading, isError: hitsError, error: hitsFailure } = useQuery({
    queryKey: ["lesson-search", query],
    queryFn: () => lessonsApi.search(query),
    enabled: searching,
    staleTime: 0,
  });
  // The banner's "N brands": one page of one row only for its count.
  const { data: brandTotal } = useQuery({
    queryKey: ["iran-brands-total"],
    queryFn: () => iranBrandsApi.list({ pageSize: 1 }).then((page) => page.count),
    staleTime: 30 * 60_000,
  });
  useTour("lessons", !isLoading && !isError);

  const categories = useMemo(() => groupByCategory(data ?? []), [data]);

  return (
    <Screen refreshing={isRefetching} onRefresh={refetch} keyboardShouldPersistTaps="handled">
      <ScreenChrome title={t("lessonsTitle")} tour="lessons" />
      <TourTarget id="lessons.search" style={{ marginBottom: spacing.md }}>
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
        }}
      >
        <AppText weight="800" size={16} color={q ? colors.accent : colors.muted} style={{ lineHeight: 20 }}>
          ⌕
        </AppText>
        <TextInput
          value={q}
          onChangeText={setQ}
          accessibilityLabel={t("lessonsSearchPlaceholder")}
          placeholder={t("lessonsSearchPlaceholder")}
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
      </TourTarget>

      {!searching ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => navigate("drugBrands")}
          style={{ marginBottom: spacing.md }}
        >
          <LinearGradient
            colors={[colors.accent, colors.accent2]}
            start={{ x: 0, y: 0 }}
            end={{ x: 1, y: 1 }}
            style={{ borderRadius: 16, padding: 16 }}
          >
            <View style={{ flexDirection: row, alignItems: "center", gap: 10 }}>
              <View
                style={{
                  width: 34,
                  height: 34,
                  borderRadius: 11,
                  backgroundColor: colors.cardBg,
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <IconImage name="spec-general" size={17} />
              </View>
              <AppText weight="800" size={15} color={colors.onAccent} style={{ flex: 1 }}>
                {isFa ? "برندهای دارویی ایران" : "Iranian drug brands"}
              </AppText>
              {brandTotal ? (
                <View
                  style={{
                    backgroundColor: colors.onAccentChip,
                    borderWidth: 1,
                    borderColor: colors.onAccentChipBorder,
                    borderRadius: 8,
                    paddingHorizontal: 9,
                    paddingVertical: 4,
                  }}
                >
                  <AppText weight="800" size={11} color={colors.onAccent}>
                    {isFa ? `${n(brandTotal)} برند` : `${n(brandTotal)} brands`}
                  </AppText>
                </View>
              ) : null}
            </View>
            <AppText weight="600" size={12} color={colors.onAccentSub} style={{ marginTop: 9, lineHeight: 20 }}>
              {isFa
                ? "برند، نام ژنریک و شرکت تأمین‌کننده در بازار ایران — قابل جست‌وجو"
                : "Brand, generic name and supplier on the Iranian market — searchable"}
            </AppText>
            <View
              style={{
                alignSelf: "flex-start",
                marginTop: 12,
                flexDirection: row,
                alignItems: "center",
                gap: 4,
                backgroundColor: colors.cardBg,
                borderRadius: 11,
                paddingHorizontal: 12,
                paddingVertical: 7,
              }}
            >
              <AppText weight="800" size={12} color={colors.accent}>
                {isFa ? "مشاهدهٔ فهرست" : "View the list"}
              </AppText>
              <Chevron color={colors.accent} />
            </View>
          </LinearGradient>
        </Pressable>
      ) : null}

      {searching ? (
        <DrugSearchResults hits={hits} loading={hitsLoading && !hits} failed={hitsError} error={hitsFailure} />
      ) : isLoading ? (
        <LoadingState />
      ) : isError ? (
        <Card>
          <AppText weight="700" color={colors.denyLabel}>
            {t("loadFailed")}
          </AppText>
        </Card>
      ) : (
        categories.map((category, i) => {
          const card = (
            <CategoryCard
              key={category.code}
              category={category}
              isOpen={openCategory === category.code}
              onToggle={() => setOpenCategory(openCategory === category.code ? null : category.code)}
              openTopic={openTopic}
              onToggleTopic={(code) => setOpenTopic((cur) => (cur === code ? null : code))}
            />
          );
          // the tour points at the first category
          return i === 0 ? (
            <TourTarget key={category.code} id="lessons.category">
              {card}
            </TourTarget>
          ) : (
            card
          );
        })
      )}
    </Screen>
  );
}

/** The drug search's answers, in place of the topic list while a query is
 * typed: each drug's name in both languages, opening its lesson in its first
 * chapter -- or, for a drug taught in several, in whichever chapter is tapped. */
function DrugSearchResults({
  hits,
  loading,
  failed,
  error,
}: {
  hits: LessonDrugSearchResult[] | undefined;
  loading: boolean;
  failed: boolean;
  error?: unknown;
}) {
  const { t, isFa, row } = useLang();
  const { colors, shadows } = useTheme();
  const navigate = useNav((s) => s.navigate);

  if (loading) return <LoadingState />;
  if (failed) {
    if (isSubscriptionRequired(error)) return <SubscriptionRequired />;
    return (
      <AppText weight="700" color={colors.denyLabel} style={{ paddingVertical: 12 }}>
        {t("loadFailed")}
      </AppText>
    );
  }
  if (!hits || hits.length === 0) {
    return (
      <AppText muted weight="600" size={13} center style={{ paddingVertical: 24 }}>
        {t("lessonsSearchEmpty")}
      </AppText>
    );
  }

  const open = (slug: string, code: string) => navigate("lessonDetail", { code, slug });

  return (
    <View style={{ gap: 8 }}>
      {hits.map((hit) => {
        const primary = isFa ? hit.name_fa || hit.name : hit.name;
        const secondary = isFa ? (hit.name_fa ? hit.name : "") : hit.name_fa;
        return (
          <View
            key={hit.slug}
            style={[
              { backgroundColor: colors.cardBg, borderRadius: 16, boxShadow: colors.cardShadow, },
              shadows.raisedSm,
            ]}
          >
            <Pressable
              accessibilityRole="button"
              onPress={() => open(hit.slug, hit.chapters[0].code)}
              style={{ flexDirection: row, alignItems: "center", gap: 10, padding: 14 }}
            >
              <View style={{ flex: 1 }}>
                <AppText weight="800" size={15}>
                  {primary}
                </AppText>
                <View style={{ marginTop: 5 }}><DrugReviewBadge reviewed={hit.is_reviewed === true} /></View>
                {secondary ? (
                  <AppText muted weight="600" size={12.5} style={{ marginTop: 1 }}>
                    {secondary}
                  </AppText>
                ) : null}
              </View>
              {hit.chapters.length === 1 ? (
                <AppText muted weight="700" size={11.5} numberOfLines={1} style={{ maxWidth: "45%" }}>
                  {isFa ? hit.chapters[0].name_fa : hit.chapters[0].name_en}
                </AppText>
              ) : null}
              <Chevron />
            </Pressable>
            {hit.chapters.length > 1 ? (
              <View style={{ flexDirection: row, flexWrap: "wrap", gap: 6, paddingHorizontal: 14, paddingBottom: 12 }}>
                {hit.chapters.map((chapter) => (
                  <Pressable
                    key={chapter.code}
                    onPress={() => open(hit.slug, chapter.code)}
                    style={{
                      paddingHorizontal: 10,
                      paddingVertical: 4,
                      borderRadius: 999,
                      backgroundColor: colors.accent + "14",
                    }}
                  >
                    <AppText weight="700" size={11.5} color={colors.accent}>
                      {isFa ? chapter.name_fa : chapter.name_en}
                    </AppText>
                  </Pressable>
                ))}
              </View>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

/** The outer accordion: a body-system/domain (e.g. "Cardiovascular & blood")
 * holding a handful of clinical topics — so a learner picks a system first
 * instead of scanning 50+ topics in one flat list. */
function CategoryCard({
  category,
  isOpen,
  onToggle,
  openTopic,
  onToggleTopic,
}: {
  category: LessonCategory;
  isOpen: boolean;
  onToggle: () => void;
  openTopic: string | null;
  onToggleTopic: (code: string) => void;
}) {
  const { colors, shadows } = useTheme();
  const { isFa, n, row } = useLang();

  const total = category.topics.reduce(
    (a, g) => a + g.subgroups.reduce((b, s) => b + s.total, 0),
    0,
  );
  const done = category.topics.reduce(
    (a, g) => a + g.subgroups.reduce((b, s) => b + s.done, 0),
    0,
  );
  const pct = total ? Math.round((done / total) * 100) : 0;
  const categoryIcon = iconFor(`cat-${category.code}`);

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
      <Pressable
        onPress={onToggle}
        style={{ padding: 16, flexDirection: row, alignItems: "center", gap: 12 }}
      >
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
          {categoryIcon ? (
            <IconImage name={categoryIcon} size={30} />
          ) : (
            <AppText weight="900" size={16} color={colors.accent}>
              {n(category.topics.length)}
            </AppText>
          )}
        </View>
        <View style={{ flex: 1 }}>
          <AppText weight="900" size={15}>
            {isFa ? category.name_fa : category.name_en}
          </AppText>
          <AppText muted weight="600" size={12} style={{ marginTop: 2 }}>
            {n(category.topics.length)} {isFa ? "موضوع" : "topics"} · {n(done)}/{n(total)}
          </AppText>
          <View
            style={{
              height: 5,
              borderRadius: 3,
              backgroundColor: colors.trackBg,
              marginTop: 9,
              overflow: "hidden",
            }}
          >
            <View style={{ width: `${Math.max(3, pct)}%`, height: 5, backgroundColor: colors.accent }} />
          </View>
        </View>
        <AppText muted size={13} weight="800">
          {isOpen ? "▲" : "▼"}
        </AppText>
      </Pressable>

      {isOpen ? (
        <View style={{ paddingHorizontal: 12, paddingBottom: 12, gap: 8 }}>
          {category.topics.map((topic) => (
            <GroupCard
              key={topic.code}
              group={topic}
              isOpen={openTopic === topic.code}
              onToggle={() => onToggleTopic(topic.code)}
            />
          ))}
        </View>
      ) : null}
    </View>
  );
}

function GroupCard({
  group,
  isOpen,
  onToggle,
}: {
  group: LessonGroup;
  isOpen: boolean;
  onToggle: () => void;
}) {
  const { colors } = useTheme();
  const { isFa, n, row } = useLang();
  const navigate = useNav((s) => s.navigate);

  const total = group.subgroups.reduce((a, s) => a + s.total, 0);
  const done = group.subgroups.reduce((a, s) => a + s.done, 0);
  const pct = total ? Math.round((done / total) * 100) : 0;
  const topicIcon = iconFor(`topic-${group.code}`);

  return (
    <View
      style={{
        backgroundColor: colors.softBg,
        borderRadius: 14,
        boxShadow: colors.cardShadow,
        overflow: "hidden",
      }}
    >
      <Pressable
        onPress={onToggle}
        style={{ padding: 12, flexDirection: row, alignItems: "center", gap: 10 }}
      >
        {topicIcon ? <IconImage name={topicIcon} size={34} /> : null}
        <View style={{ flex: 1 }}>
          <AppText weight="800" size={13}>
            {isFa ? group.name_fa : group.name_en}
          </AppText>
          <AppText muted weight="600" size={12} style={{ marginTop: 1 }}>
            {n(group.subgroups.length)} {isFa ? "زیرگروه" : "subgroups"} · {n(done)}/{n(total)}
          </AppText>
          <View
            style={{
              height: 4,
              borderRadius: 2,
              backgroundColor: colors.trackBg,
              marginTop: 8,
              overflow: "hidden",
            }}
          >
            <View style={{ width: `${Math.max(3, pct)}%`, height: 4, backgroundColor: colors.accent }} />
          </View>
        </View>
        <AppText muted size={12} weight="800">
          {isOpen ? "▲" : "▼"}
        </AppText>
      </Pressable>

      {isOpen ? (
        <View style={{ paddingHorizontal: 12, paddingBottom: 12, gap: 6 }}>
          {group.subgroups.map((sub) => {
            const sp = sub.total ? sub.done / sub.total : 0;
            return (
              <Pressable
                key={sub.code}
                onPress={() => navigate("lessonList", { code: sub.code })}
                style={{
                  backgroundColor: colors.cardBg,
                  borderRadius: 12,
                  padding: 11,
                  overflow: "hidden",
                }}
              >
                <View
                  style={{
                    position: "absolute",
                    ...(isFa ? { right: 0 } : { left: 0 }),
                    top: 0,
                    bottom: 0,
                    width: `${sp * 100}%`,
                    backgroundColor: colors.leitnerActiveBg,
                  }}
                />
                <View
                  style={{ flexDirection: row, justifyContent: "space-between", alignItems: "center" }}
                >
                  <AppText weight="700" size={12}>
                    {sub.code} — {isFa ? sub.name_fa : sub.name_en}
                  </AppText>
                  <AppText weight="800" size={12} color={sp >= 1 ? colors.accent : colors.muted}>
                    {n(sub.done)}/{n(sub.total)}
                  </AppText>
                </View>
              </Pressable>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}
