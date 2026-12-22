"""Regression tests for the P0 hierarchical-vector fixes.

Covers: global first vector search + requirement-aware rebind, real union
article set into hierarchy, reconstructed-tree subtree expansion, inherited
subtree evidence scores/guarantees, and per-article vector focus thresholds.
"""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_lab import question_profile as profiles
from apps.ai_lab import lexical, test_reference_index as fixtures
from apps.ai_lab import hybrid_agent
from apps.ai_lab.models import ReferenceArticle, ReferenceSection
from apps.ai_lab.retrieval import Passage
from . import evidence, hierarchy
from .models import RetrievalGeneration, SearchChunk
from .retrieval import HybridRetriever, inherit_subtree_scores
from .scope import SourceScope


def _p(num, text, *, article="10", title="Reference", heading="Treatment", path=None):
    hp = tuple(path) if path is not None else (heading,)
    return Passage(
        f"P{num}", article, title, heading, text,
        {"screen": "uptodateArticle", "params": {"id": article, "sectionId": heading, "searchAnchor": f"a{num}"}},
        "a" * 64, heading_path=hp, ordinal=num,
    )


def _bare_retriever():
    retriever = object.__new__(HybridRetriever)
    retriever.scope = SourceScope()
    return retriever


class P0RebindRuleTests(SimpleTestCase):
    def _profile(self):
        return profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })

    def test_rebind_triggers_when_fallback_scope_covers_no_requested_aspect(self):
        retriever = _bare_retriever()
        retriever.scope.bind(["3851"], fallback=True)
        generic = [_p(1, "Focal seizures are a common neurologic condition.")]
        reason = retriever._should_rebind(
            "focal seizure treatment", generic, question_profile=self._profile(),
        )
        self.assertTrue(reason.startswith("uncovered:"), reason)
        self.assertIn("treatment_selection", reason)
        self.assertIn("drug_regimen", reason)

    def test_rebind_does_not_trigger_when_fallback_scope_covers_requirements(self):
        retriever = _bare_retriever()
        retriever.scope.bind(["3851"], fallback=True)
        covered = [_p(
            1,
            "We recommend lamotrigine 100 mg once daily; avoid use in pregnancy unless benefits outweigh risks.",
            heading="Pharmacotherapy",
        )]
        self.assertEqual(
            retriever._should_rebind("focal seizure treatment", covered,
                                     question_profile=self._profile()),
            "",
        )

    def test_rebind_keeps_empty_scope_rule_and_exact_scope_exemption(self):
        retriever = _bare_retriever()
        retriever.scope.bind(["3851"], fallback=True)
        self.assertEqual(retriever._should_rebind("q", []), "no_passages")
        retriever.scope = SourceScope()
        retriever.scope.bind(["3851"])
        self.assertEqual(
            retriever._should_rebind("q", [_p(1, "Focal seizures overview.")],
                                     question_profile=self._profile()),
            "",
        )


