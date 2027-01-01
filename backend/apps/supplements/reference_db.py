"""The supplement and herbal monographs as portable reference-data files (see
apps.core.reference_db), so a database without the pipeline snapshot -- the
production server -- can be loaded with exactly what `import_supplements`
wrote here.

Like the openfda profiles the data is split over parts of at most `max_bytes`
each (supplements.part01.db, supplements.part02.db ...). Every part is a
complete SQLite file with the same tables and the usual `meta`, plus the
export's id and the part's number and count: an import refuses an incomplete
set or parts of two different exports. The ingredients, monographs, products
and their tags travel in part 1; the monograph text fills the parts in order.

Rows are keyed by the snapshot's own ids, never by this database's primary
keys, so the same file loads into any database and a monograph keeps its
address.

Tables: ingredient, monograph, section, product, product_ingredient.
"""

import sqlite3
import uuid
from pathlib import Path

from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

from apps.core.reference_db import FORMAT, SCHEMA_VERSION, rows

from .models import Ingredient, Monograph, MonographSection, Product, ProductIngredient

DATASET = "supplements"
PART_GLOB = f"{DATASET}.part*.db"

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE ingredient (
    external_id INTEGER PRIMARY KEY, store TEXT NOT NULL, name_fa TEXT NOT NULL, name_en TEXT NOT NULL,
    category TEXT NOT NULL, shelf TEXT NOT NULL, aliases TEXT NOT NULL
);
CREATE TABLE monograph (external_id INTEGER PRIMARY KEY, source_note TEXT NOT NULL);
CREATE TABLE section (
    external_id INTEGER NOT NULL, key TEXT NOT NULL, text_fa TEXT NOT NULL, text_en TEXT NOT NULL,
    PRIMARY KEY (external_id, key)
);
CREATE TABLE product (
    kind TEXT NOT NULL, irc_no TEXT NOT NULL, name_fa TEXT NOT NULL, name_en TEXT NOT NULL,
    producer TEXT NOT NULL, PRIMARY KEY (kind, irc_no)
);
CREATE TABLE product_ingredient (
    kind TEXT NOT NULL, irc_no TEXT NOT NULL, external_id INTEGER NOT NULL,
    PRIMARY KEY (kind, irc_no, external_id)
);
"""


def part_name(number):
    return f"{DATASET}.part{number:02d}.db"


class _Parts:
    """Writes the parts one after another, each a `.partial` file until the
    whole export is done (see export)."""

    def __init__(self, out, max_bytes, export_id):
        self.out, self.max_bytes, self.export_id = out, max_bytes, export_id
        self.paths, self.counts, self.conn = [], [], None
        self.next()

    def next(self):
        if self.conn is not None:
            self.conn.commit()
            self.conn.close()
        path = self.out / (part_name(len(self.paths) + 1) + ".partial")
        path.unlink(missing_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA journal_mode = OFF")
        self.conn.execute("PRAGMA synchronous = OFF")
        self.conn.executescript(SCHEMA)
        self.paths.append(path)
        self.counts.append({table: 0 for table in ("ingredient", "monograph", "section", "product", "product_ingredient")})

    def size(self):
        page_count = self.conn.execute("PRAGMA page_count").fetchone()[0]
        return page_count * self.conn.execute("PRAGMA page_size").fetchone()[0]

    def close(self, exported_at):
        """Finishes every part's meta now that their number is known."""
        self.conn.commit()
        self.conn.close()
        for number, (path, counts) in enumerate(zip(self.paths, self.counts), start=1):
            conn = sqlite3.connect(path)
            meta = {
                "format": FORMAT,
                "schema_version": str(SCHEMA_VERSION),
                "dataset": DATASET,
                "exported_at": exported_at,
                "export_id": self.export_id,
                "part": str(number),
                "parts": str(len(self.paths)),
                **{f"count.{table}": str(n) for table, n in counts.items()},
            }
            conn.executemany("INSERT INTO meta VALUES (?, ?)", meta.items())
            conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
            conn.commit()
            conn.close()


