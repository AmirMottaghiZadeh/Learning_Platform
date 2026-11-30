import sqlite3
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.drugs.models import Ingredient, IranDrugBrand


class IranBrandTests(TestCase):
    """The imported IFDA stock rows: search, per-drug lookup, display split."""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("u", "u@example.com", "x")
        cls.ingredient = Ingredient.objects.create(name="metoclopramide", rxcui="6915", slug="metoclopramide-6915")
        rows = [
            ("DEMETIC   INJECTION PARENTERAL 5 mg/1mL 2 mL",
             "METOCLOPRAMIDE (AS HYDROCHLORIDE) INJECTION PARENTERAL 5 mg/1mL 2 mL"),
            ("PLASIL TABLET ORAL 10 mg", "METOCLOPRAMIDE HYDROCHLORIDE TABLET ORAL 10 mg"),
        ]
        for row, (brand, generic) in enumerate(rows):
            IranDrugBrand.objects.create(
                product_row=row, brand_name=brand, generic_name=generic, company="داروسازی نمونه",
                ingredient_name="metoclopramide", ingredient_rxcui="6915", match_status="mapped",
            )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_search_matches_brand_generic_and_company(self):
        expected = {"DEMETIC": 1, "PLASIL": 1, "METOCLOPRAMIDE": 2, "داروسازی نمونه": 2}
        for term, count in expected.items():
            response = self.client.get("/api/drugs/brands/", {"search": term})
            self.assertEqual(response.status_code, 200, term)
            self.assertEqual(response.data["count"], count, term)

    def test_brand_is_split_from_its_form_for_display(self):
        response = self.client.get("/api/drugs/brands/", {"search": "DEMETIC"})
        first = response.data["results"][0]
        self.assertEqual(first["brand"], "DEMETIC")
        self.assertEqual(first["form"], "INJECTION PARENTERAL 5 mg/1mL 2 mL")

    def test_by_drug_returns_the_brands_of_that_ingredient(self):
        response = self.client.get(f"/api/drugs/brands/by-drug/{self.ingredient.slug}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        missing = self.client.get("/api/drugs/brands/by-drug/no-such-drug-1/")
        self.assertEqual(missing.data, [])

    def test_import_command_upserts_from_the_standalone_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "iran_drug_brands.db"
            source = sqlite3.connect(path)
            source.execute(
                "CREATE TABLE iran_brands (product_row INTEGER, code TEXT, generic_name TEXT, brand_name TEXT,"
                " company TEXT, ingredient_name TEXT, ingredient_rxcui TEXT, match_status TEXT, stock TEXT,"
                " shortage_universities TEXT, supply_status TEXT, source_date TEXT)")
            source.executemany(
                "INSERT INTO iran_brands VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [(0, "", "G", "DEMETIC NEW LABEL", "شرکت", "metoclopramide", "6915", "mapped", "", "", "", "1404/03/11"),
                 (9, "77", "G2", "NEW BRAND", "شرکت", "", "", "unmatched", "", "", "", "1404/03/11")])
            source.commit()
            source.close()
            call_command("import_iran_brands", path=str(path), stdout=StringIO())
        self.assertEqual(IranDrugBrand.objects.count(), 3)
        self.assertEqual(IranDrugBrand.objects.get(product_row=0).brand_name, "DEMETIC NEW LABEL")

    def test_command_rejects_a_missing_file(self):
        with self.assertRaises(CommandError):
            call_command("import_iran_brands", path="/nonexistent/iran_drug_brands.db", stdout=StringIO())
