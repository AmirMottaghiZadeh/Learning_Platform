"""The supplement and herbal endpoints read the app's own tables, filled by
`import_supplements` from the pipeline snapshot. These tests build the tables
directly; the command tests at the end build a small snapshot file and run the
whole import -> export -> import path over it.
"""

import sqlite3
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import services
from .models import Ingredient, Monograph, MonographSection, Product, ProductIngredient

SNAPSHOT_SCHEMA = """
create table supp_ingredient (
    id integer primary key, name_en text, name_fa text, category text, aliases_json text,
    is_excipient integer default 0, material_label text
);
create table supp_monograph_fa (
    ingredient_id integer primary key, name_en text, name_fa text,
    summary_fa text, summary_en text, uses_fa text, uses_en text,
    dosage_fa text, dosage_en text, warnings_fa text, warnings_en text, source_note_fa text
);
create table supp_product (
    kind text, irc_no text, fa_name text, en_name text, producer text,
    primary key (kind, irc_no)
);
create table supp_product_ingredient (ingredient_id integer, kind text, irc_no text);
"""

SNAPSHOT_ROWS = {
    "supp_ingredient": [
        (1, "Vitamin A", "ویتامین A", "vitamin", '["retinol"]', 0, "supplement"),
        (2, "Zinc", "روی", "mineral", "", 0, "supplement"),
        (3, "Flavourings", "طعم‌دهنده‌ها", "flavor", "", 1, "excipient"),
        (4, "Ginger", "زنجبیل", "botanical", "", 0, "herbal"),
        (5, "Ginkgo", "ژینکو", "botanical", "", 0, "herbal"),
        # Labelled "other", and the snapshot gives it no monograph: not imported.
        (6, "Marketing Term", "واژه بازاریابی", "other", "", 1, "other"),
    ],
    "supp_monograph_fa": [
        (1, "Vitamin A", "ویتامین A", "خلاصهٔ ویتامین آ", "", "کاربرد", "", "• بزرگسالان: ۹۰۰ میکروگرم", "Adults: 900 mcg", "• هشدار", "", "NIH ODS"),
        (2, "Zinc", "روی", "خلاصهٔ روی", "", "", "", "", "", "", "", "NIH ODS"),
        (3, "Flavourings", "طعم‌دهنده‌ها", "", "", "", "", "", "", "", "", ""),
        (4, "Ginger", "زنجبیل", "خلاصهٔ زنجبیل", "", "• تهوع بارداری — شواهد متوسط.", "", "• ۱ گرم در روز", "", "", "", "EMA/HMPC"),
        (5, "Ginkgo", "ژینکو", "خلاصهٔ ژینکو", "", "• بهبود حافظه و خواب.", "", "", "", "", "", "EMA/HMPC"),
    ],
    "supp_product": [
        ("supplement", "IRC-1", "درای ویتامین آ", "DRY VITAMIN A", "BASF"),
        ("supplement", "IRC-2", "کپسول مولتی‌ویتامین", "MULTIVITAMIN CAPSULE", "Daru"),
        ("herbal", "IRC-3", "کپسول زنجبیل", "GINGER CAPSULE", "Gol"),
    ],
    "supp_product_ingredient": [
        (1, "supplement", "IRC-1"),
        (1, "supplement", "IRC-2"),
        (4, "herbal", "IRC-3"),
    ],
}


def build_snapshot(path):
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SNAPSHOT_SCHEMA)
        for table, rows in SNAPSHOT_ROWS.items():
            placeholders = ", ".join("?" for _ in rows[0])
            conn.executemany(f"insert into {table} values ({placeholders})", rows)
        conn.commit()
    finally:
        conn.close()


def _ingredient(external_id, store, name_fa, name_en, shelf, category="", aliases="", source="", sections=None):
    ingredient = Ingredient.objects.create(
        external_id=external_id, store=store, name_fa=name_fa, name_en=name_en,
        shelf=shelf, category=category or shelf, aliases=aliases,
    )
    monograph = Monograph.objects.create(ingredient=ingredient, source_note=source)
    for key, (text_fa, text_en) in (sections or {}).items():
        MonographSection.objects.create(monograph=monograph, key=key, text_fa=text_fa, text_en=text_en)
    return ingredient


