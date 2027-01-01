"""Load the Iranian drug brands from the standalone SQLite file into Postgres.

The file is built outside this repo by `~/Documents/P_data/tools/export_iran_brands.py`
and copied to the server. Run on the backend server:

    python manage.py import_iran_brands --path=/path/to/iran_drug_brands.db

Idempotent: rows are upserted on `product_row`, so re-running after a newer
stock snapshot replaces the data it carries and never duplicates it.
"""

import sqlite3

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.drugs.models import IranDrugBrand

FIELDS = (
    "product_row", "code", "generic_name", "brand_name", "company",
    "ingredient_name", "ingredient_rxcui", "match_status", "stock",
    "shortage_universities", "supply_status", "source_date",
)
BATCH = 2000


class Command(BaseCommand):
    help = "Import Iranian drug brands (generic name, brand, supplier) from iran_drug_brands.db."

    def add_arguments(self, parser):
        parser.add_argument("--path", required=True, help="Path to iran_drug_brands.db on this server.")
        parser.add_argument("--dry-run", action="store_true", help="Report what would change, write nothing.")

    def handle(self, *args, **options):
        path = options["path"]
        try:
            source = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            source.row_factory = sqlite3.Row
            rows = source.execute(f"select {', '.join(FIELDS)} from iran_brands").fetchall()
        except sqlite3.Error as exc:
            raise CommandError(f"Cannot read {path}: {exc}") from exc

        if not rows:
            raise CommandError("iran_brands is empty; nothing to import.")

        models = []
        for row in rows:
            data = {field: ("" if row[field] is None else str(row[field])) for field in FIELDS}
            data["product_row"] = int(data["product_row"])
            models.append(IranDrugBrand(**data))

        if options["dry_run"]:
            self.stdout.write(f"Would upsert {len(models)} brands (dry run).")
            return

        with transaction.atomic():
            IranDrugBrand.objects.bulk_create(
                models, batch_size=BATCH,
                update_conflicts=True, unique_fields=["product_row"],
                update_fields=[f for f in FIELDS if f != "product_row"],
            )
        ingredients = (IranDrugBrand.objects.exclude(ingredient_name="")
                       .values("ingredient_name").distinct().count())
        self.stdout.write(self.style.SUCCESS(
            f"Imported {IranDrugBrand.objects.count()} brands across {ingredients} ingredients."
        ))
