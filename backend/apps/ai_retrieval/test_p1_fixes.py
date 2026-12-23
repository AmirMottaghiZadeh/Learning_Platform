"""Regression tests for the P1 hierarchical-vector fixes.

Covers generalized section/title regexes, structural unrequested disease
qualifiers and condition-path scoring, subtree caps/floor and per-article
guarantee, catalog concept union + title token matching + Persian/English
synonyms, profile/intent-aware article candidates and softened preferred-root
rank, and primary/modifier condition consumption.
"""
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from apps.ai_lab import lexical, question_profile as profiles
from apps.ai_lab.models import (
    ReferenceArticle, ReferenceGeneration, ReferenceParagraph, ReferenceSection, ReferenceSource,
)
from . import hierarchy, regimens, retrieval
from .models import RetrievalGeneration, SearchAlias, SearchConcept


def _section(pk, heading, path=None, *, ordinal=None, parent_id=None, hierarchy_known=True):
    path = tuple(path) if path is not None else (heading,)
    return SimpleNamespace(
        pk=pk, ordinal=ordinal if ordinal is not None else pk,
        heading=heading, heading_path=path, parent_id=parent_id,
        hierarchy_known=hierarchy_known,
    )


class P1GeneralizedRegexAndQualifierTests(SimpleTestCase):
    def test_dosing_and_primary_therapy_regexes_cover_general_therapy_wording(self):
        for heading in (
            "Initial therapy", "First-line therapy", "Choosing initial therapy",
            "Selection of therapy", "Monotherapy", "Antiseizure medications",
            "Antiepileptic drugs", "Antidepressant therapy", "SSRI selection",
            "SNRI therapy",
        ):
            with self.subTest(heading=heading):
                self.assertTrue(hierarchy.DOSING_SECTION.search(heading), heading)
        for heading in (
            "Initial therapy", "First-line therapy", "Choosing initial",
            "Selection", "Monotherapy", "Antiseizure", "Antiepileptic",
            "Antidepressants", "SSRI", "SNRI",
        ):
            with self.subTest(heading=heading):
                self.assertTrue(hierarchy.DOSING_HIGH_PRIORITY.search(heading), heading)
        for title in (
            "Major depressive disorder: Initial treatment",
            "Seizures: Choosing initial therapy",
            "Focal seizures: First-line therapy",
            "Treatment selection in epilepsy",
        ):
            with self.subTest(title=title):
                self.assertTrue(hierarchy.PRIMARY_THERAPY_TITLE.search(title), title)

    def test_structural_qualifier_penalty_is_not_diabetes_specific(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        self.assertEqual(
            hierarchy.unwanted_title_penalty(
                "Focal seizures: Treatment", "focal seizure treatment", profile,
                intent="drug_therapy",
            ),
            0,
        )
        for title in (
            "Treatment of focal seizures in patients with brain tumors",
            "Focal seizures in adults with chronic kidney disease: Treatment",
            "Diabetic ketoacidosis in pregnancy",
        ):
            with self.subTest(title=title):
                self.assertGreater(
                    hierarchy.unwanted_title_penalty(
                        title, "focal seizure treatment", profile, intent="drug_therapy",
                    ),
                    0,
                )
        # When the qualifier is actually requested, there is no penalty.
        requested_profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "treatment of focal seizures in patients with brain tumors",
            "regimen_requested": True,
            "conditions": [
                {"name": "focal seizures", "status": "reported"},
                {"name": "brain tumors", "status": "reported"},
            ],
        })
        self.assertEqual(
            hierarchy.unwanted_title_penalty(
                "Treatment of focal seizures in patients with brain tumors",
                "focal seizure treatment brain tumors", requested_profile,
                intent="drug_therapy",
            ),
            0,
        )

    def test_primary_focal_seizure_article_outranks_brain_tumor_qualifier(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        context = lexical.search_context(
            "focal seizure treatment", ["focal seizure treatment"],
            intent="drug_therapy", question_profile=profile,
        )
        primary = SimpleNamespace(source_id="4101", title="Focal seizures: Treatment")
        qualifier = SimpleNamespace(
            source_id="4102",
            title="Focal seizures in patients with brain tumors: Treatment",
        )
        ranked = hierarchy.rank_articles(
            [qualifier, primary], "focal seizure treatment",
            context=context, profile=profile, intent="drug_therapy", limit=10,
        )
        self.assertEqual([row.source_id for row in ranked], ["4101", "4102"])

    def test_section_condition_match_bonus_and_qualifier_penalty(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        query = "focal seizure treatment"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        article = SimpleNamespace(pk=99, source_id="4103", title="Focal seizures: Treatment")
        matched = _section(1, "Focal seizures", ordinal=1)
        unrelated = _section(2, "Brain tumors", ordinal=2)
        plain = _section(3, "Overview", ordinal=3)
        scored, _by_id, _children = hierarchy.score_article_sections(
            article, [matched, unrelated, plain], query, context=context,
            profile=profile, audience="general", intent="drug_therapy",
        )
        scores = {sid: value for value, sid in scored}
        self.assertGreater(scores[1], scores[3], scores)
        self.assertGreater(scores[3], scores[2], scores)
        self.assertGreaterEqual(scores[1] - scores[3], 10.0)
        self.assertGreaterEqual(scores[3] - scores[2], 4.0)


class P1ArticleScoreWeightTests(SimpleTestCase):
    def test_article_score_contributes_more_than_half_to_equal_sections(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        query = "focal seizure treatment"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        primary = SimpleNamespace(pk=1, source_id="4201", title="Focal seizures: Initial therapy")
        qualifier = SimpleNamespace(
            pk=2, source_id="4202",
            title="Focal seizures in patients with brain tumors: Initial therapy",
        )
        section = _section(1, "Initial therapy", ordinal=1)
        primary_score, _, _ = hierarchy.score_article_sections(
            primary, [section], query, context=context, profile=profile,
            intent="drug_therapy",
        )
        qualifier_score, _, _ = hierarchy.score_article_sections(
            qualifier, [section], query, context=context, profile=profile,
            intent="drug_therapy",
        )
        title_delta = hierarchy.article_title_score(
            primary.title, query, context=context, profile=profile, intent="drug_therapy",
        ) - hierarchy.article_title_score(
            qualifier.title, query, context=context, profile=profile, intent="drug_therapy",
        )
        self.assertGreater(title_delta, 0)
        self.assertAlmostEqual(
            primary_score[0][0] - qualifier_score[0][0],
            hierarchy.ARTICLE_SCORE_WEIGHT * title_delta,
            places=3,
        )
        self.assertGreaterEqual(hierarchy.ARTICLE_SCORE_WEIGHT, 0.5)
        self.assertLessEqual(hierarchy.SUBTREE_FLOOR_RATIO, 0.35)

    def test_default_subtree_caps_are_widened(self):
        import inspect
        params = inspect.signature(hierarchy.select_section_subtrees).parameters
        self.assertEqual(params["max_subtrees_per_article"].default, 6)
        self.assertEqual(params["max_total_subtrees"].default, 24)


class _SubtreeFixture(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        source = ReferenceSource.objects.create(id="p1-source", backend="utd")
        cls.generation = ReferenceGeneration.objects.create(
            source=source, source_revision="r1", snapshot_version="v1",
            extraction_version="e1", format_version=1, status="ready",
            expected_articles=10,
        )

    def _article(self, source_id, title, headings):
        article = ReferenceArticle.objects.create(
            generation=self.generation, source_id=source_id, title=title,
            source_version="v1", content_hash="a" * 64, blob_hash="b" * 64,
            raw_block_count=len(headings), eligible_block_count=len(headings),
            eligible_section_count=len(headings),
        )
        for idx, heading in enumerate(headings, 1):
            section = ReferenceSection.objects.create(
                article=article, ordinal=idx, source_id=f"S{idx}", heading=heading,
                heading_path=[heading], hierarchy_known=True,
            )
            ReferenceParagraph.objects.create(
                article=article, section=section, ordinal=idx, retrieval_number=idx,
                source_anchor=f"A{idx}", kind="text", text=f"{heading} paragraph {source_id}.",
            )
        return article

    def _chunk(self, article, score):
        rows = list(ReferenceParagraph.objects.filter(article=article).order_by("ordinal"))
        return SimpleNamespace(
            pk=hash((article.source_id, rows[0].pk)) % 100000,
            source_id=article.source_id,
            block_ids=[row.pk for row in rows],
            heading_path=[rows[0].section.heading],
            heading=rows[0].section.heading,
        )

    def _profile(self):
        return profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })


class P1SubtreeGuaranteeAndCapTests(_SubtreeFixture):
    def test_top_ranked_article_keeps_one_subtree_even_below_global_cut(self):
        query = "focal seizure treatment"
        profile = self._profile()
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        primary = self._article("4301", "Focal seizures: Treatment", ["Diagnosis", "Follow-up"])
        distractor = self._article(
            "4302", "Focal seizures in patients with brain tumors: Treatment",
            ["Initial therapy", "Dosing", "Monotherapy", "First-line therapy", "Selection", "Antiseizure medications"],
        )
        distractor_chunks = [self._chunk(distractor, 0.95)]
        distractor_scores = {chunk.pk: 0.95 for chunk in distractor_chunks}
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, [distractor, primary], query,
            context=context, chunks=distractor_chunks, chunk_scores=distractor_scores,
            profile=profile, intent="drug_therapy", max_total_subtrees=2,
        )
        selected_articles = [item["article_id"] for item in audit["selected"]]
        self.assertLessEqual(len(selected_articles), 2)
        self.assertIn("4301", selected_articles)

    def test_default_caps_limit_total_and_per_article_subtrees(self):
        query = "focal seizure treatment"
        profile = self._profile()
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        headings = [
            "Initial therapy", "Dosing", "Monotherapy", "First-line therapy",
            "Selection", "Antiseizure medications", "Titration", "Monitoring",
        ]
        articles = [
            self._article(f"431{idx}", f"Focal seizures: Treatment option {idx}", headings)
            for idx in range(5)
        ]
        chunks, chunk_scores = [], {}
        for article in articles:
            for row in ReferenceParagraph.objects.filter(article=article).order_by("ordinal"):
                chunk = SimpleNamespace(
                    pk=(hash((article.source_id, row.pk)) % 100000) + row.ordinal,
                    source_id=article.source_id,
                    block_ids=[row.pk],
                    heading_path=[row.section.heading],
                    heading=row.section.heading,
                )
                chunks.append(chunk)
                chunk_scores[chunk.pk] = 0.9
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, articles, query,
            context=context, chunks=chunks, chunk_scores=chunk_scores,
            profile=profile, intent="drug_therapy",
        )
        self.assertLessEqual(audit["subtrees"], 24)
        per_article = {}
        for item in audit["selected"]:
            per_article[item["article_id"]] = per_article.get(item["article_id"], 0) + 1
        self.assertTrue(per_article)
        self.assertLessEqual(max(per_article.values()), 6)


