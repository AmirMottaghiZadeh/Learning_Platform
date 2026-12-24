"""Focused tests for Phase 4: telemetry stage, writer max_tokens, evidence
overhead budget, batched multi-query embeddings, near-duplicate query dedupe,
cache code_signature, and .env.example alignment."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from django.conf import settings
from django.core.cache import caches
from django.test import SimpleTestCase, override_settings

from apps.ai_lab import hybrid_agent, persian, question_profile as profiles, response_cache, telemetry
from apps.ai_lab.retrieval import Passage
from apps.ai_retrieval import vectors
from apps.ai_retrieval.chunking import token_count
from apps.ai_retrieval.retrieval import HybridRetriever


class Phase4InfraTests(SimpleTestCase):
    def test_hierarchy_scope_is_registered_in_telemetry_stages(self):
        self.assertIn("hierarchy_scope", telemetry.STAGES)

    def test_code_signature_includes_persian_and_question_profile(self):
        source = Path(response_cache.__file__).read_text()
        self.assertIn('"persian.py"', source)
        self.assertIn('"question_profile.py"', source)
        self.assertIn('"hierarchy.py"', source)

    def test_clinical_queries_deduplicates_same_content_word_sets(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "type 2 diabetes drug therapy in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        analysis = {
            "subjects": [{"en": "type 2 diabetes", "kind": "condition"}],
            "contexts": ["pregnancy"],
            "population": [],
        }
        # Exact same content words reordered -> must not produce duplicate vector queries.
        queries = persian.clinical_queries("pregnancy type 2 diabetes drug therapy", analysis, profile)
        norm_sets = [
            frozenset(w.lower() for w in q.split() if w.lower() not in {"in", "of", "for", "and", "the"})
            for q in queries
        ]
        self.assertEqual(len(norm_sets), len(set(norm_sets)))

    @override_settings(AI_LAB_WRITER_MAX_TOKENS=4096, AI_LAB_HYBRID_CONTEXT_TOKENS=6000)
    def test_writer_uses_writer_max_tokens_and_subtracts_prompt_overhead(self):
        p = Passage(
            "P1", "10", "Reference", "Treatment",
            "Insulin 0.7 units/kg/day subcutaneously is preferred in pregnancy.",
            {"screen": "uptodateArticle", "params": {"id": "10", "sectionId": "S1", "searchAnchor": "a1"}},
            "a" * 64, heading_path=("Treatment",),
        )
        retriever = SimpleNamespace(
            generation=SimpleNamespace(pk="gen1", embedding_ready=True),
            check_cancelled=lambda: None,
            article_candidates=lambda q, limit=16: [{"id": "10", "title": "Reference"}],
            validate=lambda fresh=False: None,
            search=lambda query, **kwargs: ([p], {"engine": "hybrid", "score_mode": "cosine", "vector_scores": {"P1": 0.9}}),
        )
        plan_reply = {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "call_1", "type": "function", "function": {
                "name": "search_references",
                "arguments": (
                    '{"query":"diabetes pregnancy","lookup_kind":"topic","audience":"general",'
                    '"intent":"drug_therapy","question_profile":{"kind":"disease_question",'
                    '"objectives":["drug_therapy"],"focus":"diabetes in pregnancy","regimen_requested":true,'
                    '"conditions":[{"name":"type 2 diabetes","status":"reported"}],"constraints":["pregnancy"]}}'
                ),
            }}],
        }
        writer_reply = {"role": "assistant", "content": "انسولین ترجیح دارد. [P1]"}
        admit_budgets = []
        original_admit = hybrid_agent._admit_evidence

        def spy_admit(ev, short_ids, passages, *, token_budget=None, **kwargs):
            admit_budgets.append(token_budget)
            return original_admit(ev, short_ids, passages, token_budget=token_budget, **kwargs)

        with patch.object(hybrid_agent, "stream_chat", side_effect=[(plan_reply, {}), (writer_reply, {})]) as stream, \
                patch.object(hybrid_agent, "_admit_evidence", side_effect=spy_admit):
            hybrid_agent.answer_hybrid("دارودرمانی دیابت در بارداری؟", [], None, retriever=retriever)

        self.assertEqual(stream.call_args_list[0].kwargs["max_tokens"], 2400)
        self.assertEqual(stream.call_args_list[1].kwargs["max_tokens"], 4096)
        self.assertEqual(len(admit_budgets), 1)
        self.assertIsNotNone(admit_budgets[0])
        self.assertLess(admit_budgets[0], 6000)
        # The search tool schema is part of every writer request and must be
        # subtracted from the evidence budget, not silently added on top.
        fixed = (token_count(hybrid_agent.AGENT_PROMPT)
                 + token_count(json.dumps(hybrid_agent.SEARCH_TOOL, ensure_ascii=False)))
        self.assertLessEqual(admit_budgets[0], 6000 - fixed)

    def test_semantic_scores_batches_multiple_uncached_queries_into_one_embed_call(self):
        caches["ai_lab"].clear()
        retriever = HybridRetriever.__new__(HybridRetriever)
        retriever.request = SimpleNamespace(user=SimpleNamespace(pk="phase4-batch"))
        retriever.generation = SimpleNamespace(pk=uuid.uuid4(), embedding_profile=None, embedding_ready=True)
        retriever.check_cancelled = lambda: None
        c1, c2 = uuid.uuid4(), uuid.uuid4()
        embed_calls = []

        def fake_embed(texts, *, purpose="document", check_cancelled=None):
            embed_calls.append((list(texts), purpose))
            return [[1.0, 0.0] if "alpha" in t else [0.0, 1.0] if "beta" in t else [0.7, 0.7] for t in texts], {
                "provider_requests": 1,
            }

        def fake_search_scored(gen, vec, limit, **kwargs):
            return [(c1, 0.85), (c2, 0.40)] if vec[0] > 0.8 else [(c1, 0.50), (c2, 0.91)]

        with patch("apps.ai_retrieval.retrieval.embeddings.profile", return_value={"id": "p4", "dimensions": 2}), \
                patch("apps.ai_retrieval.retrieval.embeddings.embed", side_effect=fake_embed), \
                patch("apps.ai_retrieval.retrieval.embeddings.embed_query", side_effect=AssertionError("must batch")), \
                patch.object(vectors, "search_scored", side_effect=fake_search_scored):
            scored, meta = retriever.semantic_scores(["alpha q", "beta q", "gamma q"], "general", source_ids=["100"])

        self.assertEqual(len(embed_calls), 1)
        self.assertEqual(embed_calls[0], (["alpha q", "beta q", "gamma q"], "query"))
        self.assertEqual(meta["requests"], 1)
        self.assertEqual(meta["queries"], 3)
        self.assertAlmostEqual(scored[c1], 0.85, places=3)
        self.assertAlmostEqual(scored[c2], 0.91, places=3)

    def test_env_example_matches_new_defaults(self):
        text = (Path(settings.BASE_DIR) / ".env.example").read_text()
        for expected in [
            "AI_LAB_HYBRID_TOP_K=0",
            "AI_LAB_HYBRID_CANDIDATES=0",
            "AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=0",
            "AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1",
            "AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16",
            "AI_LAB_HYBRID_MIN_SIMILARITY=0.25",
            "AI_LAB_WRITER_MAX_TOKENS=4096",
        ]:
            self.assertIn(expected, text)
        # Phase B re-introduced the bounded rerank: the .env.example carries
        # the new keys and no legacy AI_LAB_RERANK_* values.
        self.assertIn("AI_LAB_RERANK_ENABLED=True", text)
        self.assertIn("AI_LAB_RERANK_CANDIDATES=30", text)
        self.assertIn("AI_LAB_RERANK_TOP_K=20", text)
        self.assertIn("AI_LAB_HYBRID_CANDIDATE_POOL=80", text)