class P0RetrievalIntegrationTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        self.write_article(
            "3851",
            fixtures.html("Pharmacotherapy", "Focal seizures: we recommend lamotrigine 100 mg daily."),
            title="Focal seizures: Treatment",
        )
        self.write_article(
            "3852",
            fixtures.html("Pharmacotherapy", "Focal seizures in adults: overview paragraph source text."),
            title="Focal seizures in adults",
        )
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.generation.embedding_ready = True
        self.generation.save(update_fields=["embedding_ready"])
        self.request = SimpleNamespace(user=SimpleNamespace(pk="p0", is_authenticated=True, is_staff=True))

    @override_settings(AI_LAB_HYBRID_SEMANTIC_FOLLOWUP=True)
    def test_first_topic_vector_search_is_global_and_followup_and_drug_stay_scoped(self):
        retriever = HybridRetriever(self.request, generation=self.generation)
        retriever.scope.bind(["3851"])
        captured = []

        def fake_scores(queries, audience, *, source_ids=None, min_similarity=None):
            captured.append(source_ids)
            return {}, {"queries": len(queries), "requests": 0}

        with patch.object(retriever, "semantic_scores", side_effect=fake_scores), \
                patch("apps.ai_retrieval.source_context.expand", side_effect=lambda r, s, *a, **kw: (s, {"enabled": False})):
            retriever.search("focal seizures treatment", intent="treatment")
            retriever.search("focal seizures dosing", intent="drug_therapy")
        self.assertIsNone(captured[0])
        self.assertEqual(captured[1], ["3851"])

        drug_retriever = HybridRetriever(self.request, generation=self.generation)
        drug_retriever.scope.bind(["3851"])
        drug_captured = []
        with patch.object(drug_retriever, "semantic_scores",
                          side_effect=lambda q, a, *, source_ids=None, min_similarity=None: (
                              drug_captured.append(source_ids) or ({}, {"queries": 1, "requests": 0}))), \
                patch("apps.ai_retrieval.source_context.expand", side_effect=lambda r, s, *a, **kw: (s, {"enabled": False})):
            drug_retriever.search("lamotrigine", lookup_kind="drug")
        self.assertEqual(drug_captured[0], ["3851"])

    def test_fallback_scope_with_existing_but_uncovered_passages_rebinds(self):
        retriever = HybridRetriever(self.request, generation=self.generation)
        retriever.scope.bind(["3852"], fallback=True)
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        calls = []

        def fake_rebind(*args, **kwargs):
            calls.append(kwargs.get("reason"))
            return False

        with patch.object(retriever, "semantic_scores", return_value=({}, {"queries": 1, "requests": 0})), \
                patch.object(retriever, "_rebind_scope", side_effect=fake_rebind), \
                patch("apps.ai_retrieval.source_context.expand", side_effect=lambda r, s, *a, **kw: (s, {"enabled": False})):
            passages, audit = retriever.search(
                "focal seizures treatment", intent="drug_therapy", question_profile=profile,
            )
        self.assertTrue(passages)
        self.assertTrue(calls and calls[0].startswith("uncovered:"), calls)