class P1TitleTokenMatchTests(_SubtreeFixture):
    def setUp(self):
        # The title catalog is cached per generation id; clear it between tests
        # because each test writes its own articles into the shared generation.
        retrieval.article_title_catalog.cache_clear()

    def test_condition_title_match_handles_plural_and_word_order_without_icontains(self):
        self._article("4401", "Seizures and epilepsy in adults: Treatment", ["Treatment"])
        self._article("4402", "Seizures in patients with primary and metastatic brain tumors: Treatment", ["Treatment"])
        self._article("4403", "Hypertension in adults: Treatment", ["Treatment"])
        matched = [source_id for source_id, _ in retrieval.title_condition_candidates(
            self.generation.pk, conditions=["focal seizures"], limit=10)]
        self.assertIn("4401", matched)
        self.assertIn("4402", matched)
        self.assertNotIn("4403", matched)

    def test_term_title_match_is_stem_based(self):
        self._article("4404", "Seizures: Treatment", ["Treatment"])
        self._article("4405", "Migraine: Treatment", ["Treatment"])
        matched = [source_id for source_id, _ in retrieval.title_condition_candidates(
            self.generation.pk, terms=["seizure"], limit=10)]
        self.assertIn("4404", matched)
        self.assertNotIn("4405", matched)