def _product(kind, irc_no, name_fa, name_en, producer, *ingredients):
    product = Product.objects.create(kind=kind, irc_no=irc_no, name_fa=name_fa, name_en=name_en, producer=producer)
    for ingredient in ingredients:
        ProductIngredient.objects.create(product=product, ingredient=ingredient)
    return product


class FixtureMixin:
    def setUp(self):
        vitamin = _ingredient(
            1, "supplement", "ویتامین A", "Vitamin A", "vitamin", category="vitamin",
            aliases='["retinol"]', source="NIH ODS",
            sections={"summary": ("خلاصهٔ ویتامین آ", ""), "uses": ("کاربرد", ""), "dosage": ("• دوز", "Adults: 900 mcg")},
        )
        zinc = _ingredient(2, "supplement", "روی", "Zinc", "mineral", sections={"summary": ("خلاصهٔ روی", "")})
        ginger = _ingredient(
            4, "herbal", "زنجبیل", "Ginger", "digestive", category="botanical",
            sections={"summary": ("خلاصهٔ زنجبیل", ""), "uses": ("• تهوع", ""), "dosage": ("• ۱ گرم", "")},
        )
        ginkgo = _ingredient(5, "herbal", "ژینکو", "Ginkgo", "calm", category="botanical", sections={"uses": ("• خواب", "")})
        _product("supplement", "IRC-1", "درای ویتامین آ", "DRY VITAMIN A", "BASF", vitamin)
        _product("supplement", "IRC-2", "کپسول مولتی‌ویتامین", "MULTIVITAMIN CAPSULE", "Daru", vitamin)
        _product("herbal", "IRC-3", "کپسول زنجبیل", "GINGER CAPSULE", "Gol", ginger)
        self.vitamin, self.zinc, self.ginger, self.ginkgo = vitamin, zinc, ginger, ginkgo


class StoreServiceTests(FixtureMixin, TestCase):
    def test_a_supplement_shelf_counts_only_its_own_monographs(self):
        shelves = services.categories("supplement")
        self.assertEqual([(s["key"], s["count"]) for s in shelves], [("vitamin", 1), ("mineral", 1)])
        self.assertEqual(shelves[0]["title_fa"], "ویتامین‌ها")

    def test_herbal_shelves_are_the_stored_ones(self):
        shelves = {s["key"]: s["count"] for s in services.categories("herbal")}
        self.assertEqual(shelves, {"digestive": 1, "calm": 1})

    def test_search_matches_persian_english_and_aliases(self):
        self.assertEqual([i["id"] for i in services.monographs("supplement", query="ویتامین")], [1])
        self.assertEqual([i["id"] for i in services.monographs("supplement", query="zinc")], [2])
        self.assertEqual([i["id"] for i in services.monographs("supplement", query="retinol")], [1])

    def test_a_category_narrows_the_list(self):
        self.assertEqual([i["id"] for i in services.monographs("supplement", category="mineral")], [2])

    def test_a_monograph_carries_its_sections_in_reading_order_and_its_products(self):
        monograph = services.monograph("supplement", 1)
        self.assertEqual([s["key"] for s in monograph["sections"]], ["summary", "uses", "dosage"])
        self.assertEqual(monograph["category_title_fa"], "ویتامین‌ها")
        self.assertEqual(monograph["product_count"], 2)
        self.assertEqual(len(monograph["products"]), 2)
        self.assertEqual(monograph["source"], "NIH ODS")

    def test_every_product_is_returned_not_the_first_page(self):
        many = [
            _product("supplement", f"IRC-{n}", f"محصول {n}", f"PRODUCT {n}", f"Company {n % 7}", self.vitamin)
            for n in range(100, 160)
        ]
        monograph = services.monograph("supplement", 1)
        self.assertEqual(monograph["product_count"], 62)
        self.assertEqual(len(monograph["products"]), 62)
        self.assertIn("IRC-159", {p["irc_no"] for p in monograph["products"]})
        self.assertTrue(all(product.kind == "supplement" for product in many))

    def test_the_product_list_can_be_searched_by_name_or_company(self):
        by_name = services.monograph("supplement", 1, product_query="multivitamin")
        self.assertEqual([p["irc_no"] for p in by_name["products"]], ["IRC-2"])
        # The count stays the whole list; only the returned rows narrow.
        self.assertEqual(by_name["product_count"], 2)
        by_company = services.monograph("supplement", 1, product_query="BASF")
        self.assertEqual([p["irc_no"] for p in by_company["products"]], ["IRC-1"])
        by_persian = services.monograph("supplement", 1, product_query="مولتی")
        self.assertEqual([p["irc_no"] for p in by_persian["products"]], ["IRC-2"])

    def test_a_monograph_from_the_other_store_is_not_found(self):
        with self.assertRaises(services.MonographNotFound):
            services.monograph("herbal", 1)

    def test_an_unknown_store_is_rejected(self):
        with self.assertRaises(services.UnknownStore):
            services.categories("pharmacy")

    def test_an_empty_database_is_unavailable_not_an_empty_store(self):
        Ingredient.objects.all().delete()
        with self.assertRaises(services.StoreUnavailable):
            services.categories("supplement")


