"""Unit tests for the deterministic Persian layer; no snapshot or model call."""
import csv
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from apps.ai_lab import lexical, persian
from apps.uptodate import search_concepts


def write(directory, name, header, rows):
    with (Path(directory) / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


class TokensTests(SimpleTestCase):
    def test_persian_and_english_tokens_are_both_kept(self):
        self.assertEqual(lexical.tokens("دوز وارفارین Warfarin 5 mg"), ["دوز", "وارفارین", "warfarin", "mg"])


class PersianQueryTests(SimpleTestCase):
    ANALYSIS = {"available": True, "subjects": [{"fa": "وارفارین", "en": "warfarin"}],
                "english_terms": ["warfarin", "kidney", "dosing"], "query": "warfarin kidney dosing"}

    def test_a_recognized_entity_survives_planner_paraphrase(self):
        self.assertEqual(persian.augment("vitamin k antagonist dose", self.ANALYSIS),
                         "vitamin k antagonist dose warfarin")

    def test_a_persian_planner_query_is_replaced_by_canonical_terms(self):
        self.assertEqual(persian.augment("دوز وارفارین در کلیه", self.ANALYSIS),
                         "warfarin kidney dosing")

    def test_retrieval_question_keeps_persian_facts_and_adds_source_vocabulary(self):
        question = persian.retrieval_question("وارفارین در بارداری؟", self.ANALYSIS)
        self.assertTrue(question.startswith("وارفارین در بارداری؟"))
        self.assertIn("warfarin kidney dosing", question)


class CatalogLexiconTests(SimpleTestCase):
    """The CSV lexicon must resolve through the live catalog without files on disk."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        write(self.directory.name, "concepts_fa.csv", ["fa", "en", "kind", "status", "note"], [
            ["استامینوفن", "acetaminophen", "drug", "proposed", ""],
            ["پره‌اکلامپسی", "preeclampsia", "condition", "proposed", ""],
        ])
        write(self.directory.name, "drugs_fa.csv", ["fa", "en", "key", "article_id", "method", "status"], [
            ["کومادین", "warfarin", "c:303", "", "generated", "proposed"],
        ])
        write(self.directory.name, "terms.csv", ["key", "role", "forms", "status", "note"], [
            ["pregnancy", "context", "بارداری|pregnancy", "proposed", ""],
        ])
        (Path(self.directory.name) / "common_fa.txt").write_text("", encoding="utf-8")

    def tearDown(self):
        self.directory.cleanup()

    def lexicon(self):
        queries = [("acetaminophen", "101", 100), ("preeclampsia", "202", 90),
                   ("warfarin", "303", 80), ("aspirin", "404", 70)]
        topics = {identifier: ["", "", "", ""] for _, identifier, _ in queries}
        return search_concepts.ConceptLexicon.from_catalog(
            queries, topics, {"acetaminophen", "warfarin", "aspirin"}, directory=self.directory.name)

    def test_persian_forms_resolve_to_english_concepts(self):
        lexicon = self.lexicon()
        tagging = lexicon.tag("استامینوفن در بارداری")
        keys = [span.entries[0].key for span in tagging.spans]
        self.assertIn("c:101", keys)
        self.assertIn("context:pregnancy", keys)

    def test_iranian_brand_resolves_to_its_generic(self):
        lexicon = self.lexicon()
        tagging = lexicon.tag("کومادین با آسپرین")
        self.assertEqual(tagging.spans[0].entries[0].key, "c:303")

    def test_shorthand_is_stripped_from_the_canonical_label(self):
        lexicon = search_concepts.ConceptLexicon.from_catalog(
            [("pe preeclampsia", "202", 100), ("preeclampsia", "202", 60)],
            {"202": ["", "", "", ""]}, set(), directory=self.directory.name)
        self.assertEqual(lexicon.concepts["202"].label, "preeclampsia")
