"""Source-level regimen coverage used for retrieval and packing, never to generate a dose."""
from functools import lru_cache
import re

from apps.ai_lab import lexical
from apps.uptodate.search_catalog import normalize
from . import evidence
from .chunking import source_metadata


ROUTE = re.compile(r"\b(?:oral(?:ly)?|intravenous(?:ly)?|intramuscular(?:ly)?|subcutaneous(?:ly)?|topical(?:ly)?|inhaled|rectal|intranasal|IV|IM|PO|SC)\b", re.I)
INTERVAL = re.compile(
    r"\b(?:daily|weekly|monthly|once|twice|(?:three|four|\d+) times (?:a |per )?(?:day|week)|"
    r"every\s+\d+|single dose|at bedtime|as needed|q\d+h|bid|tid|qid|"
    r"per\s*(?:day|week|dose|hour)|/\s*(?:day|wk|dose|hr?|kg\s*/\s*day|kg\s+per\s+day))\b",
    re.I,
)
DURATION = re.compile(r"\b(?:(?:for\s+|duration(?: of (?:therapy|treatment))?\s*:\s*)(?:\d+(?:\s*(?:to|[-–])\s*\d+)?|one|two|three|four|five|six|seven|ten)\s+(?:days?|weeks?|months?)|single dose|one.time dose|until\b|indefinitely|lifelong)\b", re.I)
PARTS = frozenset(("amount", "route", "interval", "duration"))
REGIMEN_CUE = re.compile(lexical.REGIMEN_HEADING + r"|\b(?:initial|titration|daily|once|twice|every|oral|intravenous)\b", re.I)
CONCENTRATION = re.compile(r"\b(?:contains?|available as|supplied as|concentration of)\b", re.I)
FORMULATION = re.compile(r"\b(?:how supplied|dosage forms?|available (?:forms?|strengths?)|storage|pricing)\b", re.I)
LABEL = re.compile(r"^(?:oral|intravenous|intramuscular|subcutaneous|topical|initial|maintenance|maximum|adults?|children|note|immediate.release|extended.release)\s*:$", re.I)
EXCLUDED = re.compile(r"\b(?:avoid|not recommend(?:ed)?|against|contraindicat\w*|interact\w*|rather than|instead of|compared (?:with|to)|prefer\w* .+?\bover)\b", re.I)
POSITIVE = re.compile(r"\b(?:recommend(?:ed)?|suggest(?:ed)?|prefer(?:red)?|first.line|treat(?:ed)? with|options? (?:are|include)|we use|alternatives? (?:are|include))\b", re.I)

# Doses and instructions that belong to one subgroup ("In older adults, start
# sertraline at 25 mg daily", "Renal impairment: reduce dose by 50%") are not
# the routine regimen for a general adult question.  Headings such as "Special
# populations" or "Dose adjustments" carry the same restriction without naming
# the subgroup in every row, so heading and text are checked together.
POPULATION_TERMS = {
    "geriatric": re.compile(r"\b(?:older\s+adults?|older\s+patients?|elderly|geriatric)\b", re.I),
    "pediatric": re.compile(r"\b(?:pediatric|paediatric|children|child|infants?|neonat\w*|adolescents?)\b", re.I),
    "pregnancy": re.compile(r"\b(?<!non)pregnan(?:t|cy|cies)\b|\b(?:pregestational|gestational|antenatal|maternal)\b", re.I),
    "lactation": re.compile(r"\b(?:lactat\w*|breastfeed\w*|nursing)\b", re.I),
    "renal": re.compile(r"\b(?:renal|kidney|dialysis|creatinine clearance)\b", re.I),
    "hepatic": re.compile(r"\b(?:hepatic|liver\s+(?:impairment|disease|failure)|cirrhosis)\b", re.I),
}
POPULATION_HEADING = re.compile(r"\bspecial populations?\b", re.I)


FIRST_LINE_HEADING = re.compile(
    r"summary and recommendations?|initial (?:treatment|management|approach)|"
    r"treatment approach|our approach|first[- ]line|preferred|"
    r"selecting an antidepressant|choice of drug|severity-based approach|"
    r"pharmacotherapy|antidepressant medications?", re.I)
LATER_LINE_TEXT = re.compile(
    r"treatment[- ]resistant|resistant|refractory|psychotic|psychosis|"
    r"rapid onset|catatoni|electroconvulsive|\bect\b|ketamine|esketamine|"
    r"درمان مقاوم|مقاوم به درمان|مقاوم|روان.?پریشی|سایکوز|کتامین", re.I)


def later_line_requested(text):
    """True when the question/profile explicitly asks a later-line branch."""
    return bool(LATER_LINE_TEXT.search(text or ""))


