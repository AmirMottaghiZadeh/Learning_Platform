import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from apps.ai_lab import evaluation
from apps.ai_lab.management.commands.evaluate_retrieval_recall import (
    load_cases,
    recall_at,
    reciprocal_rank,
)


class RecallMetricTests(SimpleTestCase):
    def test_recall_counts_every_expected_article_in_the_ranking(self):
        self.assertEqual(recall_at(["1", "2"], ["1", "3"]), 0.5)
        self.assertEqual(recall_at(["1", "2"], ["2", "1"]), 1.0)
        self.assertEqual(recall_at(["1"], []), 0.0)
        self.assertIsNone(recall_at([], ["1"]))

    def test_reciprocal_rank_uses_the_first_expected_position(self):
        self.assertEqual(reciprocal_rank({"2"}, ["1", "2"]), 0.5)
        self.assertEqual(reciprocal_rank({"3"}, ["1", "2"]), 0.0)
        self.assertEqual(reciprocal_rank({"1"}, ["1"]), 1.0)

    def test_a_csv_dataset_is_loaded_with_its_expected_articles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.csv"
            path.write_text('id,question,article_ids\nc1,"سؤال فارسی","1|2"\n', encoding="utf-8")
            self.assertEqual(load_cases(path), [{"id": "c1", "question": "سؤال فارسی", "expected": ["1", "2"]}])

    def test_the_benchmark_cases_are_a_usable_recall_suite(self):
        cases = load_cases(evaluation.DEFAULT_DATASET)
        self.assertGreaterEqual(len(cases), 50)
        self.assertTrue(all(case["expected"] for case in cases))
