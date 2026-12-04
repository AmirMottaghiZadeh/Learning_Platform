"""Read-only access to the supplement and herbal snapshot.

The snapshot is a single SQLite file produced by the content pipeline; nothing
here writes to it. Every function takes the store name ("supplement" or
"herbal"), which is the ``material_label`` the pipeline attached to each
ingredient.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

from .categories import HERBAL_CATEGORIES, SUPPLEMENT_CATEGORIES, herbal_category


STORES = ("supplement", "herbal")
CATEGORY_TITLES = {
    "supplement": {key: (fa, en) for key, fa, en in SUPPLEMENT_CATEGORIES},
    "herbal": {key: (fa, en) for key, fa, en in HERBAL_CATEGORIES},
}

# (key, field suffix, Persian title, English title)
SECTIONS = [
    ("summary", "خلاصه", "Summary"),
    ("identity", "شناسنامه", "Identity"),
    ("function", "عملکرد", "Function"),
    ("uses", "کاربردها", "Uses"),
    ("evidence", "شواهد", "Evidence"),
    ("dosage", "دوز مصرف", "Dosage"),
    ("forms", "اشکال موجود", "Forms"),
    ("sources", "منابع غذایی", "Food sources"),
    ("reference_intakes", "مقادیر مرجع", "Reference intakes"),
    ("deficiency", "کمبود", "Deficiency"),
    ("excess", "مصرف بیش از حد", "Excess"),
    ("warnings", "هشدارها", "Warnings"),
    ("contraindications", "موارد منع مصرف", "Contraindications"),
    ("adverse", "عوارض", "Adverse effects"),
    ("interactions", "تداخل‌ها", "Interactions"),
    ("pregnancy", "بارداری و شیردهی", "Pregnancy and lactation"),
]


class UnknownStore(ValueError):
    pass


class StoreUnavailable(RuntimeError):
    pass


class MonographNotFound(LookupError):
    pass


def _path():
    path = Path(settings.SUPPLEMENTS_DB_PATH)
    if not path.exists():
        raise StoreUnavailable(f"supplement snapshot not found: {path}")
    return path


@contextmanager
def _connect():
    conn = sqlite3.connect(f"file:{_path()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _check_store(store):
    if store not in STORES:
        raise UnknownStore(store)


def _rows(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


def _base_rows(conn, store):
    return _rows(
        conn,
        """
        select i.id, i.name_en, i.name_fa, i.category, coalesce(i.aliases_json, '') as aliases,
               coalesce(m.summary_fa, '') as summary_fa, coalesce(m.summary_en, '') as summary_en,
               coalesce(m.uses_fa, '') as uses_fa, coalesce(m.uses_en, '') as uses_en
        from supp_ingredient i
        join supp_monograph_fa m on m.ingredient_id = i.id
        where i.is_excipient = 0 and i.material_label = ?
        order by i.name_fa is null, i.name_fa, i.name_en
        """,
        (store,),
    )


def _shelf(store, row):
    return herbal_category(row["uses_fa"], row["uses_en"]) if store == "herbal" else row["category"]


def _titles(store, key):
    """A shelf's (fa, en) title -- the raw key for anything outside the taxonomy."""
    return CATEGORY_TITLES[store].get(key, (key, key))


def categories(store):
    """Every shelf in a store, with the number of monographs on it."""
    _check_store(store)
    with _connect() as conn:
        rows = _base_rows(conn, store)
    counts = {}
    for row in rows:
        counts[_shelf(store, row)] = counts.get(_shelf(store, row), 0) + 1

    titles = CATEGORY_TITLES[store]
    ordered = [key for key, _, _ in (SUPPLEMENT_CATEGORIES if store == "supplement" else HERBAL_CATEGORIES)]
    unknown = sorted(key for key in counts if key not in titles)
    result = []
    for key in ordered + unknown:
        if not counts.get(key):
            continue
        title_fa, title_en = _titles(store, key)
        result.append({"key": key, "title_fa": title_fa, "title_en": title_en, "count": counts[key]})
    return result


def monographs(store, category=None, query=None, limit=60):
    """Monographs in a store, optionally narrowed to one shelf or a search."""
    _check_store(store)
    query = (query or "").strip().casefold()
    with _connect() as conn:
        rows = _base_rows(conn, store)

    items = []
    for row in rows:
        if category and _shelf(store, row) != category:
            continue
        if query and not _matches(row, query):
            continue
        items.append(_item(store, row))
        if len(items) >= limit:
            break
    return items


def _matches(row, query):
    haystacks = (row["name_fa"], row["name_en"], row["aliases"])
    return any(query in (value or "").casefold() for value in haystacks)


def _item(store, row):
    title_fa, title_en = _titles(store, _shelf(store, row))
    return {
        "id": row["id"],
        "name_fa": row["name_fa"] or row["name_en"],
        "name_en": row["name_en"],
        "category": _shelf(store, row),
        "category_title_fa": title_fa,
        "category_title_en": title_en,
        "summary": row["summary_fa"] or row["summary_en"] or "",
    }


def monograph(store, ingredient_id):
    """One monograph with every non-empty section and its mapped products."""
    _check_store(store)
    with _connect() as conn:
        row = conn.execute(
            """
            select i.id, i.name_en, i.name_fa, i.category, m.*
            from supp_ingredient i
            join supp_monograph_fa m on m.ingredient_id = i.id
            where i.is_excipient = 0 and i.material_label = ? and i.id = ?
            """,
            (store, ingredient_id),
        ).fetchone()
        if row is None:
            raise MonographNotFound(ingredient_id)
        total_products = conn.execute(
            "select count(*) from supp_product_ingredient where ingredient_id = ?",
            (ingredient_id,),
        ).fetchone()[0]
        products = _rows(
            conn,
            """
            select p.kind, p.irc_no, p.fa_name, p.en_name, p.producer
            from supp_product_ingredient pi
            join supp_product p on p.kind = pi.kind and p.irc_no = pi.irc_no
            where pi.ingredient_id = ?
            order by p.kind, p.fa_name, p.en_name
            limit 40
            """,
            (ingredient_id,),
        )

    sections = []
    for key, title_fa, title_en in SECTIONS:
        text_fa = (row[f"{key}_fa"] if f"{key}_fa" in row.keys() else "") or ""
        text_en = (row[f"{key}_en"] if f"{key}_en" in row.keys() else "") or ""
        if text_fa.strip() or text_en.strip():
            sections.append({
                "key": key,
                "title_fa": title_fa,
                "title_en": title_en,
                "text_fa": text_fa,
                "text_en": text_en,
            })

    shelf = _shelf(store, row)
    title_fa, title_en = _titles(store, shelf)
    return {
        "id": row["id"],
        "name_fa": row["name_fa"] or row["name_en"],
        "name_en": row["name_en"],
        "category": shelf,
        "category_title_fa": title_fa,
        "category_title_en": title_en,
        "source": row["source_note_fa"] or "",
        "sections": sections,
        "product_count": total_products,
        "products": [
            {
                "kind": product["kind"],
                "irc_no": product["irc_no"],
                "name_fa": product["fa_name"] or product["en_name"] or "",
                "name_en": product["en_name"] or product["fa_name"] or "",
                "producer": product["producer"] or "",
            }
            for product in products
        ],
    }