def drug_priority(requested_later, passage, sentence="", *, root_order=None, explicit=False):
    """Tuple where larger is a better evidence/dosing priority for a drug."""
    path = " ".join((*(getattr(passage, "heading_path", ()) or ()), getattr(passage, "section", "") or ""))
    root_position = (root_order or {}).get(getattr(passage, "article_id", ""), 999)
    later = bool(LATER_LINE_TEXT.search(path) or LATER_LINE_TEXT.search(sentence or ""))
    return (
        int(bool(explicit)),
        int(bool(evidence.RECOMMENDATION.search(sentence or ""))),
        int(bool(FIRST_LINE_HEADING.search(path))),
        int(requested_later or not later),
        -root_position,
    )


def requested_population(text, audience="general"):
    """Population subgroups the question itself asks about.

    A heading of "Special populations" alone does not request any subgroup;
    only the question/constraint words (and a pediatric audience) select one.
    """
    value = text or ""
    requested = {group for group, pattern in POPULATION_TERMS.items() if pattern.search(value)}
    if audience == "pediatric":
        requested.add("pediatric")
    return frozenset(requested)


def unrequested_population(path, text, requested):
    """True when the path/text is limited to a subgroup the question did not ask.

    ``requested`` is the set from :func:`requested_population`.  A clause that
    names a subgroup is kept only when the question asks that same subgroup;
    a "Special populations" heading is treated as restricted whenever the
    clause does not name a requested subgroup.
    """
    scope = f"{path or ''} {text or ''}"
    named = {group for group, pattern in POPULATION_TERMS.items() if pattern.search(scope)}
    if named:
        return not named <= set(requested or ())
    return bool(POPULATION_HEADING.search(path or "") and not requested)

STANDARD_ADULT_DOSE = re.compile(
    r"\b(?:usual|standard|same)\s+(?:adult\s+(?:dos(?:e|ing|age)|regimen)|"
    r"(?:dos(?:e|ing|age)|regimen)\s+as (?:that (?:used )?in |for |in )?(?:non[- ]?pregnant (?:women|adults)|adults))\b",
    re.I)


def drug_aliases(name):
    """Canonical normalized aliases for a drug name, including simple singular/plural."""
    cleaned = normalize(name or "")
    if not cleaned:
        return set()
    aliases = {cleaned}
    parts = cleaned.split()
    if len(parts) == 1 and len(parts[0]) >= 5:
        if parts[0].endswith("s") and not parts[0].endswith("ss"):
            aliases.add(parts[0][:-1])
        else:
            aliases.add(parts[0] + "s")
    return aliases


def drug_name_matches(title_root, drug_names):
    """True when a monograph root matches any drug name across singular/plural forms."""
    root_forms = drug_aliases(title_root)
    if not root_forms:
        return False
    for name in drug_names:
        if root_forms & drug_aliases(name):
            return True
    return False


CONDITION_QUALIFIERS = frozenset({
    "type", "types", "stage", "stages", "grade", "grades", "class", "level", "step",
}) | lexical.SUSPICION_QUALIFIERS


@lru_cache(maxsize=256)
def prepare_condition(condition):
    """Normalize a condition once so every paragraph can reuse the same matcher."""
    cond_norm = normalize(lexical.strip_suspicion_qualifiers(condition or ""))
    if not cond_norm:
        return None
    cond_tokens = tuple(t for t in lexical.tokens(cond_norm)
                        if t not in lexical.STOP_WORDS
                        and t not in lexical.SUSPICION_QUALIFIERS)
    cond_stems = frozenset(lexical.title_stem(t) for t in cond_tokens)
    core_stems = frozenset(
        lexical.title_stem(t) for t in cond_tokens
        if t not in CONDITION_QUALIFIERS and not t.isdigit()
    )
    return (
        cond_norm,
        cond_tokens,
        cond_stems,
        core_stems,
        frozenset(re.findall(r"\btype\s+([1-4])\b", cond_norm)),
        frozenset(re.findall(r"\bstage\s+([1-5])\b", cond_norm)),
    )


@lru_cache(maxsize=512)
def prepare_scope(scope_text):
    """Normalize/tokenize a paragraph/heading once for all condition checks."""
    scope_norm = normalize(scope_text or "")
    if not scope_norm:
        return None
    scope_tokens = lexical.tokens(scope_norm)
    return (
        scope_norm,
        frozenset(lexical.title_stem(t) for t in scope_tokens),
        frozenset(re.findall(r"\btype\s+([1-4])\b", scope_norm)),
        frozenset(re.findall(r"\bstage\s+([1-5])\b", scope_norm)),
    )


