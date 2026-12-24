"""Phase B regression tests: candidate pool cap, bounded LLM rerank, pinned
guarantees (dose/recommendation/restriction), fallback safety and caching."""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.cache import caches
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, persian, question_profile as profiles
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.models import ReferenceArticle
from apps.ai_lab.retrieval import Passage
from apps.ai_retrieval import regimens, reranker
from apps.ai_retrieval.models import RetrievalGeneration
from apps.ai_retrieval.retrieval import HybridRetriever


def _p(num, text, *, article="10", title="Reference", heading="Section", path=None):
    hp = tuple(path) if path is not None else (heading,)
    return Passage(
        f"P{num}", article, title, heading, text,
        {"screen": "uptodateArticle",
         "params": {"id": article, "sectionId": heading, "searchAnchor": f"a{num}"}},
        "a" * 64, heading_path=hp, ordinal=num,
    )


class PhaseBRerankerTests(SimpleTestCase):
    def setUp(self):
        caches["ai_lab"].clear()

    def test_rerank_reorders_and_keeps_pinned_first_and_top_k(self):
        rows = [
            _p(num, f"Generic background paragraph {num}.") for num in range(1, 7)
        ]
        # The model ranks the last candidate first and P5 second.
        order = ["c6", "c5", "c1", "c2", "c3", "c4"]
        with override_settings(AI_LAB_RERANK_CANDIDATES=6, AI_LAB_RERANK_TOP_K=4), \
                patch.object(reranker, "chat", return_value=({"order": order}, {})) as chat:
            chosen, audit = reranker.rerank_passages(
                "سؤال", rows, pinned_ids={"P1"})
        chat.assert_called_once()
        self.assertTrue(audit["reranked"])
        self.assertEqual(audit["top_k"], 4)
        # Pinned P1 stays first even though the model placed it third;
        # the remaining slots follow the model order (P6, P5, P1 dropped as
        # already placed, then P2).
        self.assertEqual([row.id for row in chosen], ["P1", "P6", "P5", "P2"])

    def test_invalid_output_and_provider_error_fall_back_to_input_order(self):
        rows = [_p(num, f"Paragraph {num}.") for num in range(1, 4)]
        with override_settings(AI_LAB_RERANK_CANDIDATES=3, AI_LAB_RERANK_TOP_K=2):
            with patch.object(reranker, "chat", return_value=({"order": ["nope"]}, {})):
                chosen, audit = reranker.rerank_passages("سؤال", rows)
            self.assertFalse(audit["reranked"])
            self.assertEqual(audit["rerank_error"], "INVALID_RERANK_OUTPUT")
            self.assertEqual([row.id for row in chosen], ["P1", "P2", "P3"])
            from apps.ai_lab.provider import ProviderError
            with patch.object(reranker, "chat", side_effect=ProviderError("PROVIDER_HTTP_ERROR")):
                chosen, audit = reranker.rerank_passages("سؤال", rows)
            self.assertFalse(audit["reranked"])
            self.assertEqual(audit["rerank_error"], "PROVIDER_HTTP_ERROR")
            self.assertEqual([row.id for row in chosen], ["P1", "P2", "P3"])

    def test_cached_order_skips_the_second_model_call(self):
        rows = [_p(num, f"Paragraph {num}.") for num in range(1, 5)]
        with override_settings(AI_LAB_RERANK_CANDIDATES=4, AI_LAB_RERANK_TOP_K=4):
            with patch.object(reranker, "chat",
                              return_value=({"order": ["c4", "c3", "c2", "c1"]}, {})) as chat:
                first, _ = reranker.rerank_passages("سؤال", rows)
                second, audit = reranker.rerank_passages("سؤال", rows)
        self.assertEqual(chat.call_count, 1)
        self.assertTrue(audit["cache_hit"])
        self.assertEqual([row.id for row in first], [row.id for row in second])
        self.assertEqual([row.id for row in second], ["P4", "P3", "P2", "P1"])

    def test_pinned_ids_cover_first_line_dose_recommendation_and_restriction(self):
        dose = _p(1, "Sertraline: initial 50 mg once daily.", heading="Dosing: Adult")
        recommendation = _p(2, "We recommend an SSRI as first-line therapy.")
        restriction = _p(3, "Avoid this regimen in pregnancy unless close monitoring applies.")
        other = _p(4, "General background.")
        ordered = [other, restriction, recommendation, dose]
        roles = {
            dose.id: {("sertraline", "amount"), ("sertraline", "interval")},
        }
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "initial antidepressant in major depressive disorder",
            "regimen_requested": True,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        })
        pinned = agent._rerank_pinned_ids(
            ordered, roles, ["sertraline"], ["treatment_selection", "drug_regimen",
                                              "important_restrictions"])
        self.assertEqual(pinned[0], dose.id)
        self.assertIn(recommendation.id, pinned)
        self.assertIn(restriction.id, pinned)

    def test_answer_loop_calls_reranker_when_enabled_and_audits_it(self):
        passage = _p(1, "We recommend insulin in pregnancy.", article="10",
                     title="Pregestational diabetes")
        retriever = SimpleNamespace(
            generation=SimpleNamespace(pk="gen-b", embedding_ready=False),
            check_cancelled=lambda: None,
            article_candidates=lambda q, limit=16: [{"id": "10", "title": "Pregestational diabetes"}],
            validate=lambda fresh=False: None,
            search=lambda query, **kwargs: ([passage], {
                "engine": "lexical", "score_mode": "lexical", "vector_scores": {},
            }),
        )
        plan_reply = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "c1", "type": "function", "function": {
                "name": "search_references", "arguments": (
                    '{"query":"pregestational diabetes pharmacotherapy","lookup_kind":"topic",'
                    '"audience":"general","intent":"drug_therapy","question_profile":'
                    '{"kind":"disease_question","objectives":["drug_therapy"],'
                    '"focus":"diabetes in pregnancy","regimen_requested":true,'
                    '"conditions":[{"name":"type 2 diabetes","status":"reported"}],'
                    '"constraints":["pregnancy"]}}'
                )}}]}
        writer_reply = {"role": "assistant", "content": "انسولین توصیه می‌شود. [P1]"}
        with override_settings(AI_LAB_RERANK_ENABLED=True, AI_LAB_RERANK_MODE="on",
                               AI_LAB_RERANK_CANDIDATES=4,
                               AI_LAB_RERANK_TOP_K=2), \
                patch.object(agent, "stream_chat",
                             side_effect=[(plan_reply, {}), (writer_reply, {})]), \
                patch.object(reranker, "rerank_passages",
                             return_value=([passage], {"enabled": True, "reranked": True,
                                                       "top_k": 2})) as reranked:
            result = agent.answer_hybrid("دارودرمانی دیابت در بارداری؟", [], None, retriever=retriever)
        reranked.assert_called_once()
        search_audit = result["parts"][0]["retrieval"]["searches"][0]
        self.assertTrue(search_audit["rerank"]["reranked"])
        self.assertEqual(search_audit["rerank"]["top_k"], 2)


class PhaseBCandidatePoolTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def test_candidate_pool_caps_the_fused_scores(self):
        self.setUp_source()
        for index in range(4):
            source_id = str(3851 + index)
            if index:
                self.add_title(source_id)
            self.write_article(
                source_id,
                fixtures.html("Treatment", f"We recommend Fixturemed option {index} 10 mg daily."),
                title=f"ConditionY treatment option {index}",
            )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        generation = RetrievalGeneration.objects.latest("created_at")
        request = SimpleNamespace(user=SimpleNamespace(pk="phase-b", is_authenticated=True, is_staff=True))
        retriever = HybridRetriever(request, generation=generation)
        with override_settings(AI_LAB_HYBRID_CANDIDATE_POOL=2):
            _, audit = retriever.search("ConditionY treatment", intent="treatment")
        self.assertLessEqual(audit["fused_candidates"], 2)

    def test_runtime_report_lists_phase_b_settings(self):
        output = StringIO()
        call_command("diagnose_smart_search", check_config=True, stdout=output)
        text = output.getvalue()
        for expected in (
            "candidate_pool = 80",
            "rerank_enabled = ",
            "rerank_candidates = 30",
            "rerank_top_k = 20",
            "hierarchy_semantic_gate = True",
        ):
            self.assertIn(expected, text)
