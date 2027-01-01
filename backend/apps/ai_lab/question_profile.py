"""Bounded question facts and goals, never clinical evidence or a guessed answer.

The existing first search-tool call supplies this profile; understanding a case
does not add another model request. Original questions remain authoritative.
"""
import re

from .provider import ProviderError


KINDS = ("clinical_scenario", "drug_question", "disease_question", "drug_disease",
         "drug_interaction", "comparison", "media_lookup", "general")
OBJECTIVES = ("emergency_care", "diagnosis", "differential", "drug_therapy", "treatment",
              "dose", "renal_dose", "adverse_effects", "contraindications", "interaction",
              "pregnancy", "mechanism", "indications", "monitoring", "comparison",
              "prevention", "general")
SETTINGS = ("general", "prehospital", "emergency", "inpatient", "outpatient")
SECRET = re.compile(r"sk-[A-Za-z0-9_-]{16,}")


def strings(limit):
    return {"type": "array", "maxItems": limit,
            "items": {"type": "string", "minLength": 1}}


SCHEMA = {"type": "object", "description": (
    "On the FIRST search call, classify the WHOLE question and preserve stated case facts. "
    "This is retrieval metadata, NOT a diagnosis or answer. Use concise English terms. "
    "Do not invent diagnoses, positive findings, demographics or clinical values. "
    "Use objectives for what is ASKED, not past treatments mentioned in the history. "
    "Repeat this unchanged or omit it on complementary searches."),
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "objectives": {"type": "array", "minItems": 1, "maxItems": 4,
                       "items": {"type": "string", "enum": list(OBJECTIVES)}},
        "focus": {"type": "string", "minLength": 2,
                  "description": "The actual clinical question, preserving critical conditions and negation."},
        "regimen_requested": {"type": "boolean", "description": (
            "True for dosing, general pharmacotherapy/first-line or later-line treatment, or a requested full therapeutic regimen. "
            "False for a suitability/contraindication/stop-or-continue decision alone, even if changing treatment is mentioned. "
            "A proposed medication is not by itself a request for its dose.")},
        "conditions": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "properties": {
                "name": {"type": "string", "minLength": 1},
                "status": {"type": "string", "enum": ["reported", "possible", "excluded"]}},
            "required": ["name", "status"], "additionalProperties": False}},
        "medications": strings(4),
        "findings": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "properties": {
                "name": {"type": "string", "minLength": 1},
                "state": {"type": "string", "enum": ["present", "absent", "unknown"]}},
            "required": ["name", "state"], "additionalProperties": False}},
        "constraints": strings(6),
        "care_setting": {"type": "string", "enum": list(SETTINGS)},
    }, "required": ["kind", "objectives", "focus", "regimen_requested"], "additionalProperties": False}


def _text(value, minimum=1):
    if not isinstance(value, str) or SECRET.search(value):
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    # Clean formatting characters but never truncate a long clinical question
    # or a long comparative focus: full wording carries the scope.
    cleaned = " ".join(
        value.replace("\r", " ").replace("\n", " ").replace("\t", " ").split()
    )
    cleaned = "".join(ch for ch in cleaned if ord(ch) >= 32).strip()
    if len(cleaned) < minimum:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    return cleaned


_NON_CONDITION_WORDS = frozenset({
    "attention", "risk", "risks", "uncomplicated", "complicated", "simple", "complex",
    "multiple", "treatment", "management", "evaluation", "diagnosis", "overview",
    "patient", "info", "information", "therapy", "general", "adult", "adults",
})


