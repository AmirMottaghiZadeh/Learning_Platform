"""Phase 2 tests: restored completeness wording in the condensed agent prompt."""
from django.test import SimpleTestCase

from apps.ai_lab import hybrid_agent as agent
from apps.ai_retrieval.chunking import token_count


class Phase2PromptTests(SimpleTestCase):
    def test_prompt_restores_completeness_rules_without_short_answer_bias(self):
        prompt = agent.AGENT_PROMPT
        self.assertNotIn("ONE concise", prompt)
        for required in (
            "Write ONE complete but focused Persian answer",
            "Do not compress a broad answer into a short summary",
            "write each branch out rather than listing only general statements",
            "Cover all relevant branches in the supplied batch, not just one",
            "use as many cited points as needed",
            "Include documented doses for every recommended drug",
            "even for first-line/initial therapy questions",
            "never omit documented doses or branches",
        ):
            self.assertIn(required, prompt)

    def test_prompt_keeps_general_translation_and_heading_rules(self):
        prompt = agent.AGENT_PROMPT
        for required in (
            "Translate faithfully into standard Persian medical wording",
            "«پایدار» only for stable",
            "«ناپایدار/همچنان» for unstable/persistent",
            "Translate headings accurately",
            "write a group heading once, not before each bullet",
        ):
            self.assertIn(required, prompt)

    def test_prompt_stays_compact_after_restoration(self):
        self.assertLessEqual(token_count(agent.AGENT_PROMPT), 1500)
        self.assertLess(len(agent.AGENT_PROMPT), 7500)
        self.assertGreater(agent.fixed_prompt_tokens(), token_count(agent.AGENT_PROMPT))

    def test_all_prompt_rules_remain(self):
        prompt = agent.AGENT_PROMPT
        for required in (
            "search_references", "question_profile", "**نتیجهٔ کلی:**",
            "**گزینه‌های دارویی:**", "**دوز و نحوه مصرف:**", "**ملاحظات و محدودیت‌ها:**",
            "[P123]", "condition-by-condition", "EVERY clinically distinct branch",
            "Write every drug name consistently in Latin letters",
            "never insert bidi or control characters", "دوز بزرگسالان در مونوگراف",
        ):
            self.assertIn(required, prompt)
