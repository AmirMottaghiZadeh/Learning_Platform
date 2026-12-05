"""Deterministic Persian question understanding for reference retrieval.

The Persian surface forms, Iranian drug names, transliteration and curated
synonyms are versioned CSV data under ``apps/uptodate/search_lexicon``.  This
module resolves them against the live search catalog and returns canonical
English concept labels.  It never calls a model: the planner may still phrase
the query, but it cannot silently drop an entity the lexicon recognized.
"""
from functools import lru_cache
from pathlib import Path
import re
import threading

from django.conf import settings

from apps.uptodate import search_concepts, services

_LOCK = threading.Lock()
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


def lexicon():
    """One process-wide lexicon per snapshot version; builds at most once."""
    try:
        version = services.snapshot_version()
    except Exception:
        version = ""
    if _build.cache_info().currsize == 0:
        with _LOCK:
            try:
                return _build(version)
            except Exception:
                return None
    try:
        return _build(version)
    except Exception:
        return None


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