class P0HierarchyUnionTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        self.add_title("3861")
        self.write_article(
            "3861",
            fixtures.html("Dosing: Adult", "Oxcarbazepine: initial 300 mg twice daily."),
            title="Oxcarbazepine: Drug information",
        )
        self.add_title("3862")
        self.write_article(
            "3862",
            fixtures.html(
                "Initial therapy",
                "We recommend lamotrigine or levetiracetam as initial monotherapy for focal seizures.",
            ),
            title="Seizures and epilepsy in adults: Treatment",
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.generation.embedding_ready = True
        self.generation.save(update_fields=["embedding_ready"])
        self.request = SimpleNamespace(user=SimpleNamespace(pk="p0-union", is_authenticated=True, is_staff=True))

    @override_settings(
        AI_LAB_TAG_SCOPED_SEARCH=True, AI_LAB_HYBRID_TOP_K=1,
        AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=1, AI_LAB_HIERARCHY_ARTICLES=48,
    )
    def test_hierarchy_sees_candidate_article_outside_scope_and_chosen(self):
        retriever = HybridRetriever(self.request, generation=self.generation)
        retriever.scope.bind(["3861"])
        chunk_scope = SearchChunk.objects.filter(generation=self.generation, source_id="3861").first()
        chunk_target = SearchChunk.objects.filter(generation=self.generation, source_id="3862").first()
        captured = {}

        def fake_hierarchy(*args, **kwargs):
            captured["articles"] = [getattr(a, "source_id", None) for a in args[1]]
            return [], {"enabled": True, "articles": len(args[1]), "subtrees": 0,
                        "paragraphs": 0, "selected": []}

        with patch.object(retriever, "semantic_scores",
                          return_value=({chunk_scope.pk: 0.95, chunk_target.pk: 0.90},
                                        {"queries": 1, "requests": 0})), \
                patch.object(retriever, "lexical_ids", return_value=([], [])), \
                patch("apps.ai_retrieval.hierarchy.select_section_subtrees", side_effect=fake_hierarchy), \
                patch("apps.ai_retrieval.source_context.expand", side_effect=lambda r, s, *a, **kw: (s, {"enabled": False})):
            retriever.search("focal seizure treatment", intent="treatment")
        # Only one chunk/article fits TOP_K=1 and the bound scope has one root;
        # the vector candidate article must still reach the hierarchy.
        self.assertIn("3862", captured.get("articles", []))
        self.assertLessEqual(len(captured.get("articles", [])), 48)


class P0ReconstructedTreeTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        self.add_title("3871")
        html = (
            '<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Pharmacotherapy</span></p>'
            '<p>We recommend lamotrigine 100 mg daily as initial therapy for focal seizures.</p>'
            '<p class="headingAnchor" id="H2"><span class="h2">Initial therapy</span></p>'
            '<p>Initial selection: monotherapy with lamotrigine or levetiracetam for focal seizures.</p>'
            '<p class="headingAnchor" id="H3"><span class="h3">Titration</span></p>'
            '<p>Increase lamotrigine gradually over several weeks to the target dose.</p>'
            '</div>'
        )
        self.write_article("3871", html, title="Seizures and epilepsy in adults: Treatment")
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")

    def test_nested_subtree_expands_from_heading_path_when_hierarchy_unknown(self):
        # Simulate legacy/incomplete snapshots: no stored parent links, but
        # heading_path still carries the real nesting.
        sections = ReferenceSection.objects.filter(article__source_id="3871")
        sections.update(hierarchy_known=False, parent=None)
        sections.filter(source_id="H1").update(heading_path=["Pharmacotherapy"])
        sections.filter(source_id="H2").update(heading_path=["Pharmacotherapy", "Initial therapy"])
        sections.filter(source_id="H3").update(
            heading_path=["Pharmacotherapy", "Initial therapy", "Titration"],
        )
        article = ReferenceArticle.objects.get(
            generation_id=self.generation.source_generation, source_id="3871",
        )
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
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.source_generation, [article], "focal seizure treatment",
            context=context, profile=profile, audience="general",
            intent="drug_therapy", max_subtrees_per_article=1,
        )
        self.assertTrue(audit["selected"])
        texts = " ".join(row.text for row in rows)
        self.assertIn("Initial selection", texts)
        self.assertIn("Increase lamotrigine gradually", texts)