def export(out, max_bytes, log=print):
    """Writes this database's monographs into parts of at most `max_bytes`
    in the directory `out`, replacing the parts of an earlier export there
    only once the new set is complete. Returns (paths, total row counts)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    parts = _Parts(out, max_bytes, uuid.uuid4().hex)
    try:
        conn, counts = parts.conn, parts.counts[0]

        conn.executemany(
            "INSERT INTO ingredient VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (i.external_id, i.store, i.name_fa or "", i.name_en or "", i.category or "", i.shelf or "", i.aliases or "")
                for i in Ingredient.objects.order_by("external_id")
            ],
        )
        counts["ingredient"] = Ingredient.objects.count()

        conn.executemany(
            "INSERT INTO monograph VALUES (?, ?)",
            [(m.ingredient.external_id, m.source_note or "") for m in Monograph.objects.select_related("ingredient")],
        )
        counts["monograph"] = Monograph.objects.count()

        conn.executemany(
            "INSERT INTO product VALUES (?, ?, ?, ?, ?)",
            [
                (p.kind, p.irc_no, p.name_fa or "", p.name_en or "", p.producer or "")
                for p in Product.objects.order_by("kind", "irc_no")
            ],
        )
        counts["product"] = Product.objects.count()

        links = [
            (tag.product.kind, tag.product.irc_no, tag.ingredient.external_id)
            for tag in ProductIngredient.objects.select_related("product", "ingredient").iterator(chunk_size=2000)
        ]
        conn.executemany("INSERT INTO product_ingredient VALUES (?, ?, ?)", links)
        counts["product_ingredient"] = len(links)

        sections = (
            MonographSection.objects.select_related("monograph__ingredient")
            .order_by("monograph__ingredient__external_id", "key")
            .only("key", "text_fa", "text_en", "monograph__ingredient__external_id")
        )
        for n, s in enumerate(sections.iterator(chunk_size=500), start=1):
            row = (s.monograph.ingredient.external_id, s.key, s.text_fa or "", s.text_en or "")
            # Room for the row (its text, generously counted) or a new part.
            needed = 2 * sum(len(str(v).encode()) for v in row) + 65536
            if n % 200 == 0:
                parts.conn.commit()
            if parts.counts[-1]["section"] and parts.size() + needed > parts.max_bytes:
                log(f"  part {len(parts.paths)}: {parts.size() / 1_000_000:.0f} MB")
                parts.next()
            parts.conn.execute("INSERT INTO section VALUES (?, ?, ?, ?)", row)
            parts.counts[-1]["section"] += 1
        parts.close(timezone.now().isoformat())
    except BaseException:
        if parts.conn is not None:
            try:
                parts.conn.close()
            except sqlite3.Error:
                pass
        for path in parts.paths:
            path.unlink(missing_ok=True)
        raise

    for old in out.glob(PART_GLOB):
        old.unlink()
    final = []
    for path in parts.paths:
        target = path.with_name(path.name[: -len(".partial")])
        path.replace(target)
        final.append(target)
    totals = {table: sum(c[table] for c in parts.counts) for table in parts.counts[0]}
    return final, totals


def open_parts(source):
    """Opens the parts of one export -- `source` is the directory holding
    them or a single part's path -- after checking that they are supplement
    parts of this format, all of one export, and that none is missing.
    Returns [(connection, meta)] in part order."""
    source = Path(source)
    paths = sorted(source.glob(PART_GLOB)) if source.is_dir() else [source]
    if not paths or not all(p.is_file() for p in paths):
        raise CommandError(f"No {PART_GLOB} files in {source}")
    opened = []
    for path in paths:
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        except sqlite3.DatabaseError as exc:
            raise CommandError(f"{path} is not a reference-data file ({exc}).") from exc
        if meta.get("format") != FORMAT or meta.get("dataset") != DATASET:
            raise CommandError(f"{path} is not a {DATASET} reference-data file.")
        if meta.get("schema_version") != str(SCHEMA_VERSION):
            raise CommandError(f"{path} is format version {meta.get('schema_version')}; this code reads {SCHEMA_VERSION}.")
        opened.append((conn, meta))
    ids = {meta["export_id"] for _, meta in opened}
    if len(ids) != 1:
        raise CommandError(f"{source} holds parts of {len(ids)} different exports; keep only one.")
    numbers = sorted(int(meta["part"]) for _, meta in opened)
    expected = int(opened[0][1]["parts"])
    if numbers != list(range(1, expected + 1)):
        missing = sorted(set(range(1, expected + 1)) - set(numbers))
        raise CommandError(f"This export has {expected} parts; missing: {', '.join(part_name(n) for n in missing)}.")
    return sorted(opened, key=lambda item: int(item[1]["part"]))


def _checked(conn, meta, table, sql):
    """The rows of `table`, after checking the part holds as many as it says."""
    expected = int(meta.get(f"count.{table}", "0"))
    found = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    if found != expected:
        raise CommandError(f"part {meta['part']}: {table} has {found} rows, its meta says {expected}.")
    return rows(conn, sql)


def load(parts, log=print):
    """Replaces this database's monographs with the parts' contents: the file
    is the whole dataset, so anything not in it is deleted -- unlike the
    formulary, nothing else (quiz questions, progress) hangs off these rows.
    One transaction: on any error nothing is written. Returns a summary."""
    summary = {}
    with transaction.atomic():
        ProductIngredient.objects.all().delete()
        Product.objects.all().delete()
        # Cascades to every monograph and section.
        Ingredient.objects.all().delete()

        ingredients = [
            Ingredient(
                external_id=row["external_id"],
                store=row["store"],
                name_fa=row["name_fa"],
                name_en=row["name_en"],
                category=row["category"],
                shelf=row["shelf"],
                aliases=row["aliases"],
            )
            for conn, meta in parts
            for row in _checked(conn, meta, "ingredient", "SELECT * FROM ingredient")
        ]
        Ingredient.objects.bulk_create(ingredients, batch_size=500)
        ingredient_pk = dict(Ingredient.objects.values_list("external_id", "pk"))
        summary["ingredient"] = len(ingredients)

        monographs = [
            Monograph(ingredient_id=ingredient_pk[row["external_id"]], source_note=row["source_note"])
            for conn, meta in parts
            for row in _checked(conn, meta, "monograph", "SELECT * FROM monograph")
        ]
        Monograph.objects.bulk_create(monographs, batch_size=500)
        monograph_pk = {
            external_id: pk
            for external_id, pk in Monograph.objects.values_list("ingredient__external_id", "pk")
        }
        summary["monograph"] = len(monographs)

        products = [
            Product(kind=row["kind"], irc_no=row["irc_no"], name_fa=row["name_fa"],
                    name_en=row["name_en"], producer=row["producer"])
            for conn, meta in parts
            for row in _checked(conn, meta, "product", "SELECT * FROM product")
        ]
        Product.objects.bulk_create(products, batch_size=500)
        product_pk = {(kind, irc): pk for kind, irc, pk in Product.objects.values_list("kind", "irc_no", "pk")}
        summary["product"] = len(products)

        links = []
        for conn, meta in parts:
            for row in _checked(conn, meta, "product_ingredient", "SELECT * FROM product_ingredient"):
                ingredient = ingredient_pk.get(row["external_id"])
                product = product_pk.get((row["kind"], row["irc_no"]))
                if ingredient is None or product is None:
                    log(f"  skipped tag {row['kind']}/{row['irc_no']}: its ingredient or product is not in the export")
                    continue
                links.append(ProductIngredient(product_id=product, ingredient_id=ingredient))
        ProductIngredient.objects.bulk_create(links, batch_size=1000)
        summary["product_ingredient"] = len(links)

        sections = []
        for conn, meta in parts:
            for row in _checked(conn, meta, "section", "SELECT * FROM section"):
                monograph = monograph_pk.get(row["external_id"])
                if monograph is None:
                    log(f"  skipped section {row['external_id']}/{row['key']}: no such monograph")
                    continue
                sections.append(MonographSection(
                    monograph_id=monograph, key=row["key"], text_fa=row["text_fa"], text_en=row["text_en"]
                ))
                if len(sections) >= 500:
                    MonographSection.objects.bulk_create(sections, batch_size=500)
                    sections = []
        if sections:
            MonographSection.objects.bulk_create(sections, batch_size=500)
        summary["section"] = MonographSection.objects.count()
    return summary
