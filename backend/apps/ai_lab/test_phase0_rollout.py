"""Phase 0 tests: dark rollout flags, cache-key inputs and early quote gates."""
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from apps.ai_lab import phase_c, response_cache
from apps.ai_lab.management.commands.evaluate_smart_search import Command
from types import SimpleNamespace
from unittest.mock import patch


class Phase0FlagTests(SimpleTestCase):
    def test_new_path_flags_default_to_off_and_legacy(self):
        self.assertFalse(settings.AI_LAB_FAST_PATH_ENABLED)
        self.assertGreaterEqual(settings.AI_LAB_FAST_TOP_K, 1)
        self.assertFalse(settings.AI_LAB_DECOMPOSE_QUERIES)
        self.assertGreaterEqual(settings.AI_LAB_DECOMPOSE_MAX_QUERIES, 1)
        self.assertFalse(settings.AI_LAB_QUOTE_GROUNDING)
        self.assertIn(settings.AI_LAB_RERANK_MODE, {"off", "conditional", "on"})
        self.assertEqual(settings.AI_LAB_ENRICHMENT_MODE, "legacy")

    def test_env_example_documents_phase0_flags(self):
        env_example = (Path(settings.BASE_DIR) / ".env.example").read_text()
        for line in (
            "AI_LAB_FAST_PATH_ENABLED=False",
            "AI_LAB_FAST_TOP_K=10",
            "AI_LAB_FAST_CANDIDATES=40",
            "AI_LAB_FAST_LEXICAL_CANDIDATES=50",
            "AI_LAB_FAST_LEXICAL_TIMEOUT_MS=2500",
            "AI_LAB_FAST_WIDEN_NEIGHBORS=1",
            "AI_LAB_FAST_MAX_CHUNKS=24",
            "AI_LAB_DECOMPOSE_QUERIES=False",
            "AI_LAB_DECOMPOSE_MAX_QUERIES=4",
            "AI_LAB_QUOTE_GROUNDING=False",
            "AI_LAB_RERANK_MODE=on",
            "AI_LAB_RERANK_CONDITIONAL_MIN_SCORE=0.30",
            "AI_LAB_DOSE_REPAIR_ENABLED=False",
            "AI_LAB_ENRICHMENT_MODE=legacy",
        ):
            self.assertIn(line, env_example)

    def test_rollout_inputs_reflect_settings_and_change_cache_key_material(self):
        base = response_cache.rollout_inputs()
        self.assertEqual(set(base), {
            "fast_path", "fast_top_k", "fast", "decompose", "quote_grounding",
            "rerank_mode", "rerank_min_score", "dose_repair", "enrichment_mode",
            "fast_drug_completion_max", "planner_reasoning_effort", "scope_fallback", "title_rerank",
        })
        with override_settings(AI_LAB_FAST_PATH_ENABLED=True,
                               AI_LAB_DECOMPOSE_QUERIES=True,
                               AI_LAB_QUOTE_GROUNDING=True):
            changed = response_cache.rollout_inputs()
        self.assertNotEqual(base, changed)
        self.assertTrue(changed["fast_path"])
        self.assertEqual(changed["decompose"][0], True)
        self.assertTrue(changed["quote_grounding"])


class Phase0QuoteGateTests(SimpleTestCase):
    def test_quote_is_valid_only_when_it_occurs_in_an_admitted_passage(self):
        passages = [SimpleNamespace(text="Initial: 50 mg once daily for adults.")]
        self.assertTrue(phase_c.quote_is_valid("initial: 50 mg ONCE daily", passages))
        self.assertFalse(phase_c.quote_is_valid("100 mg twice daily", passages))
        self.assertFalse(phase_c.quote_is_valid("", passages))

    def test_quote_grounding_metrics_and_summary(self):
        passages = [SimpleNamespace(text="Initial: 50 mg once daily for adults.")]
        blocks = [
            {"text_fa": "دوز ۵۰ میلی‌گرم", "quotes": ["Initial: 50 mg once daily"]},
            {"text_fa": "ادعای جعلی", "quotes": ["100 mg twice daily"]},
            {"text_fa": "بدون نقل‌قول"},
        ]
        metrics = phase_c.evaluate_quote_grounding(blocks, passages)
        self.assertEqual(metrics["quotes_total"], 2)
        self.assertEqual(metrics["quotes_valid"], 1)
        self.assertEqual(metrics["blocks_with_quote"], 2)
        self.assertAlmostEqual(metrics["quote_validity"], 0.5, places=4)

        row = {"id": "a", "expect": "answerable", "status": "complete",
               "complete": False, "wall_ms": 10.0, "operations": {},
               "quote_validity": metrics["quote_validity"]}
        summary = phase_c.summarize([row])
        self.assertAlmostEqual(summary["quote_validity"], 0.5, places=4)
        gates = {"metrics": {"quote_validity": {"min": 0.9}},
                 "baseline_tolerance": {"quote_validity": 0.0}}
        issues = phase_c.evaluate_gate(summary, gates)
        self.assertTrue(any(issue["metric"] == "quote_validity"
                            and issue["type"] == "metric_below_minimum" for issue in issues))
        baseline_issues = phase_c.evaluate_gate(summary, gates, baseline={"quote_validity": 1.0})
        self.assertTrue(any(issue["metric"] == "quote_validity"
                            and issue["type"] == "regression_vs_baseline"
                            for issue in baseline_issues))

    def test_gates_file_accepts_dose_and_quote_metrics(self):
        gates = phase_c.load_gates()
        self.assertIn("dose_coverage", gates["metrics"])
        self.assertIn("quote_validity", gates["metrics"])


class Phase0CommandModeTests(SimpleTestCase):
    def test_fast_and_both_modes_are_accepted_once_phase4_lands(self):
        row = {"id": "topic-enuresis-treatment", "expect": "answerable", "status": "complete",
               "complete": False, "recall_at_1": 0.0, "recall_at_5": 0.0, "recall_at_10": 0.0,
               "fact_coverage": 0.0, "dose_coverage": 0.0, "citation_validity": 0.0,
               "wall_ms": 10.0, "operations": {}}
        for mode in ("fast", "both"):
            out = StringIO()
            with patch.object(Command, "_generation",
                              return_value=SimpleNamespace(pk="gen-phase-c")), \
                    patch.object(Command, "_run_case", return_value=row) as runner:
                call_command("evaluate_smart_search", case=["topic-enuresis-treatment"],
                             mode=mode, no_gate=True, stdout=out)
            self.assertIn("GATE OK", out.getvalue())
            modes = [call.kwargs.get("mode") for call in runner.call_args_list]
            if mode == "fast":
                self.assertEqual(modes, ["fast"])
            else:
                self.assertEqual(set(modes), {"legacy", "fast"})

    def test_legacy_mode_is_recorded_in_report(self):
        row = {"id": "topic-enuresis-treatment", "expect": "answerable", "status": "complete",
               "complete": False, "recall_at_1": 0.0, "recall_at_5": 0.0, "recall_at_10": 0.0,
               "fact_coverage": 0.0, "dose_coverage": 0.0, "citation_validity": 0.0,
               "wall_ms": 10.0, "operations": {}}
        out = StringIO()
        with patch.object(Command, "_generation",
                          return_value=SimpleNamespace(pk="gen-phase-c")), \
                patch.object(Command, "_run_case", return_value=row):
            call_command("evaluate_smart_search", case=["topic-enuresis-treatment"],
                         mode="legacy", no_gate=True, stdout=out)
        self.assertIn("GATE OK", out.getvalue())