class P0InheritedScoreTests(SimpleTestCase):
    def test_subtree_paragraphs_inherit_section_or_article_scores(self):
        scored = _p(1, "Scored paragraph.", article="10", heading="Initial therapy")
        same_section = _p(2, "Unscored sibling.", article="10", heading="Initial therapy")
        nested = _p(3, "Unscored nested paragraph.", article="10", heading="Titration",
                    path=("Initial therapy", "Titration"))
        other_article = _p(4, "Unscored in article with no score.", article="20", heading="Titration",
                           path=("Initial therapy", "Titration"))
        scores = inherit_subtree_scores(
            [scored, same_section, nested, other_article],
            {"P2", "P3", "P4"}, {"P1": 0.8},
        )
        self.assertAlmostEqual(scores["P2"], 0.784, places=3)
        self.assertAlmostEqual(scores["P3"], 0.68, places=3)
        self.assertNotIn("P4", scores)

    def test_subtree_paragraphs_inherit_article_candidate_score_without_chosen_chunk(self):
        # The article was discovered only through the hierarchy, so it has no
        # passage-level vector score; the article's best candidate chunk score
        # is still available.
        nested = _p(11, "Unscored paragraph from hierarchy-only article.", article="30",
                    heading="Initial therapy", path=("Pharmacotherapy", "Initial therapy"))
        scores = inherit_subtree_scores(
            [nested], {"P11"}, {}, article_scores={"30": 0.72},
        )
        self.assertAlmostEqual(scores["P11"], 0.612, places=3)

    def test_ordered_evidence_guarantees_required_roles_in_vector_path(self):
        neutral = _p(1, "General discussion of focal seizures.", article="10",
                     title="Seizures treatment", heading="Overview")
        recommendation = _p(2, "We recommend lamotrigine as initial monotherapy for focal seizures.",
                            article="10", title="Seizures treatment", heading="Initial therapy")
        dose = _p(3, "Lamotrigine 100 mg once daily.", article="20",
                  title="Lamotrigine: Drug information", heading="Dosing")
        restriction = _p(4, "Avoid use in pregnancy unless benefits outweigh risks.", article="20",
                         title="Lamotrigine: Drug information", heading="Dose")
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        ordered = hybrid_agent.ordered_evidence(
            [neutral, recommendation, dose, restriction], "focal seizure treatment",
            ["treatment_selection", "drug_regimen", "important_restrictions"],
            question_profile=profile, intent="treatment",
            vector_scores={"P1": 0.95, "P2": 0.50, "P3": 0.45, "P4": 0.40},
        )
        self.assertEqual({p.id for p in ordered[:3]}, {"P2", "P3", "P4"})

    def test_generic_regimen_role_guarantees_dose_without_named_drug(self):
        other = _p(1, "General discussion.", heading="Overview")
        dose = _p(2, "Initial 300 mg twice daily; increase weekly.", heading="Dosing: Adult")
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        ordered = hybrid_agent.ordered_evidence(
            [other, dose], "focal seizure treatment", ["drug_regimen"],
            question_profile=profile, intent="treatment",
            regimen_roles={"P2": {("", "amount")}},
            vector_scores={"P1": 0.95, "P2": 0.40},
        )
        self.assertEqual(ordered[0].id, "P2")


class P0VectorFocusThresholdTests(SimpleTestCase):
    @override_settings(AI_LAB_HYBRID_MIN_SIMILARITY=0.25)
    def test_relative_threshold_is_per_article_not_global(self):
        high = _p(1, "High similarity monograph paragraph.", article="10", title="Drug monograph")
        treat1 = _p(2, "Treatment recommendation for focal seizures.", article="20", title="Seizures treatment")
        treat2 = _p(3, "Titration and monitoring advice.", article="20", title="Seizures treatment")
        selected, audit = evidence.focus_passages(
            [high, treat1, treat2], "تشنج فوکال", "focal seizure treatment",
            intent="drug_therapy",
            vector_scores={"P1": 0.90, "P2": 0.52, "P3": 0.40},
        )
        self.assertTrue(audit["per_article_threshold"])
        # The old global threshold (0.90 * 0.7 = 0.63) deleted both paragraphs
        # of the correct treatment article.
        self.assertEqual({p.id for p in selected}, {"P1", "P2", "P3"})
        self.assertAlmostEqual(audit["similarity_threshold"], 0.364, places=3)

    @override_settings(AI_LAB_HYBRID_MIN_SIMILARITY=0.25)
    def test_voice_roles_survive_relative_threshold_when_grounded(self):
        high = _p(1, "High similarity background.", article="10", title="Reference")
        top = _p(2, "Highest paragraph in the treatment article.", article="20", title="Seizures treatment")
        second = _p(3, "Second paragraph in the treatment article.", article="20", title="Seizures treatment")
        role = _p(4, "We recommend lamotrigine for focal seizures.", article="20",
                  title="Seizures treatment", heading="Initial therapy")
        selected, _audit = evidence.focus_passages(
            [high, top, second, role], "تشنج فوکال", "focal seizure treatment",
            intent="drug_therapy",
            vector_scores={"P1": 0.95, "P2": 0.70, "P3": 0.55, "P4": 0.38},
        )
        self.assertIn("P4", {p.id for p in selected})
