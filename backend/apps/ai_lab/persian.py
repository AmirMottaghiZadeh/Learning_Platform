"""Deterministic Persian question understanding for reference retrieval.

The Persian surface forms, Iranian drug names, transliteration and curated
synonyms are versioned CSV data under ``apps/uptodate/search_lexicon``.  This
module resolves them against the live search catalog and returns canonical
English concept labels.  It never calls a model: the planner may still phrase
the query, but it cannot silently drop an entity the lexicon recognized.
"""
from contextlib import contextmanager
from functools import lru_cache
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pickle
import re
import tempfile
import threading

from django.conf import settings

from apps.uptodate import search_concepts, services

_LOCK = threading.Lock()
_RESOLVED = {}
LEXICON_CACHE_VERSION = 1
_ASCII = re.compile(r"[A-Za-z]")
_POPULATIONS = {"pediatric", "neonate", "adult", "geriatric", "pregnancy", "lactation", "patient", "prehospital"}
# Resource-type nouns ("algorithm", "table", ...) tell the discovery planner
# what to open; they are not clinical entities and must not dilute a title or
# paragraph search query. Specific titled algorithms (e.g. "ACLS algorithm")
# remain ordinary concepts.
_GENERIC_RESOURCE_CONCEPTS = {
    "algorithm", "algorithms", "table", "tables", "figure", "figures", "image", "images",
    "graphic", "graphics", "picture", "pictures", "chart", "charts", "diagram", "diagrams",
    "guideline", "guidelines", "article", "articles", "topic", "topics",
}
# A lexicon reading below this confidence is a guess; it may guide the planner
# but it must never be injected into the English query as a fact.
AUGMENT_MIN_SCORE = 0.8
# Persian negation follows the noun ("دیابت ندارد") or precedes it ("بدون دیابت").
_NEGATION_AFTER = re.compile(r"^(?:را\s+)?(?:ندارد|ندارند|نداشت|نداشتند|نیست|نیستند|نبود|نمی\s*باشد|منفی|رد)\b")
_NEGATION_BEFORE = re.compile(r"(?:بدون|عدم|فقدان|فاقد)\s*$")
# Planner filler that says nothing about the clinical concept. It dilutes the
# query embedding (a rheumatoid arthritis question once retrieved darunavir
# interactions) and must never be the semantic search text.
GENERIC_QUERY_TERMS = frozenset(
    "population populations unspecified general pharmacologic pharmacological medications medication management".split())
# An intent that changes what part of an article is evidence.  The hint is the
# same vocabulary the lexical scorer already understands.
_INTENT_HINTS = {
    "dosing": "dosing", "dosage": "dosing dosage", "administration": "administration",
    "adverse": "adverse reactions side effects", "interaction": "interaction",
    "food_interaction": "food interaction", "mechanism": "mechanism", "indications": "indications",
    "contraindications": "contraindications", "warnings": "warnings", "monitoring": "monitoring",
    "diagnosis": "diagnosis evaluation", "differential": "differential diagnosis", "treatment": "treatment",
    "drug_therapy": "drug therapy pharmacotherapy medication", "prevention": "prevention",
    "comparison": "comparison", "pregnancy": "pregnancy", "renal": "renal dosing",
    "overdose": "overdose", "storage": "storage", "brand": "brand names",
}


def _empty():
    return {"subjects": [], "contexts": [], "intents": [], "population": [], "english_terms": [],
            "query": "", "unknown_fa": [], "confirmed": False, "available": False}


def _generic_names():
    """Normalized generic names of the indexed drug monographs; never a scan of bodies."""
    try:
        from . import reference_index
        from .models import ReferenceArticle
        generation = reference_index.active_generation(reference_index.source_stamp())
        if not generation:
            return set()
        names = set()
        titles = ReferenceArticle.objects.filter(
            generation_id=generation, is_directory=False,
            title__icontains="Drug information").values_list("title", flat=True)
        for title in titles.iterator(chunk_size=2000):
            name = title.rsplit(":", 1)[0]
            variants = [name, search_concepts._PAREN.sub("", name), *re.findall(r"\(([^)]*)\)", name)]
            for variant in variants:
                value = search_concepts.normalize(variant)
                if value:
                    names.add(value)
                    names.add(" ".join(search_concepts._SALTS.sub(" ", value).split()))
        return names - {""}
    except Exception:
        # A missing index must degrade to planner-only retrieval, not fail a search.
        return set()


@lru_cache(maxsize=1)
def _build(version):
    root = Path(getattr(settings, "UPTODATE_DB_DIR", "") or "")
    if getattr(settings, "UPTODATE_DB_DIR", "") and (root / "search.db").is_file() and (root / "fts.db").is_file():
        return search_concepts.ConceptLexicon.from_snapshot(root)
    # The live catalog is already materialized in Postgres (162k aliases on the
    # current full generation).  It is the same search.db vocabulary, so the
    # lexicon does not need a second copy of the snapshot on the host.
    try:
        from apps.ai_retrieval.models import RetrievalHead, SearchAlias, SearchConcept
        head = RetrievalHead.objects.select_related("active").first()
        generation = head.active if head else None
        if generation is None or generation.status != "ready" or not generation.catalog_ready:
            return None
        topics = {row[0]: row[1] for row in SearchConcept.objects.filter(
            generation=generation).values_list("source_id", "topic_lists").iterator(chunk_size=5000)}
        queries = SearchAlias.objects.filter(generation=generation).select_related("concept").values_list(
            "alias", "concept__source_id", "weight").iterator(chunk_size=10000)
        return search_concepts.ConceptLexicon.from_catalog(queries, topics, _generic_names())
    except Exception:
        return None


