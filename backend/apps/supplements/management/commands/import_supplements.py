"""Load the supplement and herbal monographs from the pipeline snapshot into
this database, the way ``import_openfda`` loads the drug profiles.

The upstream is the read-only SQLite file the supplements pipeline builds:
``supp_ingredient`` (one row per ingredient, labelled ``supplement``,
``herbal`` or ``other``), ``supp_monograph_fa`` (one Persian monograph per
ingredient, its text in ``<section>_fa`` / ``<section>_en`` columns) and
``supp_product`` / ``supp_product_ingredient`` (the Iranian products, each
tagged to the ingredients it contains).

Every ingredient that carries a monograph is imported, excipients included:
the snapshot has 98 of them (carrier oils, flavourings, the excipients
themselves) and they are monographs too, so nothing is dropped. They keep
their own store, "excipient", which the app's two shelves do not serve yet.
The herbal shelf is computed here from each monograph's stated uses
(categories.herbal_category) and stored, so a request never re-derives it.

Re-running replaces the whole dataset -- it is entirely derived from the
snapshot, and nothing else in the database refers to these rows.

    python manage.py import_supplements --dry-run
    python manage.py import_supplements
    python manage.py import_supplements --source ~/openfda/.../supplements_herbal.db
"""

import sqlite3
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.supplements.categories import herbal_category
from apps.supplements.models import Ingredient, Monograph, MonographSection, Product, ProductIngredient, SECTION_KEYS


class _DryRun(Exception):
    pass


def _clean(value):
    """Text as Postgres can hold it: a NUL byte is legal in SQLite and not in
    a Postgres text column, and the IFDA product list carries one."""
    return (value or "").replace("\x00", "")


def _text(row, column, strip=True):
    """A column's value, or "" when the snapshot predates that column."""
    if column not in row.keys():
        return ""
    value = _clean(row[column])
    return value.strip() if strip else value


def read_snapshot(conn, log=print, limit=0):
    """The snapshot's ingredients (with their monograph and products) as plain
    dicts, ready for `write`."""
    ingredients = conn.execute(
        """
        select i.id, i.name_en, i.name_fa, i.category, coalesce(i.aliases_json, '') as aliases,
               i.material_label
        from supp_ingredient i
        join supp_monograph_fa m on m.ingredient_id = i.id
        order by i.id
        """ + ("limit ?" if limit else ""),
        (limit,) if limit else (),
    ).fetchall()

    monographs, sections = {}, {}
    products = {}
    # A tag can repeat upstream (the same product listed twice for one
    # ingredient); the database keeps one row per product and ingredient.
    links = set()
    for row in ingredients:
        monograph = conn.execute(
            "select * from supp_monograph_fa where ingredient_id = ?", (row["id"],)
        ).fetchone()
        text = {key: (_text(monograph, f"{key}_fa", strip=False), _text(monograph, f"{key}_en", strip=False)) for key in SECTION_KEYS}
        sections[row["id"]] = {key: value for key, value in text.items() if any(part.strip() for part in value)}
        monographs[row["id"]] = _text(monograph, "source_note_fa")
        for product in conn.execute(
            """
            select p.kind, p.irc_no, p.fa_name, p.en_name, p.producer
            from supp_product_ingredient pi
            join supp_product p on p.kind = pi.kind and p.irc_no = pi.irc_no
            where pi.ingredient_id = ?
            """,
            (row["id"],),
        ):
            product = {key: _clean(value) if isinstance(value, str) else value for key, value in dict(product).items()}
            products[(product["kind"], product["irc_no"])] = product
            links.add((product["kind"], product["irc_no"], row["id"]))

    return {
        "ingredients": [{key: _clean(value) if isinstance(value, str) else value for key, value in dict(row).items()} for row in ingredients],
        "monographs": monographs,
        "sections": sections,
        "products": list(products.values()),
        "links": sorted(links),
    }


def _shelf(row, sections):
    """The shelf an ingredient is grouped under: the snapshot's own category
    for supplements, the monograph's stated uses for herbs."""
    if row["material_label"] == "herbal":
        uses_fa, uses_en = sections.get(row["id"], {}).get("uses", ("", ""))
        return herbal_category(uses_fa, uses_en)
    return row["category"] or ""


