"""Focused tests for Phase 2: score-driven selection, no artificial caps or
supplement search, structured multi-query embeddings, real cosine similarity
preservation, removal of manual bonuses, and vector-driven focus/ordering."""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, persian, question_profile as profiles
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.retrieval import Passage
from . import evidence, vectors
from .models import RetrievalGeneration, SearchChunk
from .retrieval import HybridRetriever


def _passage(num, text, *, article="10", title="Reference", heading="Section", media=(), relations=(), path=None):
    hp = tuple(path) if path is not None else (heading,)
    return Passage(
        f"P{num}", article, title, heading, text,
        {"screen": "uptodateArticle", "params": {"id": article, "sectionId": heading, "searchAnchor": f"a{num}"}},
        "a" * 64, heading_path=hp, ordinal=num, media=media, relations=relations,
    )


class Phase2ConfigAndMultiQueryTests(SimpleTestCase):
    def test_artificial_caps_are_disabled_by_default(self):
        self.assertEqual(settings.AI_LAB_HYBRID_TOP_K, 0)
        self.assertEqual(settings.AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE, 0)
        self.assertEqual(settings.AI_LAB_HYBRID_CANDIDATES, 0)

    def test_clinical_queries_builds_structured_multi_queries(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "monitoring"],
            "focus": "type 2 diabetes treatment and monitoring in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "medications": ["metformin"],
            "constraints": ["pregnancy"],
        })
        analysis = {"subjects": [{"en": "type 2 diabetes", "kind": "condition"}], "contexts": ["pregnancy"], "population": []}
        queries = persian.clinical_queries("type 2 diabetes pregnancy", analysis, profile)
        self.assertGreaterEqual(len(queries), 3)
        joined = " || ".join(queries).lower()
        self.assertIn("type 2 diabetes", joined)
        self.assertIn("pregnancy", joined)
        self.assertTrue(any("dosing" in q.lower() or "titration" in q.lower() for q in queries))
        self.assertTrue(any("metformin" in q.lower() for q in queries))

    @override_settings(AI_LAB_HYBRID_MIN_SIMILARITY=0.40)
    def test_focus_passages_uses_real_vector_scores_and_preserves_subtrees(self):
        low = _passage(1, "We recommend Fixturemed 500 mg daily in pregnancy.", heading="Pharmacotherapy")
        high = _passage(2, "Detailed insulin titration protocol with basal-bolus split.", heading="Notes")
        subtree = _passage(3, "Additional nested paragraph inside winning subtree.", heading="Titration")
        selected, audit = evidence.focus_passages(
            [low, high, subtree], "دوز انسولین در بارداری", "insulin dosing pregnancy",
            intent="drug_therapy",
            subtree_ids={"P3"},
            vector_scores={"P1": 0.25, "P2": 0.88, "P3": 0.20},
        )
        self.assertEqual(audit["mode"], "vector")
        # High-similarity passage P2 beats low-similarity regex-heavy P1.
        self.assertEqual([p.id for p in selected], ["P2", "P3"])

    def test_ordered_evidence_uses_real_vector_scores_without_manual_bonuses(self):
        # P1 is a drug monograph with a dose (old code gave +60); P2 is a linked
        # table (old code gave +120); P3 has the highest real cosine similarity.
        p1 = _passage(1, "Metformin 500 mg orally daily.", title="Metformin: Drug information", heading="Dosing: Adult")
        p2 = _passage(2, "Summary table.", title="Diabetes", heading="Table",
                      media=({"key": "t1", "kind": "table", "title": "T1"},),
                      relations=({"source_id": "P3", "kind": "graphic_links", "label": "table"},))
        p3 = _passage(3, "Start insulin 0.7 to 1.0 units/kg/day subcutaneously in pregnancy.",
                      title="Pregnancy management", heading="Insulin therapy")
        ordered = agent.ordered_evidence(
            [p1, p2, p3], "insulin dosing in pregnancy", ["drug_regimen"],
            vector_scores={"P1": 0.42, "P2": 0.31, "P3": 0.91},
        )
        self.assertEqual([p.id for p in ordered], ["P3", "P1", "P2"])


