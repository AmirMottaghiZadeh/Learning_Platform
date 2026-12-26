"""Phase 7 tests: early source publication before the writer and rollout gates."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from django.test import SimpleTestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, phase_c
from apps.ai_lab.test_hybrid_agent import reference, tool
from apps.ai_retrieval import fast_retrieval


class Phase7EarlySourceTests(SimpleTestCase):
    def test_early_batch_is_score_ranked_and_capped(self):
        articles = ["A1", "A1", "A1", "A2", "A2", "A2", "A3", "A4", "A5"]
        passages = [
            SimpleNamespace(id=f"P{n + 1}", article_id=article, title=f"Article {article}",
                            ordinal=n + 1, text="x")
            for n, article in enumerate(articles)
        ]
        audit = {"hierarchy": {"paragraph_scores": {
            passage.id: float(100 - n) for n, passage in enumerate(passages)
        }}}
        grouped = agent._early_source_batch(passages, audit, limit_articles=3, per_article=2)
        self.assertEqual(len(grouped), 3)
        self.assertTrue(all(len(rows) <= 2 for rows in grouped.values()))
        self.assertEqual(list(grouped), ["A1", "A2", "A3"])
        self.assertEqual([row.id for row in grouped["A1"]], ["P1", "P2"])

    @override_settings(AI_LAB_FAST_PATH_ENABLED=True, AI_LAB_ENRICHMENT_MODE="legacy",
                       AI_LAB_TAG_SCOPED_SEARCH=False, AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1,
                       AI_LAB_RERANK_MODE="off")
    def test_fast_path_publishes_sources_before_writer(self):
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        audit = {
            "engine": "hybrid_fast", "fast_path": True,
            "vector_scores": {"P1": 0.9, "P2": 0.8},
            "hierarchy": {"paragraph_scores": {"P1": 0.9, "P2": 0.8}},
            "subtree_passage_ids": ["P1", "P2"], "subtree_table_ids": [],
            "source_context": {},
        }
        messages = [tool(intent="general"),
                    {"role": "assistant", "content": "پاسخ فارسی مستند. [P1]"}]
        order = []

        def stream(*args, **kwargs):
            order.append("model")
            return messages.pop(0), {}

        def publish(event):
            order.append(("publish", event["article_id"],
                          len(event["citations"])))

        def observe(event):
            if event.get("type") == "titles" and event.get("articles"):
                order.append(("titles", len(event["articles"])))

        with patch.object(fast_retrieval, "search_fast",
                          return_value=([reference(1), reference(2)], audit)), \
                patch.object(agent, "stream_chat", side_effect=stream):
            agent.answer_hybrid("پاسخ چیست؟", [], None, retriever=retriever,
                               publish=publish, observe=observe)
        self.assertEqual(order[0], "model")
        self.assertEqual(order[1], ("titles", 1))
        self.assertEqual(order[2], ("publish", "10", 2))
        self.assertIn("model", order[3:])
        writer_index = order.index("model", 1)
        self.assertLess(2, writer_index)

    def test_calibrated_gates_have_fast_stage_budgets(self):
        gates = phase_c.load_gates()
        self.assertEqual(gates["version"], "phase-c-gates-2026-12-24-v2")
        self.assertIn("fast_embed", gates["latency_ms"]["stage_p95_ms"])
        self.assertIn("retrieval", gates["latency_ms"]["stage_p95_ms"])
        self.assertLessEqual(gates["metrics"]["completeness"]["min"], 0.5684)
        self.assertLessEqual(gates["metrics"]["dose_coverage"]["min"], 0.6654)