class P1CatalogConceptUnionTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.generation = RetrievalGeneration.objects.create(
            source_identity="p1-catalog", source_revision="r1",
            source_generation="00000000-0000-0000-0000-000000000001",
            chunker_version="v1", expected_articles=2,
        )
        narrow = SearchConcept.objects.create(
            generation=self.generation, source_id="narrow",
            topic_lists=["4101", "", "", "", ""],
        )
        broad = SearchConcept.objects.create(
            generation=self.generation, source_id="broad",
            topic_lists=["4102,4103", "", "", "", ""],
        )
        SearchAlias.objects.create(
            generation=self.generation, concept=narrow, alias="focal seizure", weight=100,
        )
        SearchAlias.objects.create(
            generation=self.generation, concept=broad, alias="focal seizure treatment", weight=100,
        )
        self.retriever = object.__new__(retrieval.HybridRetriever)
        self.retriever.generation = self.generation
        self.retriever.permitted = lambda identifier: True

    def test_catalog_ids_unions_topic_lists_of_all_matching_concepts(self):
        identifiers = self.retriever.catalog_ids(
            "focal seizure treatment", "general", intent="drug_therapy",
        )
        self.assertIn("4101", identifiers)
        self.assertIn("4102", identifiers)
        self.assertIn("4103", identifiers)
        self.assertEqual(len(self.retriever._catalog_groups), 2)

    def test_focal_seizure_persian_synonyms_are_in_lexicon_csv(self):
        from apps.uptodate.search_concepts import LEXICON_DIR
        import csv
        with open(LEXICON_DIR / "concepts_fa.csv", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        focal_forms = {
            form.strip()
            for row in rows if row["en"] in {"focal seizures", "focal seizure"}
            for form in row["fa"].split("|")
        }
        for form in ("تشنج فوکال", "تشنج کانونی", "صرع کانونی", "صرع فوکال", "تشنج موضعی"):
            self.assertIn(form, focal_forms)