def clean_conditions(rows):
    """Normalize condition labels for retrieval matching.

    Remove diagnostic-evidence qualifiers ("suspected", "possible", ...;
    uncertainty already lives in ``status``) and drop a strictly more generic
    condition when a more specific named condition is present
    ("meningitis" beside "bacterial meningitis"). Order and status are kept;
    equal-stem distinct rows are never dropped (e.g. numbered conditions).
    """
    from . import lexical
    cleaned = []
    seen = set()
    for row in rows or ():
        if isinstance(row, dict):
            name = row.get("name", "")
            clean = lexical.strip_suspicion_qualifiers(name) or name
            item = {**row, "name": clean}
            key = (clean.casefold(), row.get("status"))
        else:
            clean = lexical.strip_suspicion_qualifiers(row) or row
            item = clean
            key = clean.casefold()
        if key in seen:
            continue
        seen.add(key)
        words = [word for word in lexical.tokens(clean)
                 if word not in lexical.STOP_WORDS
                 and word not in lexical.SUSPICION_QUALIFIERS]
        if not words or all(word in _NON_CONDITION_WORDS for word in words):
            # Generic meta words recorded by the planner/lexicon are not
            # clinical conditions and must not steer scope.
            continue
        stems = frozenset(lexical.title_stem(word) for word in words)
        cleaned.append((item, stems))
    kept = []
    for index, (item, stems) in enumerate(cleaned):
        if any(stems and stems < other_stems
               for other_index, (_other, other_stems) in enumerate(cleaned)
               if other_index != index):
            continue
        kept.append(item)
    return kept


def validate(value):
    """Reject malformed/unbounded model metadata before any source query."""
    # regimen_evidence is an internal flag set by for_question (never sent by
    # the planner) and must survive re-validation by the retriever.
    if not isinstance(value, dict) or set(value) - set(SCHEMA["properties"]) - {"regimen_evidence"}:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    if "regimen_evidence" in value and type(value["regimen_evidence"]) is not bool:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    if value.get("kind") not in KINDS:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    goals = value.get("objectives")
    if (not isinstance(goals, list) or not 1 <= len(goals) <= 4
            or any(not isinstance(goal, str) or goal not in OBJECTIVES for goal in goals)
            or len(set(goals)) != len(goals)):
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    result = {"kind": value["kind"], "objectives": list(goals),
              "focus": _text(value.get("focus"), 2)}
    regimen = value.get("regimen_requested")
    if regimen is None:
        # Only infer when the planner left the field out. An explicit false is
        # its clinical judgement: a safety decision that mentions changing
        # therapy, or a nonpharmacologic first-line answer, is not a request
        # for a dosing regimen.
        regimen = goals[0] in {"treatment", "drug_therapy"}
    if type(regimen) is not bool:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    # Dosing objectives and a primary drug-therapy goal always need a regimen;
    # a secondary mention of drug therapy inside a safety decision does not.
    result["regimen_requested"] = regimen or goals[0] == "drug_therapy" or bool(
        {"dose", "renal_dose"} & set(goals))
    for field, limit in [("medications", 4), ("constraints", 6)]:
        rows = value.get(field, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
        result[field] = list(dict.fromkeys(_text(row) for row in rows))
    for field, limit, state, choices in [
            ("conditions", 4, "status", {"reported", "possible", "excluded"}),
            ("findings", 6, "state", {"present", "absent", "unknown"})]:
        rows = value.get(field, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
        result[field] = []
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"name", state}
                    or not isinstance(row.get(state), str) or row[state] not in choices):
                raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
            result[field].append({"name": _text(row["name"]), state: row[state]})
    result["conditions"] = clean_conditions(result["conditions"])
    setting = value.get("care_setting", "general")
    if not isinstance(setting, str) or setting not in SETTINGS:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    result["care_setting"] = setting
    if value.get("regimen_evidence") is True:
        result["regimen_evidence"] = True
    return result


def entities(profile):
    """Only named entities; absent findings/excluded diagnoses are not positives."""
    conditions = [row["name"] for row in profile.get("conditions", []) if row["status"] != "excluded"]
    medications = profile.get("medications", [])
    ordered = medications + conditions if profile.get("kind") == "drug_question" else conditions + medications
    return list(dict.fromkeys(ordered))


def keywords(profile, original=()):
    # A broad case must not lose its distinguishing finding to generic query
    # hints. Unknown/absent facts stay in the full model/verification profile.
    important = [row["name"] for row in profile["findings"] if row["state"] == "present"]
    return list(dict.fromkeys([*important, *profile["constraints"], *original]))[:8]


