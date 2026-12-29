"""Deterministic Iranian brand-name -> English generic resolver.

The app already ships the IFDA Iranian drug-brand catalogue (``IranDrugBrand``):
each row maps a brand (``brand_name``) to its generic/ingredient name
(``ingredient_name`` / ``ingredient_rxcui``). Smart search reads this table so a
question phrased with a brand (Latin "Cellcept" or Persian «سل‌سپت») is
retrieved against the generic drug's UpToDate monograph instead of the brand
string, which the reference index does not contain.

No model call and no network access: the mapping is built once from the table
and cached; the lexicon/transliteration skeleton from ``search_concepts`` is
reused for Persian spellings of Latin brand names.
"""
import re

from django.core.cache import caches
from apps.uptodate import search_concepts

CACHE_KEY = "ai-lab:brand-resolver:v1"
CACHE_TTL = 6 * 3600

# A brand_name cell carries the product form after the brand, separated by two
# spaces or a dosage-form noun: "PLADIC   INJECTION PARENTERAL 5 mg/1mL 2 mL".
_DOSAGE_FORM = re.compile(
    r"\s{2,}|\s+(?=TABLET|CAPSULE|INJECTION|SYRUP|CREAM|OINTMENT|DROPS|SOLUTION|"
    r"SUSPENSION|SPRAY|INHALER|GEL|SUPPOSITORY|POWDER|LOTION|PATCH|SHAMPOO|"
    r"SACHET|AMPOULE|VIAL|FILM|GRANULE|ELIXIR|EMULSION|PASTE|PESSARY|WAFER)",
    re.I,
)
_PAREN = re.compile(r"\s*\([^)]*\)")
_SALT_WORDS = frozenset({
    "sodium", "potassium", "calcium", "magnesium", "hydrochloride", "hcl", "sulfate",
    "sulphate", "acetate", "maleate", "citrate", "phosphate", "bromide", "chloride",
    "mesylate", "tartrate", "succinate", "fumarate", "besylate", "hydrobromide",
    "monohydrate", "dihydrate", "anhydrous", "usp",
})
_MIN_PERSIAN_LETTERS = 4
_SIMILARITY_FLOOR = 0.85
_SINGLE_CANDIDATE_FLOOR = 0.50
# Common Persian question words are not drug names even if a consonant skeleton
# happens to collide with a Latin brand. The lexicon additionally contributes
# every word it already consumed.
_COMMON_FA = frozenset({
    "چیست", "کدام", "چگونه", "چطور", "آیا", "برای", "باره", "مورد", "لطفا", "لطفاً",
    "سلام", "کمک", "بگیرم", "بخورم", "کنم", "شود", "میشود", "دارد", "هست", "بود",
    "بهترین", "بهتر", "اولین", "آخرین", "جدید", "مهم", "مقدار", "زمان", "مدت",
})


def _brand_head(value):
    """The brand token(s) without the product form and strength."""
    text = _PAREN.sub("", str(value or "")).strip()
    if not text:
        return ""
    return " ".join(_DOSAGE_FORM.split(text, maxsplit=1)[0].split())


def _ingredient(value):
    text = " ".join(str(value or "").strip().lower().split())
    if not text:
        return ""
    # "metoprolol tartrate" -> "metoprolol"; keep multi-word distinct names.
    words = text.split()
    if len(words) > 1:
        trimmed = [word for word in words if word not in _SALT_WORDS]
        if trimmed:
            text = " ".join(trimmed)
    return text


def _build():
    from apps.drugs.models import IranDrugBrand

    latin, skeletons, generics = {}, {}, {}
    rows = (IranDrugBrand.objects.exclude(ingredient_name="")
            .values_list("brand_name", "generic_name", "ingredient_name"))
    for brand_name, generic_name, ingredient_name in rows.iterator(chunk_size=2000):
        ingredient = _ingredient(ingredient_name)
        if not ingredient:
            continue
        head = _brand_head(brand_name)
        generic_head = _brand_head(generic_name)
        for candidate in (head, generic_head):
            normalized = search_concepts.normalize(candidate)
            if len(normalized) >= 3:
                latin.setdefault(normalized, set()).add(ingredient)
                generics.setdefault(normalized, ingredient)
        if head:
            # Persian speakers transliterate the Latin brand name: index its
            # consonant skeleton for unknown Persian words in a question.
            tokens = search_concepts.normalize(head).split()
            if len(tokens) == 1 and len(tokens[0]) >= 3:
                letters = search_concepts.letters_en(tokens[0])
                skeleton = search_concepts.consonants(letters)
                if skeleton:
                    skeletons.setdefault(skeleton, []).append(
                        (letters, tokens[0], ingredient))
    for key, values in skeletons.items():
        skeletons[key] = sorted(set(values))
    return {
        "latin": {key: sorted(values) for key, values in latin.items()},
        "skeletons": skeletons,
        "generics": generics,
    }


