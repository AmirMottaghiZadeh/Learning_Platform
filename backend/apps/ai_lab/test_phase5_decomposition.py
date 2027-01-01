"""Planner queries argument validation (kept after the fast path removal)."""
import json

from django.test import SimpleTestCase

from apps.ai_lab import hybrid_agent as agent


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
