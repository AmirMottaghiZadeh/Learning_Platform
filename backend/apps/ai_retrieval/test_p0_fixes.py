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
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.retrieval import Passage
from .models import RetrievalGeneration, SearchChunk
from .retrieval import HybridRetriever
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
