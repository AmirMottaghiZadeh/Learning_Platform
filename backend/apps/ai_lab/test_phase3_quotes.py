"""Phase 3 tests: quote-grounded writer claims and validation."""
from django.test import SimpleTestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, phase_c
from apps.ai_lab.retrieval import Passage


def _passage(identifier, text):
    return Passage(
        identifier, "10", "Reference title", "Dosing", text,
        {"screen": "uptodateArticle", "params": {
            "id": "10", "sectionId": "H1", "searchAnchor": "utd-" + "a" * 32,
            "searchContentHash": "b" * 64}},
        "b" * 64, heading_path=("Dosing",),
    )


class Phase3PromptTests(SimpleTestCase):
    def test_quote_grounding_prompt_is_opt_in(self):
        with override_settings(AI_LAB_QUOTE_GROUNDING=False):
            self.assertNotIn("QUOTE GROUNDING", agent.system_prompt())
            self.assertNotIn("{{...}}", agent.system_prompt())
        with override_settings(AI_LAB_QUOTE_GROUNDING=True):
            prompt = agent.system_prompt()
            self.assertIn("QUOTE GROUNDING", prompt)
            self.assertIn("{{...}}", prompt)
            self.assertIn("exact English source phrase", prompt)
            self.assertGreater(agent.fixed_prompt_tokens(), agent.fixed_prompt_tokens(False))


class Phase3ClaimQuoteTests(SimpleTestCase):
    def test_valid_quote_is_extracted_and_shown_with_citation(self):
        source = _passage("P1", "Initial: 50 mg once daily; may increase to 200 mg/day.")
        text = "دوز اولیه ۵۰ میلی‌گرم روزانه است. {{Initial: 50 mg once daily}} [P1]"
        blocks, uncited = agent._claims(text, [source])
        self.assertFalse(uncited)
        self.assertEqual(blocks[0]["text"], "دوز اولیه ۵۰ میلی‌گرم روزانه است.")
        self.assertEqual(blocks[0]["source_ids"], ["P1"])
        self.assertEqual(blocks[0]["quotes"], ["Initial: 50 mg once daily"])
        self.assertNotIn("{{", blocks[0]["text"])
        payload = agent.answer_blocks(blocks)
        self.assertEqual(payload[0]["quotes"], ["Initial: 50 mg once daily"])
        self.assertEqual(phase_c.evaluate_quote_grounding(payload, [source])["quote_validity"], 1.0)

    def test_quote_matching_is_whitespace_and_case_tolerant(self):
        source = _passage("P1", "Initial: 50 mg once daily.")
        self.assertTrue(agent.quote_is_grounded("initial:  50 MG once daily", [source]))
        self.assertFalse(agent.quote_is_grounded("Initial: 100 mg once daily", [source]))

    def test_invalid_quote_is_dropped_but_claim_remains(self):
        source = _passage("P1", "Initial: 10 mg once daily.")
        stats = {}
        blocks, uncited = agent._claims(
            "دوز ۱۰۰ میلی‌گرم است. {{Initial: 100 mg once daily}} [P1]",
            [source], quote_stats=stats,
        )
        self.assertFalse(uncited)
        self.assertEqual(blocks[0]["text"], "دوز ۱۰۰ میلی‌گرم است.")
        self.assertEqual(blocks[0]["source_ids"], ["P1"])
        self.assertEqual(blocks[0]["quotes"], [])
        self.assertNotIn("quotes", agent.answer_blocks(blocks)[0])
        self.assertEqual(stats, {"total": 1, "valid": 0, "dropped": 1})

    def test_quote_is_checked_against_the_cited_passage_only(self):
        source1 = _passage("P1", "Initial: 10 mg once daily.")
        source2 = _passage("P2", "Initial: 50 mg once daily.")
        blocks, _uncited = agent._claims(
            "دوز ۵۰ میلی‌گرم روزانه است. {{Initial: 50 mg once daily}} [P1]",
            [source1, source2],
        )
        self.assertEqual(blocks[0]["source_ids"], ["P1"])
        self.assertEqual(blocks[0]["quotes"], [])

    def test_leading_citation_keeps_its_quote_and_unknown_citation_strips_braces(self):
        source = _passage("P1", "Initial: 50 mg once daily.")
        blocks, uncited = agent._claims(
            "- [P1] دوز {{Initial: 50 mg once daily}} است.\n\nادعای نامعتبر {{Initial: 50 mg once daily}} [P999]",
            [source],
        )
        self.assertTrue(uncited)
        self.assertEqual(blocks[0]["text"], "دوز است.")
        self.assertEqual(blocks[0]["source_ids"], ["P1"])
        self.assertEqual(blocks[0]["quotes"], ["Initial: 50 mg once daily"])
        self.assertEqual(blocks[1]["source_ids"], [])
        self.assertNotIn("{{", blocks[1]["text"])
        self.assertEqual(blocks[1]["quotes"], [])

    def test_claim_without_quotes_is_unchanged(self):
        source = _passage("P1", "Initial: 50 mg once daily.")
        blocks, _uncited = agent._claims("دوز اولیه طبق منبع است. [P1]", [source])
        self.assertEqual(agent.answer_blocks(blocks),
                         [{"text_fa": "دوز اولیه طبق منبع است.", "source_ids": ["P1"]}])
