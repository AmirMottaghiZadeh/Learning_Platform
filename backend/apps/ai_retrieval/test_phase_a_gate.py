"""Phase A regression tests: condition-anchored article gate, section caps,
condition-catalog scoring, focus passage ceiling and linear evidence admission."""
import json
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, lexical, question_profile as profiles
from apps.ai_lab.models import (
    ReferenceArticle, ReferenceGeneration, ReferenceParagraph, ReferenceSection, ReferenceSource,
)
from apps.ai_lab.retrieval import Passage
from apps.ai_retrieval import evidence, hierarchy, regimens


def _passage(num, text, *, article="10", title="Reference", heading="Section", media=(),
             relations=(), path=None):
    hp = tuple(path) if path is not None else (heading,)
    return Passage(
        f"P{num}", article, title, heading, text,
        {"screen": "uptodateArticle",
         "params": {"id": article, "sectionId": heading, "searchAnchor": f"a{num}"}},
        "a" * 64, heading_path=hp, ordinal=num, media=media, relations=relations,
    )


class PhaseAArticleGateTests(SimpleTestCase):
    def _profile_and_context(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure treatment pharmacotherapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        query = "focal seizure treatment pharmacotherapy"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        return profile, context, query

    def test_condition_catalog_hit_treats_umbrella_title_as_condition_match(self):
        profile, context, query = self._profile_and_context()
        title = "Initial treatment of epilepsy in adults"
        plain = hierarchy.article_title_score(
            title, query, context=context, profile=profile,
            audience="general", lookup_kind="topic", intent="drug_therapy",
        )
        catalog = hierarchy.article_title_score(
            title, query, context=context, profile=profile,
            audience="general", lookup_kind="topic", intent="drug_therapy",
            condition_catalog_hit=True,
        )
        self.assertLess(plain, settings.AI_LAB_HIERARCHY_MIN_TITLE_SCORE)
        self.assertGreaterEqual(catalog, settings.AI_LAB_HIERARCHY_MIN_TITLE_SCORE)

    def test_generic_therapy_title_without_condition_stays_below_floor(self):
        profile, context, query = self._profile_and_context()
        score = hierarchy.article_title_score(
            "Pharmacotherapy for smoking cessation in adults", context=context,
            query=query, profile=profile, audience="general",
            lookup_kind="topic", intent="drug_therapy",
        )
        self.assertLess(score, settings.AI_LAB_HIERARCHY_MIN_TITLE_SCORE)
        self.assertFalse(regimens.condition_matches(
            "focal seizures", "pharmacotherapy for smoking cessation in adults"))

    def test_explicit_patient_qualifier_is_still_penalized_for_catalog_hits(self):
        profile, _context, query = self._profile_and_context()
        penalty = hierarchy.unwanted_title_penalty(
            "Focal seizures in patients with brain tumors: Treatment",
            query, profile, intent="drug_therapy", allow_unrequested_disease=True,
        )
        self.assertGreater(penalty, 0)

    def test_childhood_titles_are_excluded_as_pediatric(self):
        profile, _context, query = self._profile_and_context()
        self.assertTrue(hierarchy.is_excluded_article_title(
            "Self-limited focal epilepsies of childhood", query, profile,
            audience="general", has_non_pediatric=True,
        ))


class PhaseAFocusAndAdmissionTests(SimpleTestCase):
    @override_settings(AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES=3)
    def test_focus_enforces_passage_ceiling_and_keeps_first_line_dose(self):
        drug = _passage(1, "Sertraline: initial 50 mg once daily.", heading="Dosing: Adult")
        others = [
            _passage(number, f"Other source paragraph {number}.", heading="Background")
            for number in range(2, 8)
        ]
        scores = {drug.id: 0.20, **{p.id: 0.8 for p in others}}
        selected, audit = evidence.focus_passages(
            [drug, *others], "افسردگی", "major depressive disorder",
            intent="drug_therapy", vector_scores=scores,
            regimen_roles={drug.id: {("sertraline", "amount")}},
            regimen_drug_order=["sertraline"],
        )
        self.assertEqual(audit["mode"], "vector")
        self.assertLessEqual(len(selected), 3)
        self.assertIn(drug.id, {p.id for p in selected})

    def test_admit_evidence_uses_precomputed_retention_index(self):
        passages = [_passage(number, f"Short source {number}.") for number in range(1, 121)]
        capacity = agent.token_count(
            json.dumps(agent._evidence_payload([passages[0]]), ensure_ascii=False)) + 40
        evidence_map, bindings = {}, {}
        with override_settings(AI_LAB_HYBRID_CONTEXT_TOKENS=capacity), \
                patch("apps.ai_retrieval.evidence.retain_with_context",
                      side_effect=AssertionError("O(N^2) retain not allowed")):
            fresh = agent._admit_evidence(evidence_map, bindings, passages)
        self.assertTrue(fresh)
        self.assertTrue(evidence_map)

    def test_protected_ids_survive_broken_link_pruning(self):
        child = _passage(
            1, "Dose 10 mg daily.",
            relations=({"source_id": "missing-parent", "kind": "source_link", "label": "label"},),
        )
        plain = _passage(2, "Another paragraph.")
        capacity = agent.token_count(
            json.dumps(agent._evidence_payload([child, plain]), ensure_ascii=False)) + 40
        evidence_map, bindings = {}, {}
        with override_settings(AI_LAB_HYBRID_CONTEXT_TOKENS=capacity):
            agent._admit_evidence(evidence_map, bindings, [child, plain],
                                  protected_ids={child.id})
        self.assertTrue(any(p.text == child.text for p in evidence_map.values()))


class PhaseAArticleGateIntegrationTests(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        source = ReferenceSource.objects.create(id="phasea-source", backend="utd")
        cls.generation = ReferenceGeneration.objects.create(
            source=source, source_revision="r1", snapshot_version="v1",
            extraction_version="e1", format_version=1, status="ready",
            expected_articles=10,
        )

    def _article(self, source_id, title, headings=("Treatment",)):
        article = ReferenceArticle.objects.create(
            generation=self.generation, source_id=source_id, title=title,
            source_version="v1", content_hash="a" * 64, blob_hash="b" * 64,
            raw_block_count=len(headings), eligible_block_count=len(headings),
            eligible_section_count=len(headings),
        )
        for index, heading in enumerate(headings, 1):
            section = ReferenceSection.objects.create(
                article=article, ordinal=index, source_id=f"S{index}", heading=heading,
                heading_path=[heading], hierarchy_known=True,
            )
            ReferenceParagraph.objects.create(
                article=article, section=section, ordinal=index, retrieval_number=index,
                source_anchor=f"A{index}", kind="text",
                text=f"{heading} paragraph for {title}.",
            )
        return article

    def test_unrelated_generic_article_is_excluded_by_condition_gate(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure treatment pharmacotherapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        query = "focal seizure treatment pharmacotherapy"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        smoking = self._article("9101", "Pharmacotherapy for smoking cessation in adults")
        epilepsy = self._article("9102", "Initial treatment of epilepsy in adults")
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, [smoking, epilepsy], query, context=context,
            profile=profile, intent="drug_therapy",
            condition_catalog_ids={"9102"},
        )
        self.assertEqual({item["article_id"] for item in audit["selected"]}, {"9102"})
        self.assertTrue(rows)
        self.assertTrue(all(row.article.source_id == "9102" for row in rows))

    def test_semantic_score_callback_drops_lexically_matched_bipolar_article(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "major depressive disorder initial treatment",
            "regimen_requested": True,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        })
        query = "major depressive disorder initial treatment"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        main = self._article(
            "9201", "Major depressive disorder in adults: Initial treatment with antidepressants")
        bipolar = self._article(
            "9202", "Geriatric bipolar disorder: Treatment of mania and major depression")
        scores = {}
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.pk, [bipolar, main], query, context=context,
            profile=profile, intent="drug_therapy",
            condition_catalog_ids={"9201", "9202"}, min_title_score=0,
            semantic_score_fn=lambda titles, conditions, query: {"9201": 0.75, "9202": 0.40},
        )
        self.assertEqual({item["article_id"] for item in audit["selected"]}, {"9201"})
        self.assertTrue(rows)

    def test_article_semantic_scores_uses_head_title_cosine(self):
        from types import SimpleNamespace
        from django.core.cache import caches
        from apps.ai_retrieval import embeddings
        from apps.ai_retrieval.retrieval import HybridRetriever

        caches["ai_lab"].clear()
        retriever = HybridRetriever.__new__(HybridRetriever)
        retriever.generation = SimpleNamespace(
            pk="gen-semantic", embedding_profile=None, embedding_ready=True)
        retriever.check_cancelled = lambda: None
        vectors = {
            "major depressive disorder": [1.0, 0.0],
            "major depressive disorder treatment": [1.0, 0.0],
            "Major depressive disorder in adults": [1.0, 0.0],
            "Geriatric bipolar disorder": [0.0, 1.0],
        }
        captured = {}

        def fake_embed(texts, **kwargs):
            captured["texts"] = list(texts)
            return [vectors[text] for text in texts], {"provider_requests": 1}

        with patch("apps.ai_retrieval.embeddings.profile",
                   return_value={"id": "profile-semantic", "dimensions": 2}), \
                patch("apps.ai_retrieval.embeddings.embed", side_effect=fake_embed), \
                patch("apps.ai_lab.loadtest.active", return_value=False):
            scores = retriever.article_semantic_scores(
                {
                    "A": "Major depressive disorder in adults: Initial treatment with antidepressants",
                    "B": "Geriatric bipolar disorder: Treatment of mania and major depression",
                },
                ["major depressive disorder"],
                "major depressive disorder treatment",
            )
        self.assertAlmostEqual(scores["A"], 1.0, places=6)
        self.assertAlmostEqual(scores["B"], 0.0, places=6)
        self.assertIn("Major depressive disorder in adults", captured["texts"])
        self.assertIn("Geriatric bipolar disorder", captured["texts"])