def condition_matches_prepared(prepared, scope):
    if prepared is None or scope is None:
        return False
    cond_norm, cond_tokens, cond_stems, core_stems, cond_types, cond_stages = prepared
    scope_norm, scope_stems, scope_types, scope_stages = scope
    if f" {cond_norm} " in f" {scope_norm} ":
        return True
    if not cond_tokens:
        return False
    # Guard against conflicting explicit subtypes/modifiers.
    if "insipidus" in scope_norm and "insipidus" not in cond_norm:
        return False
    if cond_types and scope_types and not (cond_types & scope_types):
        return False
    if cond_stages and scope_stages and not (cond_stages & scope_stages):
        return False
    # 1) Token-order-independent stem match ("type 2 diabetes" <-> "diabetes mellitus, type 2").
    if cond_stems <= scope_stems:
        return True
    # 2) Core stem match when the source omits a subtype qualifier (e.g.
    #    "Diabetes mellitus, pregestational:" or "Diabetes in pregnancy:" for "type 2 diabetes").
    if core_stems and core_stems < cond_stems and core_stems <= scope_stems:
        return True
    return False


def condition_matches(condition, scope_text):
    """Flexible condition matcher (token-order-independent stems + qualifier guards).

    Handles UpToDate indication formatting such as "Diabetes mellitus, type 2:"
    or "Diabetes mellitus (type 2):" against queries like "type 2 diabetes",
    while refusing conflicting subtypes (e.g., type 1 vs type 2, diabetes
    insipidus vs diabetes mellitus).
    """
    return condition_matches_prepared(prepare_condition(condition), prepare_scope(scope_text))


def uses_adult_regimen(parent, drug, indications):
    heading = " ".join((parent.title, parent.section, *parent.heading_path))
    aliases = sorted(drug_aliases(drug), key=len, reverse=True)
    if not aliases:
        return False
    drug_pattern = "(?:" + "|".join(re.escape(alias) for alias in aliases) + ")"
    for sentence in re.split(r"(?<=[.;!?])\s+|\n", parent.text):
        bridge = STANDARD_ADULT_DOSE.search(sentence)
        if not bridge or EXCLUDED.search(sentence) or re.search(r"\b(?:not|never|uncertain|unclear|whether)\b", sentence, re.I):
            continue
        prefix = normalize(sentence[:bridge.start()])
        if not re.search(r"(?:^| )" + drug_pattern + r"(?: (?:at|using|with|in|the|its))*$", prefix):
            continue
        text = " " + normalize(heading + " " + sentence) + " "
        if ("pregnancy" in lexical.context_words(text)
                and any(condition_matches(condition, text) for condition in indications)):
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


def _affirmative_sentences(passage):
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
            yield affirmative


def treatment_drug_sentences(passage, catalog, class_follow):
    """Yield (drug key, sentence) so a recommendation stays attached to its drug.

    "SSRIs (such as escitalopram or sertraline) are first-line options" makes
    those two drugs first-line, while a separate "other options include ..."
    sentence in the same paragraph does not; a paragraph-level flag would merge
    both into one priority.
    """
    for sentence in _affirmative_sentences(passage):
        for key in mentioned_drugs(sentence, catalog, class_follow):
            yield key, sentence


def treatment_drugs(passage, catalog, class_follow):
    for key, _ in treatment_drug_sentences(passage, catalog, class_follow):
        yield key


def regimen_roles(passages, drugs, profile, query="", audience="general", *, source_parents=None):
    """Map original paragraph IDs to (drug, component) pairs for the asked indication."""
    if not profile or not (lexical.regimen_evidence(profile) or profile.get("medications")):
        return {}
    names = {normalize(name) for name in drugs} or {""}
    conditions = [normalize(c["name"]) for c in profile.get("conditions", ()) if c["status"] != "excluded"]
    population = lexical.context_words(" ".join((query, *profile.get("constraints", ())))) & {"pregnancy", "nonpregnant"}
    requested = requested_population(" ".join((query, *profile.get("constraints", ()))), audience)
    groups = [lexical.context_words(term) for term in profile.get("constraints", ())]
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
            if unrequested_population(" > ".join((path, *labels)), clause, requested):
                # "In older adults, start sertraline at 25 mg daily" or a row
                # under "Dose adjustments" is not the routine adult regimen.
                continue
            if conditions and not any(condition_matches(c, normalized) for c in conditions):
                continue
            if population or eligibility:
                words = lexical.context_words(scope)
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
                if root:
                    targets = {name for name in names if drug_aliases(root) & drug_aliases(name)}
                else:
                    targets = {
                        name for name in names
                        if any(f" {alias} " in normalized for alias in drug_aliases(name))
                    }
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
