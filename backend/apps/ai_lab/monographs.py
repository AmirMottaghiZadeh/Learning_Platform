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
    return _BARE_NAMES.get(name)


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
