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
    """Return only an exact generic or its standard edition, with stable precedence."""
    name = re.sub(r" (?:drug information|monograph)$", "", query.lower()).strip()
    if not re.fullmatch(r"[a-z][a-z0-9 ()/-]{1,99}", name):
        return ()
    editions = {"pediatric": ("pediatric drug information",),
                "patient": ("patient drug information", "patient education")}.get(audience, ("drug information",))
    stems = [name, name + " (conventional)", name + " (systemic)"]
    titles = [stem + ": " + edition for stem in stems for edition in editions]
    allowed = Q(title__iexact=titles[0])
    for title in titles[1:]:
        allowed |= Q(title__iexact=title)
    rows = ReferenceArticle.objects.filter(allowed, generation_id=generation, is_directory=False,
        eligible_block_count__gt=0).values_list("source_id", "title")
    order = {title: i for i, title in enumerate(titles)}
    return tuple(sorted(rows, key=lambda row: (order.get(row[1].lower(), len(order)), row[0])))
