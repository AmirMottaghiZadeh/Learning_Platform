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
            "True for dosing, general pharmacotherapy/first-line treatment or a requested full therapeutic regimen. "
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


def validate(value):
    """Reject malformed/unbounded model metadata before any source query."""
    if not isinstance(value, dict) or set(value) - set(SCHEMA["properties"]):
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
    setting = value.get("care_setting", "general")
    if not isinstance(setting, str) or setting not in SETTINGS:
        raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
    result["care_setting"] = setting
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
    if profile["regimen_requested"]:
        result.append("drug_regimen")
    if profile["regimen_requested"] or goals & {"treatment", "drug_therapy"}:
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
    from .lexical import first_line_without_regimen
    return not (first_line_without_regimen(question) or _DOSE_WORD.search(question))


def dose_required(profile, question="", query=""):
    """Whether missing dose evidence should make an answer partial.

    A broad 'how is this condition treated' question with several comorbid
    conditions asks for treatment choices and their documented regimens, not
    a dose line for every option its retrieved articles mention. A first-line
    question without dosing words also does not demand a regimen for each
    class. Explicit dose objectives, drug monographs, a named drug, a
    qualifier (pregnancy/renal) and single-condition regimen questions stay
    strict.
    """
    if not profile or not profile.get("regimen_requested"):
        return False
    from .lexical import first_line_without_regimen
    if question and first_line_without_regimen(question):
        return False
    goals = set(profile.get("objectives") or ())
    if profile.get("kind") == "drug_question" or goals & {"dose", "renal_dose"}:
        return True
    conditions = [c for c in profile.get("conditions", ())
                  if isinstance(c, dict) and c.get("status") != "excluded"]
    # Judge dosing from the patient's own wording, not a planner paraphrase.
    text = question or query or ""
    # A question naming several conditions and not asking for a dose is a
    # therapy-selection question; one missing dose line must not make it
    # partial, even when a population qualifier is present.
    if (question and len(conditions) >= 2 and not _DOSE_WORD.search(text)
            and profile.get("kind") != "drug_question" and not goals & {"dose", "renal_dose"}):
        return False
    if profile.get("constraints") or profile.get("medications"):
        return True
    return True


def for_question(profile, question):
    from .lexical import first_line_without_regimen

    if first_line_without_regimen(question) and {"treatment", "drug_therapy"} & set(profile["objectives"]):
        goals = [goal for goal in profile["objectives"] if goal not in {"dose", "renal_dose"}]
        return {**profile, "objectives": goals, "regimen_requested": False}
    return profile


def question_parts(question):
    # A vignette's sentences, lists and final question belong together. The
    # model can cover several requested aspects without losing the case facts
    # or making another planning call for each newline/question mark.
    return [question.strip().rstrip("؟?؛; \n")]
