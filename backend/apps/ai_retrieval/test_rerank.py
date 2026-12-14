"""The bounded reranker must fit its own output budget.

The production logs show every rerank request failing after ~4s: 24 UUID
labels cannot fit in the old 300-token ceiling, so the paid call never
produced a usable order.  These tests pin the contract: the model sees short
sequential labels, the output ceiling scales with the candidate count, and a
malformed answer still falls back to the fused order.
"""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings

from apps.ai_lab.provider import ProviderError
from apps.ai_retrieval import rerank


def _row(title, text="dose text"):
    return SimpleNamespace(pk=uuid4(), title=title, heading="Dosing", heading_path=("Dosing",), text=text)


@override_settings(AI_LAB_RERANK_CANDIDATES=24)
class RerankPayloadTests(SimpleTestCase):
    def test_the_model_receives_short_sequential_labels(self):
        rows = [_row(f"Article {index}") for index in range(24)]
        captured = {}

        def fake_chat(alias, prompt, payload, max_tokens, **kwargs):
            captured["payload"] = payload
            captured["max_tokens"] = max_tokens
            return {"order": [f"c{number}" for number in range(24, 0, -1)]}, {}

        with patch.object(rerank, "chat", side_effect=fake_chat):
            ordered, audit = rerank.rerank("question", rows, limit=12)

        labels = [candidate["id"] for candidate in captured["payload"]["candidates"]]
        self.assertEqual(labels[0], "c1")
        self.assertEqual(labels[-1], "c24")
        self.assertTrue(all(len(label) <= 3 for label in labels))
        # 24 short labels must fit: the old 300-token ceiling truncated them.
        self.assertGreaterEqual(captured["max_tokens"], 400)
        self.assertTrue(audit["reranked"])
        self.assertEqual(ordered[0].pk, rows[-1].pk)
        self.assertEqual(len(ordered), 12)

    def test_a_short_order_keeps_the_remaining_rows_in_input_order(self):
        rows = [_row("A"), _row("B"), _row("C")]
        with patch.object(rerank, "chat", return_value=({"order": ["c3"]}, {})):
            ordered, audit = rerank.rerank("question", rows, limit=3)
        self.assertEqual([row.title for row in ordered], ["C", "A", "B"])
        self.assertTrue(audit["reranked"])

    def test_a_hallucinated_label_falls_back_to_the_fused_order(self):
        rows = [_row("A"), _row("B")]
        with patch.object(rerank, "chat", return_value=({"order": ["c9"]}, {})):
            ordered, audit = rerank.rerank("question", rows, limit=2)
        self.assertEqual(ordered, rows)
        self.assertFalse(audit["reranked"])
        self.assertEqual(audit["rerank_error"], "INVALID_RERANK_OUTPUT")

    def test_a_provider_failure_is_reported_and_does_not_raise(self):
        rows = [_row("A"), _row("B")]
        with patch.object(rerank, "chat", side_effect=ProviderError("MODEL_OUTPUT_TRUNCATED")):
            ordered, audit = rerank.rerank("question", rows, limit=2)
        self.assertEqual(ordered, rows)
        self.assertEqual(audit["rerank_error"], "MODEL_OUTPUT_TRUNCATED")

    def test_a_cached_order_is_reused_without_a_paid_call(self):
        rows = [_row("A"), _row("B")]
        with patch.object(rerank, "chat", return_value=({"order": ["c2", "c1"]}, {})):
            first, _ = rerank.rerank("question", rows, limit=2)
        self.assertEqual(first[0].pk, rows[1].pk)
        with patch.object(rerank, "chat", side_effect=AssertionError("must not call the provider")):
            second, audit = rerank.rerank("question", rows, limit=2)
        self.assertEqual(second[0].pk, rows[1].pk)
        self.assertTrue(audit.get("cache_hit"))

    def test_the_reranker_receives_the_profile_and_the_whole_snippet(self):
        rows = [_row("A", "x" * 900), _row("B", "y" * 900)]
        captured = {}

        def fake_chat(alias, prompt, payload, max_tokens, **kwargs):
            captured.update(payload)
            return {"order": ["c1", "c2"]}, {}

        with patch.object(rerank, "chat", side_effect=fake_chat):
            rerank.rerank("question", rows, limit=2, profile={"objectives": ["treatment"]})
        self.assertEqual(captured["question_profile"], {"objectives": ["treatment"]})
        self.assertEqual(len(captured["candidates"][0]["text"]), 900)

    def test_a_cached_order_is_not_reused_for_another_profile(self):
        rows = [_row("A"), _row("B")]
        with patch.object(rerank, "chat", return_value=({"order": ["c2", "c1"]}, {})):
            rerank.rerank("question", rows, limit=2, profile={"objectives": ["treatment"]})
        with patch.object(rerank, "chat", return_value=({"order": ["c1", "c2"]}, {})) as chat:
            ordered, _ = rerank.rerank("question", rows, limit=2, profile={"objectives": ["diagnosis"]})
        chat.assert_called_once()
        self.assertEqual(ordered[0].pk, rows[0].pk)
