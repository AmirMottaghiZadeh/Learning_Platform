"""Source-level regimen coverage used for retrieval and packing, never to generate a dose."""
import re

from apps.ai_lab import lexical
from apps.uptodate.search_catalog import normalize
from . import evidence
from .chunking import source_metadata


ROUTE = re.compile(r"\b(?:oral(?:ly)?|intravenous(?:ly)?|intramuscular(?:ly)?|subcutaneous(?:ly)?|topical(?:ly)?|inhaled|rectal|intranasal|IV|IM|PO|SC)\b", re.I)
INTERVAL = re.compile(r"\b(?:daily|weekly|monthly|once|twice|(?:three|four|\d+) times (?:a |per )?(?:day|week)|every\s+\d+|single dose|at bedtime|as needed|q\d+h|bid|tid|qid)\b", re.I)
DURATION = re.compile(r"\b(?:(?:for\s+|duration(?: of (?:therapy|treatment))?\s*:\s*)(?:\d+(?:\s*(?:to|[-–])\s*\d+)?|one|two|three|four|five|six|seven|ten)\s+(?:days?|weeks?|months?)|single dose|one.time dose|until\b|indefinitely|lifelong)\b", re.I)
PARTS = frozenset(("amount", "route", "interval", "duration"))
REGIMEN_CUE = re.compile(lexical.REGIMEN_HEADING + r"|\b(?:initial|titration|daily|once|twice|every|oral|intravenous)\b", re.I)
CONCENTRATION = re.compile(r"\b(?:contains?|available as|supplied as|concentration of)\b", re.I)
FORMULATION = re.compile(r"\b(?:how supplied|dosage forms?|available (?:forms?|strengths?)|storage|pricing)\b", re.I)
LABEL = re.compile(r"^(?:oral|intravenous|intramuscular|subcutaneous|topical|initial|maintenance|maximum|adults?|children|note|immediate.release|extended.release)\s*:$", re.I)
EXCLUDED = re.compile(r"\b(?:avoid|not recommend(?:ed)?|against|contraindicat\w*|interact\w*|rather than|instead of|compared (?:with|to)|prefer\w* .+?\bover)\b", re.I)
POSITIVE = re.compile(r"\b(?:recommend(?:ed)?|suggest(?:ed)?|prefer(?:red)?|first.line|treat(?:ed)? with|options? (?:are|include)|we use|alternatives? (?:are|include))\b", re.I)

STANDARD_ADULT_DOSE = re.compile(
    r"\b(?:usual|standard|same)\s+(?:adult\s+(?:dos(?:e|ing|age)|regimen)|"
    r"(?:dos(?:e|ing|age)|regimen)\s+as (?:that (?:used )?in |for |in )?(?:non[- ]?pregnant (?:women|adults)|adults))\b",
    re.I)


def uses_adult_regimen(parent, drug, indications):
    heading = " ".join((parent.title, parent.section, *parent.heading_path))
    for sentence in re.split(r"(?<=[.;!?])\s+|\n", parent.text):
        bridge = STANDARD_ADULT_DOSE.search(sentence)
        if not bridge or EXCLUDED.search(sentence) or re.search(r"\b(?:not|never|uncertain|unclear|whether)\b", sentence, re.I):
            continue
        prefix = normalize(sentence[:bridge.start()])
        if not re.search(r"(?:^| )" + re.escape(drug) + r"(?: (?:at|using|with|in|the|its))*$", prefix):
            continue
        text = " " + normalize(heading + " " + sentence) + " "
        if ("pregnancy" in lexical.scope_words(text)
                and any(" " + condition + " " in text for condition in indications)):
            return True
    return False


def mentioned_drugs(text, catalog, class_follow):
    words = normalize(text).split()[:400]
    pos = 0
    while pos < len(words):
        for end in range(min(pos + 6, len(words)), pos, -1):
            key = tuple(words[pos:end])
            if key in catalog and (end == len(words) or words[end] not in class_follow):
                yield key
                pos = end
                break
        else:
            pos += 1


