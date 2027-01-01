"""Select the monograph indication block that matches the citing source context.

A Drug information article keeps many indications inside one long "Dosing"
section. Reading only the first dose rows can attach another indication's dose
to the answer. These helpers score indication label blocks against the citing
article/question context and return the matching original rows unchanged.
"""
import re

from apps.ai_lab import lexical


DOSE_SECTION = re.compile(r"\bdos(?:e|es|ing|age)\b(?!\s+forms?)", re.I)
GENERIC_TITLE = frozenset("acute chronic treatment management prognosis overview disease disorder "
                          "syndrome therapy adult adults pediatric children patient information spontaneous".split())
ROUTE_LABEL = re.compile(
    r"^(?:oral|intravenous|intramuscular|subcutaneous|topical|rectal|intranasal|parenteral|"
    r"intermittent|continuous|initial|maintenance|maximum|loading|bolus|infusion|note|dosage|dose|"
    r"titration|conversion|transition|patients?|prior|during|after|before|when|if|those|children|"
    r"adolescents|adults|infants|neonates|alternative|immediate.release|extended.release|"
    r"er|ir|sr|xl|dr|tablets?|capsules?|solutions?|suspensions?|injections?|patch|gel|cream|ointment|spray)\b",
    re.I)


def stem_terms(text):
    return lexical.clinical_terms(text)


def entity_terms(title):
    return stem_terms(title) - {lexical.title_stem(word) for word in GENERIC_TITLE}


def indication_label(text):
    """Return the indication label of a row, including combined label+note rows.

    UpToDate sometimes writes the label and its first route/note in one row:
    "Major depressive disorder (unipolar): Oral: Note: ...". Treating that
    whole row as an ordinary body row hides the indication boundary and makes
    the first block of the section (often GAD or another indication) supply
    every dose. Return the short indication part in that case.
    """
    value = (text or "").strip()
    if value.endswith(":") and len(value) <= 220 and not ROUTE_LABEL.search(value):
        return value
    head, separator, rest = value.partition(":")
    head, rest = head.strip(), rest.strip()
    if (separator and head and len(head) <= 120 and not ROUTE_LABEL.search(head)
            and (ROUTE_LABEL.search(rest) or rest.lower().startswith((
                "note", "usual", "initial", "for ", "patients", "when", "if ", "dose", "dosing")))):
        return head + ":"
    return ""


def is_indication_label(text):
    return bool(indication_label(text))


def split_blocks(rows):
    """Group one dosing section's rows into indication blocks.

    Nested population/severity labels ("Patients who present with...") stay in
    the current block; a new indication label starts the next block.
    """
    result, current = [], None
    for row in rows:
        text = (row.text or "").strip()
        if is_indication_label(text):
            current = {"labels": [row], "rows": [row]}
            result.append(current)
        else:
            if current is None:
                current = {"labels": [], "rows": []}
                result.append(current)
            current["rows"].append(row)
            if text.endswith(":") and len(text) <= 180 and not ROUTE_LABEL.search(text):
                current["labels"].append(row)
    return [block for block in result if block["rows"]]


def _block_score(block, context, entities):
    label_rows = block["labels"] or block["rows"][:2]
    label_terms = stem_terms(" ".join(
        indication_label(row.text) or (row.text or "") for row in label_rows))
    if not label_terms:
        return 0.0
    overlap = len(label_terms & context)
    precision = (overlap * overlap) / max(1, len(label_terms))
    entity_hits = len(label_terms & entities)
    body = " ".join(row.text or "" for row in block["rows"]
                    if (row.text or "").lstrip().lower().startswith("note"))
    body_terms = stem_terms(body)
    return 8.0 * entity_hits + precision + 0.25 * len(body_terms & context)


def rank_blocks(rows, *, context="", title=""):
    ctx = stem_terms(context)
    entities = entity_terms(title)
    grouped = {}
    for row in rows:
        grouped.setdefault(row.section_id, []).append(row)
    ranked = []
    for group in grouped.values():
        for block in split_blocks(group):
            ranked.append((_block_score(block, ctx, entities), block))
    ranked.sort(key=lambda item: -item[0])
    return ranked


def select_rows(rows, *, context="", title="", limit=6):
    """Return the original rows of the best matching indication block.

    When no block matches the citing context, nothing is returned: borrowing
    another indication's dose is worse than leaving the gap. A single-block or
    label-less block (a monograph with one regimen) still scores through its
    own rows above.
    """
    ranked = rank_blocks(rows, context=context, title=title)
    if not ranked:
        return [], {"score": 0.0}
    score, block = ranked[0]
    if score <= 0:
        return [], {"score": 0.0}
    label = (indication_label(block["labels"][0].text) if block["labels"]
             else (indication_label(block["rows"][0].text) or block["rows"][0].text or ""))
    # Heading/label rows are attached to the dose rows as preceding context by
    # the passage builder; only content rows consume the paragraph budget.
    content = [row for row in block["rows"]
               if not ((row.text or "").strip().endswith(":") and len((row.text or "").strip()) <= 220)]
    chosen = (content or block["rows"])[:max(1, limit)]
    return chosen, {"score": round(score, 3), "label": (label or "")[:180]}