def _cache_directory():
    configured = str(getattr(settings, "AI_LAB_LEXICON_CACHE_DIR", "") or "").strip()
    return Path(configured) if configured else Path(settings.BASE_DIR) / ".cache"


def _generation_key():
    """The active reference generation: aliases and topics live there."""
    try:
        from apps.ai_retrieval.models import RetrievalHead
        head = RetrievalHead.objects.select_related("active").only("active_id").first()
        return str(head.active_id) if head and head.active_id else ""
    except Exception:
        return ""


def _csv_fingerprint():
    """A code deploy can change the curated CSVs without changing the source."""
    try:
        return [[path.name, path.stat().st_size, path.stat().st_mtime_ns]
                for path in sorted(Path(search_concepts.LEXICON_DIR).glob("*.csv"))]
    except OSError:
        return []


def _code_fingerprint():
    """A pickle written by older lexicon code may miss attributes it now needs."""
    try:
        source = Path(search_concepts.__file__).read_bytes()
    except OSError:
        return ""
    return hashlib.sha256(source).hexdigest()[:16]


def _cache_path(version):
    key = hashlib.sha256(json.dumps(
        [LEXICON_CACHE_VERSION, version, _generation_key(), _csv_fingerprint(), _code_fingerprint()],
        sort_keys=True).encode()
    ).hexdigest()[:40]
    return _cache_directory() / f"persian-lexicon-{key}.pickle"


def _prune_cached(keep=2):
    """Bound the cache: an unknown source version once wrote a second 111MB copy."""
    try:
        files = sorted(_cache_directory().glob("persian-lexicon-*.pickle"),
                       key=lambda path: path.stat().st_mtime_ns, reverse=True)
    except OSError:
        return
    for stale in files[keep:]:
        try:
            stale.unlink()
        except OSError:
            pass


def _load_cached(path):
    try:
        with path.open("rb") as handle:
            value = pickle.load(handle)
        return value if isinstance(value, search_concepts.ConceptLexicon) else None
    except Exception:
        return None