class Phase2RetrievalVectorTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        html = (
            '<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Overview</span></p>'
            '<p>Diabetes mellitus in pregnancy overview background text for ranking.</p>'
            '<p class="headingAnchor" id="H2"><span class="h1">Insulin dosing</span></p>'
            '<p>Total daily insulin dose is 0.7 to 1.0 units/kg per day subcutaneously.</p>'
            '</div>'
        )
        self.write_article("3851", html, title="Preexisting diabetes mellitus: Pregnancy management")
        self.add_title("3852")
        self.write_article("3852", fixtures.html("Summary", "Unrelated general adult diabetes background paragraph text."), title="General diabetes")
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.generation.embedding_ready = True
        self.generation.save(update_fields=["embedding_ready"])
        self.request = SimpleNamespace(user=SimpleNamespace(pk="phase2", is_authenticated=True, is_staff=True))

    def test_search_preserves_real_cosine_scores_without_manual_bonus_override(self):
        chunks = list(SearchChunk.objects.filter(generation=self.generation).order_by("source_id", "ordinal"))
        dosing_chunk = next(c for c in chunks if "0.7 to 1.0" in c.text)
        other_chunk = next(c for c in chunks if "overview background" in c.text)
        general_chunk = next(c for c in chunks if c.source_id == "3852")

        fake_scores = {
            dosing_chunk.pk: 0.93,
            other_chunk.pk: 0.41,
            general_chunk.pk: 0.30,
        }
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "insulin dosing in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "diabetes mellitus", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        retriever = HybridRetriever(self.request, generation=self.generation)
        with patch.object(retriever, "semantic_scores", return_value=(fake_scores, {"queries": 2, "requests": 0})) as sem, \
                patch("apps.ai_retrieval.source_context.expand", side_effect=lambda r, s, *a, **kw: (s, {"enabled": False})):
            passages, audit = retriever.search(
                "diabetes mellitus pregnancy insulin dosing",
                question="دوز انسولین در بارداری",
                intent="drug_therapy",
                question_profile=profile,
                semantic_queries=["diabetes mellitus pregnancy", "insulin dosing regimen in pregnancy"],
            )
        sem.assert_called_once()
        self.assertEqual(audit["score_mode"], "cosine")
        self.assertEqual(len(audit["semantic_queries"]), 2)
        # First passage must be the real highest cosine similarity chunk.
        self.assertIn("0.7 to 1.0", passages[0].text)
        self.assertAlmostEqual(audit["vector_scores"][passages[0].id], 0.93, places=2)

    def test_semantic_scores_aggregates_max_cosine_across_multi_queries_without_limit(self):
        c1, c2 = list(SearchChunk.objects.filter(generation=self.generation).order_by("pk")[:2])
        retriever = HybridRetriever(self.request, generation=self.generation)
        calls = []

        embed_calls = []

        def fake_embed(texts, *, purpose="document", check_cancelled=None):
            embed_calls.append((list(texts), purpose))
            return [[1.0, 0.0] if "first" in t else [0.0, 1.0] for t in texts], {"provider_requests": 1}

        def fake_search_scored(gen, vec, limit, **kwargs):
            calls.append((vec, limit, kwargs.get("source_ids")))
            if vec[0] > 0.5:
                return [(c1.pk, 0.80), (c2.pk, 0.30)]
            return [(c1.pk, 0.45), (c2.pk, 0.92)]

        with patch("apps.ai_retrieval.retrieval.embeddings.profile", return_value={"id": "p", "dimensions": 2}), \
                patch("apps.ai_retrieval.retrieval.embeddings.embed", side_effect=fake_embed), \
                patch.object(vectors, "search_scored", side_effect=fake_search_scored):
            scored, meta = retriever.semantic_scores(["first query", "second query"], "general", source_ids=["3851"])
        self.assertEqual(len(embed_calls), 1)
        self.assertEqual(embed_calls[0][1], "query")
        self.assertEqual(meta["queries"], 2)
        # No 60-chunk limit when scoped to top articles!
        self.assertTrue(all(limit is None and sids == ["3851"] for _, limit, sids in calls))
        # Aggregated using real max cosine similarity.
        self.assertAlmostEqual(scored[c1.pk], 0.80, places=3)
        self.assertAlmostEqual(scored[c2.pk], 0.92, places=3)
