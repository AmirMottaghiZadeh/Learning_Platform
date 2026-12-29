"""Iranian brand-name -> English generic resolution tests (no database)."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.ai_lab import brands, monographs, persian


def _mapping():
    return {
        "latin": {
            "cellcept": ["mycophenolate mofetil"],
            "pladic": ["metoclopramide"],
        },
        "skeletons": {
            "slspt": [("silsipt", "cellcept", "mycophenolate mofetil")],
            "pldk": [("pladik", "pladic", "metoclopramide")],
            "srtd": [("siritidi", "seretide", "salmeterol")],
        },
        "generics": {"cellcept": "mycophenolate mofetil"},
    }


class BrandBuildTests(SimpleTestCase):
    def test_brand_head_and_ingredient_cleanup(self):
        self.assertEqual(
            brands._brand_head("PLADIC   INJECTION PARENTERAL 5 mg/1mL 2 mL"), "PLADIC")
        self.assertEqual(
            brands._brand_head("CELLCEPT   TABLET ORAL 500 mg"), "CELLCEPT")
        self.assertEqual(brands._ingredient("METOPROLOL TARTRATE"), "metoprolol")
        self.assertEqual(brands._ingredient("MYCOPHENOLATE MOFETIL"), "mycophenolate mofetil")

    def test_build_indexes_latin_brand_and_persian_skeleton(self):
        rows = [
            ("PLADIC   INJECTION PARENTERAL 5 mg/1mL 2 mL",
             "METOCLOPRAMIDE (AS HYDROCHLORIDE) INJECTION PARENTERAL 5 mg/1mL 2 mL",
             "metoclopramide"),
            ("CELLCEPT   TABLET ORAL 500 mg",
             "MYCOPHENOLATE MOFETIL TABLET ORAL 500 mg", "mycophenolate mofetil"),
        ]
        chain = SimpleNamespace(
            exclude=lambda **kwargs: SimpleNamespace(
                values_list=lambda *args: SimpleNamespace(
                    iterator=lambda chunk_size=2000: iter(rows))))
        fake = SimpleNamespace(objects=chain)
        with patch("apps.drugs.models.IranDrugBrand", fake):
            mapping = brands._build()
        self.assertEqual(mapping["latin"]["cellcept"], ["mycophenolate mofetil"])
        self.assertEqual(mapping["latin"]["pladic"], ["metoclopramide"])
        self.assertIn("slspt", mapping["skeletons"])
        self.assertIn("pldk", mapping["skeletons"])


class BrandResolveTests(SimpleTestCase):
    def setUp(self):
        patcher = patch.object(brands, "_current", return_value=_mapping())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_latin_brand_in_question_resolves_to_generic(self):
        result = brands.resolve("What is the dose of Cellcept?")
        self.assertEqual([item["ingredient"] for item in result], ["mycophenolate mofetil"])
        self.assertTrue(result[0]["whole"] is False)

    def test_persian_brand_spelling_and_whole_question(self):
        result = brands.resolve("سل سپت")
        self.assertEqual([item["ingredient"] for item in result], ["mycophenolate mofetil"])
        self.assertTrue(result[0]["whole"])

        in_question = brands.resolve("دوز سل سپت در پیوند کلیه")
        self.assertEqual([item["ingredient"] for item in in_question], ["mycophenolate mofetil"])

    def test_brand_window_is_not_blocked_by_a_lexicon_word_inside_it(self):
        # «سل» alone can be tagged as tuberculosis; the full brand «سل سپت»
        # must still resolve to Cellcept.
        result = brands.resolve("دوز سل سپت", ignore=["دوز", "سل"])
        self.assertEqual([item["ingredient"] for item in result], ["mycophenolate mofetil"])

    def test_common_persian_words_are_not_brands(self):
        self.assertEqual(brands.resolve("درمان فشار خون"), [])

    def test_english_terms_and_bare_name_use_the_resolver(self):
        self.assertEqual(persian.english_terms("Cellcept"), ["mycophenolate mofetil"])
        self.assertEqual(monographs.bare_name("Cellcept"), "mycophenolate mofetil")
        self.assertEqual(monographs.bare_name("سل سپت"), "mycophenolate mofetil")