def _save_cached(path, value):
    """Atomic, owner-only write; a failed cache is never a failed search."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
        os.chmod(temporary, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            pickle.dump(value, handle, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporary, path)
    except Exception:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


@contextmanager
def _cache_build_lock(path):
    """Let one process build a missing pickle while siblings wait for it.

    Every prefork child used to start ``_build`` at the same time on a cold
    worker, multiplying a ~111MB structure and a ~23s build by the pool size.
    The lock lives in the host temp directory, not the cache directory, so it
    never looks like a stale pickle to pruning.
    """
    lock_path = Path(tempfile.gettempdir()) / (
        "persian-lexicon-" + hashlib.sha256(str(path).encode()).hexdigest()[:16] + ".lock")
    handle = None
    try:
        descriptor = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        handle = os.fdopen(descriptor, "w")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    except Exception:
        if handle is not None:
            handle.close()
            handle = None
    try:
        yield
    finally:
        if handle is not None:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
            handle.close()


def lexicon():
    """One process-wide lexicon per snapshot; shared across processes on disk.

    Building it reads the whole alias catalog (162k rows) and took ~23s in
    production, so the first worker wrote it to disk and every later worker
    or restart loads it instead of rebuilding.  A cache problem falls back to
    the build; it never breaks the search.
    """
    try:
        version = services.snapshot_version()
    except Exception:
        version = ""
    if version in _RESOLVED:
        return _RESOLVED[version]
    with _LOCK:
        if version in _RESOLVED:
            return _RESOLVED[version]
        path = _cache_path(version)
        value = _load_cached(path)
        if value is None:
            with _cache_build_lock(path):
                value = _load_cached(path)
                if value is None:
                    try:
                        value = _build(version)
                    except Exception:
                        return None
                    # An unknown source version (a brief MySQL miss at worker
                    # start) must not become a second cache entry: it would
                    # never be reused.
                    if value is not None and version:
                        _save_cached(path, value)
                        _prune_cached()
        if value is not None:
            _RESOLVED.clear()
            _RESOLVED[version] = value
        _prune_cached()
        return value


def _label(lex, key):
    clean = getattr(lex, "clean_labels", {}).get(key)
    if clean:
        return clean
    if key.startswith("c:"):
        concept = lex.concepts.get(key[2:])
        if concept and concept.label:
            return concept.label
    return ""


def negated(question, phrase):
    """True when the Persian surface form is negated in the question.

    Retrieval hints are appended to an English query, so a negated entity must
    not become a positive search term ("دیابت ندارد" is not a diabetes lookup).
    This is a surface heuristic on the original wording, never a clinical fact.
    """
    if not isinstance(question, str) or not isinstance(phrase, str):
        return False
    text, surface = search_concepts.normalize(question), search_concepts.normalize(phrase)
    if not surface:
        return False
    start = text.find(surface)
    if start < 0:
        return False
    after = text[start + len(surface):].strip()
    before = text[:start].rstrip()
    return bool(_NEGATION_AFTER.match(after) or _NEGATION_BEFORE.search(before))


def english_terms(name):
    """Canonical English labels for one entity name; ASCII names pass through.

    A planner may write a Persian condition or medication into the profile.
    Every downstream stage (regimen attribution, the monograph dose sweep,
    title filters and lexical constraints) matches English source text, so a
    Persian name there silently disables them. An unresolved name is returned
    unchanged rather than dropped.
    """
    if not isinstance(name, str) or not name.strip():
        return []
    value = name.strip()
    if _ASCII.search(value):
        try:
            from . import brands
            ingredients = brands.ingredients_for(value)
        except Exception:
            ingredients = []
        return ingredients or [value]
    nested = analyze(value)
    return list(dict.fromkeys(row["en"] for row in nested.get("subjects", ()) if row.get("en")))


def english_phrase(text):
    """English source vocabulary for a Persian constraint; ASCII passes through."""
    if not isinstance(text, str) or not text.strip():
        return ""
    value = text.strip()
    if _ASCII.search(value):
        return value
    nested = analyze(value)
    labels = [row["en"] for row in nested.get("subjects", ())]
    labels += list(nested.get("contexts", ()))
    labels += [name for name in nested.get("population", ()) if name in _POPULATIONS]
    return " ".join(dict.fromkeys(label for label in labels if label))



# The lexicon emits fine-grained intent labels; question_profile.OBJECTIVES is
# the typed vocabulary the retrieval and ordering code understand. Keep this
# mapping in one place so a dose/contraindication question reaches the same
# regimen/safety guarantees on the deterministic path as a planner profile.
_INTENT_OBJECTIVE = {
    "dosing": "dose", "dosage": "dose", "dosage_forms": "dose", "administration": "dose",
    "renal": "renal_dose",
    "contraindications": "contraindications", "warnings": "contraindications",
    "adverse": "adverse_effects",
    "interaction": "interaction", "food_interaction": "interaction",
    "pregnancy": "pregnancy", "monitoring": "monitoring", "comparison": "comparison",
    "prevention": "prevention", "diagnosis": "diagnosis", "differential": "differential",
    "clinical_features": "diagnosis", "screening": "prevention",
    "treatment": "treatment", "drug_therapy": "drug_therapy", "alternative": "treatment",
    "mechanism": "mechanism", "pharmacokinetics": "mechanism", "indications": "indications",
    "overdose": "emergency_care",
}


def analysis_objectives(analysis):
    """Map lexicon intent labels to bounded question-profile objectives."""
    result = []
    for intent in ((analysis or {}).get("intents") or ()):
        objective = _INTENT_OBJECTIVE.get(intent, intent if intent in {
            "emergency_care", "diagnosis", "differential", "drug_therapy", "treatment",
            "dose", "renal_dose", "adverse_effects", "contraindications", "interaction",
            "pregnancy", "mechanism", "indications", "monitoring", "comparison",
            "prevention", "general"} else None)
        if objective and objective not in result:
            result.append(objective)
    return result


def analysis_lookup_kind(profile, analysis=None, question=""):
    """Choose a monograph lookup only when the named drug is the subject.

    A disease-therapy/guideline question can mention a medication in its
    vignette; it still needs the topic article. A dose, renal/hepatic,
    contraindication, adverse-effect, interaction, pregnancy or monitoring
    question about a named drug needs the drug monograph.
    """
    if not profile or not (profile.get("medications") or ()):
        return "topic"
    objectives = set(profile.get("objectives") or ())
    drug_objectives = {"dose", "renal_dose", "contraindications", "adverse_effects",
                       "interaction", "pregnancy", "monitoring", "indications", "mechanism"}
    if profile.get("kind") == "drug_question" or objectives & drug_objectives:
        return "drug"
    constraints = " ".join(str(item) for item in (profile.get("constraints") or ()))
    if constraints and re.search(
            r"kidney|renal|dialysis|hepatic|liver|pregnan|lactat|breastfeed|older|geriatric|pediatric|neonat",
            constraints, re.I):
        return "drug"
    # A general/diagnosis profile can still be a drug-adjustment or safety
    # question ("minimum interval", "is this form allowed?", "status of use").
    text = question or (analysis or {}).get("query") or ""
    if re.search(r"دوز|دوزینگ|فاصله زمانی|حداقل|حداکثر|کاندید|وضعیت مصرف|مجاز|تنظیم دوز|عوارض|تداخل|منع مصرف|پایش|سطح دارو|ایمنی دارو", text, re.I):
        return "drug"
    return "topic"

def analysis_profile(analysis):
    """Minimal retrieval profile built from the deterministic Persian analysis.

    Used before the planner has returned its own question_profile so the
    first candidate list already knows the recognized conditions, drugs,
    constraints and requested objectives instead of ranking a bare query.
    The planner's validated profile still replaces this on the first search.
    """
    if not isinstance(analysis, dict) or not analysis.get("available"):
        return None
    rows = [
        row for row in (analysis.get("subjects") or ())
        if isinstance(row, dict) and isinstance(row.get("en"), str) and row["en"].strip()
    ]
    from . import lexical
    conditions, medications, seen = [], [], set()
    for row in rows:
        name = lexical.strip_suspicion_qualifiers(row["en"].strip()) or row["en"].strip()
        key = ("c", name.casefold())
        if row.get("kind") in {"condition", "symptom"}:
            if key not in seen:
                seen.add(key)
                conditions.append({"name": name, "status": "reported"})
        elif row.get("kind") == "drug":
            key = ("m", name.casefold())
            if key not in seen:
                seen.add(key)
                medications.append(name)
    constraints = list(dict.fromkeys(
        str(value).strip() for value in [
            *(analysis.get("contexts") or ()),
            *(analysis.get("population") or ()),
        ] if isinstance(value, str) and str(value).strip()
    ))[:6]
    from .question_profile import clean_conditions
    conditions = clean_conditions(conditions)
    objectives = analysis_objectives(analysis)[:4]
    if not objectives:
        objectives = ["general"]
    kind = "drug_question" if medications and not conditions else (
        "drug_disease" if medications and conditions else "disease_question"
    )
    return {
        "kind": kind,
        "objectives": objectives[:4],
        "focus": str(analysis.get("query") or "").strip(),
        "regimen_requested": bool({"treatment", "drug_therapy", "dose", "renal_dose"} & set(objectives)),
        "conditions": conditions[:4],
        "medications": medications[:4],
        "findings": [],
        "constraints": constraints[:6],
        "care_setting": "general",
    }


# Contexts that qualify a condition in the source's own tagging vocabulary.
# They must stay attached to the tag queries ("severe depression"), not be
# reduced to a generic word at the end of a bag-of-words query.
_TAG_MODIFIERS = ("acute", "chronic", "severe", "mild")
_TAG_QUALIFIER_TEMPLATES = {
    "pregnancy": ("{label} in pregnancy", "{label} pregnancy"),
    "postpartum": ("{label} postpartum", "postpartum {label}"),
    "lactation": ("{label} in lactation", "{label} during lactation"),
    "kidney": ("{label} in kidney disease", "{label} kidney disease"),
    "liver": ("{label} in liver disease", "{label} liver disease"),
}
_TREATMENT_PREFIXES = ("medications for ", "drug therapy for ", "drug treatment for ",
                       "treatment of ", "treatment for ", "management of ", "pharmacotherapy for ")
_TREATMENT_SUFFIXES = (" treatment", " therapy", " pharmacotherapy", " management",
                       " medications", " drugs")


def _catalog_alias(lex, phrase):
    """True when the normalized English phrase is a real search.db alias."""
    normalized = search_concepts.normalize(phrase)
    if not normalized:
        return False
    entries = lex.forms.get(normalized) or ()
    return any(entry.source == "search.db" and entry.role == "subject" for entry in entries)


def _contains_catalog_alias(lex, phrase):
    words = search_concepts.normalize(phrase).split()
    for size in range(len(words), 0, -1):
        for start in range(len(words) - size + 1):
            if _catalog_alias(lex, " ".join(words[start:start + size])):
                return True
    return False


def _tag_variants(label):
    value = " ".join(str(label or "").strip().lower().split())
    if not value:
        return []
    variants = [value]
    for prefix in _TREATMENT_PREFIXES:
        if value.startswith(prefix) and len(value) > len(prefix):
            variants.append(value[len(prefix):].strip())
    for suffix in _TREATMENT_SUFFIXES:
        if value.endswith(suffix) and len(value) > len(suffix):
            variants.append(value[:-len(suffix)].strip())
    return list(dict.fromkeys(var for var in variants if var))


_TAG_QUALIFIER_GUARD = frozenset({
    "severe", "mild", "moderate", "acute", "chronic", "psychotic", "psychosis",
    "resistant", "refractory", "postpartum", "antenatal", "prenatal", "pregnancy",
    "pregnant", "lactation", "breastfeeding", "pediatric", "paediatric", "children",
    "child", "infant", "adolescent", "geriatric", "elderly", "bipolar", "seasonal",
})


def _tag_allowed_tokens(question="", analysis=None, profile=None):
    """English vocabulary from the original question and validated profile.

    Used to reject a model-proposed tag that invents an unrequested branch
    (for example 'treatment-resistant' or 'psychotic' in a general severe
    depression question)."""
    parts = []
    if question:
        parts.append(str(question))
        parts.append(english_phrase(question) or "")
    if isinstance(analysis, dict):
        for row in analysis.get("subjects") or ():
            if isinstance(row, dict) and row.get("en"):
                parts.append(str(row["en"]))
        for key in ("contexts", "population", "english_terms"):
            for item in analysis.get(key) or ():
                if isinstance(item, str):
                    parts.append(item)
        if analysis.get("query"):
            parts.append(str(analysis["query"]))
    if isinstance(profile, dict):
        for row in profile.get("conditions") or ():
            name = row.get("name") if isinstance(row, dict) else row
            if isinstance(name, str):
                parts.append(name)
        for item in profile.get("medications") or ():
            if isinstance(item, str):
                parts.append(item)
        for item in profile.get("constraints") or ():
            if isinstance(item, str):
                parts.append(item)
        if isinstance(profile.get("focus"), str):
            parts.append(profile["focus"])
        for row in profile.get("findings") or ():
            if isinstance(row, dict) and row.get("name"):
                parts.append(str(row["name"]))
    return set(search_concepts.normalize(" ".join(parts)).split())


def normalize_tag_queries(values, *, limit=8, question="", analysis=None, profile=None):
    """Validate model-proposed tag queries against the live search catalog.

    Only phrases that resolve to a real search.db alias (exactly or as the
    longest alias inside the phrase) survive; modifiers are never stripped.
    When the original question/analysis/profile is supplied, a tag may not
    invent an unrequested severity, subtype, population or treatment line
    (e.g. treatment-resistant or psychotic in a general severe MD question).
    """
    if not isinstance(values, (list, tuple)):
        return []
    lex = lexicon()
    if lex is None:
        return []
    allowed = _tag_allowed_tokens(question, analysis, profile) if (question or analysis or profile) else None
    result = []
    for raw in values:
        if not isinstance(raw, str):
            continue
        text = raw.strip()
        if len(text) < 2 or len(text) > 120 or re.search(r"sk-[A-Za-z0-9_-]{16,}", text):
            continue
        if not _ASCII.search(text):
            text = english_phrase(text) or text
        normalized = search_concepts.normalize(text)
        if not normalized or not _contains_catalog_alias(lex, normalized):
            continue
        if allowed is not None:
            gated = set(normalized.split()) & _TAG_QUALIFIER_GUARD
            if gated and not gated <= allowed:
                continue
        if normalized not in result:
            result.append(normalized)
        if len(result) >= limit:
            break
    return result


def tag_queries(analysis, question="", profile=None, *, limit=8):
    """Deterministic fallback tag queries for search.db topic discovery.

    The LLM planner's structured tag_queries have priority; this builder keeps
    the same contract when the model is unavailable or omits them. Every
    condition keeps its severity/modifier and treatment intent as separate,
    catalog-validated aliases ("severe depression", "severe depression
    treatment", "major depressive disorder treatment").
    """
    if not isinstance(analysis, dict) or not analysis.get("available"):
        return []
    lex = lexicon()
    if lex is None:
        return []
    profile = profile or {}
    subjects = [row for row in (analysis.get("subjects") or ())
                if isinstance(row, dict) and isinstance(row.get("en"), str) and row["en"].strip()
                and not row.get("confirm")]
    disease_labels, class_labels, other_labels = [], [], []

    def add_label(target, value):
        from . import lexical
        text = lexical.strip_suspicion_qualifiers(value)
        text = " ".join(str(text or "").strip().lower().split())
        if text and text not in target:
            target.append(text)

    for row in (profile.get("conditions") or ()):
        name = row.get("name") if isinstance(row, dict) else row
        if isinstance(row, dict) and row.get("status") == "excluded":
            continue
        add_label(disease_labels, name)
    for row in subjects:
        kind = row.get("kind")
        if kind in {"condition", "symptom"}:
            add_label(disease_labels, row["en"])
        elif kind == "class" or any(str(row["en"]).lower().startswith(p) for p in _TREATMENT_PREFIXES):
            add_label(class_labels, row["en"])
        elif kind in {"drug", "test", "organism", "anatomy"}:
            add_label(other_labels, row["en"])
    for name in (profile.get("medications") or ()):
        if isinstance(name, str):
            add_label(other_labels, name)

    intents = set(analysis.get("intents") or ())
    objectives = set(profile.get("objectives") or ())
    treatment = bool(class_labels or ({"drug_therapy", "treatment", "dosing", "dosage", "alternative"} & intents)
                     or ({"treatment", "drug_therapy", "dose", "renal_dose"} & objectives))
    recognized = {str(item).lower() for item in [
        *(analysis.get("contexts") or ()), *(analysis.get("population") or ())]}
    from . import lexical
    for constraint in (profile.get("constraints") or ()):
        if isinstance(constraint, str) and constraint.strip():
            categories = lexical.context_categories(constraint)
            recognized |= set(categories) if categories else {constraint.strip().lower()}
    modifiers = [value for value in _TAG_MODIFIERS if value in recognized][:2]
    qualifiers = [value for value in _TAG_QUALIFIER_TEMPLATES if value in recognized][:2]

    result = []

    def add(phrase):
        normalized = search_concepts.normalize(phrase)
        if not normalized or normalized in result:
            return
        if not _catalog_alias(lex, normalized):
            return
        result.append(normalized)

    def add_qualified(base):
        for qualifier in qualifiers:
            for template in _TAG_QUALIFIER_TEMPLATES[qualifier]:
                qualified = template.format(label=base)
                if treatment:
                    add(f"{qualified} treatment")
                add(qualified)

    def add_for(label):
        variants = _tag_variants(label)
        for variant in variants[1:]:
            for modifier in (modifiers or []):
                if treatment:
                    add(f"{modifier} {variant} treatment")
                add(f"{modifier} {variant}")
            add_qualified(variant)
            if treatment:
                add(f"{variant} treatment")
                add(f"{variant} pharmacotherapy")
            add(variant)
        for modifier in (modifiers or []):
            if treatment:
                add(f"{modifier} {label} treatment")
            add(f"{modifier} {label}")
        add_qualified(label)
        if treatment:
            add(f"{label} treatment")
            add(f"{label} pharmacotherapy")
        add(label)

    for label in disease_labels + class_labels + other_labels:
        add_for(label)
        if len(result) >= limit:
            break
    return result[:limit]


def analysis_audience(analysis):
    """Map recognized population terms to the retrieval audience enum."""
    population = set((analysis or {}).get("population") or ())
    if population & {"pediatric", "neonate"}:
        return "pediatric"
    if population & {"adult", "geriatric"}:
        return "adult"
    return "general"


def normalize_profile(profile):
    """Replace Persian entity names in a profile with the source's English labels.

    The planner is allowed to write Persian names; the rest of the pipeline is
    not, because regimens, the monograph dose sweep and title filters all match
    English source text. Status, state and every other fact stay untouched, and
    a name the lexicon cannot resolve is kept as written.
    """
    if not isinstance(profile, dict):
        return profile
    from . import lexical
    from .question_profile import clean_conditions
    result = {**profile}
    conditions = {}
    for row in profile.get("conditions", ()):
        if isinstance(row, dict):
            labels = english_terms(row.get("name", ""))
            name = labels[0] if labels else row.get("name", "")
            name = lexical.strip_suspicion_qualifiers(name) or name
            row = {**row, "name": name}
            conditions.setdefault(name, row)
        elif isinstance(row, str):
            labels = english_terms(row)
            value = labels[0] if labels else row
            value = lexical.strip_suspicion_qualifiers(value) or value
            conditions.setdefault(value, value)
    result["conditions"] = clean_conditions(list(conditions.values()))
    medications = []
    for row in profile.get("medications", ()):
        labels = english_terms(row) if isinstance(row, str) else []
        medications.append(labels[0] if labels else row)
    result["medications"] = list(dict.fromkeys(medications))
    constraints = []
    for row in profile.get("constraints", ()):
        phrase = english_phrase(row) if isinstance(row, str) else ""
        constraints.append(phrase or row)
    result["constraints"] = list(dict.fromkeys(constraints))
    return result


def enrich_profile(profile, analysis):
    """Merge deterministic lexicon contexts (pregnancy, renal, pediatric, …)
    into a planner profile. A planner omission must not drop the population
    context the Persian lexicon already recognized."""
    if not isinstance(profile, dict):
        return profile
    from . import lexical
    result = {**profile}
    existing = [str(item).strip() for item in result.get("constraints", [])
                if isinstance(item, str) and str(item).strip()]
    known = set().union(*(lexical.context_categories(item) for item in existing)) if existing else set()
    seen = {item.casefold() for item in existing}
    extras = []
    for value in [*(analysis.get("contexts") or ()), *(analysis.get("population") or ())]:
        term = str(value).strip() if isinstance(value, str) else ""
        if not term:
            continue
        categories = lexical.context_categories(term)
        if categories and categories <= known:
            continue
        if term.casefold() in seen:
            continue
        extras.append(term)
        seen.add(term.casefold())
        known |= categories
    result["constraints"] = list(dict.fromkeys([*extras, *existing]))[:6]
    return result


UPDATE_QUESTION = re.compile(
    r"what['’]?s new|practice changing|به[\s\u200c]?روزرسانی|به[\s\u200c]?روز شده|"
    r"آخرین\s+(?:راهنما|توصیه|شواهد|به[\s\u200c]?روزرسانی)|جدیدترین\s+(?:راهنما|شواهد|توصیه)|"
    r"(?:ژانویه|فوریه|مارس|آوریل|مه|ژوئن|جولای|اوت|سپتامبر|اکتبر|نوامبر|دسامبر|january|february|march|april|may|june|july|august|september|october|november|december)"
    r"[^\n]{0,40}20(?:2[4-9]|3\d)|20(?:2[4-9]|3\d)[^\n]{0,30}(?:guideline|update|trial|approval|warning)|"
    r"کارآزمایی|مطالعه\s+(?:بالینی|تصادفی)|randomi[sz]ed\s+trial|\btrial\b|\bFDA\b|"
    r"تأییدیه|تاییدیه|approval|whats new", re.I)


_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def is_update_question(text):
    return bool(UPDATE_QUESTION.search(str(text or "").translate(_FA_DIGITS)))


def analyze(question):
    """Resolve the Persian question to canonical English concepts.

    Returns a small, bounded profile.  ``confirmed`` is False when the lexicon
    had to use a condition/drug transliteration or an ambiguous shared form;
    the planner is then still authoritative but must keep the entity.
    """
    result = _empty()
    if not isinstance(question, str) or not question.strip():
        return result
    lex = lexicon()
    if lex is None:
        return result
    try:
        tagging = lex.tag(question)
    except Exception:
        return result
    subjects, contexts, intents, population = [], [], [], []
    confirmed = True
    for item in tagging.interpretation():
        if "respelled" in item:
            confirmed = False
            continue
        if item.get("kind") not in {"condition", "drug", "symptom", "test", "class", "organism", "anatomy"}:
            continue
        label = _label(lex, item.get("key", ""))
        if not label:
            continue
        if str(label).strip().lower() in _GENERIC_RESOURCE_CONCEPTS:
            continue
        subjects.append({"fa": item.get("text", ""), "en": label, "kind": item.get("kind", ""),
                         "score": item.get("score"), "confirm": bool(item.get("confirm", False))})
        if item.get("confirm"):
            confirmed = False
    for key in tagging.keys("context"):
        contexts.append(key.split(":", 1)[-1])
    for key in tagging.keys("intent"):
        intents.append(key.split(":", 1)[-1])
    # «بدون عارضه» / «بی‌عارضه» means uncomplicated (no complication), not a
    # request for adverse effects. Keep the intent only when the question also
    # names an actual adverse-effect request.
    if ("adverse" in intents
            and re.search(r"(?:بدون|بی|فاقد)\s*[\u200c ]?عارضه", question)
            and not re.search(r"عوارض|عارضه\s*(?:جانبی|دارویی)|side effect|adverse", question, re.I)):
        intents = [item for item in intents if item != "adverse"]
    for key in tagging.keys("population"):
        population.append(key.split(":", 1)[-1])

    # Iranian brand names (IranDrugBrand) -> English generic ingredient. The
    # reference index only has generic monograph names, so a brand question
    # must resolve before the query/profile is built. Words the lexicon already
    # consumed (dose, condition, intent, ...) are never reconsidered as brands.
    try:
        from . import brands
        consumed = set()
        for span in (*tagging.spans, *tagging.embedded):
            consumed.update(search_concepts.normalize(getattr(span, "text", "")).split())
        resolved_brands = brands.resolve(question, ignore=consumed)
    except Exception:
        resolved_brands = []
    if resolved_brands:
        surfaces = {search_concepts.normalize(item["surface"]) for item in resolved_brands}
        surface_tokens = {token for surface in surfaces for token in surface.split()}
        subjects = [
            row for row in subjects
            if not (row.get("kind") in {"drug", "condition", "symptom"}
                    and search_concepts.normalize(row.get("fa", "")) in surface_tokens)
        ]
        existing = {str(row.get("en", "")).casefold() for row in subjects}
        for item in resolved_brands:
            label = item["ingredient"]
            if not label or label.casefold() in existing:
                continue
            subjects.append({"fa": item["surface"], "en": label, "kind": "drug",
                             "score": 1.0, "confirm": False,
                             "brand": item.get("brand", "")})
            existing.add(label.casefold())

    subjects = list({(row["en"].lower(), row["kind"]): row for row in subjects}.values())[:6]
    contexts = list(dict.fromkeys(contexts))[:6]
    intents = list(dict.fromkeys(intents))[:6]
    population = list(dict.fromkeys(population))[:3]

    concept_terms = [row["en"] for row in subjects] + contexts
    concept_terms += [name for name in population if name in _POPULATIONS and name not in {"prehospital"}]
    # Persian clinical questions often carry the exact English drug/test/trial
    # name (T. gondii, TMP-SMX, GOLD, CD4). The lexicon only resolves what it
    # knows; keep the unrecognized Latin terms so retrieval still sees them.
    latin_words = re.findall(r"[A-Za-z][A-Za-z0-9]*(?:[./-][A-Za-z0-9]+)*", question)
    known = {term.casefold() for term in concept_terms if isinstance(term, str)}
    for word in latin_words:
        cleaned = word.strip(".-/").lower()
        if (len(cleaned) >= 2 and cleaned not in {"the", "and", "with", "for", "from", "that", "this", "are", "was", "not", "but", "may"}
                and cleaned not in known):
            concept_terms.append(word.strip(".-/"))
            known.add(cleaned)
            if len(concept_terms) >= 20:
                break
    if is_update_question(question):
        # Recent-update questions are answered by the source's What's new /
        # Practice Changing Updates articles; expose those terms to retrieval.
        concept_terms.extend(["what's new", "practice changing updates"])
    concept_terms = list(dict.fromkeys(term for term in concept_terms if term))[:22]
    # The retrieval query carries clinical concepts, not generic intent words:
    # "drug therapy pharmacotherapy medication" dilutes both title matching and
    # initial alias lookup. English terms still keep the intent hints for the
    # lexical scorer and retrieval_question.
    terms = list(concept_terms)
    terms += [hint for name in intents for hint in _INTENT_HINTS.get(name, "").split()]
    terms = list(dict.fromkeys(term for term in terms if term))[:22]
    result.update(subjects=subjects, contexts=contexts, intents=intents, population=population,
                  english_terms=terms, query=" ".join(concept_terms),
                  unknown_fa=list(tagging.unknown)[:8], confirmed=confirmed and bool(subjects),
                  available=True)
    return result


def augment(query, analysis, question=""):
    """Keep every confidently recognized lexicon subject in the planner's query.

    A recognized entity is not a suggestion.  If the planner paraphrases or
    switches to Persian, the canonical English label is appended rather than
    letting the retrieval fail on vocabulary the source does not contain.  An
    uncertain reading or a negated entity is deliberately not appended: it
    would turn a guess or an excluded diagnosis into a positive search term.
    """
    if not analysis or not analysis.get("available"):
        return query
    query = (query or "").strip()
    if query and not _ASCII.search(query):
        # The planner answered in Persian; the deterministic query is the only
        # vocabulary the English source can match.  Check this BEFORE appending
        # a label, otherwise the appended label hides the Persian query.
        return analysis.get("query") or query
    labels = [row["en"] for row in analysis.get("subjects", ())
              if row.get("en") and not row.get("confirm")
              and (row.get("score") is None or row.get("score") >= AUGMENT_MIN_SCORE)
              and not negated(question, row.get("fa", ""))]
    if labels:
        words = set(search_concepts.normalize(query).split())
        additions = []
        connectors = {"in", "of", "on", "for", "with", "and", "or", "to", "the", "a", "an", "during"}
        for label in labels:
            # A lexicon concept can be a qualified phrase ("herpes zoster in
            # pregnancy") while the planner's query already names the condition
            # and the profile carries the qualifier. Append only informative
            # missing words instead of duplicating the whole phrase.
            missing = [word for word in search_concepts.normalize(label).split()
                       if word not in words and word not in connectors]
            if missing:
                additions.append(" ".join(missing))
                words.update(missing)
        if additions:
            query = " ".join([query, *additions]).strip()
    return query


def retrieval_question(question, analysis):
    """The question text the lexical scorer should see.

    Scores and intent regexes are bilingual, but their token vocabulary is the
    English source. Appending the canonical terms keeps the original Persian
    facts (negation, population) while giving the scorer the source vocabulary.
    """
    terms = (analysis or {}).get("english_terms") or ()
    if not terms:
        return question
    return f"{question}\n{' '.join(terms)}"


def clinical_query(query, analysis, profile=None):
    """The concept-only query used for the vector embedding.

    The planner is asked to include the population and objective, but it also
    writes filler ("population unspecified general population", "pharmacologic
    treatment medications"). Embedded as-is, that filler dominates the vector
    and pulls unrelated articles. This keeps the recognized entities, the
    profile's condition/medication names and the meaningful query words.
    """
    terms = [row["en"] for row in (analysis or {}).get("subjects", ()) if row.get("en")]
    for row in (profile or {}).get("conditions", ()):
        name = row.get("name") if isinstance(row, dict) else row
        if isinstance(name, str) and name.strip():
            terms.append(name.strip())
    for name in (profile or {}).get("medications", ()):
        if isinstance(name, str) and name.strip():
            terms.append(name.strip())
    for constraint in (profile or {}).get("constraints", ()):
        if isinstance(constraint, str) and constraint.strip():
            from . import lexical
            if lexical.context_categories(constraint):
                terms.append(" ".join(sorted(lexical.scope_words(constraint))))
    for token in (query or "").split():
        clean = token.strip(".,;:()[]").lower()
        if clean and clean not in GENERIC_QUERY_TERMS:
            terms.append(token.strip(".,;:()[]"))
    seen, words = set(), []
    for term in terms:
        for token in term.split():
            key = token.lower()
            if key and key not in seen:
                seen.add(key)
                words.append(token)
    return " ".join(words)


def clinical_queries(query, analysis, profile=None, *, max_queries=4):
    """Build structured multi-queries for distinct aspects of a question.

    Replaces a single flat bag-of-words embedding string with focused natural
    queries: (1) core condition + context, (2) treatment/pharmacotherapy/dosing
    when requested, (3) per-drug dosing/management queries for named drugs, and
    (4) distinct secondary clinical objectives (monitoring, contraindications,
    adverse effects, diagnosis, comparison).
    """
    profile = profile or {}
    conditions = [
        str(row.get("name", "") if isinstance(row, dict) else row).strip()
        for row in (profile.get("conditions") or ())
        if not (isinstance(row, dict) and row.get("status") == "excluded")
        and str(row.get("name", "") if isinstance(row, dict) else row).strip()
    ]
    if not conditions:
        conditions = [
            row["en"].strip() for row in (analysis or {}).get("subjects", ())
            if row.get("en") and row.get("kind") in {"condition", "symptom"}
        ]
    medications = [
        str(name).strip() for name in (profile.get("medications") or ())
        if isinstance(name, str) and name.strip()
    ]
    if not medications:
        medications = [
            row["en"].strip() for row in (analysis or {}).get("subjects", ())
            if row.get("en") and row.get("kind") == "drug"
        ]
    from . import lexical
    constraints = []
    for item in (profile.get("constraints") or ()):
        if isinstance(item, str) and item.strip() and lexical.context_categories(item):
            label = " ".join(sorted(lexical.scope_words(item)))
            if label and label not in constraints:
                constraints.append(label)
    for item in [*(analysis or {}).get("contexts", ()), *(analysis or {}).get("population", ())]:
        if isinstance(item, str) and item.strip() and item.strip() in _POPULATIONS:
            if item.strip() not in constraints:
                constraints.append(item.strip())

    objectives = [obj for obj in (profile.get("objectives") or ()) if isinstance(obj, str)]
    primary_subject = ", ".join(conditions[:2] or medications[:2])

    def context_phrase_for(text):
        present = set(re.findall(r"[a-z0-9]+", str(text or "").casefold()))
        missing = []
        for constraint in constraints[:2]:
            words = re.findall(r"[a-z0-9]+", constraint.casefold())
            if words and not set(words) <= present:
                missing.append(constraint)
        return (" in " + " ".join(missing)) if missing else ""
    queries = []
    seen_sets = []
    _connectors = frozenset({"in", "of", "for", "with", "and", "or", "the", "a", "an", "during", "to"})

    def add(text):
        cleaned = " ".join(str(text or "").split()).strip()
        if not cleaned or cleaned.casefold() in {q.casefold() for q in queries}:
            return
        word_set = frozenset(
            w.strip(".,;:()[]").casefold() for w in cleaned.split()
            if w.strip(".,;:()[]").casefold() not in _connectors
        )
        # Skip near-identical queries whose content-word set already exists.
        if word_set and any(word_set == existing for existing in seen_sets):
            return
        queries.append(cleaned)
        if word_set:
            seen_sets.append(word_set)

    # 1) Core natural query (planner's concept query + primary condition/context).
    base = clinical_query(query, analysis, profile)
    if primary_subject:
        main_aspect = objectives[0].replace("_", " ") if objectives and objectives[0] != "general" else ""
        subject_text = f"{primary_subject} {main_aspect}" if main_aspect else primary_subject
        add(f"{subject_text}{context_phrase_for(subject_text)}")
    add(base)

    # 2) Dedicated dosing/pharmacotherapy query when treatment or regimen is asked.
    regimen = lexical.regimen_evidence(profile) or bool(
        {"treatment", "drug_therapy", "dose", "renal_dose"} & set(objectives)
    )
    if regimen and primary_subject:
        add(f"{primary_subject}{context_phrase_for(primary_subject)} pharmacotherapy dosing regimen titration")

    # 3) Per-medication focused query (up to 2 named drugs).
    for med in medications[:2]:
        med_subject = (f"{med} dosing administration in {conditions[0]}"
                       if conditions else f"{med} dosing administration")
        add(f"{med_subject}{context_phrase_for(med_subject)}")

    # 4) Distinct secondary clinical objective query.
    secondary_hints = {
        "monitoring": "monitoring follow-up targets",
        "contraindications": "contraindications precautions drugs to avoid",
        "adverse_effects": "adverse effects safety warnings",
        "interaction": "drug interactions management",
        "diagnosis": "diagnosis evaluation criteria",
        "differential": "differential diagnosis distinguishing features",
        "comparison": "comparison preferred selection",
    }
    for obj in objectives[1:]:
        if obj in secondary_hints and primary_subject:
            add(f"{primary_subject}{context_phrase_for(primary_subject)} {secondary_hints[obj]}")

    return queries[:max(1, max_queries)]


def entity_terms(question, profile=None, analysis=None):
    """English entity labels for a profile the planner wrote in Persian."""
    analysis = analysis or analyze(question)
    labels = [row["en"] for row in analysis.get("subjects", ())]
    for field in ("conditions", "medications"):
        for row in (profile or {}).get(field, ()):
            name = row.get("name") if isinstance(row, dict) else None
            if name and not _ASCII.search(name):
                nested = analyze(name)
                labels.extend(item["en"] for item in nested.get("subjects", ()))
    return list(dict.fromkeys(label for label in labels if label))
