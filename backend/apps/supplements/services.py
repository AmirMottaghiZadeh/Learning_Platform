"""Read the supplement and herbal monographs from the app's database.

The rows come from `manage.py import_supplements` (or `import_supplements_db`
on a server without the pipeline snapshot); nothing here writes. Every
function takes the store name ("supplement" or "herbal"), which is the
`material_label` the pipeline attached to each ingredient.
"""

import json

from django.db.models import Count, Q

from .categories import HERBAL_CATEGORIES, SUPPLEMENT_CATEGORIES
from .models import Ingredient, MonographSection, ProductIngredient, SECTION_KEYS


STORES = ("supplement", "herbal")
CATEGORY_TITLES = {
    "supplement": {key: (fa, en) for key, fa, en in SUPPLEMENT_CATEGORIES},
    "herbal": {key: (fa, en) for key, fa, en in HERBAL_CATEGORIES},
}

# (key, Persian title, English title), in reading order.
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
_SECTION_ORDER = {key: n for n, (key, _, _) in enumerate(SECTIONS)}
_SECTION_TITLES = {key: (fa, en) for key, fa, en in SECTIONS}

# How many monographs a list returns.
LIST_LIMIT = 60


class UnknownStore(ValueError):
    pass


class StoreUnavailable(RuntimeError):
    pass


class MonographNotFound(LookupError):
    pass


def _check_store(store):
    if store not in STORES:
        raise UnknownStore(store)


def _check_loaded():
    """An empty table means the dataset was never imported here -- a 503 that
    says so, rather than two empty stores that look broken."""
    if not Ingredient.objects.exists():
        raise StoreUnavailable("the supplement dataset has not been imported")


def _aliases(text, limit=8):
    """The snapshot's aliases_json as a short list of other names."""
    try:
        names = json.loads(text or "[]")
    except ValueError:
        return []
    if not isinstance(names, list):
        return []
    return [str(name).strip() for name in names if str(name).strip()][:limit]


def _titles(store, key):
    """A shelf's (fa, en) title -- the raw key for anything outside the taxonomy."""
    return CATEGORY_TITLES[store].get(key, (key, key))


def _shelf_rows(store):
    return Ingredient.objects.filter(store=store)


def categories(store):
    """Every shelf in a store, with the number of monographs on it."""
    _check_store(store)
    _check_loaded()
    counts = dict(_shelf_rows(store).values("shelf").annotate(n=Count("id")).values_list("shelf", "n"))

    ordered = [key for key, _, _ in (SUPPLEMENT_CATEGORIES if store == "supplement" else HERBAL_CATEGORIES)]
    unknown = sorted(key for key in counts if key not in CATEGORY_TITLES[store])
    result = []
    for key in ordered + unknown:
        if not counts.get(key):
            continue
        title_fa, title_en = _titles(store, key)
        result.append({"key": key, "title_fa": title_fa, "title_en": title_en, "count": counts[key]})
    return result


def monographs(store, category=None, query=None, limit=LIST_LIMIT):
    """Monographs in a store, optionally narrowed to one shelf or a search."""
    _check_store(store)
    _check_loaded()
    rows = _shelf_rows(store)
    if category:
        rows = rows.filter(shelf=category)
    query = (query or "").strip()
    if query:
        rows = rows.filter(
            Q(name_fa__icontains=query) | Q(name_en__icontains=query) | Q(aliases__icontains=query)
        )
    rows = rows.order_by("name_fa", "name_en")[:limit]

    summaries = {
        section.monograph.ingredient.external_id: section
        for section in MonographSection.objects.filter(
            key="summary", monograph__ingredient__in=[row.pk for row in rows]
        ).select_related("monograph__ingredient")
    }
    return [_item(store, row, summaries.get(row.external_id)) for row in rows]


def _item(store, row, summary):
    title_fa, title_en = _titles(store, row.shelf)
    return {
        "id": row.external_id,
        "name_fa": row.name_fa or row.name_en,
        "name_en": row.name_en,
        "category": row.shelf,
        "category_title_fa": title_fa,
        "category_title_en": title_en,
        "summary": ((summary.text_fa or summary.text_en) if summary else ""),
    }


def monograph(store, ingredient_id, product_query=None):
    """One monograph: every non-empty section, and every product it is tagged
    to -- narrowed by `product_query` when the reader searches the list (a
    popular ingredient runs to hundreds, so the page never truncates: it
    returns them all and the search does the narrowing)."""
    _check_store(store)
    _check_loaded()
    row = _shelf_rows(store).filter(external_id=ingredient_id).first()
    if row is None:
        raise MonographNotFound(ingredient_id)
    monograph_row = getattr(row, "monograph", None)
    if monograph_row is None:
        raise MonographNotFound(ingredient_id)

    sections = sorted(monograph_row.sections.all(), key=lambda s: _SECTION_ORDER.get(s.key, len(SECTIONS)))
    sections_out = []
    for section in sections:
        if not ((section.text_fa or "").strip() or (section.text_en or "").strip()):
            continue
        title_fa, title_en = _SECTION_TITLES.get(section.key, (section.key, section.key))
        sections_out.append({
            "key": section.key,
            "title_fa": title_fa,
            "title_en": title_en,
            "text_fa": section.text_fa or "",
            "text_en": section.text_en or "",
        })

    tags = ProductIngredient.objects.filter(ingredient=row).select_related("product")
    product_count = tags.count()
    match = (product_query or "").strip()
    if match:
        tags = tags.filter(
            Q(product__name_fa__icontains=match)
            | Q(product__name_en__icontains=match)
            | Q(product__producer__icontains=match)
        )
    tags = tags.order_by("product__kind", "product__name_fa", "product__name_en")
    products = [
        {
            "kind": tag.product.kind,
            "irc_no": tag.product.irc_no,
            "name_fa": tag.product.name_fa or tag.product.name_en,
            "name_en": tag.product.name_en or tag.product.name_fa,
            "producer": tag.product.producer or "",
        }
        for tag in tags
    ]

    title_fa, title_en = _titles(store, row.shelf)
    return {
        "id": row.external_id,
        "name_fa": row.name_fa or row.name_en,
        "name_en": row.name_en,
        "category": row.shelf,
        "category_title_fa": title_fa,
        "category_title_en": title_en,
        "source": monograph_row.source_note or "",
        "aliases": _aliases(row.aliases),
        "sections": sections_out,
        # Every product, however many; `products` is the same list, or the
        # ones matching the page's product search.
        "product_count": product_count,
        "products": products,
    }
