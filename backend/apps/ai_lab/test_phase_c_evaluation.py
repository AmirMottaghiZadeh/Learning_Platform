"""Phase C tests: 100-case benchmark schema, deterministic metrics and regression gate."""
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from apps.ai_lab import phase_c
from apps.ai_lab.management.commands.evaluate_smart_search import Command
from apps.ai_lab.retrieval import Passage


def _passage(identifier, article, text, heading, *, path=None, target=True, content_hash="a" * 64):
    heading_path = tuple(path) if path is not None else (heading,)
    citation = ({"screen": "uptodateArticle",
                 "params": {"id": article, "sectionId": heading,
                            "searchAnchor": "anchor" + identifier,
                            "searchContentHash": content_hash}}
                if target else None)
    return Passage(
        identifier, article, "Reference title", heading, text, citation,
        content_hash, heading_path=heading_path, ordinal=1,
    )


class PhaseCBenchmarkDatasetTests(SimpleTestCase):
    def test_benchmark_has_100_cases_with_expected_facts_and_doses(self):
        data = phase_c.load_benchmark()
        cases = data["cases"]
        self.assertEqual(len(cases), 100)
        self.assertEqual(data.get("version"), "phase-c-2026-12-24-v1")
        answerable = [case for case in cases if case.get("expect") == "answerable"]
        self.assertGreaterEqual(len(answerable), 90)
        facts = [fact for case in cases for fact in (case.get("expected_facts") or [])]
        dose_cases = [case for case in cases if case.get("expected_doses")]
        self.assertGreaterEqual(len(facts), 100)
        self.assertGreaterEqual(len(dose_cases), 35)
        for case in answerable:
            self.assertTrue(case.get("expected_sources"))
            self.assertTrue(case.get("expected_facts"))
            for fact in case["expected_facts"]:
                self.assertIn("article_id", fact)
                self.assertIn("heading", fact)
                self.assertIn("terms", fact)
        for case in dose_cases:
            self.assertTrue(case.get("dose_required"))
            for dose in case["expected_doses"]:
                self.assertIsInstance(dose, str)
                self.assertTrue(dose.strip())

    def test_gate_config_loads_expected_sections(self):
        gates = phase_c.load_gates()
        self.assertIn("metrics", gates)
        self.assertIn("latency_ms", gates)
        self.assertIn("stage_p95_ms", gates["latency_ms"])
        self.assertGreater(gates["metrics"]["recall_at_5"]["min"], 0)


class PhaseCMetricTests(SimpleTestCase):
    def _case(self):
        return {
            "id": "c1", "expect": "answerable", "category": "adult_treatment",
            "question": "سؤال",
            "expected_sources": [{"article_id": "10", "headings": ["Initial therapy", "Dosing"]}],
            "expected_facts": [
                {"article_id": "10", "heading": "Initial therapy", "terms": ["initial"]},
                {"article_id": "10", "heading": "Dosing", "terms": []},
            ],
            "expected_doses": ["50 mg", "0.7 to 1.0 units/kg/day"],
        }

    def test_recall_facts_doses_citations_and_completeness(self):
        passages = [
            _passage("P1", "10", "We recommend 50 mg initial therapy.", "Initial therapy"),
            _passage("P2", "10", "0.7 to 1.0 units/kg/day subcutaneously.", "Dosing"),
        ]
        row = phase_c.evaluate_case(self._case(), passages)
        self.assertEqual(row["recall_at_1"], 1.0)
        self.assertEqual(row["recall_at_5"], 1.0)
        self.assertEqual(row["facts_covered"], 2)
        self.assertEqual(row["fact_coverage"], 1.0)
        self.assertEqual(row["doses_covered"], 2)
        self.assertEqual(row["dose_coverage"], 1.0)
        self.assertEqual(row["citation_validity"], 1.0)
        self.assertTrue(row["complete"])

    def test_missing_dose_and_unrelated_article_reduce_coverage(self):
        passages = [_passage("P1", "20", "Unrelated paragraph.", "Other")]
        row = phase_c.evaluate_case(self._case(), passages)
        self.assertEqual(row["recall_at_1"], 0.0)
        self.assertEqual(row["fact_coverage"], 0.0)
        self.assertEqual(row["dose_coverage"], 0.0)
        self.assertFalse(row["complete"])

    def test_invalid_citation_target_is_detected(self):
        good = _passage("P1", "10", "We recommend 50 mg initial therapy.", "Initial therapy")
        broken = _passage("P2", "10", "0.7 to 1.0 units/kg/day.", "Dosing", target=False)
        row = phase_c.evaluate_case(self._case(), [good, broken])
        self.assertEqual(row["citation_validity"], 0.5)
        self.assertFalse(row["complete"])

    def test_abstain_case_is_not_counted_as_answerable(self):
        case = {"id": "c2", "expect": "abstain", "question": "سؤال", "expected_sources": []}
        row = phase_c.evaluate_case(case, [])
        self.assertTrue(row["abstained"])
        self.assertNotIn("recall_at_5", row)


