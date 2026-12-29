"""Resolve standalone medication names against reference titles before broad topic tags."""
from functools import lru_cache
import re
import unicodedata

from django.db.models import Q

from .models import ReferenceArticle
from .question_profile import validate


OVERVIEW_HEADINGS = r"labeled indications|indications and usage|pharmacologic category|mechanism of action"


# These source spellings disambiguate two similar names even when a planner
# transliterates them inconsistently. Only a whole, standalone name is matched.
_BARE_NAMES = {
    "سیرولیموس": "sirolimus", "سیرولیمس": "sirolimus", "sirolimus": "sirolimus",
    "تاکرولیموس": "tacrolimus", "تاکرولیمس": "tacrolimus", "tacrolimus": "tacrolimus",
}


def bare_name(question):
    name = unicodedata.normalize("NFKC", question).strip().rstrip("؟?").strip().lower()
    name = name.translate(str.maketrans("يك", "یک", "ـ\u200c"))
    name = "".join(char for char in name if not unicodedata.combining(char))
    if name in _BARE_NAMES:
        return _BARE_NAMES[name]
    # A standalone Iranian brand name ("سل‌سپت", "Cellcept") resolves to its
    # generic drug before the planner decides it is a general question.
    try:
        from . import brands
        matches = brands.resolve(question)
    except Exception:
        matches = []
    whole = [item for item in matches if item.get("whole") and item.get("ingredient")]
    ingredients = list(dict.fromkeys(item["ingredient"] for item in whole))
    return ingredients[0] if len(ingredients) == 1 else None


def general_profile(name):
    return validate({"kind": "drug_question", "objectives": ["general"],
                     "focus": name + " drug information", "medications": [name]})


@lru_cache(maxsize=512)
def title_candidates(generation, query, audience):
    """Return only an exact generic or its standard edition, with stable precedence.

    The source titles a monograph with a qualifier that is the same drug
    ("Adalimumab (including biosimilars): Drug information") and with a
    formulation qualifier that is a different product ("Sirolimus (topical)"
    vs "(conventional)"). The drug-name match strips the biosimilar qualifier
    and accepts the conventional/systemic stems, so an exact monograph is
    resolved without a fuzzy title scan.
    """
    name = re.sub(r" (?:drug information|monograph)$", "", query.lower()).strip()
    if not re.fullmatch(r"[a-z][a-z0-9 ()/-]{1,99}", name):
        return ()
    name = " ".join(name.split())
    editions = {"pediatric": ("pediatric drug information",),
                "patient": ("patient drug information", "patient education")}.get(audience, ("drug information",))
    stems = [name, name + " (conventional)", name + " (systemic)"]
    # "Amoxicillin and clavulanate" is searched as "amoxicillin clavulanate".
    for variant in list(stems):
        if " and " in variant:
            stems.append(variant.replace(" and ", " "))
    order = {}
    for index, stem in enumerate(stems):
        order.setdefault(_monograph_root(stem), index)
    edition_order = {edition: index for index, edition in enumerate(editions)}
    rows = ReferenceArticle.objects.filter(generation_id=generation, is_directory=False,
        eligible_block_count__gt=0, title__icontains="drug information").values_list("source_id", "title")
    found = []
    for source_id, title in rows:
        stem, separator, edition = title.partition(":")
        edition = " ".join(edition.lower().split())
        if not separator or edition not in edition_order:
            continue
        root = _monograph_root(stem)
        if root in order:
            found.append((order[root], edition_order[edition], source_id, title))
    return tuple((source_id, title) for _, _, source_id, title in sorted(found))


def _monograph_root(title):
    """Normalized drug name of a monograph title stem.

    ``(including biosimilars)`` describes extra editions of the same drug;
    other parentheticals are formulations or salts and stay part of the name.
    """
    stem = re.sub(r"\s*\([^)]*biosimilar[^)]*\)", "", title or "", flags=re.I)
    return " ".join(stem.lower().split())


@lru_cache(maxsize=512)
def _catalog(generation):
    return tuple(ReferenceArticle.objects.filter(generation_id=generation, is_directory=False,
        eligible_block_count__gt=0, title__icontains="drug information").values_list("source_id", "title"))


def _tokens(value):
    return {word for word in re.findall(r"[a-z0-9]+", (value or "").lower())
            if word not in {"and", "with", "plus", "the", "of", "a", "an"}}


def matched_candidates(generation, query, medications=(), audience="general", *, limit=8):
    """Exact single-drug monographs and combination monographs named in a question.

    A question such as "Sacubitril/Valsartan dose" or "amoxicillin
    clavulanate renal dosing" names a fixed combination whose monograph title
    is "Sacubitril and valsartan" / "Amoxicillin and clavulanate". Matching the
    combination root against the question's own tokens resolves it without
    hardcoding drug pairs, and still falls back to each single drug's exact
    monograph when no combination title exists.
    """
    editions = {"pediatric": ("pediatric drug information",),
                "patient": ("patient drug information", "patient education")}.get(audience, ("drug information",))
    edition_order = {edition: index for index, edition in enumerate(editions)}
    available = _tokens(query)
    for name in medications or ():
        available |= _tokens(name)
    found = {}
    def offer(source_id, title, matched, order=999):
        stem, separator, edition = title.partition(":")
        edition = " ".join(edition.lower().split())
        if not separator or edition not in edition_order:
            return
        score = (-matched, order, edition_order[edition], source_id)
        previous = found.get(source_id)
        if previous is None or score < previous[0]:
            found[source_id] = (score, title)
    # Single named medications in the planner/profile order: the first-named
    # drug must not lose the section budget to a later-listed co-medication
    # just because its source_id is larger.
    names = [str(name) for name in (medications or ()) if str(name).strip()]
    for order, name in enumerate(dict.fromkeys(names)):
        for source_id, title in title_candidates(generation, name, audience):
            offer(source_id, title, 1, order)
    for source_id, title in title_candidates(generation, str(query or ""), audience):
        offer(source_id, title, 1, 999)
    # Combination monographs: every root token must be present in the
    # question's own vocabulary, and the root must have at least two tokens.
    for source_id, title in _catalog(generation):
        stem, separator, edition = title.partition(":")
        edition = " ".join(edition.lower().split())
        if not separator or edition not in edition_order:
            continue
        root = _tokens(_monograph_root(stem))
        if len(root) < 2 or not root <= available:
            continue
        # A single-token drug name must not match an unrelated multi-word title
        # through a generic adjective; require every component to be present.
        offer(source_id, title, len(root), 0)
    ordered = sorted(found.items(), key=lambda pair: pair[1][0])
    results = []
    seen = set()
    for source_id, (_, title) in ordered:
        if source_id in seen:
            continue
        if len(results) >= limit:
            break
        seen.add(source_id)
        results.append((source_id, title))
    return tuple(results)