def write(data, log=print):
    """Replaces this database's monographs with the snapshot's, in one
    transaction. Returns the row counts written."""
    with transaction.atomic():
        ProductIngredient.objects.all().delete()
        Product.objects.all().delete()
        Ingredient.objects.all().delete()  # cascades to monographs and sections

        Ingredient.objects.bulk_create(
            [
                Ingredient(
                    external_id=row["id"],
                    store=row["material_label"] or "other",
                    name_fa=row["name_fa"] or "",
                    name_en=row["name_en"] or "",
                    category=row["category"] or "",
                    shelf=_shelf(row, data["sections"]),
                    aliases=row["aliases"] or "",
                )
                for row in data["ingredients"]
            ],
            batch_size=500,
        )
        ingredient_pk = dict(Ingredient.objects.values_list("external_id", "pk"))

        Monograph.objects.bulk_create(
            [
                Monograph(ingredient_id=ingredient_pk[external_id], source_note=source)
                for external_id, source in data["monographs"].items()
            ],
            batch_size=500,
        )
        monograph_pk = {
            external_id: pk for external_id, pk in Monograph.objects.values_list("ingredient__external_id", "pk")
        }

        sections = [
            MonographSection(monograph_id=monograph_pk[external_id], key=key, text_fa=text_fa, text_en=text_en)
            for external_id, texts in data["sections"].items()
            for key, (text_fa, text_en) in texts.items()
        ]
        MonographSection.objects.bulk_create(sections, batch_size=500)

        Product.objects.bulk_create(
            [
                Product(
                    kind=row["kind"],
                    irc_no=row["irc_no"],
                    name_fa=row["fa_name"] or "",
                    name_en=row["en_name"] or "",
                    producer=row["producer"] or "",
                )
                for row in data["products"]
            ],
            batch_size=500,
        )
        product_pk = {(kind, irc): pk for kind, irc, pk in Product.objects.values_list("kind", "irc_no", "pk")}

        links = [
            ProductIngredient(product_id=product_pk[(kind, irc)], ingredient_id=ingredient_pk[external_id])
            for kind, irc, external_id in data["links"]
            if (kind, irc) in product_pk and external_id in ingredient_pk
        ]
        ProductIngredient.objects.bulk_create(links, batch_size=1000)

    return {
        "ingredient": len(data["ingredients"]),
        "monograph": len(data["monographs"]),
        "section": len(sections),
        "product": len(data["products"]),
        "product_ingredient": len(links),
    }


class Command(BaseCommand):
    help = "Import supplement and herbal monographs from the pipeline snapshot SQLite DB."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            default=str(getattr(settings, "SUPPLEMENTS_DB_PATH", "") or ""),
            help="Path to the supplements snapshot (default: settings.SUPPLEMENTS_DB_PATH).",
        )
        parser.add_argument("--limit", type=int, default=0, help="Import at most this many ingredients (0 = all).")
        parser.add_argument("--dry-run", action="store_true", help="Read and report, but roll back all writes.")

    def handle(self, *args, **options):
        source = Path(options["source"]) if options["source"] else None
        if source is None or not source.is_file():
            raise CommandError(
                f"Snapshot not found: {source or '(no --source and SUPPLEMENTS_DB_PATH is empty)'}"
            )
        started = time.monotonic()
        conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            data = read_snapshot(conn, log=self.stdout.write, limit=options["limit"])
        finally:
            conn.close()
        self.stdout.write(
            f"{source.name}: {len(data['ingredients'])} ingredients, "
            f"{len(data['products'])} products, {len(data['links'])} tags"
        )
        try:
            with transaction.atomic():
                summary = write(data, log=self.stdout.write)
                if options["dry_run"]:
                    raise _DryRun
        except _DryRun:
            self._report(summary)
            self.stdout.write(self.style.WARNING("Dry run: everything above was rolled back."))
            return
        self._report(summary)
        self.stdout.write(self.style.SUCCESS(f"Done in {time.monotonic() - started:.0f}s."))

    def _report(self, summary):
        for table, count in summary.items():
            self.stdout.write(f"  {table}: {count}")
