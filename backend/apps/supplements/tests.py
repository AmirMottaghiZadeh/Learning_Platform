"""The supplement/herbal endpoints read a snapshot that lives outside the
project's database, so these tests build a throwaway snapshot with the same
shape (only the columns the services read) and point SUPPLEMENTS_DB_PATH at
it. Nothing here writes to it: the services open it read-only.
"""

import sqlite3
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import services

SCHEMA = """
create table supp_ingredient (
    id integer primary key,
    name_en text,
    name_fa text,
    category text,
    aliases_json text,
    is_excipient integer default 0,
    material_label text
);
create table supp_monograph_fa (
    ingredient_id integer primary key,
    name_en text,
    name_fa text,
    summary_fa text,
    summary_en text,
    uses_fa text,
    uses_en text,
    dosage_fa text,
    dosage_en text,
    warnings_fa text,
    warnings_en text,
    source_note_fa text
);
create table supp_product (
    kind text,
    irc_no text,
    fa_name text,
    en_name text,
    producer text,
    primary key (kind, irc_no)
);
create table supp_product_ingredient (
    ingredient_id integer,
    kind text,
    irc_no text
);
"""

ROWS = {
    "supp_ingredient": [
        (1, "Vitamin A", "ویتامین A", "vitamin", '["retinol"]', 0, "supplement"),
        (2, "Zinc", "روی", "mineral", "", 0, "supplement"),
        (3, "Flavourings", "طعم‌دهنده‌ها", "other", "", 1, "supplement"),
        (4, "Ginger", "زنجبیل", "botanical", "", 0, "herbal"),
        (5, "Ginkgo", "ژینکو", "botanical", "", 0, "herbal"),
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


def _build_snapshot(path):
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA)
        for table, rows in ROWS.items():
            placeholders = ", ".join("?" for _ in rows[0])
            conn.executemany(f"insert into {table} values ({placeholders})", rows)
        conn.commit()
    finally:
        conn.close()


class SnapshotTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._dir = tempfile.TemporaryDirectory()
        cls._path = Path(cls._dir.name) / "supplements_herbal.db"
        _build_snapshot(cls._path)
        cls._override = override_settings(SUPPLEMENTS_DB_PATH=str(cls._path))
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        cls._dir.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="supp", password="x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)


class StoreServiceTests(SnapshotTestCase):
    def test_a_supplement_shelf_counts_only_its_own_monographs(self):
        shelves = services.categories("supplement")
        self.assertEqual(
            [(s["key"], s["count"]) for s in shelves],
            [("vitamin", 1), ("mineral", 1)],
        )
        self.assertEqual(shelves[0]["title_fa"], "ویتامین‌ها")

    def test_excipients_are_not_monographs(self):
        ids = [item["id"] for item in services.monographs("supplement")]
        self.assertNotIn(3, ids)

    def test_herbal_shelves_come_from_the_monographs_own_uses(self):
        shelves = {s["key"]: s["count"] for s in services.categories("herbal")}
        # Ginger states nausea/digestion; ginkgo states sleep -- both on the
        # shelf their own uses name, not one shared "botanical" bucket.
        self.assertEqual(shelves, {"digestive": 1, "calm": 1})

    def test_search_matches_persian_english_and_aliases(self):
        self.assertEqual([i["id"] for i in services.monographs("supplement", query="ویتامین")], [1])
        self.assertEqual([i["id"] for i in services.monographs("supplement", query="zinc")], [2])
        self.assertEqual([i["id"] for i in services.monographs("supplement", query="retinol")], [1])

    def test_a_category_narrows_the_list(self):
        self.assertEqual([i["id"] for i in services.monographs("supplement", category="mineral")], [2])

    def test_a_monograph_carries_its_non_empty_sections_and_products(self):
        monograph = services.monograph("supplement", 1)
        keys = [s["key"] for s in monograph["sections"]]
        self.assertEqual(keys, ["summary", "uses", "dosage", "warnings"])
        self.assertEqual(monograph["category_title_fa"], "ویتامین‌ها")
        self.assertEqual(monograph["product_count"], 2)
        self.assertEqual(len(monograph["products"]), 2)
        self.assertEqual(monograph["source"], "NIH ODS")

    def test_a_monograph_from_the_other_store_is_not_found(self):
        with self.assertRaises(services.MonographNotFound):
            services.monograph("herbal", 1)

    def test_an_unknown_store_is_rejected(self):
        with self.assertRaises(services.UnknownStore):
            services.categories("pharmacy")


class StoreViewTests(SnapshotTestCase):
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
        anonymous = APIClient()
        response = anonymous.get("/api/v1/supplements/categories/", {"store": "supplement"})
        self.assertIn(response.status_code, (401, 403))

    def test_a_missing_snapshot_is_a_503_not_a_500(self):
        with override_settings(SUPPLEMENTS_DB_PATH="/nonexistent/supplements.db"):
            response = self.client.get("/api/v1/supplements/categories/", {"store": "supplement"})
        self.assertEqual(response.status_code, 503)