def requirements(profile):
    goals = set(profile["objectives"])
    result = ["requested_aspects"]
    if profile["kind"] == "clinical_scenario":
        result.append("case_applicability")
    if goals & {"diagnosis", "differential"}:
        result.append("diagnostic_assessment")
    if "emergency_care" in goals:
        result.append("immediate_actions")
    if "contraindications" in goals:
        result.append("intervention_safety")
    if profile["kind"] in {"drug_disease", "drug_interaction"} or "interaction" in goals:
        result.append("entity_relationship")
    if goals & {"treatment", "drug_therapy"}:
        result.append("treatment_selection")
    # Phase 1: a first-line/later-line drug-therapy question still gathers and
    # reports the documented starting regimen (regimen_evidence=True) even when
    # a missing dose must not mark the whole answer partial (dose_required).
    if profile["regimen_requested"] or profile.get("regimen_evidence"):
        result.append("drug_regimen")
    if profile["regimen_requested"] or profile.get("regimen_evidence") or goals & {"treatment", "drug_therapy"}:
        result.append("important_restrictions")
    return result


_DOSE_WORD = re.compile(
    r"دوز|مقدار|دوزاژ|رژیم|نحوه\s*مصرف|راه\s*مصرف|مسیر\s*تجویز|دفعات|مدت\s*درمان|"
    r"\bdos(?:e|es|ing|age)\b|\bregimen\b|\btitrat|\broute\b|\bfrequency\b|\bduration\b", re.I)


def broad_general_therapy(question, profile):
    """A general 'what drug therapy is appropriate for this condition'
    question, without a specific dosing request. Its answer should include
    documented doses, but a missing dose for an incidental option must not
    mark the whole answer partial when some dosing evidence is supplied."""
    if not question or not profile or profile.get("kind") != "disease_question":
        return False
    if not ({"treatment", "drug_therapy"} & set(profile.get("objectives") or ())):
        return False
    if profile.get("medications"):
        return False
    from .lexical import treatment_selection_without_regimen
    return not (treatment_selection_without_regimen(question) or _DOSE_WORD.search(question))


def primary_and_modifier_conditions(profile):
    """Split reported/possible conditions into (primary, modifiers).

    Secondary comorbid conditions (e.g. hyperlipidemia in a pregnant patient
    with type 2 diabetes) act as clinical modifiers instead of overriding the
    primary condition and population scope.
    """
    active = [
        row["name"] for row in (profile or {}).get("conditions", ()) or ()
        if isinstance(row, dict) and row.get("status") != "excluded" and row.get("name")
    ]
    if not active:
        return [], []
    return [active[0]], active[1:]


def dose_required(profile, question="", query=""):
    """Whether missing dose evidence should make an answer partial.

    The number of conditions mentioned in the question MUST NOT suppress the
    dosing requirement (Phase 3 fix). First-line questions without dosing words
    still skip demanding a regimen; explicit dose objectives, drug questions,
    named drugs, constraints and regimen requests remain strict.
    """
    if not profile or not profile.get("regimen_requested"):
        return False
    from .lexical import treatment_selection_without_regimen
    if question and treatment_selection_without_regimen(question):
        return False
    return True


def for_question(profile, question):
    from .lexical import treatment_selection_without_regimen

    if treatment_selection_without_regimen(question) and (
            {"treatment", "drug_therapy"} & set(profile["objectives"])
            or profile.get("regimen_requested") or profile.get("regimen_evidence")):
        goals = [goal for goal in profile["objectives"] if goal not in {"dose", "renal_dose"}] or ["treatment"]
        return {**profile, "objectives": goals, "regimen_requested": False, "regimen_evidence": True}
    return profile


def question_parts(question):
    # A vignette's sentences, lists and final question belong together. The
    # model can cover several requested aspects without losing the case facts
    # or making another planning call for each newline/question mark.
    return [question.strip().rstrip("؟?؛; \n")]
