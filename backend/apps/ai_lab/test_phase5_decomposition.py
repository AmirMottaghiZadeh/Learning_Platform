"""Phase 5 tests: multi-query decomposition (planner queries + deterministic aspects)."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from django.test import SimpleTestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, question_profile as profiles
from apps.ai_lab.test_hybrid_agent import reference, tool
from apps.ai_retrieval import fast_retrieval


def _depression_profile():
    value = profiles.validate({
        "kind": "disease_question", "objectives": ["drug_therapy"],
        "focus": "initial antidepressant treatment", "regimen_requested": True,
        "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        "medications": [], "constraints": [], "findings": [], "care_setting": "general",
    })
    return profiles.for_question(value, "دارودرمانی اولیه افسردگی اساسی")


class Phase5ArgumentTests(SimpleTestCase):
    def _call(self, **arguments):
        return {"function": {"name": "search_references",
                             "arguments": json.dumps({"query": "major depressive disorder", **arguments})}}

    def test_queries_list_is_accepted_and_deduplicated(self):
        value = agent._arguments(self._call(queries=[
            "major depressive disorder dose", "major depressive disorder dose",
            "major depressive disorder restrictions",
        ]))
        self.assertEqual(value["queries"], [
            "major depressive disorder dose", "major depressive disorder restrictions",
        ])

    def test_invalid_queries_are_rejected(self):
        for bad in (["x"], "not-a-list", ["sk-" + "x" * 25], ["ok query"] * 6):
            with self.assertRaises(agent.ProviderError):
                agent._arguments(self._call(queries=bad))


class Phase5DecomposeTests(SimpleTestCase):
    def test_depression_first_line_therapy_adds_a_dose_query(self):
        profile = _depression_profile()
        queries = fast_retrieval.decompose_queries(
            "major depressive disorder initial antidepressant treatment",
            question="دارودرمانی اولیه افسردگی اساسی",
            question_profile=profile, intent="drug_therapy",
        )
        self.assertGreaterEqual(len(queries), 2)
        self.assertEqual(queries[0], "major depressive disorder initial antidepressant treatment")
        self.assertTrue(any("dose" in query for query in queries[1:]))

    def test_multi_condition_and_comparison_get_condition_queries(self):
        value = profiles.validate({
            "kind": "comparison", "objectives": ["differential", "treatment"],
            "focus": "differential and treatment of two conditions", "regimen_requested": False,
            "conditions": [{"name": "otitis media", "status": "reported"},
                           {"name": "sinusitis", "status": "reported"}],
            "medications": [], "constraints": [], "findings": [], "care_setting": "general",
        })
        queries = fast_retrieval.decompose_queries(
            "otitis media sinusitis differential treatment", question="اوتیت و سینوزیت",
            question_profile=value, intent="differential")
        self.assertTrue(any("otitis media" in query for query in queries))
        self.assertTrue(any("sinusitis" in query for query in queries))

    def test_constraints_and_query_cap(self):
        value = profiles.validate({
            "kind": "disease_question", "objectives": ["drug_therapy"],
            "focus": "treatment in pregnancy", "regimen_requested": True,
            "conditions": [{"name": "hypertension", "status": "reported"}],
            "medications": [], "constraints": ["pregnancy"], "findings": [],
            "care_setting": "general",
        })
        with override_settings(AI_LAB_DECOMPOSE_MAX_QUERIES=3):
            queries = fast_retrieval.decompose_queries(
                "hypertension treatment pregnancy", question="درمان فشار خون بارداری",
                question_profile=value, intent="drug_therapy")
        self.assertLessEqual(len(queries), 3)
        self.assertTrue(any("pregnancy" in query for query in queries[1:]))

    def test_no_profile_returns_the_primary_query(self):
        self.assertEqual(fast_retrieval.decompose_queries("enuresis treatment"),
                         ["enuresis treatment"])
        self.assertEqual(fast_retrieval.decompose_queries(""), [])


class Phase5FastMultiQueryTests(SimpleTestCase):
    def _retriever(self, rows):
        retriever = SimpleNamespace(
            generation=SimpleNamespace(pk="gen", embedding_profile=None, source_generation="src"),
            permitted=lambda source_id: True, validate=lambda **kwargs: None,
        )
        retriever._embed_queries_batched = lambda queries, configuration: (
            {query: [0.1] * 768 for query in queries}, 1, 0)
        retriever.passages = lambda chosen: [
            SimpleNamespace(id="P" + str(row.block_ids[0]), article_id=row.source_id,
                            text=row.text, title="Reference", section="Dosing",
                            heading_path=tuple(row.heading_path), media=[], relations=(), context=())
            for row in chosen
        ]
        return retriever

    @override_settings(AI_LAB_FAST_TOP_K=1, AI_LAB_FAST_MAX_CHUNKS=2, AI_LAB_FAST_WIDEN_NEIGHBORS=0)
    def test_each_query_keeps_its_own_top_chunk(self):
        a = SimpleNamespace(pk=uuid.uuid4(), source_id="10", ordinal=1, text="Alpha",
                            heading_path=["Dosing"], block_ids=["a"])
        b = SimpleNamespace(pk=uuid.uuid4(), source_id="20", ordinal=1, text="Beta",
                            heading_path=["Dosing"], block_ids=["b"])
        rows = [a, b]
        with patch.object(fast_retrieval.embeddings, "profile", return_value={"id": "p", "dimensions": 768}), \
                patch.object(fast_retrieval, "_vector_rankings",
                             return_value=({"q1": [a.pk], "q2": [b.pk]}, {a.pk: 0.9, b.pk: 0.7})), \
                patch.object(fast_retrieval, "_lexical_rankings",
                             return_value=({"q1": [], "q2": []}, False)), \
                patch.object(fast_retrieval, "_widen_rows", side_effect=lambda gen, r, n, m: list(r)), \
                patch.object(fast_retrieval, "SearchChunk", SimpleNamespace(
                    objects=SimpleNamespace(filter=lambda *args, **kwargs: rows))):
            passages, audit = fast_retrieval.search_fast(
                self._retriever(rows), ["q1", "q2"], question="q")
        self.assertEqual({passage.text for passage in passages}, {"Alpha", "Beta"})
        self.assertEqual(audit["fast"]["queries"], ["q1", "q2"])


class Phase5AgentTests(SimpleTestCase):
    @override_settings(AI_LAB_FAST_PATH_ENABLED=True, AI_LAB_DECOMPOSE_QUERIES=True,
                       AI_LAB_TAG_SCOPED_SEARCH=False, AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1)
    def test_agent_passes_planner_and_deterministic_queries_to_fast_search(self):
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        audit = {
            "engine": "hybrid_fast", "fast_path": True,
            "vector_scores": {"P1": 0.9},
            "hierarchy": {"paragraph_scores": {"P1": 0.9}},
            "subtree_passage_ids": ["P1"], "subtree_table_ids": [],
            "source_context": {},
        }
        profile = _depression_profile()
        messages = [
            tool("major depressive disorder initial treatment", intent="drug_therapy",
                 question_profile=profile,
                 queries=["major depressive disorder antidepressant dose"]),
            {"role": "assistant", "content": "پاسخ فارسی مستند. [P1]"},
        ]
        with patch.object(fast_retrieval, "search_fast",
                          return_value=([reference(
                              1, "We recommend initial treatment for major depressive disorder.")],
                              audit)) as fast, \
                patch.object(agent, "stream_chat",
                             side_effect=[(message, {}) for message in messages]):
            result = agent.answer_hybrid("دارودرمانی اولیه افسردگی اساسی", [], None, retriever=retriever)
        queries = fast.call_args.args[1]
        self.assertGreaterEqual(len(queries), 2)
        self.assertEqual(queries[0], "major depressive disorder initial treatment")
        self.assertIn("major depressive disorder antidepressant dose", queries)
        self.assertTrue(any("dose" in query for query in queries[1:]))
        self.assertEqual(result["parts"][0]["status"], "answered")
