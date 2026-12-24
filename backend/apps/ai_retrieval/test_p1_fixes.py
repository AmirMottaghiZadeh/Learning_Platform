"""Regression tests for the P1 hierarchical-vector fixes.

Covers generalized section/title regexes, structural unrequested disease
qualifiers and condition-path scoring, subtree caps/floor and per-article
guarantee, catalog concept union + title token matching + Persian/English
synonyms, profile/intent-aware article candidates and softened preferred-root
rank, and primary/modifier condition consumption.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from django.db import connection
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.ai_lab import hybrid_agent as agent, lexical, persian, question_profile as profiles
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


class P1HeadingFirstScoreTests(SimpleTestCase):
    def test_title_orders_articles_and_section_score_has_no_article_constant(self):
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
        # Heading-first: the same heading scores identically in both articles;
        # title relevance orders articles instead of adding a constant.
        self.assertAlmostEqual(primary_score[0][0], qualifier_score[0][0], places=3)
        self.assertEqual(hierarchy.ARTICLE_SCORE_WEIGHT, 0.0)
        ranked = hierarchy.rank_articles(
            [qualifier, primary], query, context=context, profile=profile,
            intent="drug_therapy", limit=10,
        )
        self.assertEqual([row.source_id for row in ranked], ["4201", "4202"])

    def test_default_subtree_caps_come_from_phase_a_settings(self):
        import inspect
        params = inspect.signature(hierarchy.select_section_subtrees).parameters
        # Defaults are resolved from settings (None sentinel) and enforce the
        # Phase A per-article/total caps; an explicit 0 stays unlimited.
        self.assertIsNone(params["max_subtrees_per_article"].default)
        self.assertIsNone(params["max_total_subtrees"].default)
        self.assertIsNone(params["max_articles"].default)
        self.assertEqual(settings.AI_LAB_HIERARCHY_ARTICLES, 8)
        self.assertEqual(settings.AI_LAB_HIERARCHY_MIN_TITLE_SCORE, 50.0)
        self.assertEqual(settings.AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE, 3)
        self.assertEqual(settings.AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES, 24)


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

    def test_default_has_no_total_or_per_article_subtree_cap(self):
        query = "focal seizure treatment"
        profile = self._profile()
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        headings = [
            "Initial therapy", "Dosing", "Monotherapy", "First-line therapy",
            "Selection", "Antiseizure medications", "Dosing regimen", "Initial selection",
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
            max_subtrees_per_article=0, max_total_subtrees=0, max_articles=0,
            min_title_score=0,
        )
        per_article = {}
        for item in audit["selected"]:
            per_article[item["article_id"]] = per_article.get(item["article_id"], 0) + 1
        # Explicit 0 keeps the legacy unlimited behaviour (Phase A defaults
        # come from settings and cap the selection).
        self.assertEqual(set(per_article), {article.source_id for article in articles})
        self.assertTrue(all(count >= len(headings) for count in per_article.values()),
                        per_article)
        self.assertGreaterEqual(audit["subtrees"], len(headings) * len(articles))

    def test_default_caps_limit_articles_sections_and_score_floor(self):
        query = "focal seizure treatment"
        profile = self._profile()
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        headings = [
            "Initial therapy", "Dosing", "Monotherapy", "First-line therapy",
            "Selection", "Antiseizure medications", "Dosing regimen", "Initial selection",
        ]
        articles = [
            self._article(f"433{idx}", f"Focal seizures: Treatment option {idx}", headings)
            for idx in range(11)
        ]
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, articles, query,
            context=context, profile=profile, intent="drug_therapy",
        )
        per_article = {}
        for item in audit["selected"]:
            per_article[item["article_id"]] = per_article.get(item["article_id"], 0) + 1
        self.assertLessEqual(audit["articles"], settings.AI_LAB_HIERARCHY_ARTICLES)
        self.assertLessEqual(len(per_article), settings.AI_LAB_HIERARCHY_ARTICLES)
        self.assertTrue(all(count <= settings.AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE
                            for count in per_article.values()), per_article)
        self.assertLessEqual(audit["subtrees"], settings.AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES)

    def test_nested_sub_headings_and_every_paragraph_enter_scope(self):
        article = self._article("4321", "Focal seizures: Treatment", [])
        paths = [
            ("S1", "Pharmacotherapy", ("Treatment", "Pharmacotherapy"), 1),
            ("S2", "Initial therapy", ("Treatment", "Pharmacotherapy", "Initial therapy"), 2),
            ("S3", "Monotherapy", ("Treatment", "Pharmacotherapy", "Initial therapy", "Monotherapy"), 3),
        ]
        sections = []
        for source_id, heading, path, ordinal in paths:
            sections.append(ReferenceSection.objects.create(
                article=article, ordinal=ordinal, source_id=source_id, heading=heading,
                heading_path=list(path), hierarchy_known=True,
            ))
        paragraphs = []
        for index, (section, reason, text) in enumerate([
            (sections[0], "", "Pharmacotherapy overview."),
            (sections[0], "too_short", "Short label in the same section."),
            (sections[1], "", "Initial therapy recommendation."),
            (sections[1], "too_long", "Long prose in the selected section."),
            (sections[1], "complex_table", "Table row inside the selected section."),
            (sections[1], "navigation", "Directory navigation row."),
            (sections[2], "", "Monotherapy with lamotrigine."),
        ], 1):
            paragraphs.append(ReferenceParagraph.objects.create(
                article=article, section=section, ordinal=index, retrieval_number=index,
                source_anchor=f"A{index}", kind="text", text=text,
                exclusion_reason=reason,
            ))
        profile = self._profile()
        query = "focal seizure treatment"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, [article], query,
            context=context, profile=profile, intent="drug_therapy",
        )
        selected_paths = {" > ".join(item["path"]) for item in audit["selected"]}
        self.assertIn("Treatment > Pharmacotherapy > Initial therapy > Monotherapy",
                      selected_paths)
        included = {row.pk for row in rows}
        for row in paragraphs:
            if row.exclusion_reason == "navigation":
                self.assertNotIn(row.pk, included)
            else:
                self.assertIn(row.pk, included)

    def test_paragraph_scores_are_independent_and_selection_is_level_by_level(self):
        article = self._article("4322", "Focal seizures: Treatment", [])
        overview = ReferenceSection.objects.create(
            article=article, ordinal=1, source_id="S1", heading="Overview",
            heading_path=["Overview"], hierarchy_known=True,
        )
        parent = ReferenceSection.objects.create(
            article=article, ordinal=2, source_id="S2", heading="General treatment",
            heading_path=["General treatment"], hierarchy_known=True,
        )
        child = ReferenceSection.objects.create(
            article=article, ordinal=3, source_id="S3", heading="Monotherapy",
            heading_path=["General treatment", "Monotherapy"], hierarchy_known=True,
            parent=parent,
        )
        background_row = ReferenceParagraph.objects.create(
            article=article, section=overview, ordinal=1, retrieval_number=1,
            source_anchor="A1", kind="text",
            text="Focal seizure treatment overview and prognosis in adults.",
        )
        generic_row = ReferenceParagraph.objects.create(
            article=article, section=parent, ordinal=2, retrieval_number=2,
            source_anchor="A2", kind="text",
            text="General treatment principles for focal seizures are discussed here.",
        )
        relevant_row = ReferenceParagraph.objects.create(
            article=article, section=child, ordinal=3, retrieval_number=3,
            source_anchor="A3", kind="text",
            text="We recommend lamotrigine 100 mg daily as initial therapy for focal seizures.",
        )
        profile = self._profile()
        query = "focal seizure treatment"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, [article], query,
            context=context, profile=profile, intent="drug_therapy",
        )
        selected_paths = {" > ".join(item["path"]) for item in audit["selected"]}
        # The deep sub-heading is evaluated in its parent path context and is
        # selected even though its generic parent heading alone is unremarkable.
        self.assertIn("General treatment > Monotherapy", selected_paths)
        included = {row.pk for row in rows}
        self.assertIn(relevant_row.pk, included)
        self.assertIn(background_row.pk, included)
        # Every paragraph has its own relevance score, not the section score.
        scores = audit["paragraph_scores"]
        self.assertGreater(scores["P" + str(relevant_row.pk)], scores["P" + str(generic_row.pk)])
        self.assertGreater(scores["P" + str(relevant_row.pk)], scores["P" + str(background_row.pk)])
        # The most relevant paragraph is first in the guaranteed scope.
        self.assertEqual(rows[0].pk, relevant_row.pk)
        self.assertEqual(audit["top_paragraph_ids"][0], "P" + str(relevant_row.pk))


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


class P1ProfileAwareCandidateTests(SimpleTestCase):
    @staticmethod
    def _analysis(**overrides):
        base = {
            "available": True,
            "subjects": [
                {"fa": "تشنج فوکال", "en": "focal seizures", "kind": "condition",
                 "score": 0.9, "confirm": False},
                {"fa": "لاموتریژین", "en": "lamotrigine", "kind": "drug",
                 "score": 0.8, "confirm": False},
            ],
            "contexts": ["pregnancy"],
            "intents": ["drug_therapy", "dose"],
            "population": ["adult"],
            "query": "focal seizures lamotrigine pregnancy drug therapy dose",
        }
        base.update(overrides)
        return base

    def test_analysis_profile_maps_subjects_contexts_and_objectives(self):
        profile = persian.analysis_profile(self._analysis())
        self.assertEqual(profile["kind"], "drug_disease")
        self.assertEqual(profile["conditions"], [{"name": "focal seizures", "status": "reported"}])
        self.assertEqual(profile["medications"], ["lamotrigine"])
        self.assertEqual(profile["constraints"], ["pregnancy", "adult"])
        self.assertEqual(profile["objectives"], ["drug_therapy", "dose"])
        self.assertTrue(profile["regimen_requested"])
        self.assertEqual(persian.analysis_audience(self._analysis()), "adult")
        self.assertEqual(
            persian.analysis_audience(self._analysis(population=["pediatric"])), "pediatric",
        )
        self.assertEqual(persian.analysis_audience(self._analysis(population=[])), "general")

    def test_drug_only_analysis_profile_is_drug_question(self):
        profile = persian.analysis_profile(self._analysis(
            subjects=[{"fa": "لاموتریژین", "en": "lamotrigine", "kind": "drug",
                       "score": 0.8, "confirm": False}],
            contexts=[], intents=["dose"],
        ))
        self.assertEqual(profile["kind"], "drug_question")
        self.assertEqual(profile["medications"], ["lamotrigine"])
        self.assertEqual(profile["conditions"], [])

    def test_unavailable_analysis_has_no_profile(self):
        self.assertIsNone(persian.analysis_profile({"available": False}))

    @override_settings(AI_LAB_TAG_SCOPED_SEARCH=False)
    def test_agent_loop_passes_analysis_profile_intent_and_audience_to_candidates(self):
        from django.conf import settings

        analysis = self._analysis()
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        retriever.article_candidates.return_value = []

        class StopLoop(Exception):
            pass

        with patch.object(agent.persian, "analyze", return_value=analysis), \
                patch.object(agent, "stream_chat", side_effect=StopLoop):
            with self.assertRaises(StopLoop):
                agent._answer_agent_loop("سؤال", [], None, retriever=retriever)
        retriever.article_candidates.assert_called_once()
        args, kwargs = retriever.article_candidates.call_args
        self.assertEqual(args[0], analysis["query"])
        self.assertEqual(kwargs["audience"], "adult")
        self.assertEqual(kwargs["intent"], "drug_therapy")
        self.assertEqual(kwargs["lookup_kind"], "topic")
        self.assertEqual(kwargs["profile"], persian.analysis_profile(analysis))
        self.assertEqual(
            kwargs["limit"], settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES,
        )


class P1PrimaryModifierConsumptionTests(SimpleTestCase):
    def _profile(self):
        return profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "type 2 diabetes pharmacotherapy with hyperlipidemia",
            "regimen_requested": True,
            "conditions": [
                {"name": "type 2 diabetes", "status": "reported"},
                {"name": "hyperlipidemia", "status": "reported"},
            ],
        })

    def test_single_condition_promotes_section_heading_match_for_any_condition_count(self):
        from apps.ai_lab.retrieval import Passage

        def passage(num, text, *, article, title, heading, path=None):
            return Passage(
                f"P{num}", article, title, heading, text,
                {"screen": "uptodateArticle",
                 "params": {"id": article, "sectionId": heading, "searchAnchor": f"a{num}"}},
                "a" * 64,
                heading_path=tuple(path) if path is not None else (heading,),
                ordinal=num,
            )

        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        unrelated = passage(
            1, "General headache treatment discussion.",
            article="20", title="Migraine: Treatment", heading="Treatment",
        )
        matching_section = passage(
            2, "Lamotrigine is started for focal seizures.",
            article="10", title="Epilepsy: Overview", heading="Initial therapy",
            path=("Focal seizures", "Initial therapy"),
        )
        ordered = agent.ordered_evidence(
            [unrelated, matching_section], "focal seizure treatment",
            ["treatment_selection"], question_profile=profile, intent="drug_therapy",
            vector_scores={"P1": 0.95, "P2": 0.50},
        )
        self.assertEqual([p.id for p in ordered], ["P2", "P1"])

    def test_primary_condition_outweighs_modifier_in_article_promotion(self):
        from apps.ai_lab.retrieval import Passage

        profile = self._profile()
        modifier = Passage(
            "P1", "30", "Hyperlipidemia: Management", "Treatment",
            "Statins lower LDL cholesterol.", {}, "a" * 64,
            heading_path=("Treatment",), ordinal=1,
        )
        primary = Passage(
            "P2", "10", "Type 2 diabetes mellitus: Treatment", "Initial therapy",
            "Metformin is initial therapy.", {}, "b" * 64,
            heading_path=("Initial therapy",), ordinal=2,
        )
        ordered = agent.ordered_evidence(
            [modifier, primary], "type 2 diabetes hyperlipidemia treatment",
            ["treatment_selection"], question_profile=profile, intent="drug_therapy",
            vector_scores={"P1": 0.93, "P2": 0.80},
        )
        self.assertEqual(ordered[0].article_id, "10")
        self.assertEqual({p.article_id for p in ordered[:2]}, {"10", "30"})

    def test_primary_condition_section_and_title_outweigh_modifier(self):
        profile = self._profile()
        query = "management"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        article = SimpleNamespace(pk=1, source_id="4701", title="Clinical management")
        primary_section = _section(1, "Type 2 diabetes", ordinal=1)
        modifier_section = _section(2, "Hyperlipidemia", ordinal=2)
        scored, _by_id, _children = hierarchy.score_article_sections(
            article, [primary_section, modifier_section], query,
            context=context, profile=profile, intent="drug_therapy",
        )
        scores = {sid: value for value, sid in scored}
        self.assertGreater(scores[1], scores[2])
        self.assertGreaterEqual(scores[1] - scores[2], 5.0)

        primary_title = hierarchy.article_title_score(
            "Type 2 diabetes mellitus: Treatment", query,
            profile=profile, intent="drug_therapy",
        )
        modifier_title = hierarchy.article_title_score(
            "Hyperlipidemia: Treatment", query,
            profile=profile, intent="drug_therapy",
        )
        self.assertGreater(primary_title, modifier_title)


class P1RootRankingTests(_SubtreeFixture):
    def _retriever(self):
        retriever = object.__new__(retrieval.HybridRetriever)
        retriever.generation = SimpleNamespace(source_generation=self.generation.pk)
        retriever.permitted = lambda identifier: True
        retriever._article_cache = {}
        return retriever

    def test_preferred_root_does_not_outrank_condition_and_context_match(self):
        self._article("4501", "Migraine in pregnancy: Treatment", ["Treatment"])
        self._article("4502", "Focal seizures in pregnancy: Treatment", ["Treatment"])
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        roots = self._retriever()._choose_roots(
            ["4501", "4502"], "focal seizure treatment pregnancy",
            "general", "topic", "drug_therapy", profile, limit=2,
            preferred=("4501",),
        )
        self.assertEqual(roots[0], "4502")

    def test_preferred_root_wins_when_match_signals_tie(self):
        self._article("4503", "Focal seizures: Treatment", ["Treatment"])
        self._article("4504", "Focal seizures: Treatment", ["Treatment"])
        roots = self._retriever()._choose_roots(
            ["4504", "4503"], "focal seizure treatment",
            "general", "topic", "drug_therapy", self._profile(), limit=2,
            preferred=("4503",),
        )
        self.assertEqual(roots[0], "4503")

    def test_article_candidates_forwards_profile_audience_and_intent(self):
        self._article("4502", "Focal seizures: Treatment", ["Treatment"])
        profile = self._profile()
        retriever = self._retriever()
        retriever.catalog_ids = MagicMock(return_value=["4502"])
        retriever.article_shortlist = MagicMock(return_value=["4502"])
        retriever._choose_roots = MagicMock(return_value=["4502"])
        rows = retriever.article_candidates(
            "focal seizure treatment", audience="adult", intent="drug_therapy",
            lookup_kind="topic", profile=profile, limit=3,
        )
        retriever.catalog_ids.assert_called_once_with(
            "focal seizure treatment", "adult", "drug_therapy", "topic", profile,
        )
        args, kwargs = retriever._choose_roots.call_args
        self.assertEqual(args[0], ["4502"])
        self.assertEqual(args[1], "focal seizure treatment")
        self.assertEqual(args[2], "adult")
        self.assertEqual(args[3], "topic")
        self.assertEqual(args[4], "drug_therapy")
        self.assertEqual(args[5], profile)
        self.assertEqual(kwargs["limit"], 3)
        self.assertEqual(rows, [{"id": "4502", "title": "Focal seizures: Treatment"}])

    def test_rank_articles_preferred_is_a_tiebreak_not_an_override(self):
        profile = self._profile()
        context = lexical.search_context(
            "focal seizure treatment", ["focal seizure treatment"],
            intent="drug_therapy", question_profile=profile,
        )
        preferred = SimpleNamespace(source_id="4601", title="Migraine: Treatment")
        matching = SimpleNamespace(source_id="4602", title="Focal seizures: Treatment")
        ranked = hierarchy.rank_articles(
            [preferred, matching], "focal seizure treatment",
            context=context, profile=profile, intent="drug_therapy",
            preferred=("4601",), limit=10,
        )
        self.assertEqual([row.source_id for row in ranked], ["4602", "4601"])


class P1HierarchyPerformanceTests(_SubtreeFixture):
    """The hierarchy must stay bounded when the catalog holds many articles.

    The worker used to spend 107-115s and 3413 queries inside
    ``hierarchy_scope`` because every catalog/scope/planner article entered
    subtree scoring and each tree level issued its own paragraph query, which
    ended in ``SoftTimeLimitExceeded``. These tests pin the article cap, the
    one-query-per-article paragraph loading and the single title scoring pass.
    """

    def _context_and_profile(self, query="focal seizure treatment"):
        profile = self._profile()
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        return profile, context

    def test_max_articles_defaults_to_settings_and_caps_scored_articles(self):
        import inspect
        params = inspect.signature(hierarchy.select_section_subtrees).parameters
        self.assertIsNone(params["max_articles"].default)

        query = "focal seizure treatment"
        profile, context = self._context_and_profile(query)
        articles = [
            self._article(f"470{idx}", f"Focal seizures: Treatment option {idx}",
                          ["Initial therapy", "Dosing"])
            for idx in range(5)
        ]
        weak = self._article(
            "4710", "Focal seizures in patients with brain tumors: Overview",
            ["Initial therapy"],
        )
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, [weak, *articles], query,
            context=context, profile=profile, intent="drug_therapy", max_articles=3,
        )
        self.assertEqual(audit["articles"], 3)
        selected_ids = {item["article_id"] for item in audit["selected"]}
        self.assertNotIn("4710", selected_ids)
        self.assertTrue(selected_ids)
        self.assertTrue(all(article_id.startswith("470") for article_id in selected_ids))

    def test_paragraph_loading_is_one_query_per_article_not_per_tree_level(self):
        query = "focal seizure treatment"
        profile, context = self._context_and_profile(query)
        articles = []
        for a_index in range(3):
            article = self._article(
                f"472{a_index}", f"Focal seizures: Treatment chapter {a_index}",
                [],
            )
            parent = ReferenceSection.objects.create(
                article=article, ordinal=1, source_id="R1", heading="Initial therapy",
                heading_path=["Initial therapy"], hierarchy_known=True,
            )
            child = ReferenceSection.objects.create(
                article=article, ordinal=2, source_id="R2", heading="Monotherapy",
                heading_path=["Initial therapy", "Monotherapy"], hierarchy_known=True,
                parent=parent,
            )
            grandchild = ReferenceSection.objects.create(
                article=article, ordinal=3, source_id="R3", heading="Dosing",
                heading_path=["Initial therapy", "Monotherapy", "Dosing"],
                hierarchy_known=True, parent=child,
            )
            for ordinal, section in enumerate((parent, child, grandchild), 1):
                for row_index in range(2):
                    ReferenceParagraph.objects.create(
                        article=article, section=section, ordinal=ordinal * 10 + row_index,
                        retrieval_number=ordinal * 10 + row_index,
                        source_anchor=f"B{ordinal}{row_index}", kind="text",
                        text=f"Focal seizure initial therapy monotherapy dosing row {row_index}.",
                    )
            articles.append(article)

        with CaptureQueriesContext(connection) as captured:
            rows, audit = hierarchy.select_section_subtrees(
                self.generation.pk, articles, query,
                context=context, profile=profile, intent="drug_therapy", max_articles=3,
            )
        # 1 sections query + 1 paragraph query per article + 1 final row load.
        # Per-level loading used to add one query per tree depth per article
        # (and one per article for every extra article in the catalog).
        self.assertLessEqual(len(captured.captured_queries), 8, captured.captured_queries)
        self.assertTrue(rows)
        self.assertGreaterEqual(audit["subtrees"], 3)
        self.assertGreaterEqual(audit["paragraphs"], len(rows))

    def test_title_scoring_runs_once_per_article(self):
        query = "focal seizure treatment"
        profile, context = self._context_and_profile(query)
        articles = [
            self._article(f"473{idx}", f"Focal seizures: Treatment option {idx}",
                          ["Initial therapy"])
            for idx in range(4)
        ]
        calls = []
        original = hierarchy.article_title_score

        def counting(title, *args, **kwargs):
            calls.append(title)
            return original(title, *args, **kwargs)

        with patch.object(hierarchy, "article_title_score", side_effect=counting):
            hierarchy.select_section_subtrees(
                self.generation.pk, articles, query,
                context=context, profile=profile, intent="drug_therapy",
            )
        # One pass over the catalog, never a second pass over the same titles.
        self.assertEqual(sorted(calls), sorted(article.title for article in articles))