class PhaseCSummaryAndGateTests(SimpleTestCase):
    def _rows(self):
        return [
            {"id": "a", "expect": "answerable", "status": "complete", "complete": True,
             "recall_at_1": 1.0, "recall_at_5": 1.0, "recall_at_10": 1.0,
             "fact_coverage": 1.0, "dose_coverage": 1.0, "citation_validity": 1.0,
             "wall_ms": 100.0, "operations": {"hierarchy_scope": 10.0, "embedding": 50.0}},
            {"id": "b", "expect": "answerable", "status": "complete", "complete": False,
             "recall_at_1": 0.0, "recall_at_5": 0.5, "recall_at_10": 0.5,
             "fact_coverage": 0.5, "dose_coverage": 0.0, "citation_validity": 1.0,
             "wall_ms": 300.0, "operations": {"hierarchy_scope": 30.0, "embedding": 100.0}},
        ]

    def test_summary_aggregates_metrics_and_latency_percentiles(self):
        summary = phase_c.summarize(self._rows())
        self.assertEqual(summary["answerable"], 2)
        self.assertEqual(summary["completed"], 2)
        self.assertAlmostEqual(summary["recall_at_5"], 0.75, places=3)
        self.assertAlmostEqual(summary["fact_coverage"], 0.75, places=3)
        self.assertAlmostEqual(summary["dose_coverage"], 0.5, places=3)
        self.assertAlmostEqual(summary["completeness"], 0.5, places=3)
        self.assertEqual(summary["total_wall_p50_ms"], 200.0)
        self.assertEqual(summary["total_wall_p95_ms"], 290.0)
        self.assertEqual(summary["stage_p95_ms"]["hierarchy_scope"], 29.0)

    def test_gate_passes_good_summary_and_flags_minimum_latency_and_regression(self):
        gates = {
            "metrics": {"recall_at_5": {"min": 0.70}, "completeness": {"min": 0.50}},
            "latency_ms": {"total_wall_p95_ms": {"max": 60.0},
                           "stage_p95_ms": {"embedding": {"max": 40.0}}},
            "baseline_tolerance": {"recall_at_5": 0.03},
        }
        good = phase_c.summarize(self._rows())
        # This synthetic summary has p95=290ms and embedding p95=97.5ms; loosen first.
        loose = {**gates, "latency_ms": {"total_wall_p95_ms": {"max": 500.0},
                                         "stage_p95_ms": {"embedding": {"max": 200.0}}}}
        self.assertEqual(phase_c.evaluate_gate(good, loose), [])
        issues = phase_c.evaluate_gate(good, gates)
        types = {issue["type"] for issue in issues}
        self.assertIn("latency_above_budget", types)
        self.assertIn("stage_latency_above_budget", types)
        baseline = {"recall_at_5": 0.85}
        regressions = phase_c.evaluate_gate(good, loose, baseline=baseline)
        self.assertTrue(any(issue["type"] == "regression_vs_baseline"
                            and issue["metric"] == "recall_at_5" for issue in regressions))
        within = phase_c.evaluate_gate(good, loose, baseline={"recall_at_5": 0.77})
        self.assertEqual(within, [])

    def test_command_prints_summary_and_fails_gate(self):
        row = {"id": "topic-enuresis-treatment", "expect": "answerable", "status": "complete",
               "complete": False, "recall_at_1": 0.0, "recall_at_5": 0.0, "recall_at_10": 0.0,
               "fact_coverage": 0.0, "dose_coverage": 0.0, "citation_validity": 0.0,
               "wall_ms": 10.0, "operations": {}}
        out = StringIO()
        with patch.object(Command, "_generation",
                          return_value=SimpleNamespace(pk="gen-phase-c")), \
                patch.object(Command, "_run_case", return_value=row):
            call_command("evaluate_smart_search", case=["topic-enuresis-treatment"],
                         no_gate=True, stdout=out)
        text = out.getvalue()
        self.assertIn("GATE OK", text)
        self.assertIn("recall_at_5=0.0", text)
        out = StringIO()
        with patch.object(Command, "_generation",
                          return_value=SimpleNamespace(pk="gen-phase-c")), \
                patch.object(Command, "_run_case", return_value=row):
            with self.assertRaises(CommandError) as caught:
                call_command("evaluate_smart_search", case=["topic-enuresis-treatment"],
                             stdout=out)
        self.assertEqual(str(caught.exception), "REGRESSION_GATE_FAILED")
        self.assertIn("GATE FAILED", out.getvalue())
