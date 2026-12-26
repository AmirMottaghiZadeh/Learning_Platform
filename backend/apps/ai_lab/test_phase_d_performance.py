"""Phase D tests: condensed agent prompt, cached fixed prompt cost, removed
dead model-round settings and per-request catalog memoization."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from apps.ai_lab import hybrid_agent as agent, response_cache
from apps.ai_retrieval.chunking import token_count
from apps.ai_retrieval.retrieval import HybridRetriever


class PhaseDPromptTests(SimpleTestCase):
    def test_agent_prompt_is_condensed_but_keeps_required_rules(self):
        prompt = agent.AGENT_PROMPT
        self.assertLessEqual(token_count(prompt), 1500)
        self.assertGreaterEqual(token_count(prompt), 800)
        self.assertLess(len(prompt), 7500)
        for required in (
            "search_references",
            "question_profile",
            "**نتیجهٔ کلی:**",
            "**گزینه‌های دارویی:**",
            "**دوز و نحوه مصرف:**",
            "**ملاحظات و محدودیت‌ها:**",
            "[P123]",
            "condition-by-condition",
            "EVERY clinically distinct branch",
            "Write every drug name consistently in Latin letters",
            "never insert bidi or control characters",
            "دوز بزرگسالان در مونوگراف",
        ):
            self.assertIn(required, prompt)

    def test_fixed_prompt_tokens_are_tokenized_once(self):
        agent.fixed_prompt_tokens.cache_clear()
        with patch.object(agent, "token_count", wraps=agent.token_count) as counted:
            first = agent.fixed_prompt_tokens()
            second = agent.fixed_prompt_tokens()
        self.assertEqual(first, second)
        # AGENT_PROMPT + SEARCH_TOOL on the first call, nothing on the second.
        self.assertEqual(counted.call_count, 2)
        agent.fixed_prompt_tokens.cache_clear()

    def test_dead_model_round_settings_are_removed(self):
        self.assertFalse(hasattr(settings, "AI_LAB_HYBRID_MODEL_ROUND"))
        self.assertFalse(hasattr(settings, "AI_LAB_HYBRID_MODEL_ROUND_ARTICLES"))
        env_example = (Path(settings.BASE_DIR) / ".env.example").read_text()
        self.assertNotIn("AI_LAB_HYBRID_MODEL_ROUND", env_example)
        source = Path(response_cache.__file__).read_text()
        self.assertNotIn("model_round", source)


class PhaseDCatalogMemoizationTests(SimpleTestCase):
    def test_catalog_ids_is_computed_once_per_query_and_profile(self):
        retriever = HybridRetriever.__new__(HybridRetriever)
        retriever.generation = SimpleNamespace(pk="phase-d-gen")
        retriever._catalog_cache = {}
        retriever._catalog_groups = []
        retriever.spell_correction = ""
        calls = []

        def fake_uncached(query, audience, intent, lookup_kind, question_profile):
            calls.append(query)
            retriever._catalog_groups = [["3851"]]
            return ["3851", "3852"]

        retriever._catalog_ids_uncached = fake_uncached
        first = retriever.catalog_ids("focal seizure treatment", "general", "drug_therapy",
                                      "topic", {"conditions": [{"name": "focal seizures"}]})
        second = retriever.catalog_ids("focal seizure treatment", "general", "drug_therapy",
                                       "topic", {"conditions": [{"name": "focal seizures"}]})
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 1)
        self.assertEqual(retriever._catalog_groups, [["3851"]])
        retriever.catalog_ids("other query", "general", "drug_therapy", "topic", {})
        self.assertEqual(len(calls), 2)