def _mapping():
    try:
        cached = caches["ai_lab"].get(CACHE_KEY)
        if isinstance(cached, dict) and "latin" in cached and "skeletons" in cached:
            return cached
    except Exception:
        cached = None
    try:
        value = _build()
    except Exception:
        # A missing table/migration must degrade to lexicon-only search.
        return {"latin": {}, "skeletons": {}, "generics": {}}
    try:
        caches["ai_lab"].set(CACHE_KEY, value, CACHE_TTL)
    except Exception:
        pass
    return value


def clear_cache():
    try:
        caches["ai_lab"].delete(CACHE_KEY)
    except Exception:
        pass


def _current():
    """The shared cached mapping; a missing table degrades to an empty map."""
    return _mapping()


def _persian_matches(window, mapping):
    letters = search_concepts.letters_fa(window)
    skeleton = search_concepts.consonants(letters)
    if len(skeleton) < 4:
        return []
    candidates = mapping.get("skeletons", {}).get(skeleton, ())
    if not candidates:
        return []
    scored = sorted(
        ((search_concepts.similarity(letters, candidate_letters), ingredient)
         for candidate_letters, _head, ingredient in candidates),
        key=lambda item: (-item[0], item[1]),
    )
    best = scored[0][0]
    ingredients = sorted({ingredient for score, ingredient in scored if score == best})
    all_ingredients = {ingredient for _score, ingredient in scored}
    if best >= _SIMILARITY_FLOOR or (
            len(all_ingredients) == 1 and best >= _SINGLE_CANDIDATE_FLOOR):
        return ingredients
    return []


def resolve(text, *, ignore=()):
    """Return ``[{surface, brand, ingredient, whole}]`` for brand mentions.

    Latin brand names are matched by normalized token n-grams (longest first).
    Persian spellings are matched by the transliteration skeleton with a
    similarity floor so ordinary Persian words do not become drug names.
    ``ignore`` carries Persian words already consumed by the lexicon (dose,
    condition, intent) so they are never reconsidered as a brand spelling.
    """
    if not isinstance(text, str) or not text.strip():
        return []
    mapping = _current()
    if not mapping.get("latin"):
        return []
    ignored = {search_concepts.normalize(word) for word in ignore if word}
    normalized = search_concepts.normalize(text)
    tokens = normalized.split()
    results, seen = [], set()

    def add(surface, brand, ingredient, whole=False):
        key = (surface, ingredient)
        if ingredient and key not in seen:
            seen.add(key)
            results.append({"surface": surface, "brand": brand,
                            "ingredient": ingredient, "whole": bool(whole)})

    # Latin token n-grams, longest first.
    covered = set()
    for size in range(min(4, len(tokens)), 0, -1):
        for start in range(len(tokens) - size + 1):
            span = tokens[start:start + size]
            if any(index in covered for index in range(start, start + size)):
                continue
            phrase = " ".join(span)
            ingredients = mapping.get("latin", {}).get(phrase)
            if not ingredients:
                continue
            whole = len(tokens) == size and start == 0
            for ingredient in ingredients:
                add(phrase, phrase, ingredient, whole=whole)
            covered.update(range(start, start + size))

    # Persian words: only words the lexicon did not consume, length-bounded.
    # Multi-token windows catch transliterations written with a space («سل سپت»).
    raw_tokens = re.findall(r"[\u0600-\u06ff\u200c]+", text)
    for size in range(min(3, len(raw_tokens)), 0, -1):
        for start in range(len(raw_tokens) - size + 1):
            window = raw_tokens[start:start + size]
            words = [search_concepts.normalize(item) for item in window]
            if any(len(word) < 2 for word in words):
                continue
            if size == 1 and (words[0] in ignored or words[0] in _COMMON_FA):
                continue
            if size > 1 and all(word in _COMMON_FA for word in words):
                continue
            if sum(len(word) for word in words) < _MIN_PERSIAN_LETTERS:
                continue
            joined = " ".join(words)
            whole = len(raw_tokens) == size and start == 0
            for ingredient in _persian_matches(joined, mapping):
                add(joined, " ".join(window), ingredient, whole=whole)
    return results


def ingredients_for(name):
    """Generic ingredient(s) for an exact Latin brand/generic name, else ``[]``."""
    if not isinstance(name, str) or not name.strip():
        return []
    mapping = _current()
    normalized = search_concepts.normalize(name)
    found = mapping.get("latin", {}).get(normalized)
    if found:
        return list(found)
    # Multi-token Latin names: map a single brand token inside the phrase.
    tokens = normalized.split()
    if len(tokens) == 1:
        return []
    result = []
    for token in tokens:
        result.extend(mapping.get("latin", {}).get(token, ()))
    return list(dict.fromkeys(result))