class StoreViewTests(FixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(get_user_model().objects.create_user(username="supp", password="x"))

    def test_categories_requires_a_store(self):
        self.assertEqual(self.client.get("/api/v1/supplements/categories/").status_code, 400)

    def test_categories_returns_the_shelves(self):
        response = self.client.get("/api/v1/supplements/categories/", {"store": "herbal"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual({c["key"] for c in response.data["categories"]}, {"digestive", "calm"})

    def test_monographs_accepts_a_search(self):
        response = self.client.get("/api/v1/supplements/monographs/", {"store": "herbal", "q": "زنجبیل"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([i["id"] for i in response.data["items"]], [4])

    def test_monograph_returns_the_sections(self):
        response = self.client.get("/api/v1/supplements/monographs/4/", {"store": "herbal"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name_fa"], "زنجبیل")
        self.assertEqual(response.data["product_count"], 1)

    def test_unknown_monograph_is_404(self):
        response = self.client.get("/api/v1/supplements/monographs/999/", {"store": "supplement"})
        self.assertEqual(response.status_code, 404)

    def test_requires_authentication(self):
        response = APIClient().get("/api/v1/supplements/categories/", {"store": "supplement"})
        self.assertIn(response.status_code, (401, 403))

    def test_an_unimported_dataset_is_a_503_not_a_500(self):
        Ingredient.objects.all().delete()
        response = self.client.get("/api/v1/supplements/categories/", {"store": "supplement"})
        self.assertEqual(response.status_code, 503)


@override_settings(ROOT_URLCONF="apps.supplements.maintenance_urls")
class StoreLockedTests(TestCase):
    """SUPPLEMENTS_API_ENABLED=False serves the stable 503 envelope for both
    stores instead of importing their routes."""

    def test_all_store_routes_answer_503_when_switched_off(self):
        client = APIClient()
        for path in (
            "/supplements/categories/?store=supplement",
            "/supplements/monographs/?store=herbal",
            "/supplements/monographs/4/?store=herbal",
        ):
            response = client.get(path)
            self.assertEqual(response.status_code, 503, path)
            self.assertEqual(response.json()["code"], "FEATURE_NOT_AVAILABLE")


class ImportExportTests(TestCase):
    """The three commands, over a small snapshot: import -> export -> import."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._dir = tempfile.TemporaryDirectory()
        cls.snapshot = Path(cls._dir.name) / "supplements_herbal.db"
        build_snapshot(cls.snapshot)

    @classmethod
    def tearDownClass(cls):
        cls._dir.cleanup()
        super().tearDownClass()

    def test_import_reads_every_ingredient_that_has_a_monograph(self):
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        # 3 is an excipient, and excipients carry monographs too -- imported.
        self.assertEqual(sorted(Ingredient.objects.values_list("external_id", flat=True)), [1, 2, 3, 4, 5])
        # 6 has no monograph row: there is nothing to show for it.
        self.assertFalse(Ingredient.objects.filter(external_id=6).exists())
        self.assertEqual(Ingredient.objects.get(external_id=3).store, "excipient")
        self.assertEqual(Product.objects.count(), 3)
        self.assertEqual(ProductIngredient.objects.count(), 3)
        # 1: summary, uses, dosage (fa+en), warnings -- 2: summary -- 4: summary, uses, dosage -- 5: uses
        self.assertEqual(MonographSection.objects.count(), 10)

    def test_an_excipient_monograph_is_imported_but_not_on_either_shelf(self):
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        self.assertTrue(Ingredient.objects.filter(external_id=3).exists())
        ids = [i["id"] for i in services.monographs("supplement")] + [i["id"] for i in services.monographs("herbal")]
        self.assertNotIn(3, ids)

    def test_import_computes_the_herbal_shelf_from_the_stated_uses(self):
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        self.assertEqual(Ingredient.objects.get(external_id=4).shelf, "digestive")
        self.assertEqual(Ingredient.objects.get(external_id=5).shelf, "calm")

    def test_import_keeps_the_snapshot_id_as_the_address(self):
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        self.assertEqual([i["id"] for i in services.monographs("herbal")], [4, 5])

    def test_a_dry_run_writes_nothing(self):
        call_command("import_supplements", source=str(self.snapshot), dry_run=True, verbosity=0)
        self.assertEqual(Ingredient.objects.count(), 0)

    def test_re_running_replaces_rather_than_duplicates(self):
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        self.assertEqual(Ingredient.objects.count(), 5)
        self.assertEqual(Product.objects.count(), 3)

    def test_a_missing_snapshot_is_a_command_error(self):
        with self.assertRaises(Exception):
            call_command("import_supplements", source="/nonexistent/supplements.db", verbosity=0)

    def test_export_then_import_reproduces_the_same_dataset(self):
        call_command("import_supplements", source=str(self.snapshot), verbosity=0)
        before = {
            "ingredients": list(Ingredient.objects.order_by("external_id").values_list("external_id", "store", "shelf", "name_fa")),
            "sections": MonographSection.objects.count(),
            "products": Product.objects.count(),
            "tags": ProductIngredient.objects.count(),
        }
        out = Path(self._dir.name) / "parts"
        call_command("export_supplements_db", out=str(out), max_mb=5, verbosity=0)
        self.assertEqual([p.name for p in sorted(out.glob("supplements.part*.db"))], ["supplements.part01.db"])

        Ingredient.objects.all().delete()
        Product.objects.all().delete()
        self.assertEqual(Ingredient.objects.count(), 0)

        call_command("import_supplements_db", source=str(out), verbosity=0)
        self.assertEqual(
            list(Ingredient.objects.order_by("external_id").values_list("external_id", "store", "shelf", "name_fa")),
            before["ingredients"],
        )
        self.assertEqual(MonographSection.objects.count(), before["sections"])
        self.assertEqual(Product.objects.count(), before["products"])
        self.assertEqual(ProductIngredient.objects.count(), before["tags"])
        # The addresses survive the round trip, so the app's URLs still work.
        self.assertEqual(services.monograph("herbal", 4)["name_fa"], "زنجبیل")

    def test_import_db_refuses_a_file_meant_for_another_dataset(self):
        out = Path(self._dir.name) / "wrong"
        out.mkdir()
        conn = sqlite3.connect(out / "supplements.part01.db")
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.executemany("INSERT INTO meta VALUES (?, ?)", [
            ("format", "pharmenta-reference"), ("schema_version", "1"), ("dataset", "openfda"),
            ("export_id", "x"), ("part", "1"), ("parts", "1"),
        ])
        conn.commit()
        conn.close()
        with self.assertRaises(Exception):
            call_command("import_supplements_db", source=str(out), verbosity=0)
