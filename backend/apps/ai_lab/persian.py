"""Deterministic Persian question understanding for reference retrieval.

The Persian surface forms, Iranian drug names, transliteration and curated
synonyms are versioned CSV data under ``apps/uptodate/search_lexicon``.  This
module resolves them against the live search catalog and returns canonical
English concept labels.  It never calls a model: the planner may still phrase
the query, but it cannot silently drop an entity the lexicon recognized.
"""
from functools import lru_cache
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
# An intent that changes what part of an article is evidence.  The hint is the
# same vocabulary the lexical scorer already understands.
_INTENT_HINTS = {
    "dosing": "dosing", "dosage": "dosing dosage", "administration": "administration",
    "adverse": "adverse reactions side effects", "interaction": "interaction",
    "food_interaction": "food interaction", "mechanism": "mechanism", "indications": "indications",
    "contraindications": "contraindications", "warnings": "warnings", "monitoring": "monitoring",
    "diagnosis": "diagnosis evaluation", "treatment": "treatment", "prevention": "prevention",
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
            try:
                value = _build(version)
            except Exception:
                return None
            # An unknown source version (a brief MySQL miss at worker start)
            # must not become a second cache entry: it would never be reused.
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
        subjects.append({"fa": item.get("text", ""), "en": label, "kind": item.get("kind", ""),
                         "score": item.get("score"), "confirm": bool(item.get("confirm", False))})
        if item.get("confirm"):
            confirmed = False
    for key in tagging.keys("context"):
        contexts.append(key.split(":", 1)[-1])
    for key in tagging.keys("intent"):
        intents.append(key.split(":", 1)[-1])
    for key in tagging.keys("population"):
        population.append(key.split(":", 1)[-1])

    subjects = list({(row["en"].lower(), row["kind"]): row for row in subjects}.values())[:6]
    contexts = list(dict.fromkeys(contexts))[:6]
    intents = list(dict.fromkeys(intents))[:6]
    population = list(dict.fromkeys(population))[:3]

    terms = [row["en"] for row in subjects] + contexts
    terms += [hint for name in intents for hint in _INTENT_HINTS.get(name, "").split()]
    terms += [name for name in population if name in _POPULATIONS and name not in {"prehospital"}]
    terms = list(dict.fromkeys(term for term in terms if term))[:16]
    result.update(subjects=subjects, contexts=contexts, intents=intents, population=population,
                  english_terms=terms, query=" ".join(terms)[:240],
                  unknown_fa=list(tagging.unknown)[:8], confirmed=confirmed and bool(subjects),
                  available=True)
    return result


def augment(query, analysis):
    """Keep every lexicon subject in the planner's English query.

    A recognized entity is not a suggestion.  If the planner paraphrases or
    switches to Persian, the canonical English label is appended rather than
    letting the retrieval fail on vocabulary the source does not contain.
    """
    if not analysis or not analysis.get("available"):
        return query
    query = (query or "").strip()
    if query and not _ASCII.search(query):
        # The planner answered in Persian; the deterministic query is the only
        # vocabulary the English source can match.  Check this BEFORE appending
        # a label, otherwise the appended label hides the Persian query.
        return analysis.get("query") or query
    labels = [row["en"] for row in analysis.get("subjects", ()) if row.get("en")]
    if labels:
        words = set(search_concepts.normalize(query).split())
        missing = [label for label in labels
                   if not set(search_concepts.normalize(label).split()) <= words]
        if missing:
            query = " ".join([query, *missing])[:240].strip()
    return query


def retrieval_question(question, analysis):
    """The question text the lexical scorer should see.

    Scores and intent regexes are bilingual, but their token vocabulary is the
    English source.  Appending the canonical terms keeps the original Persian
    facts (negation, population) while giving the scorer the source vocabulary.
    """
    terms = (analysis or {}).get("english_terms") or ()
    if not terms:
        return question
    return f"{question}\n{' '.join(terms)}"[:1200]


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