def treatment_drugs(passage, catalog, class_follow):
    path = " > ".join(passage.heading_path) or passage.section
    if re.search(r"to avoid|contraindicat|interaction|adverse effect", path, re.I):
        return
    therapy_section = bool(re.search(r"therap|treat|dosing|regimen|pharmacolog|first.line|medication selection", path, re.I))
    for sentence in re.split(r"(?<=[.;!?])\s+|\n", passage.text):
        # Keep the preferred option before "over", but never promote its comparator.
        sentence = re.split(r"\bover\b", sentence, maxsplit=1, flags=re.I)[0] if re.search(r"\bprefer", sentence, re.I) else sentence
        exclusion = EXCLUDED.search(sentence)
        affirmative = sentence[:exclusion.start()] if exclusion else sentence
        if exclusion and not POSITIVE.search(affirmative):
            continue
        if re.search(r"\b(?:do not|should not|not|never|no evidence (?:for|to))\s*$", affirmative, re.I):
            continue
        if re.search(r"\b(?:not (?:indicated|preferred|suggested)|should not be used|is ineffective)\b", affirmative, re.I):
            continue
        if POSITIVE.search(affirmative) or therapy_section:
            yield from mentioned_drugs(affirmative, catalog, class_follow)


def regimen_roles(passages, drugs, profile, query="", audience="general", *, source_parents=None):
    """Map original paragraph IDs to (drug, component) pairs for the asked indication."""
    if not profile or not profile.get("regimen_requested"):
        return {}
    names = {normalize(name) for name in drugs} or {""}
    conditions = [normalize(c["name"]) for c in profile.get("conditions", ()) if c["status"] != "excluded"]
    population = lexical.scope_words(" ".join((query, *profile.get("constraints", ())))) & {"pregnancy", "nonpregnant"}
    groups = [lexical.scope_words(term) for term in profile.get("constraints", ())]
    eligibility = [group for group in groups if group & {
        "renal", "hepatic", "dialysis", "immunocompromised", "immunocompetent", "severe", "mild", "lactation",
        "breastfeeding", "trimester", "neonates", "infants"}]
    roles = {}
    by_id = {p.id: p for p in passages}
    for p in by_id.values():
        path = " > ".join(p.heading_path) or p.section
        if p.media or FORMULATION.search(path):
            continue
        age, kind = source_metadata(p.title, p.heading_path or (p.section,))
        if age == "pediatric" and audience != "pediatric" or age == "adult" and audience == "pediatric":
            continue
        # The label cache can contain a previous indication above the current one.
        # Keep the closest original indication and its nested route qualifiers.
        labels = []
        for row in reversed(p.context):
            labels.append(row["quote"])
            if not LABEL.fullmatch(row["quote"].strip()):
                break
        heading = " ".join((p.title, path, *reversed(labels)))
        root = normalize(p.title.split(":", 1)[0].split("(", 1)[0]) if kind == "drug" else ""
        for clause in re.split(r"(?<=[.;!?])\s+|\n", p.text):
            scope = " ".join((heading, clause))
            normalized = " " + normalize(scope) + " "
            if conditions and not any(" " + c + " " in normalized for c in conditions):
                continue
            if population or eligibility:
                words = lexical.scope_words(scope)
                stated = words & {"pregnancy", "nonpregnant"}
                if population and stated != population:
                    # A recommendation alone cannot qualify a general adult dose.
                    # An original instruction to use that same adult regimen can.
                    if population != {"pregnancy"} or stated or not root or age != "adult":
                        continue
                    parents = [by_id[r["source_id"]] for r in p.relations if r["source_id"] in by_id]
                    if source_parents and p.article_id in source_parents:
                        parents.append(source_parents[p.article_id])
                    if not any(uses_adult_regimen(parent, root, conditions) for parent in parents):
                        continue
                if any(not group <= words for group in eligibility):
                    continue
            targets = names
            if names != {""}:
                targets = {root} & names if root else {name for name in names if " " + name + " " in normalized}
            # A comparison or a shared list is not attribution of a number to each drug.
            if len(targets) != 1 or EXCLUDED.search(clause):
                continue
            drug = next(iter(targets))
            parts = set()
            if (evidence.DOSE_NUMBER.search(clause) and REGIMEN_CUE.search(" ".join((path, clause, *labels)))
                    and not CONCENTRATION.search(clause)):
                parts.add("amount")
            if ROUTE.search(" ".join((clause, *labels, path))):
                parts.add("route")
            if INTERVAL.search(clause):
                parts.add("interval")
            if DURATION.search(clause):
                parts.add("duration")
            if parts:
                roles.setdefault(p.id, set()).update((drug, part) for part in parts)
    return roles
