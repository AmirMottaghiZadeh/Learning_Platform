"""Direct evidence lookup: indexed source tagging, lexical rank and vector rank."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import replace
from functools import reduce
from functools import lru_cache
import json
import operator
import threading
import uuid
import re
from types import SimpleNamespace

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.core.cache import caches
from django.db import connections, close_old_connections, transaction
from django.db.models import F
from django.db.models import TextField
from django.db.models.functions import Cast, Length
from django.db.models import Q
from django.db.utils import OperationalError
from django.utils.crypto import salted_hmac

from apps.billing.enforcement import require_feature
from apps.core.exceptions import PlatformAPIError
from apps.ai_lab import lexical, monographs, question_profile as profiles, reference_index, telemetry
from apps.ai_lab.models import ReferenceArticle, ReferenceParagraph, ReferenceSection
from apps.ai_lab.provider import ProviderError, check_deadline
from apps.ai_lab.passages import Passage
from apps.uptodate import services as uptodate
from apps.uptodate.search_catalog import SearchCatalog, normalize
from . import embeddings, evidence, hierarchy, indexing, monograph_facts, regimens, vectors
from .models import ReferenceMedia, RetrievalHead, SearchAlias, SearchChunk
from .chunking import BRAND_DB_PATTERN, token_count
from .query_terms import query_text
from .scope import SourceScope


def _test_owns_connection():
    """True when closing the connection would break the running TestCase."""
    return settings.RUNNING_TESTS and threading.current_thread() is threading.main_thread()


# Paragraphs that carry original source text even though the chunk index does
# not number them: short dose labels, complex tables (rowspan/colspan) and
# long prose blocks. They are admitted when they sit inside a selected section
# or subtree, so a dosing table in the right section reaches the writer.
RETRIEVABLE_EXCLUSIONS_Q = (
    Q(retrieval_number__isnull=False)
    | Q(exclusion_reason__in=["too_short", "complex_table", "too_long"])
)


def reciprocal_rank_fusion(rankings, weights=None):
    scores = {}
    weights = weights or (1.0,) * len(rankings)
    for ranking, weight in zip(rankings, weights):
        for position, identifier in enumerate(dict.fromkeys(ranking), 1):
            scores[identifier] = scores.get(identifier, 0) + weight / (60 + position)
    return scores



def merge_media_duplicates(passages):
    """One original table/image cited from several articles stays one passage."""
    merged, index = [], {}
    for passage in passages:
        if not passage.media:
            merged.append(passage)
            continue
        record = passage.media[0]
        key = record.get("key") or (record.get("title"), record.get("graphic_hash"))
        if key not in index:
            index[key] = len(merged)
            merged.append(passage)
            continue
        position = index[key]
        existing = merged[position]
        relations = list(existing.relations)
        for relation in passage.relations:
            if relation not in relations:
                relations.append(relation)
        if len(relations) != len(existing.relations):
            merged[position] = replace(existing, relations=tuple(relations))
    return merged

@contextmanager
def statement_timeout(milliseconds):
    """Bound one reference-search statement so FTS cannot consume the deadline."""
    connection = connections[indexing.alias()]
    if not milliseconds or connection.vendor != "postgresql":
        yield
        return
    with transaction.atomic(using=indexing.alias()):
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = %s", [int(milliseconds)])
        yield


# Fused scores are normalized to the best candidate; a prior may add at most
# this fraction of that score. The old raw +0.02 scope bonus was larger than a
# whole channel's top hit, so a wrong scope outvoted the global vector rank.
PRIORITY_SCALE = 0.6


def concept_terms(query, intent):
    hints = set(lexical.tokens(lexical.HINTS.get(intent, "")))
    generic = {"major", "important", "significant", "common", "first", "second", "third", "line",
               "recommended", "recommendation", "recommendations", "initial", "regimen", "regimens",
               "medication", "medications", "pediatric", "paediatric", "pharmacologic", "pharmacological"}
    if intent == "adverse_effects":
        generic.update({"serious", "severe", "key", "main", "principal"})
    return [w for w in dict.fromkeys(lexical.tokens(query))
            if w.isascii() and w not in lexical.STOP_WORDS and w not in hints and w not in generic][:24]


def query_context(query, *, question="", **kwargs):
    context = lexical.search_context(question or query, [query], **kwargs)
    qualifiers = set(lexical.tokens(query)) & {"important", "major", "serious", "significant"}
    if "adverse_effects" in context.intents and qualifiers:
        context = replace(context, aspects=tuple(dict.fromkeys([*context.aspects, *sorted(qualifiers)])))
    return context


@lru_cache(maxsize=2)
def drug_name_catalog(source_generation):
    """Small title metadata only, never a scan of article bodies at question time."""
    names = {}
    for identifier, title in ReferenceArticle.objects.filter(generation_id=source_generation,
            is_directory=False, title__icontains="drug information").values_list("source_id", "title"):
        root = tuple(normalize(title.split(":",1)[0].split("(",1)[0]).split())
        if root and len(root) <= 6:
            names.setdefault(root, []).append((identifier,title))
    # Source prose often says "insulin" while the monograph is titled
    # "Insulins: Drug information"; expose the singular alias for a one-word
    # plural monograph name so treatment-drug detection finds it.
    for root, rows in list(names.items()):
        if len(root) == 1 and len(root[0]) >= 5 and root[0].endswith("s"):
            names.setdefault((root[0][:-1],), rows)
    return names


# A title catalog is small, immutable per generation and far cheaper than
# ranking the whole chunk corpus with an OR query. The shared stemmer lives in
# lexical so monograph block matching reads the same stems.
_title_stem = lexical.title_stem


@lru_cache(maxsize=2)
def article_title_catalog(source_generation):
    """Normalized title tokens and prepared condition scope per article.

    Loaded once per generation. ``prepare_scope`` is computed here instead of
    per condition call: condition matching runs over every title, and
    re-tokenizing all titles for each new condition cost seconds.
    """
    rows = []
    for source_id, title in ReferenceArticle.objects.filter(
            generation_id=source_generation, is_directory=False
    ).values_list("source_id", "title"):
        scope = regimens.prepare_scope(title)
        if scope is None:
            continue
        rows.append((source_id, title, scope[1], scope))
    return tuple(rows)


@lru_cache(maxsize=64)
def _title_condition_candidates_cached(source_generation, clean_conditions, term_stems, limit, min_ratio):
    condition_groups = []
    for cond in clean_conditions:
        group = {_title_stem(token) for token in lexical.tokens(cond)
                 if token not in lexical.STOP_WORDS and not token.isdigit()}
        if group:
            condition_groups.append(group)
    if not clean_conditions and not term_stems:
        return ()
    prepared_conditions = [
        regimens.prepare_condition(cond) for cond in clean_conditions]
    scored = []
    for source_id, title, title_stems, scope in article_title_catalog(source_generation):
        strong = sum(
            1 for prepared in prepared_conditions
            if regimens.condition_matches_prepared(prepared, scope))
        ratio = max((len(group & title_stems) / len(group) for group in condition_groups), default=0.0)
        term_overlap = len(term_stems & title_stems)
        if strong == 0 and ratio < min_ratio and term_overlap == 0:
            continue
        scored.append((-strong, -ratio, -term_overlap, len(title), source_id, title))
    scored.sort()
    rows = tuple((source_id, title) for *_, source_id, title in scored)
    return rows[:limit] if limit else rows


def title_condition_candidates(source_generation, conditions=(), terms=(), *,
                               limit=40, min_ratio=0.5):
    """``(source_id, title)`` rows whose titles match conditions/terms by stems.

    Results are cached per generation and normalized terms; title metadata is
    immutable for a generation.
    """
    clean_conditions = tuple(dict.fromkeys(
        str(cond).strip() for cond in conditions if str(cond).strip()))
    term_stems = frozenset(
        _title_stem(token) for token in terms
        if token and token not in lexical.STOP_WORDS)
    return list(_title_condition_candidates_cached(
        str(source_generation), clean_conditions, term_stems,
        int(limit) if limit else 0, float(min_ratio)))


@lru_cache(maxsize=128)
def _title_stem_matches_cached(source_generation, stems, limit):
    matches = []
    for source_id, title, title_stems, _scope in article_title_catalog(source_generation):
        overlap = len(stems & title_stems)
        if overlap:
            matches.append((-overlap, len(title), source_id))
    matches.sort()
    return tuple(source_id for _, _, source_id in matches[:limit])


def inherit_subtree_scores(passages, subtree_ids, passage_vector_scores, *, article_scores=None):
    """Give hierarchy-loaded subtree paragraphs an inherited similarity score.

    A paragraph loaded because it belongs to a winning section subtree often
    has no chunk hit of its own. Without a score it enters ordering as 0 and
    lands behind every scored paragraph. Inherit the best cosine score of the
    same section (or a fraction of the article's best). ``article_scores``
    carries the best candidate cosine per article, so an article discovered
    only by the hierarchy (its chunks were outside ``chosen``) still gets a
    grounded inherited score. Mutates and returns ``passage_vector_scores``.
    """
    if not subtree_ids or not (passage_vector_scores or article_scores):
        return passage_vector_scores
    section_best, article_best = {}, {
        article_id: float(score) for article_id, score in (article_scores or {}).items()
    }
    for passage in passages:
        sim = passage_vector_scores.get(passage.id)
        if sim is None:
            continue
        key = (passage.article_id, tuple(passage.heading_path or ()) or (passage.section,))
        section_best[key] = max(section_best.get(key, 0.0), sim)
        article_best[passage.article_id] = max(article_best.get(passage.article_id, 0.0), sim)
    for passage in passages:
        if passage.id not in subtree_ids or passage.id in passage_vector_scores or passage.media:
            continue
        key = (passage.article_id, tuple(passage.heading_path or ()) or (passage.section,))
        base = section_best.get(key)
        inherited = base * 0.98 if base is not None else article_best.get(passage.article_id, 0.0) * 0.85
        if inherited > 0:
            passage_vector_scores[passage.id] = inherited
    return passage_vector_scores


# Qualifiers that describe a narrower/conflicting subtype or treatment line
# than the condition the profile asks about. A tag-ranked title may not pull
# one of these branches into the scope unless the profile/question names it.
_TAG_CONFLICT_QUALIFIERS = frozenset({
    "pulmonary", "portal", "intracranial", "ocular", "secondary", "resistant",
    "refractory", "psychotic", "bipolar", "seasonal", "nocturnal", "postpartum",
    "antenatal", "prenatal", "gestational", "maternal", "palliative",
})
_CONTEXT_IMPLIED_QUALIFIERS = {
    "postpartum": frozenset({"pregnancy", "postpartum"}),
    "antenatal": frozenset({"pregnancy"}),
    "prenatal": frozenset({"pregnancy"}),
    "gestational": frozenset({"pregnancy"}),
    "maternal": frozenset({"pregnancy"}),
}


_GENERIC_TAG_ALIASES = frozenset({
    "adult", "adults", "pediatric", "paediatric", "child", "children", "infant", "infants",
    "neonate", "neonates", "neonatal", "geriatric", "elderly", "pregnant", "pregnancy",
    "patient", "patients", "patient education", "drug", "drugs", "medication", "medications",
    "treatment", "therapy", "management", "disease", "diseases", "disorder", "disorders",
    "syndrome", "condition", "conditions", "acute", "chronic", "severe", "mild",
    "uncomplicated", "complicated", "simple", "complex", "antibiotic", "antibiotics",
    "analgesic", "analgesics", "attention", "risk", "risks", "recurrence", "recurrent",
    "primary", "secondary", "initial", "first", "second", "multiple", "asymptomatic",
    "symptomatic", "prevention", "screening", "evaluation", "diagnosis", "comparison",
    "pharmacotherapy", "drug therapy",
})


_GENERIC_CONDITION_TAG_WORDS = frozenset({
    "uncomplicated", "complicated", "simple", "complex", "recurrent", "recurrence",
    "primary", "secondary", "initial", "first", "second", "line", "attention", "risk",
    "multiple", "asymptomatic", "symptomatic", "treatment", "therapy", "management",
    "evaluation", "diagnosis", "acute", "chronic", "severe", "mild", "moderate",
}) | evidence.GENERIC_CONDITION_WORDS | lexical.SUSPICION_QUALIFIERS


def condition_tag_ids(tag_queries, tag_groups, profile):
    """Topic IDs from tag queries that actually name the asked condition.

    search.db's curated topic lists are the authority for synonym-titled
    articles (e.g. focal seizures -> "Initial treatment of epilepsy in
    adults", whose title does not contain focal/seizure). Only groups whose
    tag query shares a condition token are trusted; unrelated fuzzy alias
    matches never become condition authority.
    """
    words = set()
    for row in (profile or {}).get("conditions", ()) or ():
        name = row.get("name", "") if isinstance(row, dict) else str(row)
        if isinstance(row, dict) and row.get("status") == "excluded":
            continue
        words.update(word for word in lexical.tokens(name)
                     if word not in lexical.STOP_WORDS
                     and word not in lexical.SUSPICION_QUALIFIERS
                     and word not in _GENERIC_CONDITION_TAG_WORDS)
    trusted = set()
    for query_text, group in zip(tag_queries or (), tag_groups or ()):
        if set(lexical.tokens(str(query_text))) & words:
            trusted.update(str(identifier) for identifier in (group or ()))
    return trusted


_NON_DRUG_TITLE = re.compile(
    r"\b(?:epidemiology|etiology|pathogenesis|mindfulness|behavioral activation|"
    r"cognitive[- ]behavioral|psychotherapy|diagnosis|clinical features)\b", re.I)
_DRUG_TITLE = re.compile(
    r"\b(?:drug|medication|antidepressant|pharmacolog|pharmacotherap|dosing|dose|prescription)\b", re.I)


def _title_conflicts_with_profile(title, profile_text, context_canon=()):
    lower = str(title or "").lower()
    if re.search(r"\b(?:guideline links|practice guidelines?|society guidelines?)\b", lower):
        return True
    for qualifier in _TAG_CONFLICT_QUALIFIERS:
        if not re.search(rf"(?<![a-z]){re.escape(qualifier)}(?![a-z])", lower):
            continue
        if qualifier in profile_text:
            continue
        implied = _CONTEXT_IMPLIED_QUALIFIERS.get(qualifier, frozenset())
        if context_canon and implied & set(context_canon):
            continue
        return True
    return False


def _profile_text(profile, query=""):
    parts = [str(query or "")]
    if isinstance(profile, dict):
        parts.extend(str(row.get("name", "") if isinstance(row, dict) else row)
                     for row in (profile.get("conditions") or ()))
        parts.extend(str(item) for item in (profile.get("constraints") or ()))
        parts.extend(str(item) for item in (profile.get("medications") or ()))
        parts.extend(str(row.get("name", "")) for row in (profile.get("findings") or ())
                     if isinstance(row, dict))
        if isinstance(profile.get("focus"), str):
            parts.append(profile["focus"])
    return " ".join(parts).lower()


def _primary_condition_core(profile):
    """Stem group of the primary condition with context words removed."""
    for row in (profile or {}).get("conditions", ()):
        if isinstance(row, dict) and row.get("status") == "excluded":
            continue
        name = row.get("name", "") if isinstance(row, dict) else str(row)
        stems = []
        for word in lexical.tokens(name):
            if (word in lexical.STOP_WORDS or word in lexical.SUSPICION_QUALIFIERS
                    or word in evidence.CONDITION_QUALIFIERS or word.isdigit()):
                continue
            if lexical.context_categories(word):
                continue
            stems.append(_title_stem(word))
        if stems:
            return frozenset(stems)
    return frozenset()


class HybridRetriever:
    def __init__(self, request, *, generation=None, check_cancelled=lambda:None):
        self.request, self.consumed = request, set()
        self.scope = SourceScope()
        self.scope_article = None
        self.search_count = 0
        self.spell_correction = ""
        self.lexical_timeout = False
        self._article_cache = {}
        self._section_cache = {}
        self._label_cache = {}
        self._catalog_cache = {}
        self._tag_candidate_ids = []
        self._scope_fallback_stage = ""
        self._scope_fallback_reason = ""
        self._scope_fallback_added_roots = []
        self._scope_fallback_global_roots = []
        self._scope_fallback_attempts = 0
        # When an exhausted article allowance rejects every candidate, the
        # search must surface the plan limit (402) instead of reporting a
        # fabricated "no evidence" answer.
        self._quota_error = None
        self.check_cancelled = check_cancelled
        require_feature(request, "uptodate")
        self.stamp = reference_index.source_stamp()
        source = reference_index.active_generation(self.stamp)
        if generation is None:
            head = RetrievalHead.objects.filter(pk=self.stamp.identity).select_related("active").first()
            generation = head.active if head else None
            if generation and generation.scope != "full":
                raise ProviderError("HYBRID_INDEX_NOT_READY")
        if (generation is None or generation.status != "ready" or not generation.catalog_ready
                or generation.source_revision != self.stamp.revision or generation.source_generation != source):
            raise ProviderError("HYBRID_INDEX_NOT_READY")
        self.generation = generation

    def validate(self, *, fresh=False):
        if (reference_index.source_stamp(fresh=fresh) != self.stamp
                or reference_index.active_generation(self.stamp, fresh=fresh) != self.generation.source_generation):
            raise ProviderError("REFERENCE_INDEX_STALE")

    def _note_denial(self, exc):
        """Remember a quota rejection so an all-denied search raises it."""
        if getattr(exc, "code", None) == "QUOTA_EXCEEDED" and self._quota_error is None:
            self._quota_error = exc
        return False

    def permitted(self, identifier):
        try:
            require_feature(self.request, "uptodate", item=identifier, consume=False)
            return True
        except PlatformAPIError as exc:
            return self._note_denial(exc)

    def register_related(self, parent, target, *, kind="source_link"):
        if self.scope.pinned:
            # Article-scoped search already bound every linked topic; never
            # widen it to other articles discovered during retrieval.
            return str(target) in set(self.scope.ids)
        if not settings.AI_LAB_TAG_SCOPED_SEARCH or not self.scope.established:
            return True
        return self.scope.follow(parent, target, limit=max(1, settings.AI_LAB_SOURCE_CONTEXT_LINKED_ARTICLES), kind=kind)

    def _joint_condition_article_ids(self, profile, *, limit=12):
        """Articles whose titles cover every active condition of a multi-condition question.

        A co-condition chapter can be absent from each individual condition's
        topic list (e.g. "Treatment of hypertension in asthma and COPD" for
        asthma + hypertension). Title metadata is immutable, so this scan is
        cheap and never queries paragraphs or embeddings.
        """
        names = [
            str(row.get("name", "") if isinstance(row, dict) else row).strip()
            for row in (profile or {}).get("conditions", ()) or ()
            if not (isinstance(row, dict) and row.get("status") == "excluded")
            and str(row.get("name", "") if isinstance(row, dict) else row).strip()
        ]
        if len(names) < 2:
            return []
        prepared = [regimens.prepare_condition(name) for name in names]
        prepared = [item for item in prepared if item is not None]
        if len(prepared) < 2:
            return []
        result = []
        for source_id, _title, _stems, scope in article_title_catalog(self.generation.source_generation):
            if all(regimens.condition_matches_prepared(item, scope) for item in prepared):
                result.append(source_id)
                if len(result) >= limit:
                    break
        return result

    def _choose_roots(self, identifiers, query, audience, lookup_kind, intent, profile, *, groups=(), limit=None, preferred=(), tag_order=None, trusted_tag_ids=()):
        rows = list(ReferenceArticle.objects.filter(generation_id=self.generation.source_generation,
            source_id__in=list(dict.fromkeys(identifiers))[:200], is_directory=False).only(
                "source_id", "title", "content_hash", "related_topics", "is_directory", "generation_id"))
        order = {identifier: n for n, identifier in enumerate(identifiers)}
        concepts = set(concept_terms(query, intent))
        entity_rows = []
        for entity in profiles.entities(profile or {}):
            cleaned = lexical.strip_suspicion_qualifiers(entity) or entity
            words = [word for word in lexical.tokens(cleaned)
                     if word not in lexical.STOP_WORDS
                     and word not in lexical.SUSPICION_QUALIFIERS
                     and word not in {"history", "severe", "previous", "prior"}]
            if words:
                entity_rows.append(words)
        entities = [set(words) for words in entity_rows]
        entity_heads = [_title_stem(words[-1]) for words in entity_rows]
        context = query_context(query, lookup_kind=lookup_kind, audience=audience,
                                intent=intent, question_profile=profile)
        preferred_order = list(dict.fromkeys(preferred))
        preferred = set(preferred_order)
        tag_order = dict(tag_order or {})
        trusted_tags = set(trusted_tag_ids or ())
        query_stems = {_title_stem(token) for token in (
            set(concepts) | set(context.aspects) | {token for entity in entities for token in entity})}
        entity_stems = [frozenset(_title_stem(token) for token in words) for words in entity_rows]
        primary_stems = evidence.primary_condition_stems(profile)
        modifier_stems = evidence.modifier_condition_stems(profile)
        context_canon = set()
        for constraint in (profile or {}).get("constraints", ()):
            context_canon |= set(lexical.context_words(str(constraint))) & set(lexical.CONTEXT_SYNONYMS)
        context_condition_stems = [frozenset(lexical.title_stem(word)
                                             for word in lexical.tokens(row.get("name", "") if isinstance(row, dict) else str(row))
                                             if word not in lexical.STOP_WORDS and word not in evidence.CONDITION_QUALIFIERS
                                             and not word.isdigit())
                                   for row in (profile or {}).get("conditions", ())]
        context_condition_stems = [group for group in context_condition_stems if group]
        # The planner's pediatric audience is itself the population decision;
        # an article about febrile seizures need not repeat "children" in its
        # title. Only adult-specific titles are rejected/penalized instead.
        effective_context_canon = context_canon - ({"pediatric"} if audience == "pediatric" else set())
        profile_text = _profile_text(profile, query)
        primary_core = _primary_condition_core(profile)
        conditions_active = [
            str(row.get("name", "") if isinstance(row, dict) else row).strip()
            for row in (profile or {}).get("conditions", ())
            if not (isinstance(row, dict) and row.get("status") == "excluded")
            and str(row.get("name", "") if isinstance(row, dict) else row).strip()
        ]
        # A secondary severity/population variant of the same condition (e.g.
        # 'severe depression' beside 'major depressive disorder') must not widen
        # the condition gate; only genuinely distinct co-conditions may match.
        condition_context = set()
        for word in lexical.tokens(conditions_active[0] if conditions_active else ""):
            condition_context |= set(lexical.context_categories(word))
        condition_match_names = conditions_active[:1]
        generic_condition_words = (
            evidence.GENERIC_CONDITION_WORDS | lexical.SUSPICION_QUALIFIERS
            | evidence.CONDITION_QUALIFIERS)
        for name in conditions_active[1:]:
            names = [word for word in lexical.tokens(name)
                     if word not in lexical.STOP_WORDS
                     and word not in generic_condition_words
                     and not lexical.context_categories(word)]
            stems = frozenset(_title_stem(word) for word in names)
            if not stems:
                continue
            # Keep genuinely distinct co-conditions, and also a more specific
            # refinement of the primary condition ("bacterial meningitis"
            # beside "meningitis") when it contributes a distinguishing stem.
            if any(_title_stem(word) not in primary_core for word in names):
                condition_match_names.append(name)
        tag_relevance_cache = {}

        def condition_title_matches(article):
            if article.source_id in tag_relevance_cache:
                return tag_relevance_cache[article.source_id]
            title = article.title or ""
            if _title_conflicts_with_profile(title, profile_text, context_canon):
                relevant = False
            elif (intent in {"drug_therapy", "dose", "renal_dose"}
                  and _NON_DRUG_TITLE.search(title) and not _DRUG_TITLE.search(title)):
                relevant = False
            elif ((condition_context - ({"pediatric"} if audience == "pediatric" else set()))
                  and not ((condition_context - ({"pediatric"} if audience == "pediatric" else set()))
                           <= lexical.context_words(title))):
                relevant = False
            elif article.source_id in trusted_tags:
                # A validated search.db topic list can name an article whose
                # title uses a synonym (focal seizures -> epilepsy).
                relevant = True
            elif primary_core:
                title_stems = {_title_stem(token) for token in lexical.tokens(title)}
                overlap = len(primary_core & title_stems) / len(primary_core)
                relevant = overlap >= 1.0 or any(
                    regimens.condition_matches(condition, title) for condition in condition_match_names)
            else:
                relevant = True
            tag_relevance_cache[article.source_id] = relevant
            return relevant

        def tag_root_relevant(article):
            if not condition_title_matches(article):
                return False
            if effective_context_canon and not (effective_context_canon <= lexical.context_words(article.title)):
                return False
            return True

        joint_condition_names = [
            str(row.get("name", "") if isinstance(row, dict) else row).strip()
            for row in (profile or {}).get("conditions", ()) or ()
            if not (isinstance(row, dict) and row.get("status") == "excluded")
            and str(row.get("name", "") if isinstance(row, dict) else row).strip()
        ]

        def joint_condition_match(article):
            if len(joint_condition_names) < 2:
                return False
            title = article.title or ""
            return all(regimens.condition_matches(name, title) for name in joint_condition_names)

        requested_context = set(context_canon)
        for row in (profile or {}).get("conditions", ()) or ():
            name = row.get("name", "") if isinstance(row, dict) else str(row)
            if isinstance(row, dict) and row.get("status") == "excluded":
                continue
            requested_context.update(lexical.context_categories(name))
        requested_context.update(lexical.context_categories(query or ""))

        semantic_title_scores = {}
        if (rows and conditions_active and self.generation.embedding_ready
                and not getattr(settings, "RUNNING_TESTS", False)
                and (not trusted_tags or not any(condition_title_matches(row) for row in rows))):
            try:
                semantic_title_scores = self.article_semantic_scores(
                    {row.source_id: row.title for row in rows[:60]}, conditions_active, query) or {}
                floor = float(getattr(settings, "AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE", 0.20) or 0.20)
                trusted_tags.update(
                    source_id for source_id, score in semantic_title_scores.items()
                    if float(score or 0.0) >= floor)
            except Exception:
                semantic_title_scores = {}

        title_rerank_scores = {}
        if (rows and settings.AI_LAB_TITLE_RERANK_MODE != "off"
                and not getattr(settings, "RUNNING_TESTS", False)
                and (not trusted_tags or not any(condition_title_matches(row) for row in rows))):
            try:
                from . import title_reranker
                ordered_ids = title_reranker.rerank_titles(
                    query, profile,
                    [{"id": row.source_id, "title": row.title} for row in rows[:60]])
                if ordered_ids:
                    title_rerank_scores = {source_id: index for index, source_id in enumerate(ordered_ids)}
                    trusted_tags.update(ordered_ids)
            except Exception:
                title_rerank_scores = {}

        def title_penalty(article):
            # A validated condition topic list supplies the synonym title
            # (cystitis for UTI, nephrolithiasis for renal colic, epilepsy for
            # focal seizures); do not penalize its missing stem as an
            # unrequested disease. Explicit patient qualifiers/handouts still
            # count in unwanted_title_penalty.
            return hierarchy.unwanted_title_penalty(
                article.title, query, profile, intent=intent,
                allow_unrequested_disease=article.source_id in trusted_tags)

        def unrequested_context_penalty(article):
            # Pediatric titles are governed by the explicit audience gates
            # below; do not double-penalize them for general questions.
            contexts = set(lexical.context_categories(article.title or "")) - {"pediatric"}
            return 10 * len(contexts - requested_context)

        def rank(article):
            words = set(lexical.tokens(article.title))
            title_stems = {_title_stem(token) for token in words}
            primary_match = bool(primary_stems) and any(group <= title_stems for group in primary_stems)
            modifier_match = sum(1 for group in modifier_stems if group <= title_stems)
            context_match = (bool(context_canon and context_condition_stems)
                             and context_canon <= lexical.context_words(article.title)
                             and any(group <= title_stems for group in context_condition_stems))
            drug = "drug information" in article.title.lower()
            pediatric = bool(words & {"pediatric", "paediatric", "children", "child", "infants", "infant", "neonate", "neonates"})
            adult_only = bool(words & {"adult", "adults"}) and not pediatric
            exact_drug = set(lexical.tokens(monographs._monograph_root(article.title.split(":", 1)[0]))) == concepts
            # A word such as "sequence", "monitoring" or "prevention" must
            # not outweigh the actual condition/drug in a tagged title.
            overlap = [len(words & entity)/len(entity) for entity in entities]
            stem_overlap = [len(title_stems & group)/max(1, len(group)) for group in entity_stems]
            # Population/drug gates stay hard; the planner's own choice breaks
            # the tie only among articles that pass them. Explicit constraints
            # and actual title-term overlap outrank the generic title-fit score:
            # otherwise a broad "Hypertension in adults" chapter outranks the
            # acute-stroke article that matches the stated setting and terms.
            tag_position = tag_order.get(article.source_id)
            tag_bad = 1 if (tag_position is not None and not tag_root_relevant(article)) else 0
            return (lookup_kind == "drug" and not drug, lookup_kind == "drug" and not exact_drug,
                audience == "pediatric" and adult_only,
                (audience == "adult" or (lookup_kind == "drug" and audience == "general")) and pediatric,
                # A chapter that covers every named co-condition is the most
                # specific source for a multi-condition question.
                not joint_condition_match(article),
                # search.db tag order is the primary topic-discovery ranking;
                # a tag row that fails condition/context relevance is demoted
                # behind relevant title-catalog rows instead of polluting scope.
                tag_bad,
                # Patient handouts and unrequested qualifiers must not lead the
                # scope merely because search.db lists them first.
                title_penalty(article),
                unrequested_context_penalty(article),
                -round(float(semantic_title_scores.get(article.source_id, 0.0) or 0.0), 3),
                title_rerank_scores.get(article.source_id, 999),
                tag_position is None,
                tag_position if tag_position is not None else 10 ** 6,
                not context_match,
                not primary_match,
                -max(overlap, default=0), -max(stem_overlap, default=0),
                -sum(overlap) - sum(stem_overlap),
                -len(lexical.matching_constraints(article.title, context)),
                -len(title_stems & query_stems),
                -modifier_match,
                # The planner's own choice breaks the tie only among articles
                # that already passed the condition/constraint match signals.
                article.source_id not in preferred,
                -round(hierarchy.article_title_score(
                    article.title, query, context=context, profile=profile,
                    audience=audience, lookup_kind=lookup_kind, intent=intent,
                    concepts=concepts), 3),
                -lexical.heading_score(article.title, [article.title], context),
                -lexical.therapy_title_fit(article.title, context),
                order.get(article.source_id, 999))
        # Repair a weak tag list using title metadata once, before binding the
        # scope. This never queries paragraph bodies or calls the embedding API.
        if (rows and context.therapy_entities and settings.AI_LAB_INITIAL_SEARCH_FALLBACK
                and not any(lexical.therapy_title_fit(row.title, context) == 1 for row in rows)):
            conditions = [c["name"] for c in profile["conditions"] if c["status"] == "reported"]
            if conditions:
                existing = {row.source_id for row in rows}
                matched = [source_id for source_id, _ in title_condition_candidates(
                    self.generation.source_generation, conditions=conditions, limit=40)]
                missing = [source_id for source_id in matched if source_id not in existing]
                if missing:
                    extra = ReferenceArticle.objects.filter(
                        source_id__in=missing, generation_id=self.generation.source_generation,
                        is_directory=False,
                    ).only("source_id", "title", "content_hash", "related_topics", "is_directory",
                           "generation_id")
                    rows.extend(extra)
        rows.sort(key=rank)
        # Do not fill the scope with unrelated articles merely because the
        # candidate list was long: one wrong drug monograph (tetracycline for
        # an adalimumab question) steals a root and its chunks from the answer.
        patient_education_requested = bool(re.search(
            r"patient education|patient information|handout|راهنمای بیمار|آموزش بیمار",
            f"{query} {profile_text}", re.I))
        if rows:
            def relevant(article):
                if article.source_id in preferred:
                    return True
                if hierarchy.NON_CLINICAL_TITLE.search(article.title or "") and not patient_education_requested:
                    return False
                if tag_order and article.source_id in tag_order:
                    return tag_root_relevant(article)
                if any(article.source_id in group for group in groups):
                    return True
                if lookup_kind == "topic" and (primary_core or context_canon):
                    if not condition_title_matches(article):
                        return False
                words = set(lexical.tokens(article.title))
                title_stems = {_title_stem(token) for token in words}
                for entity, stems, head in zip(entities, entity_stems, entity_heads):
                    if not words & entity:
                        continue
                    # One shared modifier ("bacterial" in bacterial vaginosis)
                    # must not admit an article whose title lacks the condition
                    # head ("meningitis"). A single-stem entity still matches
                    # on any of its words.
                    if (len(entity) <= 1 or head in title_stems
                            or len(stems & title_stems) / max(1, len(stems)) > 0.5):
                        return True
                query_stems = {_title_stem(token) for token in (
                    set(concepts) | set(context.aspects) | {token for entity in entities for token in entity})}
                if title_stems & query_stems:
                    return True
                if lexical.therapy_title_fit(article.title, context) > 0:
                    return True
                if primary_stems and any(group <= title_stems for group in primary_stems):
                    return True
                if modifier_stems and any(group <= title_stems for group in modifier_stems):
                    return True
                if (context_canon and context_condition_stems
                        and context_canon <= lexical.context_words(article.title)
                        and any(group <= title_stems for group in context_condition_stems)):
                    return True
                return lexical.heading_score(article.title, [article.title], context) > 0
            relevant_rows = [row for row in rows if relevant(row)]
            if relevant_rows:
                rows = relevant_rows
        limit = max(1, limit or settings.AI_LAB_SOURCE_CONTEXT_START_ARTICLES)
        chosen = []
        def take(article):
            if len(chosen) >= limit or article.source_id in chosen or not self.permitted(article.source_id):
                return False
            chosen.append(article.source_id)
            self._article_cache[article.source_id] = article
            return True
        # One root per alias-matched concept, but only when the question names
        # more than one: a single entity's topic list can itself be wrong (the
        # title repair below exists for that), while two entities must never
        # let one of them take every root. Ranking by title words alone buries
        # the synonym-titled article ("Intracerebral hemorrhage" for
        # "hemorrhagic stroke"), which is how a scope ended up searching only
        # the ordinary hypertension chapter.
        by_id = {article.source_id: article for article in rows}
        # The caller's explicit medication/title picks keep a root slot before
        # broad condition chapters fill the whole scope.
        # Preserve caller order: tag topic order (and planner article_ids)
        # must reach the writer in the same order they were ranked.
        for identifier in preferred_order:
            if identifier in by_id:
                take(by_id[identifier])
        # A population/context-specific article whose title names the condition
        # and the requested context (pregnancy/renal/…) is a primary source;
        # take it before alias-group roots can fill the whole scope. Exclude
        # unrequested acute-complication titles (e.g. DKA) and patient handouts.
        if context_canon and context_condition_stems:
            conditions_raw = [
                str(row.get("name", "") if isinstance(row, dict) else row)
                for row in (profile or {}).get("conditions", ())
                if not (isinstance(row, dict) and row.get("status") == "excluded")
            ]
            context_rows = sorted(
                (article for article in rows
                 if context_canon <= lexical.context_words(article.title)
                 and any(regimens.condition_matches(cond, article.title) for cond in conditions_raw)
                 and title_penalty(article) == 0
                 and re.search(r"management|treatment|therap|pharmacolog|dosing|dosage|glycemic|glucose|medication",
                               article.title, re.I)),
                key=rank)
            for article in context_rows:
                if tag_order and article.source_id not in tag_order:
                    continue
                take(article)
        # The primary condition's article is the main source; a comorbid
        # modifier condition (hyperlipidemia in a pregnant diabetic patient)
        # must not displace it even when alias groups fill the whole scope.
        if primary_stems:
            primary_rows = sorted(
                (article for article in rows
                 if any(group <= {_title_stem(token) for token in lexical.tokens(article.title)}
                        for group in primary_stems)
                 and title_penalty(article) == 0),
                key=rank)
            for article in primary_rows[:max(1, limit // 2)]:
                if tag_order and article.source_id not in tag_order:
                    continue
                take(article)
        if len(groups) > 1:
            # Each named condition keeps more than one root when the scope has
            # room: a comparative diagnosis needs both the main condition
            # article and its differential/clinical-features article, and a
            # verbose multi-edition condition must not fill every root itself.
            per_group = max(1, min(3, limit // (2 * len(groups))))
            for group in groups:
                members = sorted((by_id[identifier] for identifier in group if identifier in by_id), key=rank)
                taken = 0
                for article in members:
                    if len(chosen) >= limit or taken >= per_group:
                        break
                    if take(article):
                        taken += 1
                if len(chosen) >= limit:
                    break
        for article in rows:
            if len(chosen) >= limit:
                break
            take(article)
        return chosen

    def article_shortlist(self, identifiers, query, audience, intent, lookup_kind, profile):
        """Union of alias tags, global lexical hits and condition titles.

        A tag catalog cannot see a synonym-titled article ("Intracerebral
        hemorrhage" for "hemorrhagic stroke"), and a title-word rank alone
        buries it. The shortlist is the union; ``_choose_roots`` ranks it. Scope
        is then a prior and an expansion start point, never a three-article
        filter that makes every other article unreachable.
        """
        named_monographs = self._named_monographs(query, profile, audience)
        update_ids = self._update_article_ids(query, audience)
        if lookup_kind == "drug" or not settings.AI_LAB_TAG_SCOPED_SEARCH:
            return list(dict.fromkeys([*update_ids, *identifiers, *named_monographs]))
        if connections[indexing.alias()].vendor != "postgresql":
            # lexical_ids raises HYBRID_REQUIRES_POSTGRESQL with a clear code;
            # the shortlist must not fail first with a backend error.
            return list(dict.fromkeys(identifiers))
        result = list(dict.fromkeys(identifiers))
        limit = max(20, settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES * 4)
        # Title-catalog matching replaces the old strict/AND/OR FTS trio. On the
        # deployed reference database the OR ranking over ~1.35M chunks took
        # tens of seconds and ran twice per search (candidate fetch + scope
        # bind). Titles are a small immutable catalog; matching them in memory
        # is milliseconds and keeps every article visible to the shortlist.
        hint_words = set()
        for name in dict.fromkeys([intent, *((profile or {}).get("objectives") or ())]):
            hint_words.update(lexical.tokens(lexical.HINTS.get(name, "")))
        terms = {token for token in lexical.tokens(query)
                 if token not in lexical.STOP_WORDS and token not in hint_words}
        terms.update(concept_terms(query, intent))
        stems = {_title_stem(token) for token in terms if token.isascii()}
        if stems:
            result.extend(_title_stem_matches_cached(
                str(self.generation.source_generation), frozenset(stems), limit))
        conditions = [row["name"] for row in (profile or {}).get("conditions", ())
                      if row.get("status") != "excluded"]
        if conditions:
            result.extend(source_id for source_id, _ in title_condition_candidates(
                self.generation.source_generation, conditions=conditions, limit=40))
        result.extend([*update_ids, *named_monographs])
        return list(dict.fromkeys(result))

    def article_candidates(self, query, *, audience="general", intent="general", lookup_kind="topic",
                           profile=None, limit=None, tag_queries=()):
        """Titles the planner may choose from, before any scope is bound.

        It uses the same union as the scope shortlist but never binds the scope,
        so the planning call and the retrieval call share one deterministic
        catalog view. No embedding and no model call happen here. Validated
        tag queries supply the primary article order straight from search.db.
        """
        if not isinstance(query, str) or not query.strip():
            return []
        query = query.strip()
        limit = max(1, min(60, limit or settings.AI_LAB_PLAN_CANDIDATE_ARTICLES))
        if self.scope.pinned and self.scope.roots:
            # The planner only chooses among the articles the reader already
            # pinned for this article, so no corpus-wide title discovery runs.
            roots = list(self.scope.roots)[:200]
            rows = {row.source_id: row for row in ReferenceArticle.objects.filter(
                generation_id=self.generation.source_generation, source_id__in=roots, is_directory=False)}
            return [{"id": identifier, "title": rows[identifier].title}
                    for identifier in roots if identifier in rows][:limit]
        tag_queries = tuple(dict.fromkeys(
            normalize(item) for item in (tag_queries or ())
            if isinstance(item, str) and normalize(item)
        ))[:8]
        tag_ids, tag_groups = [], []
        if tag_queries:
            try:
                tag_ids, tag_groups = self.tag_topic_ids(tag_queries, audience)
            except Exception:
                tag_ids, tag_groups = [], []
        if tag_ids:
            self._tag_candidate_ids = list(tag_ids)
        trusted_tag_ids = condition_tag_ids(tag_queries, tag_groups, profile)
        concept_ids = self.condition_concept_topics(profile, audience)
        if concept_ids:
            tag_ids = list(dict.fromkeys([*concept_ids, *tag_ids]))
            trusted_tag_ids.update(concept_ids)
        tag_order = {identifier: position for position, identifier in enumerate(tag_ids)}
        if tag_ids:
            catalog = tag_ids
            self._catalog_groups = []
        else:
            catalog = self.catalog_ids(query, audience, intent, lookup_kind, profile,
                                       tag_queries=tag_queries)
        named_monographs = self._named_monographs(query, profile, audience)
        update_ids = self._update_article_ids(query, audience)
        joint_ids = self._joint_condition_article_ids(profile)
        identifiers = self.article_shortlist(
            [*joint_ids, *update_ids, *named_monographs, *catalog], query, audience, intent, lookup_kind, profile)
        preferred = (*joint_ids, *update_ids, *named_monographs)
        roots = self._choose_roots(identifiers, query, audience, lookup_kind, intent, profile,
                                   groups=getattr(self, "_catalog_groups", ()), limit=limit,
                                   preferred=preferred, tag_order=tag_order,
                                   trusted_tag_ids=trusted_tag_ids)
        rows = {row.source_id: row for row in ReferenceArticle.objects.filter(
            generation_id=self.generation.source_generation, source_id__in=roots, is_directory=False)}
        return [{"id": identifier, "title": rows[identifier].title} for identifier in roots if identifier in rows]

    def read_articles(self, identifiers, query, *, audience="general", intent="general",
                      question="", question_profile=None, limit=None):
        """Read the best chunks of specific articles without a new scope or embedding.

        Used by the one optional model-chosen round: the article was already in
        the candidate list, so only its paragraphs are read. Entitlement and
        source freshness checks still apply.
        """
        self.validate()
        ids = [identifier for identifier in dict.fromkeys(identifiers) if self.permitted(identifier)][:6]
        if not ids:
            return []
        base = SearchChunk.objects.filter(generation=self.generation, source_id__in=ids)
        if audience in {"adult", "pediatric"}:
            base = base.exclude(audience="pediatric" if audience == "adult" else "adult")
        count = max(1, limit or settings.AI_LAB_HYBRID_TOP_K)
        expression = SearchQuery(query, config="english", search_type="websearch")
        rows = list(base.filter(search_document=expression).annotate(score=SearchRank(
            F("search_document"), expression)).order_by("-score", "pk")[:count])
        if not rows:
            rows = list(base.order_by("source_id", "ordinal")[:count])
        chosen, per_article = [], {}
        for row in rows:
            if per_article.get(row.source_id, 0) >= 3:
                continue
            per_article[row.source_id] = per_article.get(row.source_id, 0) + 1
            chosen.append(row)
            if len(chosen) >= count:
                break
        passages = self.passages(chosen)
        focused, _ = evidence.focus_passages(passages, question or query, query, lookup_kind="topic",
            audience=audience, intent=intent, question_profile=question_profile)
        self.validate()
        return focused

    def _update_article_ids(self, query, audience="general", limit=4):
        """Rank the source's What's new / Practice Changing Updates articles."""
        from apps.ai_lab import persian
        if not persian.is_update_question(query or ""):
            return []
        candidates = list(ReferenceArticle.objects.filter(
            generation_id=self.generation.source_generation, is_directory=False,
            title__iregex=r"what['’]?s new|practice changing updates",
        ).values_list("source_id", "title")[:80])
        if not candidates:
            return []
        identifiers = [source_id for source_id, _ in candidates]
        generic = {"what", "whats", "s", "new", "practice", "changing", "update", "updates",
                   "clinical", "medicine", "drug", "therapy", "disease", "diseases", "treatment",
                   "management", "dosing", "diagnosis", "guideline", "guidelines", "trial",
                   "trials", "study", "january", "february", "march", "april", "may", "june",
                   "july", "august", "september", "october", "november", "december"}
        terms = [word for word in lexical.tokens(query)
                 if word not in lexical.STOP_WORDS and word not in generic
                 and not word.isdigit() and len(word) > 2][:12]
        if not terms:
            return identifiers[:limit]
        expression = SearchQuery(" OR ".join(terms), config="english", search_type="websearch")
        base = SearchChunk.objects.filter(generation=self.generation, source_id__in=identifiers)
        if audience == "pediatric":
            base = base.exclude(audience="adult")
        elif audience == "adult":
            base = base.exclude(audience="pediatric")
        rows = list(base.filter(search_document=expression).annotate(
            score=SearchRank(F("search_document"), expression)).order_by("-score", "pk")[:30])
        ranked = []
        for row in rows:
            if row.source_id not in ranked:
                ranked.append(row.source_id)
            if len(ranked) >= limit:
                break
        return ranked

    def _update_chunks(self, query, question="", audience="general", limit=4):
        """Exact source-update chunks for a question about a recent update/trial."""
        from apps.ai_lab import persian
        text = f"{question or ''} {query or ''}"
        if not persian.is_update_question(text):
            return []
        articles = list(ReferenceArticle.objects.filter(
            generation_id=self.generation.source_generation, is_directory=False,
            title__iregex=r"what['’]?s new|practice changing updates",
        ).values_list("source_id", flat=True)[:80])
        if not articles:
            return []
        generic = {"what", "whats", "s", "new", "practice", "changing", "update", "updates",
                   "clinical", "medicine", "drug", "therapy", "disease", "diseases", "treatment",
                   "management", "dosing", "diagnosis", "guideline", "guidelines", "trial",
                   "trials", "study", "january", "february", "march", "april", "may", "june",
                   "july", "august", "september", "october", "november", "december"}
        terms = [word for word in lexical.tokens(query)
                 if word not in lexical.STOP_WORDS and word not in generic
                 and not word.isdigit() and len(word) > 2][:12]
        if not terms:
            return []
        expression = SearchQuery(" OR ".join(terms), config="english", search_type="websearch")
        base = SearchChunk.objects.filter(generation=self.generation, source_id__in=articles)
        if audience == "pediatric":
            base = base.exclude(audience="adult")
        elif audience == "adult":
            base = base.exclude(audience="pediatric")
        rows = list(base.filter(search_document=expression).annotate(
            score=SearchRank(F("search_document"), expression)).order_by("-score", "pk")[:40])
        selected, seen = [], set()
        per_article = {}
        for row in rows:
            if per_article.get(row.source_id, 0) >= 2:
                continue
            if row.pk in seen:
                continue
            per_article[row.source_id] = per_article.get(row.source_id, 0) + 1
            seen.add(row.pk); selected.append(row)
            if len(selected) >= limit:
                break
        return selected

    def _named_monographs(self, query, profile, audience="general", limit=4):
        """Exact/combination monographs for the medications named in the question."""
        if not profile or not profile.get("medications"):
            return []
        key = (query, tuple(str(name) for name in profile.get("medications", ())), audience, limit)
        cached = self.__dict__.setdefault("_named_monograph_cache", {}).get(key)
        if cached is not None:
            return list(cached)
        try:
            rows = monographs.matched_candidates(
                self.generation.source_generation, query,
                profile.get("medications", ()), audience, limit=limit)
        except Exception:
            rows = ()
        result = [identifier for identifier, _ in rows if self.permitted(identifier)]
        self.__dict__["_named_monograph_cache"][key] = result
        return list(result)

    def _monograph_section_patterns(self, query, profile, audience, intent):
        """Source headings for the aspect/population the question asks about.

        Explicitly requested aspect patterns come before population-context
        patterns and the default adult dosing block, so a limited section
        budget cannot drop the asked contraindication/interaction section.
        """
        profile = profile or {}
        objectives = set(profile.get("objectives") or ()) | ({intent} if intent else set())
        constraints = " ".join(str(item) for item in (profile.get("constraints") or ()))
        text = " ".join((query or "", constraints))
        patterns = []

        def add(pattern):
            if pattern not in patterns:
                patterns.append(pattern)

        # 1) Explicit planner/lexicon objectives.
        if "renal_dose" in objectives:
            add(r"dosing[^\n]*kidney|kidney impairment|renal impairment|dialysis")
        if "contraindications" in objectives:
            add(r"contraindicat")
            add(r"boxed warning|warnings/precautions")
        if "interaction" in objectives:
            add(r"drug interactions")
            add(r"contraindicat")
        if "adverse_effects" in objectives:
            add(r"adverse reactions")
        if "pregnancy" in objectives:
            add(r"pregnancy considerations|breastfeeding considerations")
        if "monitoring" in objectives:
            add(r"monitoring parameters")
        # 2) Population/organ constraints and query population words.
        if re.search(r"kidney|renal|dialysis|crcl|egfr|کلیوی|کلیه|دیالیز", text, re.I):
            add(r"dosing[^\n]*kidney|kidney impairment|renal impairment|dialysis")
        if re.search(r"hepatic|liver|cirrhos|کبد|سیروز", text, re.I):
            add(r"dosing[^\n]*liver|liver impairment|hepatic impairment")
        if audience == "pediatric" or re.search(r"pediatric|child|infant|neonat|اطفال|کودک", text, re.I):
            add(r"dosing[^\n]*pediatric|pediatric drug information")
        if re.search(r"older|geriatric|elderly|سالمند|(?:≥|>=)\s*7[05]\b|۷[05]\s*سال", text, re.I):
            add(r"dosing[^\n]*older")
        if re.search(r"obesity|bariatric|چاقی", text, re.I):
            add(r"dosing[^\n]*obesity")
        # 3) Question wording for safety/interaction/adverse/monitoring/warnings.
        if re.search(r"contraindication|منع مصرف|ممنوعیت|آیا\s+(?:می\s?توان|مجاز|باید)|وضعیت مصرف|کاندید|ایمنی|بی.?خطر|سازگار|"
                     r"\b(?:safe|suitab\w*|eligible|can\s+(?:start|use|receive|continue)|should\s+(?:start|use|continue))\b", text, re.I):
            add(r"contraindicat")
            add(r"boxed warning|warnings/precautions")
        if re.search(r"interaction|تداخل|ترکیب|هم.?زمان|همراه|concomitant|coadmin|coadministr\w*|combination therapy|combined with|together", text, re.I):
            add(r"drug interactions")
            add(r"contraindicat")
        if re.search(r"adverse|side effect|عوارض", text, re.I):
            add(r"adverse reactions")
        if re.search(r"pregnan|lactat|breastfeed|باردار|شیرده", text, re.I):
            add(r"pregnancy considerations|breastfeeding considerations")
        if re.search(r"monitoring|پایش|پیگیری", text, re.I):
            add(r"monitoring parameters")
        if re.search(r"boxed warning|هشدار جعبه|warning|هشدار", text, re.I):
            add(r"boxed warning|warnings/precautions")
        # 4) Default adult dosing for dose/treatment/named-medication questions.
        if objectives & {"dose", "renal_dose", "treatment", "drug_therapy"} or profile.get("medications"):
            add(r"dosing:\s*adult|dosing[^\n]*adult|\bdosing\b")
        return patterns

    def _monograph_chunks(self, identifiers, query, profile, audience, intent, *, question="", limit=8):
        """Read the requested monograph section directly from the chunk index.

        A drug-in-disease question can carry a low cosine score on the
        monograph's dosing block; the named-drug guarantee must not depend on
        that score. These rows enter normal ordering/admission as original
        chunks with normal citations.
        """
        identifiers = [str(identifier) for identifier in dict.fromkeys(identifiers or ()) if identifier]
        if not identifiers:
            return []
        patterns = self._monograph_section_patterns(question or query, profile, audience, intent)
        if not patterns:
            return []
        base = SearchChunk.objects.filter(generation=self.generation, source_id__in=identifiers[:8])
        # General monographs tag a heading "Dosing: Adult" as adult; only a
        # pediatric question excludes adult chunks, and only an adult question
        # excludes pediatric chunks. General must keep both.
        if audience == "pediatric":
            base = base.exclude(audience="adult")
        elif audience == "adult":
            base = base.exclude(audience="pediatric")
        else:
            base = base.exclude(audience="pediatric")
        rows, seen = [], set()
        identifiers = [str(identifier) for identifier in identifiers if identifier][:6]
        per_article = max(2, limit // max(1, min(len(identifiers), 4)))
        # Allocate by named medication order, then by requested aspect, so the
        # first-named drug and the asked section both keep a share.
        for identifier in identifiers:
            article = base.filter(source_id=identifier)
            taken_article = 0
            for pattern in patterns:
                matched = list(article.filter(Q(heading__iregex=pattern) | Q(heading_path__iregex=pattern))
                               .order_by("ordinal")[:40])
                for row in matched:
                    if row.pk in seen:
                        continue
                    seen.add(row.pk); rows.append(row); taken_article += 1
                    if len(rows) >= limit:
                        return rows
                    if taken_article >= per_article:
                        break
                if taken_article >= per_article:
                    break
        if not rows:
            # Dosing text sometimes has a non-standard heading; keep only rows
            # under a dosing/dosage heading that carry a dose number.
            dosing = base.filter(Q(heading__iregex=r"dosing|dosage") | Q(heading_path__iregex=r"dosing|dosage"))
            for row in dosing.order_by("source_id", "ordinal")[:80]:
                if re.search(lexical.DOSE_NUMBER_PATTERN, row.text or "", re.I):
                    if row.pk not in seen:
                        seen.add(row.pk); rows.append(row)
                    if len(rows) >= limit:
                        break
        return rows

    def _recommendation_chunks(self, identifiers, query, question, profile, audience, intent, *, limit=6):
        """Original Summary/Recommendations chunks for an asked therapy question.

        A guideline's recommendation section is split across two or three
        adjacent chunks and is often the only place naming the first-line drug
        class and its preferred agent; a vector top-k over chunks can miss it
        while returning many secondary treatment chunks.
        """
        profile = profile or {}
        objectives = set(profile.get("objectives") or ()) | ({intent} if intent else set())
        topical = (profile.get("kind") in {"disease_question", "clinical_scenario", "drug_disease"}
                   and (profile.get("conditions") or profile.get("kind") != "drug_question"))
        if not (objectives & {"treatment", "drug_therapy", "dose", "renal_dose"}
                or lexical.regimen_evidence(profile) or topical):
            return []
        query_tokens = {word for word in lexical.tokens(f"{query} {question}")
                        if word not in lexical.STOP_WORDS and len(word) > 2}
        rows, seen = [], set()
        base = SearchChunk.objects.filter(generation=self.generation, source_id__in=[
            str(identifier) for identifier in dict.fromkeys(identifiers or ()) if identifier][:6])
        if audience == "adult":
            base = base.exclude(audience="pediatric")
        else:
            base = base.exclude(audience="pediatric")

        def score_chunk(row):
            text = f"{row.heading} {row.text}"
            overlap = len(query_tokens & set(lexical.tokens(text)))
            recommendation = bool(re.search(
                r"we (?:recommend|suggest|prefer)|first[- ]line|preferred|treatment of choice",
                row.text or "", re.I))
            return (-(2 * int(recommendation) + overlap), row.ordinal)

        for position, identifier in enumerate([str(item) for item in dict.fromkeys(identifiers or ())][:6]):
            article = base.filter(source_id=identifier)
            summary_rows = list(article.filter(
                Q(heading__iregex=r"summary and recommendations?|recommendations?")
                | Q(heading_path__iregex=r"summary and recommendations?|recommendations?")
            ).order_by("ordinal")[:4])
            if summary_rows:
                # Keep the whole recommendation section of the leading
                # article(s); a partial summary splits one recommendation
                # sentence across chunks and loses its dose/class qualifier.
                for row in summary_rows[:3 if position < 2 else 1]:
                    if row.pk not in seen:
                        seen.add(row.pk); rows.append(row)
            else:
                matched = list(article.filter(
                    Q(heading__iregex=r"initial (?:treatment|therapy)|first[- ]line|management|treatment|approach")
                    | Q(heading_path__iregex=r"initial (?:treatment|therapy)|first[- ]line|management|treatment|approach")
                ).order_by("ordinal")[:60])
                for row in sorted(matched, key=score_chunk)[:1]:
                    if row.pk not in seen:
                        seen.add(row.pk); rows.append(row)
            if len(rows) >= limit:
                break
        return rows[:limit]

    def _bind_scope(self, query, audience, intent, lookup_kind, profile, *, preferred=(), tag_queries=()):
        if self.scope.established:
            return
        tag_queries = tuple(dict.fromkeys(
            normalize(item) for item in (tag_queries or ())
            if isinstance(item, str) and normalize(item)
        ))[:8]
        tag_ids, tag_groups = [], []
        named_limit = max(1, min(4, settings.AI_LAB_SOURCE_CONTEXT_START_ARTICLES))
        if tag_queries and not getattr(settings, "RUNNING_TESTS", False):
            # Independent catalog/metadata reads: run them concurrently before
            # the retrieval channels start.
            with telemetry.operation("scope_metadata"):
                with ThreadPoolExecutor(max_workers=3, thread_name_prefix="scope-meta") as pool:
                    tag_future = pool.submit(copy_context().run, self.tag_topic_ids, tag_queries, audience)
                    named_future = pool.submit(
                        copy_context().run, self._named_monographs, query, profile, audience,
                        limit=named_limit)
                    update_future = pool.submit(
                        copy_context().run, self._update_article_ids, query, audience)
                    try:
                        tag_ids, tag_groups = tag_future.result()
                    except Exception:
                        tag_ids, tag_groups = [], []
                    named_monographs = named_future.result()
                    update_ids = update_future.result()
        else:
            with telemetry.operation("scope_metadata"):
                if tag_queries:
                    try:
                        tag_ids, tag_groups = self.tag_topic_ids(tag_queries, audience)
                    except Exception:
                        tag_ids, tag_groups = [], []
                named_monographs = self._named_monographs(query, profile, audience, limit=named_limit)
                update_ids = self._update_article_ids(query, audience)
        if tag_ids:
            self._tag_candidate_ids = list(tag_ids)
        trusted_tag_ids = condition_tag_ids(tag_queries, tag_groups, profile)
        concept_ids = self.condition_concept_topics(profile, audience)
        if concept_ids:
            tag_ids = list(dict.fromkeys([*concept_ids, *tag_ids]))
            trusted_tag_ids.update(concept_ids)
        tag_order = {identifier: position for position, identifier in enumerate(tag_ids)}
        if lookup_kind == "drug" and named_monographs:
            # An interaction, combination or drug-in-disease question can need
            # both the monograph and the disease topic. Bind every matched
            # monograph instead of letting the first name hide the subject.
            roots = list(named_monographs[:4])
            if profile and profile.get("conditions"):
                topic_catalog = self.catalog_ids(query, audience, intent, lookup_kind, profile,
                                                 tag_queries=tag_queries)
                topic_roots = self._choose_roots(
                    self.article_shortlist(topic_catalog, query, audience, intent, lookup_kind, profile),
                    query, audience, "topic", intent, profile,
                    groups=getattr(self, "_catalog_groups", ()),
                    limit=settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES,
                    tag_order=tag_order, trusted_tag_ids=trusted_tag_ids)
                roots.extend(identifier for identifier in topic_roots if identifier not in roots)
            self.scope.bind(roots[:max(4, settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES)])
            return
        if lookup_kind == "drug":
            names = []
            if profile:
                names.extend(str(name) for name in profile.get("medications", ()) if name)
            hints = set(lexical.tokens(lexical.HINTS.get(intent, "")))
            words = [word for word in query.split() if word.lower() not in hints]
            if words:
                names.append(" ".join(words))
            names.append(query)
            for name in dict.fromkeys(names):
                for identifier, _ in monographs.title_candidates(self.generation.source_generation, name, audience):
                    if self.permitted(identifier):
                        self.scope.bind([identifier])
                        return
        if tag_ids:
            catalog = tag_ids
            self._catalog_groups = []
        else:
            catalog = self.catalog_ids(query, audience, intent, lookup_kind, profile,
                                       tag_queries=tag_queries)
        # A population/context qualifier (pregnancy, renal, pediatric, …) often
        # lives in a dedicated management article whose title does not repeat
        # the question's exact alias. Add title-metadata candidates matching
        # both the named condition and the context synonym (bounded; no body scan).
        if profile and profile.get("constraints") and intent in {"treatment", "drug_therapy", "dose", "renal_dose"}:
            context_canon = set()
            for constraint in profile.get("constraints", ()):
                context_canon |= set(lexical.context_words(str(constraint))) & set(lexical.CONTEXT_SYNONYMS)
            condition_terms = []
            for row in profile.get("conditions", ()):
                name = row.get("name", "") if isinstance(row, dict) else str(row)
                if isinstance(row, dict) and row.get("status") == "excluded":
                    continue
                condition_terms.extend(word for word in lexical.tokens(name) if len(word) >= 4
                                       and word not in lexical.STOP_WORDS)
            if context_canon and condition_terms:
                conditions_raw = [
                    row.get("name", "") if isinstance(row, dict) else str(row)
                    for row in profile.get("conditions", ())
                    if not (isinstance(row, dict) and row.get("status") == "excluded")
                ]
                profile_text = _profile_text(profile, query)
                extra = [
                    source_id for source_id, title in title_condition_candidates(
                        self.generation.source_generation, conditions=conditions_raw, limit=None)
                    if context_canon <= lexical.context_words(title)
                    and not _title_conflicts_with_profile(title, profile_text, context_canon)
                ][:30]
                if extra:
                    # Tag-ranked roots keep the primary order; context-title
                    # fill follows them instead of displacing the tag scope.
                    catalog = list(dict.fromkeys([*catalog, *extra])) if tag_ids else list(dict.fromkeys([*extra, *catalog]))
        # No exact alias is still a fallback scope, even when the global
        # shortlist finds the article: the rebind rule keys off this flag.
        fallback = not catalog and settings.AI_LAB_INITIAL_SEARCH_FALLBACK
        joint_ids = self._joint_condition_article_ids(profile)
        catalog = list(dict.fromkeys([*joint_ids, *update_ids, *catalog, *named_monographs]))
        with telemetry.operation("scope_shortlist"):
            identifiers = self.article_shortlist([*preferred, *catalog], query, audience, intent, lookup_kind, profile)
        preferred_roots = (*joint_ids, *update_ids, *preferred, *named_monographs)
        root_limit = settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES
        if tag_ids:
            # One tag scope is a bounded set of curated roots, not all 16
            # aliases: keep top entries and reject low-rank noise.
            root_limit = min(root_limit, max(4, settings.AI_LAB_SOURCE_CONTEXT_START_ARTICLES * 3))
        with telemetry.operation("scope_roots"):
            roots = self._choose_roots(identifiers, query, audience, lookup_kind, intent, profile,
                                       groups=getattr(self, "_catalog_groups", ()),
                                       limit=root_limit,
                                       preferred=preferred_roots, tag_order=tag_order,
                                       trusted_tag_ids=trusted_tag_ids)
        if fallback and not roots:
            # Cheap title metadata first. Never OR/rank the complete paragraph corpus.
            terms = concept_terms(query, intent)
            terms = sorted(set(terms), key=lambda word: -len(word))[:4]
            identifiers = [source_id for source_id, _ in title_condition_candidates(
                self.generation.source_generation, terms=terms, limit=120)]
            roots = self._choose_roots(identifiers, query, audience, lookup_kind, intent, profile,
                                       limit=settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES,
                                       preferred=preferred)
            if not roots:
                expression = SearchQuery(query, config="english", search_type="websearch")
                base = SearchChunk.objects.filter(generation=self.generation, search_document=expression)
                if audience in {"adult", "pediatric"}:
                    base = base.exclude(audience="pediatric" if audience == "adult" else "adult")
                identifiers = list(base.annotate(score=SearchRank(F("search_document"), expression))
                    .order_by("-score", "pk").values_list("source_id", flat=True)[:40])
                if not identifiers and self.generation.embedding_ready:
                    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="reference-initial") as pool:
                        ids, _ = pool.submit(copy_context().run, self.semantic_ids, query, audience).result()
                    rows = dict(SearchChunk.objects.filter(pk__in=ids).values_list("pk", "source_id"))
                    identifiers = [rows[i] for i in ids if i in rows]
                roots = self._choose_roots(identifiers, query, audience, lookup_kind, intent, profile,
                                           limit=settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES,
                                           preferred=preferred)
        self.scope.bind(roots, fallback=fallback)

    def fuzzy_aliases(self, phrase, *, limit=2, candidates=2000):
        """Bounded typo fallback after an exact alias/title lookup failed.

        `difflib` over a prefix-bounded candidate set is enough here: the
        catalog is immutable per generation and the fallback runs only on a
        miss, never on every query.
        """
        from difflib import get_close_matches
        phrase = normalize(phrase)
        if len(phrase.replace(" ", "")) < 5:
            return []
        rows = list(SearchAlias.objects.filter(
            generation=self.generation, alias__startswith=phrase[:4]
        ).select_related("concept").order_by("-weight")[:candidates])
        if not rows:
            tail = phrase.split()[-1]
            rows = list(SearchAlias.objects.filter(
                generation=self.generation, alias__contains=tail[-5:]
            ).select_related("concept").order_by("-weight")[:candidates])
        if not rows and len(phrase) >= 4:
            rows = list(SearchAlias.objects.filter(
                generation=self.generation, alias__startswith=phrase[:3]
            ).select_related("concept").order_by("-weight")[:candidates])
        best = get_close_matches(phrase, [row.alias for row in rows], n=limit, cutoff=0.82)
        return [row for name in best for row in rows if row.alias == name][:limit]

    def condition_catalog_ids(self, conditions, audience="general"):
        """Curated topic-list articles for the asked condition names.

        Only the condition phrase itself (never the generic question words) is
        matched against the alias catalog. An exact alias returns its four
        ordered topic lists; when no exact alias exists, the longest matching
        aliases for that phrase are used. This is the deterministic
        condition-anchor signal for the Phase A article gate, independent of
        generic "treatment/pharmacotherapy" words in the question.
        """
        result = []
        for condition in conditions:
            phrase = normalize(condition or "")
            if not phrase:
                continue
            cache_key = "condition-topic-ids:v1:" + salted_hmac("condition-topic-ids", json.dumps([
                str(self.generation.pk), phrase], ensure_ascii=False)).hexdigest()
            try:
                saved = caches["ai_lab"].get(cache_key)
            except Exception:
                saved = None
            if isinstance(saved, list) and all(isinstance(item, str) for item in saved):
                result.extend(saved)
                continue
            words = phrase.split()[:16]
            phrases = [" ".join(words[start:start + size]) for size in range(1, len(words) + 1)
                       for start in range(len(words) - size + 1)]
            rows = list(SearchAlias.objects.filter(
                generation=self.generation, alias=phrase).select_related("concept"))
            if not rows:
                rows = list(SearchAlias.objects.filter(
                    generation=self.generation, alias__in=phrases
                ).select_related("concept").order_by("-weight")[:4])
            identifiers = []
            for row in rows:
                for content in row.concept.topic_lists:
                    identifiers.extend(part.strip() for part in str(content).split(",") if part.strip())
            identifiers = list(dict.fromkeys(identifiers))
            try:
                caches["ai_lab"].set(cache_key, identifiers, 86400)
            except Exception:
                pass
            result.extend(identifiers)
        return list(dict.fromkeys(result))

    def article_semantic_scores(self, articles_by_id, conditions, query):
        """Head-title embedding similarity to the condition and query.

        Returns ``{source_id: min(best condition cosine, query cosine)}``.
        Only the head part before the colon is embedded ("Major depressive
        disorder in adults" rather than the treatment subtitle), so a bipolar
        chapter whose subtitle mentions "major depression" no longer matches a
        major-depressive-disorder question. Vectors are cached per embedding
        profile + text; any provider/cache failure returns ``{}`` so the
        lexical condition gate still works.
        """
        if not articles_by_id or not self.generation.embedding_ready:
            return {}
        try:
            configuration = embeddings.profile()
            stored = self.generation.embedding_profile
            if stored and stored != configuration:
                if embeddings.vector_space(stored) != embeddings.vector_space(configuration):
                    raise ProviderError("EMBEDDING_PROFILE_CHANGED")
                configuration = stored
            dimensions = configuration["dimensions"]
            from apps.ai_lab import loadtest
            cache_ok = not loadtest.active()
            cache = caches["ai_lab"]

            def cache_key(text):
                return "article-gate-embedding:v1:" + salted_hmac(
                    "article-gate-embedding",
                    json.dumps([configuration["id"], text], ensure_ascii=False),
                    algorithm="sha256",
                ).hexdigest()

            def head_title(title):
                head = re.split(r"[:–—]", str(title or "").strip(), maxsplit=1)[0].strip()
                return head or str(title or "").strip()

            condition_texts = [str(item).strip() for item in (conditions or ()) if str(item).strip()]
            query_text = str(query or "").strip()
            heads = {
                source_id: head_title(title) for source_id, title in articles_by_id.items()
            }
            texts = list(dict.fromkeys([
                *condition_texts, *([query_text] if query_text else ()), *heads.values(),
            ]))
            vectors, missing = {}, []
            for text in texts:
                if not text:
                    continue
                cached = None
                if cache_ok:
                    try:
                        cached = cache.get(cache_key(text))
                    except Exception:
                        cached = None
                if isinstance(cached, list) and len(cached) == dimensions:
                    try:
                        vectors[text] = embeddings.validate_vector(cached, dimensions)
                        continue
                    except ProviderError:
                        pass
                missing.append(text)
            if missing:
                rows, _details = embeddings.embed(
                    missing, purpose="query", check_cancelled=self.check_cancelled)
                if len(rows) != len(missing):
                    raise ProviderError("INVALID_EMBEDDING_RESPONSE")
                for text, raw in zip(missing, rows):
                    vector = embeddings.validate_vector(raw, dimensions)
                    vectors[text] = vector
                    if cache_ok:
                        try:
                            cache.set(cache_key(text), vector,
                                      settings.AI_LAB_EMBEDDING_CACHE_TTL_SECONDS)
                        except Exception:
                            pass

            def cosine(first, second):
                return max(-1.0, min(1.0, sum(a * b for a, b in zip(first, second))))

            query_vector = vectors.get(query_text)
            condition_vectors = [vectors[text] for text in condition_texts if text in vectors]
            scores = {}
            for source_id, head in heads.items():
                vector = vectors.get(head)
                if vector is None:
                    continue
                query_similarity = cosine(vector, query_vector) if query_vector is not None else 0.0
                condition_similarity = max(
                    (cosine(vector, item) for item in condition_vectors), default=0.0)
                scores[source_id] = (
                    min(query_similarity, condition_similarity)
                    if condition_vectors else query_similarity
                )
            return scores
        except ProviderError:
            return {}

    def tag_topic_ids(self, tag_queries, audience="general", *, limit=120):
        """Rank articles directly from search.db tags for validated queries.

        Returns ``(ordered_source_ids, groups)``. Each query is resolved to its
        exact alias (or the longest alias inside it), its audience-specific
        topic list is read, and the lists are merged by weighted reciprocal
        rank. A topic appearing near the top of several tag lists (condition +
        modifier + treatment) rises naturally; modifiers are never hard
        filters, so an unusual combination still keeps the curated base list.
        No embedding or paragraph search happens here.
        """
        queries = list(dict.fromkeys(
            normalize(query) for query in (tag_queries or ())
            if isinstance(query, str) and normalize(query)
        ))[:8]
        queries = [query for query in queries if query not in _GENERIC_TAG_ALIASES]
        if not queries:
            return [], []
        cache_key = "tag-topic-ids:v2:" + salted_hmac("tag-topic-ids", json.dumps([
            str(self.generation.pk), audience, queries], ensure_ascii=False)).hexdigest()
        try:
            saved = caches["ai_lab"].get(cache_key)
        except Exception:
            saved = None
        if (isinstance(saved, dict) and isinstance(saved.get("ids"), list)
                and all(isinstance(item, str) for item in saved["ids"])
                and isinstance(saved.get("groups"), list)
                and all(isinstance(group, list) and all(isinstance(i, str) for i in group)
                        for group in saved["groups"])):
            return list(saved["ids"]), [list(group) for group in saved["groups"]]
        by_alias = {}
        exact = SearchAlias.objects.filter(
            generation=self.generation, alias__in=queries
        ).select_related("concept").order_by("-weight")
        for row in exact:
            by_alias.setdefault(row.alias, []).append(row)
        unresolved = [query for query in queries if query not in by_alias]
        if unresolved:
            phrase_map = {}
            for query in unresolved:
                words = query.split()[:16]
                for size in range(len(words), 0, -1):
                    for start in range(len(words) - size + 1):
                        phrase_map.setdefault(
                            " ".join(words[start:start + size]), []
                        ).append((query, size))
            found = {}
            for row in SearchAlias.objects.filter(
                    generation=self.generation, alias__in=list(phrase_map)
            ).select_related("concept").order_by("-weight"):
                if normalize(row.alias) in _GENERIC_TAG_ALIASES:
                    continue
                for query, size in phrase_map.get(row.alias, ()):
                    rank = (size, row.weight)
                    if query not in found or rank > found[query][0]:
                        found[query] = (rank, row)
            for query, (_, row) in found.items():
                by_alias.setdefault(query, []).append(row)
        suffix = {"pediatric": " children", "adult": " adult", "patient": " patient education"}.get(audience, "")
        scores, first_seen, groups = {}, {}, []
        for position, query in enumerate(queries):
            rows = sorted(by_alias.get(query, ()), key=lambda row: (-row.weight, row.alias))[:2]
            hits = []
            for row in rows:
                hits.extend(SearchCatalog([], {row.concept.source_id: row.concept.topic_lists}).hits(
                    row.concept.source_id, query + suffix))
            hits = list(dict.fromkeys(hits))
            groups.append(hits[:40])
            weight = 1.0 / (1.0 + 0.15 * position)
            for rank, topic in enumerate(hits):
                if topic not in first_seen:
                    first_seen[topic] = len(first_seen)
                scores[topic] = scores.get(topic, 0.0) + weight / (rank + 1.0)
        identifiers = sorted(scores, key=lambda topic: (-scores[topic], first_seen[topic]))[:max(1, limit)]
        result = (identifiers, groups)
        try:
            caches["ai_lab"].set(cache_key, {"ids": identifiers, "groups": groups}, 86400)
        except Exception:
            pass
        return result

    def condition_concept_topics(self, profile, audience="general", *, limit=8):
        """Canonical search.db topics for the profile's active conditions.

        Concept linking is the primary anchor: a condition label is resolved
        to its exact search.db alias/concept and that concept's curated topic
        list, instead of relying on fuzzy tag strings or title word overlap.
        Cached per generation/audience/condition labels.
        """
        names = tuple(dict.fromkeys(
            str(row.get("name", "") if isinstance(row, dict) else row).strip()
            for row in ((profile or {}).get("conditions") or ())
            if not (isinstance(row, dict) and row.get("status") == "excluded")
            and str(row.get("name", "") if isinstance(row, dict) else row).strip()
        ))
        if not names:
            return []
        cache_key = "condition-concept-topics:v1:" + salted_hmac(
            "condition-concept-topics",
            json.dumps([str(self.generation.pk), audience, names], ensure_ascii=False),
            algorithm="sha256",
        ).hexdigest()
        try:
            saved = caches["ai_lab"].get(cache_key)
        except Exception:
            saved = None
        if isinstance(saved, list) and all(isinstance(item, str) for item in saved):
            return list(saved)
        suffix = {"pediatric": " children", "adult": " adult", "patient": " patient education"}.get(audience, "")
        topics = []
        for name in names:
            normalized = normalize(name)
            if not normalized:
                continue
            rows = list(SearchAlias.objects.filter(
                generation=self.generation, alias=normalized
            ).select_related("concept").order_by("-weight")[:1])
            if not rows:
                words = normalized.split()[:12]
                for size in range(len(words) - 1, 0, -1):
                    for start in range(len(words) - size + 1):
                        phrase = " ".join(words[start:start + size])
                        if phrase in _GENERIC_TAG_ALIASES:
                            continue
                        match = list(SearchAlias.objects.filter(
                            generation=self.generation, alias=phrase
                        ).select_related("concept").order_by("-weight")[:1])
                        if match:
                            rows = match
                            break
                    if rows:
                        break
            for row in rows:
                hits = SearchCatalog([], {row.concept.source_id: row.concept.topic_lists}).hits(
                    row.concept.source_id, normalized + suffix)
                topics.extend(hits[:max(1, limit)])
                break
        result = list(dict.fromkeys(topics))[:max(1, int(limit or 8))]
        try:
            caches["ai_lab"].set(cache_key, result, 86400)
        except Exception:
            pass
        return result

    def catalog_ids(self, query, audience, intent="general", lookup_kind="topic", question_profile=None,
                    tag_queries=()):
        """Memoized per-request wrapper around _catalog_ids_uncached.

        One search asks for the same alias catalog from scope binding, the
        hierarchy block and lexical_ids; computing it three times spent
        seconds of pure Python per query. Validated tag queries take the
        primary path: they resolve straight to search.db topic lists.
        """
        cache = getattr(self, "_catalog_cache", None)
        if cache is None:
            cache = self._catalog_cache = {}
        tag_queries = tuple(dict.fromkeys(
            normalize(item) for item in (tag_queries or ())
            if isinstance(item, str) and normalize(item)
        ))[:8]
        key = salted_hmac("catalog-ids", json.dumps([
            str(self.generation.pk), query, audience, intent, lookup_kind,
            question_profile or {}, list(tag_queries),
        ], ensure_ascii=False, sort_keys=True, default=str), algorithm="sha256").hexdigest()
        cached = cache.get(key)
        if cached is not None:
            result, groups, correction = cached
            self._catalog_groups = [list(group) for group in groups]
            if correction:
                self.spell_correction = correction
            return list(result)
        if tag_queries:
            result = self._catalog_ids_uncached(
                query, audience, intent, lookup_kind, question_profile, tag_queries)
        else:
            result = self._catalog_ids_uncached(
                query, audience, intent, lookup_kind, question_profile)
        cache[key] = (
            list(result),
            [list(group) for group in (self._catalog_groups or ())],
            getattr(self, "spell_correction", ""),
        )
        return result

    def _catalog_ids_uncached(self, query, audience, intent="general", lookup_kind="topic", question_profile=None,
                              tag_queries=()):
        # The topic list of each alias-matched concept, in match order. Root
        # selection reads it so every named entity keeps a root of its own.
        self._catalog_groups = []
        if tag_queries:
            tag_ids, _tag_groups = self.tag_topic_ids(tag_queries, audience)
            if tag_ids:
                self._tag_groups = _tag_groups
                return tag_ids
        if lookup_kind == "drug" and not settings.AI_LAB_TAG_SCOPED_SEARCH:
            exact = monographs.title_candidates(self.generation.source_generation, query, audience)
            if exact:
                return [identifier for identifier, _ in exact if self.permitted(identifier)]
        words = normalize(query).split()[:48]
        phrases = [" ".join(words[start:start + size]) for size in range(1, len(words)+1)
                   for start in range(len(words)-size+1)]
        entity_phrases = []
        if question_profile:
            for entity in profiles.entities(question_profile)[:4]:
                parts = normalize(entity).split()[:8]
                entity_phrases.append([" ".join(parts[start:start+size]) for size in range(1,len(parts)+1)
                                       for start in range(len(parts)-size+1)])
            phrases += [phrase for group in entity_phrases for phrase in group]
        cache_key = "source-tag-metadata:v1:" + salted_hmac("source-tag-metadata", json.dumps([
            str(self.generation.pk), sorted(set(phrases))], ensure_ascii=False)).hexdigest()
        try: saved = caches["ai_lab"].get(cache_key)
        except Exception: saved = None
        if (isinstance(saved,list) and len(saved)<=300 and all(isinstance(row,dict)
                and set(row)=={"alias","weight","source_id","topic_lists"}
                and isinstance(row["alias"],str) and type(row["weight"]) is int
                and isinstance(row["source_id"],str) and isinstance(row["topic_lists"],list)
                and all(isinstance(value,str) for value in row["topic_lists"]) for row in saved)):
            matches = [SimpleNamespace(alias=row["alias"],weight=row["weight"],
                concept=SimpleNamespace(source_id=row["source_id"],topic_lists=row["topic_lists"])) for row in saved]
        else:
            matches = list(SearchAlias.objects.filter(generation=self.generation, alias__in=phrases).select_related("concept"))
            # Only immutable catalog metadata is shared, never a patient's
            # question, facts, permissions, passages or generated answer.
            saved = [{"alias":row.alias,"weight":row.weight,"source_id":row.concept.source_id,
                      "topic_lists":row.concept.topic_lists} for row in matches]
            try: caches["ai_lab"].set(cache_key,saved,86400)
            except Exception: pass
        if not matches:
            # Reuse the ordinary UpToDate spelling correction before a fuzzy
            # alias search.  Persian words are unchanged by it.
            try:
                corrected = uptodate.correct_query(query)
            except Exception:
                corrected = query
            if corrected != query:
                cwords = normalize(corrected).split()[:48]
                cphrases = [" ".join(cwords[start:start+size]) for size in range(1, len(cwords)+1)
                            for start in range(len(cwords)-size+1)]
                matches = list(SearchAlias.objects.filter(
                    generation=self.generation, alias__in=cphrases).select_related("concept"))
                if matches:
                    self.spell_correction = corrected
        if not matches:
            matches = self.fuzzy_aliases(max(phrases, key=len))
        if not matches:
            return []
        all_matches = matches
        concepts = set(concept_terms(query, intent))
        clinical = [row for row in matches if set(normalize(row.alias).split()) & concepts]
        if clinical:
            matches = clinical
        def score(row):
            start = next((n for n in range(len(words)) if " ".join(words[n:n+len(row.alias.split())]) == row.alias), len(words))
            return ((start, -len(row.alias.split()), -row.weight, row.alias) if lookup_kind == "drug"
                    else (-len(row.alias.split()), start, -row.weight, row.alias))
        match = min(matches, key=score)
        suffix = {"pediatric":" children", "adult":" adult", "patient":" patient education"}.get(audience, "")
        # Every matching concept contributes its topic list, not just the single
        # best alias: one alias ("focal seizures") can point at a monograph or a
        # narrow complication article, while a broader matching concept/monograph
        # carries the general management chapter. Order keeps the best alias
        # first and entity matches next; the union is bounded.
        chosen = []
        if question_profile:
            for group in entity_phrases:
                candidates = [row for row in all_matches if row.alias in group]
                if candidates:
                    chosen.append(min(candidates,key=lambda row:(-len(row.alias.split()),-row.weight,row.alias)))
        chosen.append(match)
        chosen.extend(sorted(matches, key=score)[:12])
        selected = list({row.concept.source_id:row for row in chosen}.values())[:8]
        catalogs = [SearchCatalog([], {row.concept.source_id:row.concept.topic_lists}).hits(
            row.concept.source_id,query+suffix) for row in selected]
        self._catalog_groups = [group for group in catalogs if group]
        # Preserve the original single-tag order. Cases/relationships may need
        # both a condition and drug tag; interleave them without extra API calls.
        return list(dict.fromkeys(identifier for n in range(max(map(len,catalogs),default=0))
                                   for group in catalogs for identifier in group[n:n+1]))

    def lexical_ids(self, query, audience, intent="general", lookup_kind="topic", question_profile=None, *, question=""):
        if connections[indexing.alias()].vendor != "postgresql":
            raise ProviderError("HYBRID_REQUIRES_POSTGRESQL")
        self.lexical_timeout = False
        raw_count = int(getattr(settings, "AI_LAB_HYBRID_CANDIDATES", 0) or 0)
        count = raw_count if raw_count > 0 else 200
        base = (SearchChunk.objects.filter(generation=self.generation)
                .annotate(brand_path=Cast("heading_path", TextField()))
                .exclude(Q(heading__iregex=BRAND_DB_PATTERN) | Q(brand_path__iregex=BRAND_DB_PATTERN)))
        scoped = settings.AI_LAB_TAG_SCOPED_SEARCH and self.scope.established
        self.lexical_scoped = bool(scoped and self.scope.ids)
        # In tag-scoped mode the bound scope is the article boundary for every
        # retrieval channel, including the first topic search. Global fallback
        # is a separate, explicit path, never an implicit merge of the corpus.
        if scoped and self.scope.ids:
            base = base.filter(source_id__in=self.scope.ids)
        excluded = "adult" if audience == "pediatric" else "pediatric" if audience == "adult" else None
        if excluded:
            base = base.exclude(audience=excluded)
        try:
            corrected = uptodate.correct_query(query)
        except Exception:
            corrected = query
        corrected = corrected if corrected != query else ""
        terms = concept_terms(corrected or query, intent)
        if not terms:
            return [], []
        broad = reduce(operator.and_, [SearchQuery(word, config="english") for word in terms])
        strict = SearchQuery(corrected or query, config="english", search_type="websearch")

        def ranked(rows, expression, *, cover=True):
            try:
                with statement_timeout(settings.AI_LAB_LEXICAL_STATEMENT_TIMEOUT_MS):
                    return list(rows.filter(search_document=expression).annotate(score=SearchRank(
                        F("search_document"), expression, cover_density=cover, normalization=32)
                        ).order_by("-score", "pk").values_list("pk", flat=True)[:count])
            except OperationalError:
                # A slow OR/AND rank must not consume the whole search deadline.
                # Keep the exact matches and let semantic/curated fill the rest.
                self.lexical_timeout = True
                return []

        exact = ranked(base, strict)
        if exact and corrected:
            self.spell_correction = corrected
        # A follow-up is already scoped. On the first search the exact websearch
        # stays global, but the broad/OR fallback is bounded to the shortlist:
        # ranking an OR over the whole 670k-chunk corpus took ~80 seconds on the
        # deployed database and killed the search before the writer ran.
        relaxed_base = base
        relaxed = ranked(relaxed_base, broad, cover=False) if len(exact) < count else []
        fallback = []
        groups = evidence.condition_groups(question_profile)
        if len(groups) > 1:
            # A comparative question needs candidates for every named condition:
            # a chunk rarely contains all conditions at once, so query each
            # condition inside the bound scope regardless of the combined count.
            per_condition = max(4, count // (2 * len(groups)))
            for group in groups:
                queries = [SearchQuery(word, config="english") for word in sorted(group)]
                if not queries:
                    continue
                group_query = reduce(operator.and_, queries) if len(queries) > 1 else queries[0]
                hits = ranked(relaxed_base, group_query, cover=False)
                if not hits and len(queries) > 1:
                    hits = ranked(relaxed_base, reduce(operator.or_, queries), cover=False)
                fallback.extend(hits[:per_condition])
        if len(set(exact + relaxed)) < min(settings.AI_LAB_HYBRID_TOP_K, count) and len(terms) > 1:
            # OR is a final sparse-result fallback over clinical concept terms,
            # never over ubiquitous words such as "adverse effects" or "dose".
            fallback_query = reduce(operator.or_, [SearchQuery(word, config="english") for word in terms])
            fallback.extend(ranked(relaxed_base, fallback_query, cover=False))
        if fallback:
            relaxed = list(dict.fromkeys([*relaxed, *fallback]))[:count]
        sources = list(self.scope.ids) if scoped else self.catalog_ids(
            query, audience, intent, lookup_kind, question_profile,
            tag_queries=getattr(self, "_active_tag_queries", ()))
        curated = []
        if sources:
            tagged = base.filter(source_id__in=sources)
            context = query_context(query, question=question, audience=audience, intent=intent, question_profile=question_profile)
            objectives = question_profile["objectives"] if question_profile else [intent]
            pattern = "|".join(lexical.INTENTS[name][1] for name in dict.fromkeys([intent,*objectives])).replace(r"\b", r"\y")
            if intent == "general" and lookup_kind == "drug":
                pattern += "|" + monographs.OVERVIEW_HEADINGS
            if intent in {"treatment", "drug_therapy"}:
                pattern += "|dosing|dosage|administration|regimen|pharmacologic|summary.*recommendations"
            heading_rows = tagged.annotate(path_text=Cast("heading_path", TextField())).values(
                "pk", "source_id", "heading", "heading_path", "ordinal")
            headings = list(heading_rows.filter(Q(heading__iregex=pattern) | Q(path_text__iregex=pattern))[:2000])
            if context.first_line_preference:
                initial = lexical.INITIAL_THERAPY.replace(r"\b", r"\y")
                matches = heading_rows.filter(Q(heading__iregex=initial) | Q(path_text__iregex=initial)
                                              | Q(text__iregex=initial)).order_by("source_id", "ordinal")[:2000]
                headings = list({row["pk"]: row for row in [*headings, *matches]}.values())
            positions = {identifier: n for n, identifier in enumerate(sources)}
            # The tag/root order comes first: a low-ranked root with a
            # matching heading must not outrank the primary tag articles.
            headings.sort(key=lambda row: (positions.get(row["source_id"], 999),
                                           -len(lexical.matching_constraints(
                                               " ".join((row["heading"], *row["heading_path"])), context)),
                                           -lexical.heading_score(row["heading"], row["heading_path"], context),
                                           row["ordinal"]))
            balanced, remainder, sections, articles = [], [], {}, {}
            for row in headings:
                section = (row["source_id"], tuple(row["heading_path"]) or (row["heading"],))
                if sections.get(section, 0) >= 3 or articles.get(row["source_id"], 0) >= 12:
                    remainder.append(row)
                    continue
                balanced.append(row)
                sections[section] = sections.get(section, 0) + 1
                articles[row["source_id"]] = articles.get(row["source_id"], 0) + 1
            # Tag-only synonyms must still reach their linked article even
            # when the alias itself never appears in the source paragraphs.
            # Never inject the article's opening blocks as evidence merely
            # because no heading matched the intent.  A wrong article is worse
            # than a miss that the global/semantic fallback can repair.
            fallback = [row["pk"] for row in (balanced + remainder)[:count]]
            curated = list(dict.fromkeys([*fallback, *ranked(tagged, broad)]))[:count]
        return list(dict.fromkeys([*exact, *relaxed]))[:count], curated

    def _query_cache_key(self, query, configuration):
        digest = salted_hmac("hybrid-query-embedding", json.dumps([
            str(self.request.user.pk), configuration["id"], query], ensure_ascii=False)).hexdigest()
        return "embedding-query:" + digest

    def _embed_query_cached(self, query, configuration):
        key = self._query_cache_key(query, configuration)
        try:
            value = caches["ai_lab"].get(key)
        except Exception:
            value = None
        metadata = {"cache_hit": value is not None, "requests": 0}
        if value is None:
            rows, details = embeddings.embed_query(query, check_cancelled=self.check_cancelled)
            value = rows[0]
            metadata.update(details, requests=details.get("provider_requests", 1))
            try:
                caches["ai_lab"].set(key, value, 3600)
            except Exception:
                pass
        return embeddings.validate_vector(value, configuration["dimensions"]), metadata

    def _embed_queries_batched(self, unique_queries, configuration):
        """Read per-query cache, then embed ALL uncached queries in ONE request."""
        vectors_by_query = {}
        uncached = []
        cache_hits = 0
        for text in unique_queries:
            key = self._query_cache_key(text, configuration)
            try:
                cached = caches["ai_lab"].get(key)
            except Exception:
                cached = None
            if cached is not None:
                try:
                    vectors_by_query[text] = embeddings.validate_vector(cached, configuration["dimensions"])
                    cache_hits += 1
                    continue
                except ProviderError:
                    pass
            uncached.append(text)
        total_requests = 0
        if len(uncached) == 1:
            rows, details = embeddings.embed_query(uncached[0], check_cancelled=self.check_cancelled)
            total_requests = details.get("provider_requests", 1)
            vec = embeddings.validate_vector(rows[0], configuration["dimensions"])
            vectors_by_query[uncached[0]] = vec
            try:
                caches["ai_lab"].set(self._query_cache_key(uncached[0], configuration), vec, 3600)
            except Exception:
                pass
        elif len(uncached) > 1:
            rows, details = embeddings.embed(uncached, purpose="query", check_cancelled=self.check_cancelled)
            total_requests = details.get("provider_requests", 1)
            if len(rows) != len(uncached):
                raise ProviderError("INVALID_EMBEDDING_RESPONSE")
            for text, raw_vec in zip(uncached, rows):
                vec = embeddings.validate_vector(raw_vec, configuration["dimensions"])
                vectors_by_query[text] = vec
                try:
                    caches["ai_lab"].set(self._query_cache_key(text, configuration), vec, 3600)
                except Exception:
                    pass
        return vectors_by_query, total_requests, cache_hits

    def semantic_scores(self, queries, audience, *, source_ids=None, min_similarity=None):
        """Run multi-query vector search (batched into one embedding call) and
        preserve real cosine similarities.

        Returns ``({chunk_id: max_cosine_similarity}, metadata)``. When
        ``source_ids`` is provided (the top 16 scoped articles), every chunk
        inside those articles above ``min_similarity`` is scored with no
        arbitrary 60-chunk cutoff.
        """
        if not _test_owns_connection():
            close_old_connections()
        if isinstance(queries, str):
            queries = [queries]
        unique_queries = list(dict.fromkeys(q.strip() for q in queries if isinstance(q, str) and q.strip()))
        if not unique_queries:
            return {}, {"requests": 0, "queries": 0}
        try:
            configuration = embeddings.profile()
            stored = self.generation.embedding_profile
            if stored and stored != configuration:
                if embeddings.vector_space(stored) != embeddings.vector_space(configuration):
                    raise ProviderError("EMBEDDING_PROFILE_CHANGED")
                configuration = stored
            raw_limit = int(getattr(settings, "AI_LAB_HYBRID_CANDIDATES", 0) or 0)
            limit = raw_limit if (raw_limit > 0 and not source_ids) else None
            threshold = (
                float(getattr(settings, "AI_LAB_HYBRID_MIN_SIMILARITY", 0.0) or 0.0)
                if min_similarity is None else float(min_similarity)
            )
            vectors_by_query, total_requests, cache_hits = self._embed_queries_batched(
                unique_queries, configuration,
            )
            combined = {}
            for text in unique_queries:
                vector = vectors_by_query[text]
                hits = vectors.search_scored(
                    self.generation, vector, limit,
                    audience=audience, source_ids=source_ids,
                    min_similarity=threshold,
                )
                for chunk_id, similarity in hits:
                    if chunk_id not in combined or similarity > combined[chunk_id]:
                        combined[chunk_id] = similarity
            ordered = dict(sorted(combined.items(), key=lambda item: (-item[1], str(item[0]))))
            metadata = {
                "requests": total_requests,
                "cache_hit": cache_hits == len(unique_queries),
                "cache_hits": cache_hits,
                "queries": len(unique_queries),
                "scored_chunks": len(ordered),
            }
            return ordered, metadata
        finally:
            if not _test_owns_connection():
                connections.close_all()

    def semantic_ids(self, query, audience):
        scored, metadata = self.semantic_scores(
            [query], audience, source_ids=None, min_similarity=0.0)
        return list(scored.keys()), metadata

    def _requirement_gaps(self, passages, question_profile, *, regimen_roles=None):
        """Requested aspects the current passages do not cover at all.

        Used only to decide whether a fallback-chosen scope deserves one
        corpus-wide retry; this is a retrieval hint, never clinical
        verification.
        """
        if not question_profile:
            return []
        body = " ".join(passage.text for passage in passages)
        text = " ".join(f"{passage.section} {passage.text}" for passage in passages)
        gaps = []
        for requirement in profiles.requirements(question_profile):
            if requirement == "treatment_selection":
                covered = bool(evidence.RECOMMENDATION.search(body) or evidence.THERAPY_TEXT.search(body))
            elif requirement == "drug_regimen":
                covered = bool(
                    evidence.DOSE_NUMBER.search(body)
                    or (regimen_roles and any(
                        part == "amount"
                        for parts in regimen_roles.values() for _drug, part in parts
                    ))
                )
            elif requirement in {"intervention_safety", "important_restrictions"}:
                covered = bool(evidence.QUALIFIER.search(text) or evidence.RESTRICTION.search(text))
            elif requirement == "diagnostic_assessment":
                covered = bool(evidence.DIAGNOSIS_TEXT.search(text))
            elif requirement == "immediate_actions":
                covered = bool(
                    evidence.THERAPY_TEXT.search(body) or evidence.DOSE_NUMBER.search(body)
                    or re.search(r"\b(?:immediately|urgent\w*|emergency|resuscitat\w*|airway|oxygen)\b", text, re.I)
                )
            elif requirement == "entity_relationship":
                covered = bool(
                    evidence.RESTRICTION.search(text) or evidence.RECOMMENDATION.search(body)
                    or evidence.DOSE_NUMBER.search(body)
                )
            else:
                continue
            if not covered:
                gaps.append(requirement)
        return gaps

    def _should_rebind(self, query, passages, *, question_profile=None, regimen_roles=None):
        if (not settings.AI_LAB_TAG_SCOPED_SEARCH or not self.scope.established
                or self.scope.rebound or self.scope.pinned):
            return ""
        # Only a fallback-chosen scope is suspect. An exact alias or title was
        # chosen deliberately, and a synonym need not appear in the text.
        if not self.scope.initial_fallback:
            return ""
        if not passages:
            return "no_passages"
        # P0: a fallback scope that returned paragraphs but covers none of the
        # question's requested aspects is still a wrong scope. Retry once
        # across the whole corpus instead of answering from incidental text.
        gaps = self._requirement_gaps(passages, question_profile, regimen_roles=regimen_roles)
        if gaps:
            return "uncovered:" + ",".join(gaps)
        return ""

    def _rebind_scope(self, query, audience, intent, lookup_kind, question_profile, *, reason, semantic_query=None):
        """Reopen a wrong scope once, using the whole corpus instead of its roots."""
        if self.scope.rebound or self.scope.pinned:
            return False
        previous = self.scope.roots
        # Drop the old roots before retrieval so both channels are global.
        self.scope = SourceScope()
        semantic, lexical = [], []
        try:
            semantic, _ = self.semantic_ids(semantic_query or query, audience)
        except ProviderError:
            pass
        try:
            lexical, _ = self.lexical_ids(query, audience, intent, lookup_kind, question_profile)
        except ProviderError:
            pass
        identifiers = [*semantic, *lexical]
        if not identifiers:
            terms = concept_terms(query, intent)[:4]
            if terms:
                identifiers = [source_id for source_id, _ in title_condition_candidates(
                    self.generation.source_generation, terms=terms, limit=120)]
        roots = self._choose_roots(identifiers, query, audience, lookup_kind, intent, question_profile,
                                   limit=settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES) if identifiers else []
        if not roots:
            # Keep the empty scope established so the caller returns a clean miss.
            self.scope = SourceScope()
            self.scope.bind((), fallback=True)
            self.scope.rebound = True
            self.scope.rebind_reason = reason + ":no_roots"
            return False
        self.scope.bind(roots, fallback=True)
        self.scope.rebound = True
        self.scope.rebind_reason = reason
        self.scope.replaced = previous
        self._article_cache.clear()
        self._section_cache.clear()
        self._label_cache.clear()
        return True

    def _expand_tag_scope(self, query, audience, intent, lookup_kind, profile, *, limit=5):
        """Tier 1 fallback: add the next curated tag roots beyond the top cap."""
        candidates = list(getattr(self, "_tag_candidate_ids", ()) or ())
        if not candidates:
            return []
        existing = set(self.scope.roots)
        remaining = [identifier for identifier in candidates if identifier not in existing]
        if not remaining:
            return []
        tag_order = {identifier: position for position, identifier in enumerate(candidates)}
        roots = self._choose_roots(
            remaining, query, audience, lookup_kind, intent, profile,
            limit=max(1, int(limit or 1)), tag_order=tag_order)
        roots = [identifier for identifier in roots if identifier not in existing]
        if roots:
            self.scope.roots = tuple(dict.fromkeys([*self.scope.roots, *roots]))
            self._scope_fallback_added_roots = roots
        return roots

    def _scope_fallback_trigger(self, passages, question_profile, regimen_roles=None):
        if not settings.AI_LAB_SCOPE_FALLBACK_ENABLED:
            return ""
        if not settings.AI_LAB_TAG_SCOPED_SEARCH or not self.scope.established or self.scope.pinned:
            return ""
        if not passages:
            return "no_passages"
        if not question_profile:
            return ""
        gaps = self._requirement_gaps(passages, question_profile, regimen_roles=regimen_roles)
        if gaps:
            return "uncovered:" + ",".join(gaps)
        return ""

    def _maybe_scope_fallback(self, query, audience, intent, lookup_kind, question_profile, reason,
                              *, regimen_roles=None, semantic_query=None):
        """Try the explicit two-tier fallback. Returns True when a retry is needed."""
        if not reason or not settings.AI_LAB_SCOPE_FALLBACK_ENABLED:
            return False
        if not settings.AI_LAB_TAG_SCOPED_SEARCH or not self.scope.established or self.scope.pinned:
            return False
        if self.scope.rebound or lookup_kind != "topic":
            return False
        stage = self._scope_fallback_stage
        if stage == "":
            added = self._expand_tag_scope(
                query, audience, intent, lookup_kind, question_profile,
                limit=settings.AI_LAB_SCOPE_FALLBACK_MAX_ROOTS)
            if added:
                self._scope_fallback_stage = "expanded_tag_roots"
                self._scope_fallback_reason = reason
                self._scope_fallback_attempts += 1
                return True
        if stage in {"", "expanded_tag_roots"}:
            if not settings.AI_LAB_SCOPE_FALLBACK_GLOBAL:
                return False
            if reason.startswith("uncovered:") and not settings.AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL:
                return False
            if not self._rebind_scope(query, audience, intent, lookup_kind, question_profile,
                                      reason="scope_fallback:" + reason, semantic_query=semantic_query):
                return False
            self._scope_fallback_stage = "global_root_discovery"
            self._scope_fallback_reason = reason
            self._scope_fallback_global_roots = list(self.scope.roots)
            self._scope_fallback_attempts += 1
            return True
        return False

    def search(self, query, *, lookup_kind="topic", audience="general", intent="general", keywords=(), question=None, question_profile=None, supplement=False, on_candidates=None, article_ids=(), semantic_query=None, semantic_queries=None, tag_queries=(), _rebinding=False):
        from . import media

        if not _rebinding:
            self._quota_error = None
            self._scope_fallback_stage = ""
            self._scope_fallback_reason = ""
            self._scope_fallback_added_roots = []
            self._scope_fallback_global_roots = []
            self._scope_fallback_attempts = 0
        self.validate()
        if question_profile is not None:
            question_profile = profiles.validate(question_profile)
            question_profile = profiles.for_question(question_profile, question or query)
        if not isinstance(query, str) or len(query.strip()) < 2:
            raise ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
        query = query.strip()
        tag_queries = tuple(dict.fromkeys(
            normalize(item) for item in (tag_queries or ())
            if isinstance(item, str) and normalize(item)
        ))[:8]
        self._active_tag_queries = tag_queries
        if settings.AI_LAB_TAG_SCOPED_SEARCH:
            query = query_text(query)
            with telemetry.operation("scope_bind"):
                self._bind_scope(media.catalog_query(query) if media.requested(question or query) else query,
                                 audience, intent, lookup_kind, question_profile,
                                 preferred=tuple(article_ids) if not self.scope.established else (),
                                 tag_queries=tag_queries)
        followup = self.search_count > 0 and not _rebinding
        self.search_count += 1
        if settings.AI_LAB_TAG_SCOPED_SEARCH and not self.scope.ids:
            if not _rebinding and self._rebind_scope(query, audience, intent, lookup_kind, question_profile,
                                                      reason="empty_scope", semantic_query=semantic_query):
                return self.search(query, lookup_kind=lookup_kind, audience=audience, intent=intent,
                    keywords=keywords, question=question, question_profile=question_profile,
                    tag_queries=tag_queries, _rebinding=True)
            if self._quota_error is not None:
                raise self._quota_error
            return [], {"engine":"scoped", "scope":self.scope.audit(), "selected_passages":0,
                "selected_chunks":0,"context_tokens":0,"embedding":{"requests":0},"degraded":None}
        cache = caches["ai_lab"]
        context = query_context(query, question=question, lookup_kind=lookup_kind,
            audience=audience, intent=intent, keywords=keywords, question_profile=question_profile)
        used_semantic_queries = list(dict.fromkeys(
            q.strip() for q in (semantic_queries or ([semantic_query] if semantic_query else [query]))
            if isinstance(q, str) and q.strip()
        ))
        cache_key = "hybrid-ranking:v14:" + salted_hmac("hybrid-ranking", json.dumps([
            str(getattr(getattr(self.request, "user", None), "pk", "diagnostic")), str(self.generation.pk),
            self.generation.embedding_profile, self.generation.embedding_ready, query, used_semantic_queries,
            lookup_kind, audience, intent,
            list(keywords), question_profile, settings.AI_LAB_HYBRID_CANDIDATES,
            getattr(settings, "AI_LAB_HYBRID_MIN_SIMILARITY", 0.0),
            self.scope.audit() if settings.AI_LAB_TAG_SCOPED_SEARCH else None, followup,
            context.first_line_regimen, context.first_line_preference, question or ""], sort_keys=True)).hexdigest()
        try:
            cached = cache.get(cache_key)
        except Exception:
            cached = None
        if (isinstance(cached, dict) and isinstance(cached.get("rankings"), list)
                and len(cached["rankings"]) == 3 and isinstance(cached.get("vector_scores", {}), dict)):
            try:
                cached_rankings = [[uuid.UUID(item) for item in ranking] for ranking in cached["rankings"]]
                cached_vector_scores = {
                    uuid.UUID(key): float(val) for key, val in (cached.get("vector_scores") or {}).items()
                }
            except (ValueError, TypeError, AttributeError):
                cached = None
        else:
            cached = None
        semantic, real_vector_scores, embedding_metadata, degraded = [], {}, {}, None
        scoped_sources = None
        if cached is not None:
            lexical_ids, semantic, curated = cached_rankings
            real_vector_scores = cached_vector_scores
            degraded = cached.get("degraded")
            embedding_metadata = {"requests": 0, "retrieval_cache_hit": True}
        elif self.generation.embedding_ready and (not followup or settings.AI_LAB_HYBRID_SEMANTIC_FOLLOWUP):
            mocked_semantic_ids = "semantic_ids" in self.__dict__
            # P0: the first topic vector search is global, like the first
            # lexical search. The bound article scope is a ranking prior, not a
            # hard filter that hides the correct article when the bound roots
            # are wrong; follow-up refinements and drug monographs stay scoped.
            scoped_sources = (
                list(self.scope.ids)
                if settings.AI_LAB_TAG_SCOPED_SEARCH and self.scope.established and self.scope.ids
                else None
            )
            pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reference-vector")
            try:
                if mocked_semantic_ids:
                    future = pool.submit(copy_context().run, self.semantic_ids,
                                         semantic_query or query, audience)
                else:
                    future = pool.submit(copy_context().run, self.semantic_scores,
                                         used_semantic_queries, audience, source_ids=scoped_sources)
                with telemetry.operation("lexical_retrieval"):
                    lexical_ids, curated = self.lexical_ids(query, audience, intent, lookup_kind, question_profile, question=question)
                try:
                    remaining = check_deadline()
                    wait = settings.AI_LAB_EMBEDDING_WAIT_SECONDS
                    if self.scope.pinned:
                        wait = min(wait, settings.AI_LAB_SCOPED_EMBEDDING_WAIT_SECONDS)
                    if remaining is not None:
                        wait = min(wait, max(0.1, remaining - 0.5))
                    if mocked_semantic_ids:
                        semantic, embedding_metadata = future.result(timeout=wait)
                    else:
                        real_vector_scores, embedding_metadata = future.result(timeout=wait)
                        semantic = list(real_vector_scores.keys())
                except FutureTimeoutError:
                    degraded = "EMBEDDING_TIMEOUT"
                except ProviderError as exc:
                    if exc.code == "EXPERIMENT_TIMEOUT":
                        raise
                    degraded = exc.code  # Keyword evidence still requires all source/quality checks.
                except Exception:
                    degraded = "EMBEDDING_UNAVAILABLE"
                finally:
                    if not future.done():
                        future.cancel()
            finally:
                # A hung embedding call must never hold the search: keyword
                # evidence inside the bound scope is already available.
                pool.shutdown(wait=False, cancel_futures=True)
        else:
            with telemetry.operation("lexical_retrieval"):
                lexical_ids, curated = self.lexical_ids(query, audience, intent, lookup_kind, question_profile, question=question)
            degraded = None if self.generation.embedding_ready else "HYBRID_EMBEDDINGS_NOT_READY"
        if cached is None and degraded is None:
            try:
                cache.set(cache_key, {
                    "rankings": [[str(item) for item in ranking] for ranking in [lexical_ids, semantic, curated]],
                    "vector_scores": {str(k): v for k, v in real_vector_scores.items()},
                    "degraded": degraded,
                }, settings.AI_LAB_RETRIEVAL_CACHE_TTL_SECONDS)
            except Exception:
                pass
        if real_vector_scores:
            # Phase 2: preserve real cosine similarity scores directly instead of
            # discarding them inside reciprocal-rank positions. Lexical-only
            # chunks stay eligible scaled strictly below strong vector hits.
            lex_scores = reciprocal_rank_fusion([lexical_ids, curated], weights=(1.0, 0.75))
            lex_top = max(lex_scores.values(), default=0.0)
            scores = {}
            for identifier in dict.fromkeys([*real_vector_scores.keys(), *lex_scores.keys()]):
                if identifier in real_vector_scores:
                    scores[identifier] = float(real_vector_scores[identifier])
                else:
                    scores[identifier] = (0.25 * lex_scores[identifier] / lex_top) if lex_top else 0.0
        else:
            scores = reciprocal_rank_fusion([lexical_ids, semantic, curated], weights=(1.0, 1.5, 0.75))
            top_score = max(scores.values(), default=0.0)
            if top_score:
                scores = {identifier: value / top_score for identifier, value in scores.items()}
        candidate_pool = int(getattr(settings, "AI_LAB_HYBRID_CANDIDATE_POOL", 0) or 0)
        if candidate_pool > 0 and len(scores) > candidate_pool:
            # Phase B: bound the fused candidate pool (80 by default) so later
            # work never touches thousands of low-ranked chunks.
            scores = dict(sorted(
                scores.items(), key=lambda item: (-item[1], str(item[0]))
            )[:candidate_pool])
        with telemetry.operation("candidate_fetch"):
            candidates = list(SearchChunk.objects.filter(pk__in=list(scores), generation=self.generation))
        allowed_extra_articles = set()
        candidates_before_scope = len(candidates)
        if (settings.AI_LAB_TAG_SCOPED_SEARCH
                and self.scope.established and self.scope.ids
                and (lookup_kind == "topic" or self.scope.pinned)):
            if self.scope.pinned:
                # The reader chose this article boundary: nothing outside the
                # article, its links and its related topics may enter.
                allowed_sources = set(self.scope.ids)
            else:
                allowed_extra_articles = set(self._named_monographs(query, question_profile, audience))
                allowed_extra_articles.update(self._update_article_ids(query, audience))
                allowed_sources = set(self.scope.ids) | allowed_extra_articles
            candidates = [row for row in candidates if row.source_id in allowed_sources]
        scope_filtered_candidates = candidates_before_scope - len(candidates)
        if lookup_kind == "drug" and intent in {"dose", "renal_dose"}:
            for neighbor, seed_id in self.dose_neighbors(candidates, audience):
                if neighbor.pk not in scores:
                    scores[neighbor.pk] = scores[seed_id] * .99
                    candidates.append(neighbor)
        def rank(row):
            # Phase 2: real vector cosine similarity drives ranking. First-line
            # sections get a soft boost when the question asks for them; later-line
            # and maintenance content stays eligible (never a negative line gate).
            line = lexical.initial_match(row.heading_path or (row.heading,), row.text) if context.first_line_preference else 0
            drug_gate = 0 if (lookup_kind != "drug" or row.source_kind == "drug") else 1
            audience_gate = 0
            if audience == "pediatric" and row.audience == "adult":
                audience_gate = 1
            elif audience == "adult" and row.audience == "pediatric":
                audience_gate = 1
            elif lookup_kind == "drug" and audience == "general" and row.source_kind == "drug" and row.audience == "pediatric":
                audience_gate = 1
            elif audience == "patient" and row.source_kind != "patient":
                audience_gate = 1
            return (drug_gate, audience_gate, -line, -scores[row.pk], str(row.pk))
        with telemetry.operation("candidate_rank"):
            candidates.sort(key=rank)
        # Phase 1 hierarchical scoping runs BEFORE any chunk selection.
        # Article discovery comes from the title catalog (alias/tag roots,
        # condition-title matching and the planner's picks), never from chunk
        # rank: the order is article title -> section -> subsection -> deeper
        # levels -> every paragraph of the chosen sections. Chunks only break
        # ties inside a selected section.
        hierarchy_audit = {"enabled": False}
        subtree_rows = []
        if lookup_kind == "topic" and not supplement:
            hierarchy_limit = max(1, int(
                getattr(settings, "AI_LAB_HIERARCHY_ARTICLES", 8)
                or settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES))
            condition_catalog = []
            scope_ordered = (list(self.scope.ids)
                             if settings.AI_LAB_TAG_SCOPED_SEARCH and self.scope.established and self.scope.ids
                             else [])
            if followup or scope_ordered:
                # A follow-up refinement and a tag-scoped first topic both keep
                # the already-bound scope order: hierarchy must not reselect a
                # different catalog of articles. The bound roots themselves are
                # the curated condition anchor, including synonym-titled
                # articles such as "Acute simple cystitis" for UTI.
                shortlist = scope_ordered or (
                    list(self.scope.ids) if settings.AI_LAB_TAG_SCOPED_SEARCH else [])
                condition_catalog = [str(item) for item in (self.scope.roots or ())]
            else:
                catalog = self.catalog_ids(query, audience, intent, lookup_kind, question_profile,
                                           tag_queries=getattr(self, "_active_tag_queries", ()))
                condition_catalog = self.condition_catalog_ids(
                    [
                        str(row.get("name", "") if isinstance(row, dict) else row)
                        for row in ((question_profile or {}).get("conditions") or ())
                        if not (isinstance(row, dict) and row.get("status") == "excluded")
                        and str(row.get("name", "") if isinstance(row, dict) else row).strip()
                    ],
                    audience=audience,
                )
                shortlist = self.article_shortlist(
                    catalog, query, audience, intent, lookup_kind, question_profile)
            # Article discovery is title/catalog driven: alias and tag roots,
            # condition-title matching, and the planner's picks. Chunk hits
            # never decide which articles enter the hierarchy (chunks belong to
            # the lowest level of the tree and may only break ties inside a
            # selected section). Chunk articles are a last-resort fallback when
            # no title-based candidate exists at all.
            allowed_selected_articles = set(scope_ordered)
            top_article_ids = list(dict.fromkeys([
                *shortlist,
                *([aid for aid in self.scope.ids if aid not in shortlist]
                  if settings.AI_LAB_TAG_SCOPED_SEARCH else ()),
                *[str(aid) for aid in article_ids
                  if not allowed_selected_articles or str(aid) in allowed_selected_articles],
            ]))
            if scope_ordered:
                hierarchy_audit["scope_roots"] = list(scope_ordered)
            if not top_article_ids:
                top_article_ids = list(dict.fromkeys(
                    row.source_id for row in candidates))[:hierarchy_limit]
            if top_article_ids:
                missing_ids = [aid for aid in top_article_ids if aid not in self._article_cache]
                if missing_ids:
                    for art in ReferenceArticle.objects.filter(
                            generation_id=self.generation.source_generation,
                            source_id__in=missing_ids, is_directory=False):
                        self._article_cache[art.source_id] = art
                top_articles = [
                    self._article_cache[aid] for aid in top_article_ids
                    if aid in self._article_cache and self.permitted(aid)
                ]
                if top_articles:
                    with telemetry.operation("hierarchy_scope"):
                        subtree_rows, hierarchy_audit = hierarchy.select_section_subtrees(
                            self.generation.source_generation, top_articles, query,
                            context=context, chunks=candidates, chunk_scores=scores,
                            profile=question_profile, audience=audience,
                            lookup_kind=lookup_kind, intent=intent,
                            max_articles=hierarchy_limit,
                            min_title_score=getattr(
                                settings, "AI_LAB_HIERARCHY_MIN_TITLE_SCORE", 50.0),
                            max_subtrees_per_article=getattr(
                                settings, "AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE", 3),
                            max_total_subtrees=getattr(
                                settings, "AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES", 24),
                            condition_catalog_ids=condition_catalog,
                            semantic_score_fn=(
                                self.article_semantic_scores
                                if getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_GATE", True)
                                else None
                            ),
                        )
                    hierarchy_audit["catalog_articles"] = len(shortlist)
                    hierarchy_audit["candidate_articles"] = len(top_article_ids)
                    hierarchy_audit["condition_catalog_articles"] = len(condition_catalog)
                    hierarchy_audit["title_score_floor"] = getattr(
                        settings, "AI_LAB_HIERARCHY_MIN_TITLE_SCORE", 50.0)
        # A comparative question names several conditions. RRF can let one
        # condition appear in all three channels and take every writer slot
        # while another condition has no lexical hit at all. Reserve the best
        # diagnostic/differential chunks of each condition's own article
        # before rerank truncates the pool to the fused top candidates.
        reserved = []
        groups = evidence.condition_groups(question_profile) if not supplement and lookup_kind == "topic" else []
        if len(groups) > 1:
            intents = list(dict.fromkeys([intent, *((question_profile or {}).get("objectives") or ())]))
            therapy_intent = bool({"treatment", "drug_therapy", "dose", "renal_dose"} & set(intents))
            patterns = [lexical.INTENTS[name][1] for name in intents
                        if name in lexical.INTENTS and name != "general"]
            per_condition = max(2, min(4, max(1, settings.AI_LAB_HYBRID_TOP_K // len(groups))))
            asked_words = ({word for group in groups for word in group}
                           | set(lexical.tokens(query)) | set(lexical.tokens(question or ""))
                           | set(lexical.tokens((question_profile or {}).get("focus", ""))))

            def aspect_rank(row):
                own = row.heading or ""
                path = " > ".join(row.heading_path or (row.heading,))
                therapy_text = bool(evidence.THERAPY_TEXT.search(row.text or "")) and not therapy_intent
                if "differential" in intents and re.search(r"differential", own, re.I):
                    return 0
                if ("differential" in intents and re.search(r"differential", path, re.I)
                        and not therapy_text):
                    return 1
                if any(re.search(pattern, own, re.I) for pattern in patterns):
                    return 1
                if therapy_text:
                    return 4
                if any(re.search(pattern, path, re.I) for pattern in patterns):
                    return 2
                return 3

            def title_penalty(row, group):
                penalty = 0
                generic_title_words = {
                    "diagnosis", "diagnostic", "clinical", "features", "manifestations",
                    "presentation", "evaluation", "criteria", "adults", "adult", "children",
                    "child", "pediatric", "paediatric", "patients", "patient", "acute", "chronic",
                    "disease", "disorder", "infection", "overview", "general", "uncomplicated",
                    "symptoms", "signs", "and", "of", "in", "the",
                }
                words = set(lexical.tokens(row.title)) - set(group) - asked_words - lexical.STOP_WORDS
                for word in words:
                    if (not therapy_intent
                            and word in {"treatment", "management", "prevention", "epidemiology",
                                         "microbiology", "complications", "prognosis", "screening", "guideline"}):
                        penalty += 2
                    elif word in {"chronic", "suppurative", "recurrent", "refractory", "complicated"}:
                        penalty += 2
                    elif diagnostic and word not in generic_title_words:
                        penalty += 1
                if diagnostic and re.search(
                        r"\b(?:diagnos\w*|clinical (?:features|manifestations|presentation)|"
                        r"evaluation|criteria)\b", row.title, re.I):
                    penalty -= 4
                return penalty

            def classify(row):
                path = " > ".join(row.heading_path or (row.heading,))
                if re.search(r"differential", path, re.I):
                    return "differential"
                if any(re.search(pattern, path, re.I) for pattern in patterns):
                    return "diagnosis"
                return "other"

            def content_score(row, group):
                text = row.text or ""
                haystack = " ".join((row.title, row.heading, *row.heading_path, text))
                stems = {lexical.title_stem(word) for word in lexical.tokens(haystack)}
                others = sum(1 for other in groups if other != group
                             and {lexical.title_stem(word) for word in other} <= stems)
                score = (20 * others + 4 * len(evidence.DIAGNOSIS_TEXT.findall(text))
                         + min(len(text), 1800) / 100)
                heading = " ".join((row.heading or "", *(row.heading_path or ()))).lower()
                if re.search(r"complication", heading):
                    score -= 12
                if evidence.NON_DIAGNOSTIC_HEADING.search(heading):
                    score -= 18
                if evidence.CROSS_REFERENCE.match(text):
                    score -= 80
                return score

            def diagnosis_score(row, group):
                own = row.heading or ""
                path = " > ".join(row.heading_path or (row.heading,))
                score = content_score(row, group)
                if any(re.search(pattern, own, re.I) for pattern in patterns):
                    score += 25
                elif any(re.search(pattern, path, re.I) for pattern in patterns):
                    score += 12
                return score

            def differential_score(row, group):
                own = row.heading or ""
                path = " ".join((row.title, row.heading, *row.heading_path, row.text or ""))
                stems = {lexical.title_stem(word) for word in lexical.tokens(path)}
                score = 0.5 * content_score(row, group)
                if re.search(r"differential", own, re.I):
                    score += 30
                if any(other != group and {lexical.title_stem(word) for word in other} <= stems
                       for other in groups):
                    score += 20
                score -= 4 * max(0, len(row.heading_path or ()) - 1)
                return score

            diagnostic = bool({"diagnosis", "differential"} & set(intents))
            reserved_ids = set()
            for group in groups:
                stems = {lexical.title_stem(word) for word in group}
                matches, fallback = [], []
                for order, row in enumerate(candidates):
                    title_stems = {lexical.title_stem(word) for word in lexical.tokens(row.title)}
                    if stems <= title_stems:
                        matches.append((order, row))
                        continue
                    haystack = {lexical.title_stem(word) for word in lexical.tokens(
                        " ".join((row.title, row.heading, *row.heading_path, row.text)))}
                    if stems <= haystack:
                        fallback.append((order, row))
                matches = matches or fallback
                if diagnostic:
                    buckets = {"diagnosis": [], "differential": [], "other": []}
                    for pair in matches:
                        buckets[classify(pair[1])].append(pair)
                    diagnosis_rows = sorted(buckets["diagnosis"], key=lambda pair: (
                        title_penalty(pair[1], group), -diagnosis_score(pair[1], group), pair[0]))
                    differential_rows = sorted(buckets["differential"], key=lambda pair: (
                        title_penalty(pair[1], group), -differential_score(pair[1], group), pair[0]))
                    diag_slots = max(1, per_condition // 2)
                    diff_slots = max(1, per_condition - diag_slots)
                    picked = [*(row for _, row in diagnosis_rows[:diag_slots]),
                              *(row for _, row in differential_rows[:diff_slots])]
                    if len(picked) < per_condition:
                        used = {row.pk for row in picked}
                        rest = sorted(
                            [*diagnosis_rows[diag_slots:], *differential_rows[diff_slots:],
                             *buckets["other"]],
                            key=lambda pair: (title_penalty(pair[1], group),
                                              -content_score(pair[1], group), pair[0]))
                        picked.extend(row for _, row in rest if row.pk not in used)
                    picked = picked[:per_condition]
                else:
                    matches.sort(key=lambda pair: (
                        aspect_rank(pair[1]), title_penalty(pair[1], group), -content_score(pair[1], group),
                        pair[0]))
                    picked = [row for _, row in matches[:per_condition]]
                for row in picked:
                    if row.pk not in reserved_ids:
                        reserved_ids.add(row.pk)
                        reserved.append(row)
        top_k_limit = int(getattr(settings, "AI_LAB_HYBRID_TOP_K", 0) or 0)
        if reserved:
            reserved_keys = {row.pk for row in reserved}
            candidates = [*reserved, *[row for row in candidates if row.pk not in reserved_keys]]
        # Phase 2: score-driven selection without artificial section shuffles or
        # max_chunks_per_article caps (unless explicitly overridden > 0 in tests).
        raw_article_cap = int(getattr(settings, "AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE", 0) or 0)
        if raw_article_cap > 0:
            diverse, overflow, section_counts = [], [], {}
            for row in candidates:
                section = (row.source_id, tuple(row.heading_path) or (row.heading,))
                section_counts[section] = section_counts.get(section, 0) + 1
                (diverse if section_counts[section] <= 2 else overflow).append(row)
            candidates = diverse + overflow
        chosen, total_tokens = [], 0
        canonical_drug = lookup_kind == "drug" and audience == "general" and any(
            row.source_kind == "drug" and row.audience != "pediatric" for row in candidates)
        seen_rows, per_article, perm_cache = set(), {}, {}
        has_non_pediatric = any(
            not hierarchy.NON_CLINICAL_TITLE.search(row.title or "")
            and not hierarchy.PEDIATRIC_TITLE.search(row.title or "")
            for row in candidates
        )

        def usable(row):
            if row.pk in seen_rows:
                return False
            if (settings.AI_LAB_TAG_SCOPED_SEARCH and lookup_kind == "topic"
                    and self.scope.established and self.scope.ids
                    and row.source_id not in self.scope.ids
                    and row.source_id not in allowed_extra_articles):
                return False
            if total_tokens + row.token_count > settings.AI_LAB_HYBRID_CONTEXT_TOKENS:
                return False
            if hierarchy.is_excluded_article_title(
                    row.title, query, question_profile,
                    audience=audience,
                    has_non_pediatric=has_non_pediatric and (
                        audience == "adult" or bool(question_profile)
                    )):
                return False
            # A default monograph lookup follows the canonical Drug information
            # edition. Do not mix pediatric-only assertions into a general
            # answer when its ordinary monograph is available. Explicit child
            # questions still use their own audience and sources.
            if canonical_drug and row.source_kind == "drug" and row.audience == "pediatric":
                return False
            if row.source_id not in perm_cache:
                try:
                    with telemetry.operation("entitlement"):
                        require_feature(self.request, "uptodate", item=row.source_id, consume=False)
                    perm_cache[row.source_id] = True
                except PlatformAPIError as exc:
                    self._note_denial(exc)
                    perm_cache[row.source_id] = False
            return perm_cache[row.source_id]

        def at_limit():
            return top_k_limit > 0 and len(chosen) >= top_k_limit

        def take(row):
            nonlocal total_tokens
            if at_limit() or not usable(row):
                return False
            seen_rows.add(row.pk)
            per_article[row.source_id] = per_article.get(row.source_id, 0) + 1
            chosen.append(row)
            total_tokens += row.token_count
            return True

        for row in reserved:
            if at_limit():
                break
            take(row)
        if raw_article_cap > 0:
            article_cap = max(raw_article_cap, top_k_limit) if lookup_kind == "drug" and top_k_limit > 0 else raw_article_cap
            for row in candidates:
                if at_limit():
                    break
                if per_article.get(row.source_id, 0) >= article_cap:
                    continue
                take(row)
        for row in candidates:
            if at_limit():
                break
            if row.pk in seen_rows:
                continue
            take(row)
        supplemented = 0
        enrichment_cap = top_k_limit if top_k_limit > 0 else len(chosen)
        if (settings.AI_LAB_HYBRID_REGIMEN_ENRICHMENT and lookup_kind == "topic"
                and enrichment_cap > 1
                and not (settings.AI_LAB_SOURCE_CONTEXT_ENABLED and question_profile
                         and lexical.regimen_evidence(question_profile) and question_profile["conditions"]
                         and settings.AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS > 0)
                and not lexical.treatment_selection_without_regimen(question or query)
                and intent in {"treatment", "drug_therapy"}):
            capacity = min(2, max(0, enrichment_cap - 1))
            core = chosen[:max(1, enrichment_cap - capacity)]
            supplements = self.regimen_supplements(core, query, audience, intent)[:capacity] if capacity else []
            if supplements:
                trial_tokens = sum(row.token_count for row in core)
                for row in supplements:
                    if trial_tokens + row.token_count > settings.AI_LAB_HYBRID_CONTEXT_TOKENS:
                        continue
                    core.append(row); trial_tokens += row.token_count; supplemented += 1
                if supplemented:
                    chosen = core
                    total_tokens = trial_tokens
        if on_candidates is not None and not supplement:
            # The ranked articles are known here, before the expensive source
            # context expansion; the reader can see titles seconds earlier.
            articles = list({row.source_id: {"id": row.source_id, "title": row.title}
                             for row in chosen}.values())
            seen_articles = {article["id"] for article in articles}
            for item in (hierarchy_audit.get("selected") or []):
                article_id = item.get("article_id")
                if article_id and article_id not in seen_articles:
                    seen_articles.add(article_id)
                    articles.append({"id": article_id, "title": item.get("title", "")})
            if articles:
                on_candidates(articles)
        with telemetry.operation("passage_build"):
            passages = self.passages(chosen, consume=False)
        subtree_ids = set()
        subtree_tables = []
        if subtree_rows:
            existing_ids = {p.id for p in passages}
            for passage in self._passages_from_rows(subtree_rows):
                subtree_ids.add(passage.id)
                if passage.id not in existing_ids:
                    existing_ids.add(passage.id)
                    passages.append(passage)
            # The full original table (headers + merged cells) for a complex
            # table admitted inside the subtree, so dose values are not read
            # only from unlabeled row fragments.
            for passage in self.subtree_tables(subtree_rows):
                if passage.id not in existing_ids:
                    existing_ids.add(passage.id)
                    passages.append(passage)
                    subtree_tables.append(passage.id)
        from . import source_context
        if supplement:
            # A follow-up only adds lexical chunks inside the established scope;
            # expanding the whole source graph a second time doubled retrieval
            # time without adding new articles.
            source_audit = {"enabled": False, "supplement": True}
        elif settings.AI_LAB_SOURCE_CONTEXT_ENABLED:
            # A small set of representative seeds is enough for source-context
            # link expansion. The earlier pre-focus pass pruned the passages to
            # six before expansion, so the rest of the paragraph list never
            # reached the writer.
            seeds = evidence.seed_passages(passages, question or query, query,
                lookup_kind=lookup_kind, audience=audience, intent=intent, keywords=keywords,
                question_profile=question_profile)
            with telemetry.operation("source_context"):
                expanded, source_audit = source_context.expand(self, seeds, question or query, query,
                    audience=audience, intent=intent, concepts=concept_terms(query, intent), question_profile=question_profile)
            merged = {passage.id: passage for passage in passages}
            for passage in expanded:
                merged.setdefault(passage.id, passage)
            passages = list(merged.values())
        else:
            source_audit = {"enabled": False}
        drugs = source_audit.get("regimen_drugs", [])
        passage_vector_scores = {}
        article_candidate_best = {}
        if real_vector_scores:
            for chunk in candidates:
                sim = real_vector_scores.get(chunk.pk)
                if sim is None:
                    continue
                sim = float(sim)
                article_candidate_best[chunk.source_id] = max(
                    article_candidate_best.get(chunk.source_id, 0.0), sim,
                )
                for block_id in (chunk.block_ids or ()):
                    pid = "P" + str(block_id)
                    if pid not in passage_vector_scores or sim > passage_vector_scores[pid]:
                        passage_vector_scores[pid] = sim
        if subtree_ids and real_vector_scores:
            # P0: paragraphs loaded by the winning section subtree often have no
            # chunk hit of their own. Without an inherited score they enter
            # ordered_evidence with sim=0 and are pushed behind every scored
            # paragraph (then cut by the token budget).
            inherit_subtree_scores(
                passages, subtree_ids, passage_vector_scores,
                article_scores=article_candidate_best,
            )
        with telemetry.operation("evidence_focus"):
            # Regimen roles are computed from the retrieved context too: a
            # treatment question names no drug, yet the recommended agents'
            # dosing rows must still be guaranteed for the writer.
            regimen_roles = (
                regimens.regimen_roles(passages, drugs, question_profile, query, audience)
                if lexical.regimen_evidence(question_profile) else {}
            )
            passages, focus = evidence.focus_passages(passages, question or query, query, regimen_roles=regimen_roles,
                lookup_kind=lookup_kind, audience=audience, intent=intent, keywords=keywords,
                question_profile=question_profile, subtree_ids=subtree_ids or None,
                vector_scores=passage_vector_scores or None,
                paragraph_scores=(hierarchy_audit.get("paragraph_scores") or None),
                regimen_drug_order=drugs or None)
        named_monographs_after = self._named_monographs(query, question_profile, audience)
        if self.scope.pinned and named_monographs_after:
            pinned_ids = set(self.scope.ids)
            named_monographs_after = [identifier for identifier in named_monographs_after
                                      if identifier in pinned_ids]
        monograph_rows = self._monograph_chunks(
            named_monographs_after, query, question_profile, audience, intent,
            question=question or query, limit=max(2, min(8, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES)))
        if monograph_rows:
            existing_ids = {passage.id for passage in passages}
            extra_passages = [passage for passage in self.passages(monograph_rows, consume=False)
                              if passage.id not in existing_ids]
            if extra_passages:
                passages.extend(extra_passages)
                for passage in extra_passages:
                    passage_vector_scores.setdefault(passage.id, 0.0)
        update_rows = self._update_chunks(query, question or query, audience, limit=4)
        if self.scope.pinned and update_rows:
            pinned_ids = set(self.scope.ids)
            update_rows = [row for row in update_rows if row.source_id in pinned_ids]
        update_sections = []
        if update_rows:
            existing_ids = {passage.id for passage in passages}
            added_update = [passage for passage in self.passages(update_rows, consume=False)
                            if passage.id not in existing_ids]
            if added_update:
                top = max(passage_vector_scores.values(), default=1.0) or 1.0
                for passage in added_update:
                    passages.append(passage)
                    passage_vector_scores[passage.id] = top
                    update_sections.append(passage.id)
        if not supplement:
            with telemetry.operation("section_expansion"):
                passages, section_audit = self.expand_evidence_sections(
                    passages, question=question or query, query=query, intent=intent,
                    question_profile=question_profile, audience=audience, lookup_kind=lookup_kind)
            with telemetry.operation("source_link_enrichment"):
                passages, selected_link_audit = source_context.enrich_selected(
                    self, passages, question or query, query, audience=audience, intent=intent,
                    concepts=concept_terms(query, intent), question_profile=question_profile)
            with telemetry.operation("drug_fact_completion"):
                passages, drug_audit = self.complete_mentioned_drugs(
                    passages, question=question or query, query=query, intent=intent,
                    question_profile=question_profile, audience=audience,
                    vector_scores=passage_vector_scores or None)
                if self.scope.pinned:
                    pinned_ids = set(self.scope.ids)
                    passages = [passage for passage in passages
                                if passage.media or passage.article_id in pinned_ids]
        else:
            section_audit = {"enabled": False, "supplement": True}
            selected_link_audit = {"enabled": False, "supplement": True}
            drug_audit = {"enabled": False, "supplement": True}
        # The same original table can be linked from several articles; it is
        # one source asset, so keep a single copy and merge its citing parents.
        passages = merge_media_duplicates(passages)
        if not passage_vector_scores and intent in {"treatment", "drug_therapy", "dose", "renal_dose"}:
            # Fallback order only when embeddings are unavailable; never undo
            # real cosine similarity ranking.
            passages = sorted(passages, key=lambda p: (
                not bool(evidence.RECOMMENDATION.search(p.text)),
                not bool(evidence.DOSE_NUMBER.search(p.text)),
                -lexical.regimen_score(p.text, p.section)))
        media_count=0
        explicit_media = media.requested(question or query)
        text_articles = {p.article_id for p in passages if not p.media}
        if not supplement and (explicit_media or text_articles):
            media_articles = self.scope.ids if explicit_media and settings.AI_LAB_TAG_SCOPED_SEARCH else text_articles
            with telemetry.operation("media_search"):
                selected=media.search(self.generation,query,article_ids=media_articles, audience=audience,
                    kinds=media.requested_kinds(question or query), scoped=not explicit_media or settings.AI_LAB_TAG_SCOPED_SEARCH,
                    implicit=not explicit_media)
            if explicit_media:
                roots = list(dict.fromkeys([*(row.source_id for row in chosen), *sorted(media_articles)]))
                if not settings.AI_LAB_TAG_SCOPED_SEARCH and not roots:
                    lookup = media.catalog_query(query)
                    page = uptodate.search_page(lookup, limit=6, offset=0, section="")
                    roots = [hit["id"] for hit in page["results"]]
                media_ids = roots[:6]
                source_articles = {article.source_id: article for article in ReferenceArticle.objects.filter(
                    generation_id=self.generation.source_generation, source_id__in=media_ids)}
                original = media.outline_media([source_articles[i] for i in media_ids if i in source_articles], [query],
                    question or query, audience, request=self.request, generation_id=self.generation.source_generation,
                    allow_related=lambda parent, target: self.register_related(parent, target, kind="media_source_link"))
                if media.ALGORITHM_INTENT.search(question or query):
                    selected = [passage for passage in selected if media.is_algorithm(passage.media[0])]
                preferred = {media.identity(p.media[0]): p for p in original}
                original_targets = {media.target_identity(p.media[0]) for p in original}
                for passage in selected:
                    if media.target_identity(passage.media[0]) not in original_targets:
                        preferred.setdefault(media.identity(passage.media[0]), passage)
                selected = list(preferred.values())
            allowed=[]
            for passage in selected:
                try:require_feature(self.request,"uptodate",item=passage.article_id,consume=False)
                except PlatformAPIError as exc:
                    self._note_denial(exc)
                    continue
                allowed.append(passage)
            if explicit_media:
                allowed, _ = media.select_media(question or query, allowed)
            combined = {p.id: p for p in (allowed if explicit_media else passages)}
            for passage in ([p for p in passages if not p.media] if explicit_media else allowed):
                combined.setdefault(passage.id,passage)
            passages=merge_media_duplicates(list(combined.values()))
        if not supplement and not _rebinding and not explicit_media:
            reason = self._should_rebind(query, passages, question_profile=question_profile,
                                         regimen_roles=regimen_roles)
            if reason and self._rebind_scope(query, audience, intent, lookup_kind, question_profile, reason=reason,
                                             semantic_query=semantic_query):
                return self.search(query, lookup_kind=lookup_kind, audience=audience, intent=intent,
                    keywords=keywords, question=question, question_profile=question_profile,
                    tag_queries=tag_queries, _rebinding=True)
        if not supplement and lookup_kind == "topic" and self.scope.established:
            fallback_reason = self._scope_fallback_trigger(
                passages, question_profile, regimen_roles=regimen_roles)
            if fallback_reason and self._maybe_scope_fallback(
                    query, audience, intent, lookup_kind, question_profile, fallback_reason,
                    regimen_roles=regimen_roles, semantic_query=semantic_query):
                return self.search(query, lookup_kind=lookup_kind, audience=audience, intent=intent,
                    keywords=keywords, question=question, question_profile=question_profile,
                    tag_queries=tag_queries, semantic_query=semantic_query,
                    semantic_queries=semantic_queries, _rebinding=True)
        if not passages and not supplement and self._quota_error is not None:
            raise self._quota_error
        media_count=sum(bool(p.media) for p in passages)
        scope_ids_audit = set(self.scope.roots) if (settings.AI_LAB_TAG_SCOPED_SEARCH
                                                   and self.scope.established and self.scope.roots) else set()
        scope_violation_count = sum(
            1 for p in passages
            if scope_ids_audit and not p.media and p.article_id not in scope_ids_audit
            and "drug information" not in (p.title or "").lower())
        self.consume_passages(passages)
        self.validate()
        return passages, {"engine":"hybrid" if semantic else "lexical", "supplement":supplement, "lexical_candidates":len(lexical_ids),
            "semantic_candidates":len(semantic), "tagging_candidates":len(curated), "selected_chunks":len(chosen),
            "fused_candidates":len(scores),
            "selected_passages":len(passages), "context_tokens":sum(token_count(p.text) for p in passages),
            "chunk_context_tokens":total_tokens,"evidence_focus":focus,
            "section_expansion":section_audit,
            "selected_link_enrichment":selected_link_audit,
            "drug_fact_completion":drug_audit,
            "regimen_supplement_chunks":supplemented,"selected_media":media_count,"source_context":source_audit,
            "monograph_sections":[p.id for p in extra_passages] if monograph_rows else [],
            "update_sections":update_sections,
            "hierarchy":hierarchy_audit,
            "subtree_passage_ids":sorted(subtree_ids),
            "subtree_table_ids":sorted(subtree_tables),
            "vector_scores":passage_vector_scores,
            "semantic_queries":used_semantic_queries,
            "semantic_source_ids":list(scoped_sources or ()),
            "lexical_scoped":bool(settings.AI_LAB_TAG_SCOPED_SEARCH and self.scope.established and self.scope.ids),
            "scope_filtered_candidates":scope_filtered_candidates,
            "scope_violation_count":scope_violation_count,
            "scope_fallback":bool(getattr(self, "_scope_fallback_stage", "")),
            "scope_fallback_stage":getattr(self, "_scope_fallback_stage", ""),
            "scope_fallback_reason":getattr(self, "_scope_fallback_reason", ""),
            "scope_fallback_added_roots":list(getattr(self, "_scope_fallback_added_roots", ())),
            "scope_fallback_global_roots":list(getattr(self, "_scope_fallback_global_roots", ())),
            "scope_rebind_attempts":int(getattr(self, "_scope_fallback_attempts", 0)),
            "tag_queries":list(tag_queries),
            "score_mode":"cosine" if real_vector_scores else "lexical",
            "generation":str(self.generation.pk), "degraded":degraded, "embedding":embedding_metadata,
            "spell_correction":self.spell_correction,
            "lexical_timeout":self.lexical_timeout,
            "scope":self.scope.audit() if settings.AI_LAB_TAG_SCOPED_SEARCH else None}

    def regimen_supplements(self, chunks, query, audience, intent):
        names = drug_name_catalog(self.generation.source_generation)
        mentioned, seen = [], set()
        for chunk in chunks:
            if chunk.source_kind == "drug":
                continue
            if re.search(r"\b(?:to avoid|contraindicat\w*)\b", " > ".join(chunk.heading_path) or chunk.heading,re.I):
                continue
            words = normalize(chunk.text).split()[:800]
            for position in range(len(words)):
                for size in range(min(6,len(words)-position),0,-1):
                    name=tuple(words[position:position+size])
                    if name in names and name not in seen:
                        mentioned.append(name);seen.add(name)
        condition = concept_terms(query,intent)
        if not condition:
            return []
        expression = reduce(operator.and_,[SearchQuery(term,config="english") for term in condition])
        selected_ids = {row.pk for row in chunks}
        excluded = "adult" if audience=="pediatric" else "pediatric" if audience=="adult" else ""
        # Bounded source-linked supplementation; the LLM still decides whether
        # the medication is recommended, contraindicated or only an alternative.
        for name in mentioned[:3]:
            sources = [identifier for identifier,_ in names[name]]
            parent = None
            if settings.AI_LAB_TAG_SCOPED_SEARCH and self.scope.established:
                parent = next((row.source_id for row in chunks if " ".join(name) in normalize(row.text)), None)
                if parent is None:
                    continue
            rows=list(SearchChunk.objects.filter(generation=self.generation,source_id__in=sources)
                .exclude(audience=excluded).exclude(pk__in=selected_ids)
                .annotate(path_text=Cast("heading_path",TextField()))
                .filter(Q(heading__iregex=lexical.REGIMEN_HEADING.replace(r"\b",r"\y"))
                        |Q(path_text__iregex=lexical.REGIMEN_HEADING.replace(r"\b",r"\y")))
                .filter(search_document=expression).annotate(score=SearchRank(F("search_document"),expression))
                .order_by("-score","ordinal")[:40])
            for neighbor,seed_id in self.dose_neighbors(rows,audience):
                if neighbor.pk not in {row.pk for row in rows} and neighbor.pk not in selected_ids:
                    neighbor.score = next(row.score for row in rows if row.pk==seed_id)
                    rows.append(neighbor)
            rows.sort(key=lambda row:("patient" in row.title.lower(),
                audience=="pediatric" and "pediatric" not in row.title.lower(),
                -lexical.regimen_score(row.text,row.heading),-row.score,row.ordinal))
            permitted=[]
            for row in rows:
                try:
                    require_feature(self.request,"uptodate",item=row.source_id,consume=False)
                except PlatformAPIError as exc:
                    self._note_denial(exc)
                    continue
                # Failed candidate lookups must not reserve every related
                # article slot before literal source links are expanded.
                if parent and not self.register_related(parent,row.source_id,kind="source_mention"):
                    continue
                permitted.append(row)
                if len(permitted)>=2:
                    break
            if permitted:
                return permitted
        return []

    def dose_neighbors(self, rows, audience):
        # A short label such as "Oral:" intentionally creates a chunk break.
        # The indication/note before it must still lead to the adjacent dose.
        seeds={}
        for row in rows:
            path=" > ".join(row.heading_path) or row.heading
            if row.source_kind=="drug" and re.search(r"dosing|dosage|\bdose\b",path,re.I) \
                    and not re.search(r"forms|storage|pricing",path,re.I) \
                    and lexical.regimen_score(row.text,row.heading)<4:
                seeds[(row.source_id,row.ordinal+1)]=row
            if len(seeds)>=12:
                break
        if not seeds:
            return []
        condition=reduce(operator.or_,[Q(source_id=identifier,ordinal=ordinal) for identifier,ordinal in seeds])
        excluded="adult" if audience=="pediatric" else "pediatric" if audience=="adult" else ""
        result=[]
        for row in SearchChunk.objects.filter(condition,generation=self.generation).exclude(audience=excluded):
            seed=seeds[(row.source_id,row.ordinal)]
            if row.heading_path==seed.heading_path and lexical.regimen_score(row.text,row.heading)>=4:
                result.append((row,seed.pk))
        return result

    def _section_evidence_rows(self, article_id, section_id, *, start=None, end=None):
        query = ReferenceParagraph.objects.filter(
            article__generation_id=self.generation.source_generation,
            article__source_id=article_id,
            section__source_id=section_id,
        ).filter(RETRIEVABLE_EXCLUSIONS_Q)
        if start is not None:
            query = query.filter(ordinal__gte=start)
        if end is not None:
            query = query.filter(ordinal__lte=end)
        return list(query.select_related("article", "section").order_by("ordinal"))

    def _article_section_rows(self, article_id, section_ids):
        rows = ReferenceParagraph.objects.filter(
            article__generation_id=self.generation.source_generation,
            article__source_id=article_id,
            section__source_id__in=section_ids,
        ).filter(RETRIEVABLE_EXCLUSIONS_Q
        ).select_related("article", "section").order_by("ordinal")
        grouped = {}
        for row in rows:
            grouped.setdefault(row.section.source_id, []).append(row)
        return grouped

    def subtree_tables(self, subtree_rows, *, limit=0):
        """Original tables that belong to the winning subtree sections.

        A complex table (rowspan/colspan) is stored both as row paragraphs and
        as one ReferenceMedia table. The rows are now admitted into the chosen
        subtree, so the complete table (headers and merged cells) is attached
        when its own text overlaps those rows or its caption names a selected
        heading. This keeps a dosing table inside the asked section in scope.
        """
        from . import media

        def norm(value):
            return " ".join(re.sub(r"[^0-9a-z\u0600-\u06FF]+", " ", (value or "").lower()).split())

        articles = list(dict.fromkeys(row.article.source_id for row in subtree_rows))
        if not articles:
            return []
        fingerprints, headings = set(), set()
        for row in subtree_rows:
            # A heading can be short and generic ("Treatment"); only a reasonably
            # specific heading may link a table by its own title/caption.
            heading = norm(row.section.heading)
            if len(heading) >= 8:
                headings.add(heading)
            if row.exclusion_reason == "complex_table":
                text = norm(row.text)
                if len(text) >= 30:
                    fingerprints.add(text[:80])
                    tokens = [token for token in text.split() if len(token) >= 4]
                    if len(tokens) >= 6:
                        fingerprints.add(" ".join(tokens[:6]))
        if not fingerprints and not headings:
            return []
        scored = []
        rows = ReferenceMedia.objects.filter(
            generation=self.generation, source_id__in=articles,
            kind="table", media_key__startswith="um-",
        ).order_by("pk")
        for media_row in rows:
            body = norm(media_row.evidence_text)
            label = norm(" ".join(filter(None, (media_row.title, media_row.caption))))
            if body and any(fingerprint in body for fingerprint in fingerprints):
                scored.append((2, media_row))
            elif label and any(heading in label for heading in headings):
                scored.append((1, media_row))
        # A table whose rows were admitted beats one linked only by a caption.
        scored.sort(key=lambda item: (-item[0], item[1].pk))
        found = []
        for _, media_row in scored:
            passage = media.passage(media_row)
            if passage is None:
                continue
            try:
                require_feature(self.request, "uptodate", item=passage.article_id, consume=False)
            except PlatformAPIError as exc:
                self._note_denial(exc)
                continue
            found.append(passage)
            if limit and len(found) >= limit:
                break
        return found

    def _passages_from_rows(self, rows):
        if not rows:
            return []
        grouped = {}
        for row in rows:
            grouped.setdefault(row.article_id, []).append(row)
        chunks = [SimpleNamespace(source_id=items[0].article.source_id,
                                  content_hash=items[0].article.content_hash,
                                  block_ids=[row.pk for row in items])
                  for items in grouped.values()]
        return self.passages(chunks, consume=False,
                             prefetched=[row for items in grouped.values() for row in items],
                             allow_unretrievable=True)

    def expand_evidence_sections(self, passages, *, question, query, intent="general",
                                 question_profile=None, audience="general", lookup_kind="topic"):
        """Attach contiguous neighbours and the requested list section to the core evidence.

        Called after the relevance focus has selected the core passages: a
        matched paragraph is often followed by the rest of the same list or
        explanation. Reading those neighbours from the source store (bounded by
        paragraph and token caps) keeps the answer complete without flooding the
        writer with the neighbourhood of every unused candidate.
        """
        if not settings.AI_LAB_SECTION_EXPANSION_ENABLED or not passages:
            return passages, {"enabled": False}
        context = query_context(query, question=question, lookup_kind=lookup_kind,
            audience=audience, intent=intent, question_profile=question_profile)
        enumerative = lexical.enumerative(question, query, question_profile)
        window = max(1, settings.AI_LAB_SECTION_NEIGHBOR_WINDOW)
        max_paragraphs = max(1, settings.AI_LAB_SECTION_MAX_PARAGRAPHS)
        max_tokens = max(1, settings.AI_LAB_SECTION_MAX_TOKENS)
        existing = {passage.id: passage for passage in passages}
        additions, seen_pk = [], set()
        grouped_by_article = {}
        for passage in passages:
            if passage.media or passage.ordinal is None:
                continue
            section_id = passage.target.get("params", {}).get("sectionId")
            if not section_id:
                continue
            grouped_by_article.setdefault(passage.article_id, {}).setdefault(section_id, []).append(passage)
        audit = {"enabled": True, "sections": 0, "full_sections": 0, "neighbor_passages": 0}
        used_total = 0
        selected_rows = []
        # A comparative question can have one article with dozens of matched
        # sections. Processing articles serially lets the first article consume
        # the whole neighbour budget before another condition is expanded.
        # Round-robin across condition/article buckets keeps every named
        # condition's section neighbours while preserving insertion order.
        groups = evidence.condition_stems(evidence.condition_groups(question_profile))
        comparative = len(groups) > 1

        def bucket_of(article_id, sample):
            if not comparative:
                return article_id
            stems = {lexical.title_stem(word) for word in lexical.tokens(sample.title)}
            for index, group in enumerate(groups):
                if group <= stems:
                    return index
            return "other"

        tasks = {}
        task_order = []
        for article_id, sections in grouped_by_article.items():
            rows_by_section = self._article_section_rows(article_id, list(sections))
            for section_id, group in sections.items():
                sample = group[0]
                path = " > ".join(sample.heading_path) or sample.section
                matches_intent = any(
                    name in lexical.INTENTS and name != "general"
                    and re.search(lexical.INTENTS[name][1], path, re.I)
                    for name in context.intents)
                drug_dosing = ("drug information" in sample.title.lower()
                               and re.search(lexical.REGIMEN_HEADING, path, re.I))
                audit["sections"] += 1
                if drug_dosing:
                    # One dose block per indication lives in a dosing section;
                    # the indication-aware path in source_context keeps the
                    # right label and its adjacent rows.
                    continue
                bucket = bucket_of(article_id, sample)
                if bucket not in tasks:
                    tasks[bucket] = []
                    task_order.append(bucket)
                tasks[bucket].append({
                    "article_id": article_id, "section_id": section_id, "group": group,
                    "rows": rows_by_section.get(section_id, []), "matches_intent": matches_intent,
                })
        pending = [tasks[bucket] for bucket in task_order]
        positions = [0] * len(pending)
        while used_total < max_tokens and any(positions[i] < len(pending[i]) for i in range(len(pending))):
            for bucket_index, bucket_tasks in enumerate(pending):
                if used_total >= max_tokens:
                    break
                if positions[bucket_index] >= len(bucket_tasks):
                    continue
                task = bucket_tasks[positions[bucket_index]]
                positions[bucket_index] += 1
                sample = task["group"][0]
                rows = task["rows"]
                full = task["matches_intent"] and (enumerative or lookup_kind == "drug")
                if not full:
                    anchors = sorted({passage.ordinal for passage in task["group"]})
                    rows = [row for row in rows
                            if anchors[0] - window <= row.ordinal <= anchors[-1] + window]
                    rows.sort(key=lambda row: (min(abs(row.ordinal - anchor) for anchor in anchors), row.ordinal))
                # Give each active bucket a fair share of what remains, while
                # still allowing later rounds to use unused tokens.
                active = sum(1 for index in range(len(pending)) if positions[index] < len(pending[index])) + 1
                allowance = max(120, (max_tokens - used_total) // active)
                selected, used = [], 0
                for row in rows:
                    if row.pk in seen_pk:
                        continue
                    if len(selected) >= max_paragraphs:
                        break
                    cost = token_count(row.text)
                    if used + cost > allowance:
                        break
                    selected.append(row)
                    used += cost
                    seen_pk.add(row.pk)
                if full:
                    audit["full_sections"] += 1
                used_total += used
                selected_rows.extend(selected)
        if selected_rows:
            for passage in self._passages_from_rows(selected_rows):
                if passage.id in existing:
                    continue
                existing[passage.id] = passage
                additions.append(passage)
                audit["neighbor_passages"] += 1
        if additions:
            audit["added_passages"] = len(additions)
        return [*passages, *additions], audit

    def complete_mentioned_drugs(self, passages, *, question, query, intent="general",
                                 question_profile=None, audience="general", vector_scores=None):
        """Complete the requested facts for every drug named in the evidence.

        A paragraph that names a drug usually has the drug's dosing,
        indications, adverse effects or other asked aspect in the same article
        (a drug subsection) or in the drug's own monograph. Known-name
        extraction is deterministic; no model call is made and the original
        paragraphs are added unchanged.
        """
        if not settings.AI_LAB_DRUG_FACT_COMPLETION_ENABLED or not passages:
            return passages, {"enabled": False}
        from .source_context import CLASS_FOLLOW
        names = drug_name_catalog(self.generation.source_generation)
        if not names:
            return passages, {"enabled": False}
        objectives = [intent]
        for objective in (question_profile or {}).get("objectives", ()) or ():
            if isinstance(objective, str) and objective not in objectives:
                objectives.append(objective)
        aspect_headings = {
            "dose": lexical.REGIMEN_HEADING,
            "renal_dose": lexical.REGIMEN_HEADING,
            "treatment": lexical.REGIMEN_HEADING,
            "drug_therapy": lexical.REGIMEN_HEADING,
            "adverse_effects": r"adverse|side effect|toxicity|warnings?|precautions",
            "indications": r"\buse\b|\buses\b|indication|approved",
            "contraindications": r"contraindicat",
            "interaction": r"interaction",
            "monitoring": r"monitor|follow.?up",
            "pregnancy": r"pregnan|lactation|breastfeed",
            "mechanism": r"mechanism|pharmacolog",
        }
        dosing_requested = any(objective in {"dose", "renal_dose", "treatment", "drug_therapy"}
                               for objective in objectives)
        patterns = [aspect_headings[objective] for objective in objectives if objective in aspect_headings]
        if not patterns:
            # A diagnostic or differential question is not about a drug's
            # dosing; a vaccine or antibiotic mentioned incidentally in a
            # differential paragraph must not pull its monograph into evidence.
            return passages, {"enabled": True, "skipped": "non_drug_aspect", "drugs": []}
        aspect = "|".join(f"(?:{pattern})" for pattern in patterns)
        avoid_mention = re.compile(
            r"\b(?:avoid(?:ed)?|contraindicat\w*|not recommended|do not use|should not be used)\b", re.I)
        profile = question_profile or {}
        requested_population = regimens.requested_population(
            " ".join([
                query or "", question or "",
                *[value for value in (profile.get("constraints") or ()) if isinstance(value, str)],
                *[(row.get("name") if isinstance(row, dict) else row) or ""
                  for row in (profile.get("conditions") or ())],
            ]),
            audience,
        )

        def sentence_with(text, start, end):
            left = max(text.rfind(mark, 0, start) for mark in ".!?\n")
            ends = [pos for pos in (text.find(mark, end) for mark in ".!?\n") if pos >= 0]
            right = min(ends) if ends else len(text)
            return text[left + 1:right + 1]

        def mention_pattern(key):
            return re.compile(r"\b" + r"[^a-z0-9]+".join(re.escape(word) for word in key) + r"\b", re.I)

        explicit_meds = {
            alias
            for med in ((question_profile or {}).get("medications") or ())
            for alias in regimens.drug_aliases(med)
        }
        try:
            root_order = {str(aid): n for n, aid in enumerate(list(self.scope.ids))}
        except Exception:
            root_order = {}
        requested_later = regimens.later_line_requested(" ".join([
            question or "", query or "", str(profile.get("focus", "")),
            *[str(row.get("name", "") if isinstance(row, dict) else row)
              for row in (profile.get("conditions") or ())],
        ]))
        mentions, first_seen, relevance = {}, {}, {}
        for passage in passages:
            if passage.media or "drug information" in (passage.title or "").lower():
                continue
            path_text = " > ".join((*passage.heading_path, passage.section))
            intent_heading = int(bool(re.search(aspect, path_text, re.I)))
            sim = float((vector_scores or {}).get(passage.id, 0.0) or 0.0)
            words = normalize(passage.text).split()[:500]
            seen = set()
            for position in range(len(words)):
                for size in range(min(6, len(words) - position), 0, -1):
                    key = tuple(words[position:position + size])
                    if (key not in names or key in seen
                            or (position + size < len(words)
                                and words[position + size] in CLASS_FOLLOW)):
                        continue
                    seen.add(key)
                    sentence = ""
                    match = mention_pattern(key).search(passage.text or "")
                    if match:
                        sentence = sentence_with(passage.text or "", match.start(), match.end())
                    if dosing_requested and sentence and avoid_mention.search(sentence):
                        # An avoided drug's dose is not needed for the answer;
                        # keep it out of the dose completion budget.
                        break
                    is_explicit = int(bool(regimens.drug_aliases(" ".join(key)) & explicit_meds))
                    is_recommended = int(bool(sentence and evidence.RECOMMENDATION.search(sentence)))
                    priority = regimens.drug_priority(
                        requested_later, passage, sentence, root_order=root_order, explicit=bool(is_explicit))
                    score = (is_explicit, is_recommended, intent_heading,
                             priority[2], priority[3], priority[4], round(sim, 4))
                    if key not in relevance or score > relevance[key]:
                        relevance[key] = score
                    mentions.setdefault(key, []).append(passage)
                    first_seen.setdefault(key, len(first_seen))
                    break
        if not relevance:
            return passages, {"enabled": True, "drugs": []}
        max_drugs = max(1, settings.AI_LAB_DRUG_FACT_MAX_DRUGS)
        per_drug = max(1, settings.AI_LAB_DRUG_FACT_MAX_ROWS_PER_DRUG)
        budget_tokens = max(1, settings.AI_LAB_DRUG_FACT_MAX_TOKENS)
        budget_paragraphs = max(1, settings.AI_LAB_DRUG_FACT_MAX_PARAGRAPHS)

        def drug_sentences(passage, key):
            # Only the sentence naming the drug counts as its own evidence:
            # a nearby dose in a list of several drugs must not hide a missing
            # dose for this drug. Punctuation is kept here (normalize strips it).
            text = passage.text or ""
            for match in mention_pattern(key).finditer(text):
                yield sentence_with(text, match.start(), match.end())

        def sentence_has_dose(sentence):
            # Uses the unified DOSE_NUMBER regex (excludes mg/dL, mmol/L,
            # mL/min, mg/mL, units/mL, g/dL and %).
            return bool(evidence.DOSE_NUMBER.search(sentence))

        def has_evidence(key):
            # A fact already next to the drug name (a dose, or a paragraph
            # under the asked heading) needs no completion; a mere mention does.
            phrase = " ".join(key)
            for passage in passages:
                if passage.media:
                    continue
                path = " > ".join((*passage.heading_path, passage.section))
                title = passage.title or ""
                if "drug information" in title.lower():
                    if regimens.unrequested_population(path, "", requested_population):
                        # "Dosage: Renal impairment" or a pediatric dose does not
                        # cover the routine adult dose of a general question.
                        continue
                    root = normalize(title.split(":", 1)[0].split("(", 1)[0])
                    text = (passage.text or "").strip()
                    dose_row = (dosing_requested and not text.lower().startswith("note")
                                and not (text.endswith(":") and len(text) <= 220)
                                and bool(evidence.DOSE_NUMBER.search(text)))
                    if regimens.drug_name_matches(root, (phrase,)) and (
                            (dose_row and re.search(lexical.REGIMEN_HEADING, path, re.I))
                            or (not dosing_requested and re.search(aspect, path, re.I))):
                        return True
                for sentence in drug_sentences(passage, key):
                    if regimens.unrequested_population(path, sentence, requested_population):
                        # "In older adults, start sertraline at 25 mg daily" is
                        # not the standard adult dose; the monograph's indication
                        # block must still be read for this drug.
                        continue
                    if dosing_requested and sentence_has_dose(sentence):
                        return True
                    if not dosing_requested and re.search(aspect, path, re.I):
                        return True
            return False

        # Phase 3: rank drugs by clinical importance to the question (explicitly
        # named > recommended > intent section > vector score), NOT raw repeat count.
        ranked = sorted(
            relevance,
            key=lambda key: tuple(-value for value in relevance[key]) + (first_seen.get(key, 0),),
        )
        mentioned, covered_drugs = [], []
        for key in ranked:
            if len(mentioned) >= max_drugs:
                break
            if has_evidence(key):
                covered_drugs.append(" ".join(key))
            else:
                mentioned.append(key)
        if not mentioned:
            return passages, {"enabled": True, "drugs": [], "covered": covered_drugs}
        article_ids = list(dict.fromkeys(
            passage.article_id for passage in passages
            if not passage.media and "drug information" not in (passage.title or "").lower()))
        base_context = [query or "", question or ""]
        profile = question_profile or {}
        if isinstance(profile.get("focus"), str):
            base_context.append(profile["focus"])
        if isinstance(profile.get("care_setting"), str):
            base_context.append(profile["care_setting"])
        terms = set()
        for row in profile.get("conditions", ()):
            name = row.get("name") if isinstance(row, dict) else row
            if isinstance(name, str):
                base_context.append(name)
                terms.update(_title_stem(token) for token in lexical.tokens(name))
        for constraint in profile.get("constraints", ()) or ():
            if isinstance(constraint, str):
                base_context.append(constraint)
        for token in lexical.tokens(query):
            if token not in lexical.STOP_WORDS:
                terms.add(_title_stem(token))
        terms.discard("")

        def dose_like(row, path=""):
            text = row.text or ""
            return bool(evidence.DOSE_NUMBER.search(text)
                        or (re.search(lexical.REGIMEN_HEADING, path, re.I)
                            and re.search(lexical.REGIMEN_NUMBER, text, re.I)))

        def relevant(row, path=""):
            return dose_like(row, path) or bool(re.search(aspect, path, re.I))

        def usable(queryset):
            return queryset.filter(RETRIEVABLE_EXCLUSIONS_Q)

        selected_rows = []
        selected_ids = {int(passage.id[1:]) for passage in passages
                        if not passage.media and passage.id.startswith("P")
                        and passage.id[1:].isdigit()}
        spent = {"tokens": 0}

        def add_rows(rows, limit):
            added = 0
            for row in rows:
                if added >= limit or len(selected_rows) >= budget_paragraphs:
                    break
                if row.pk in selected_ids:
                    continue
                cost = token_count(row.text)
                if spent["tokens"] + cost > budget_tokens:
                    continue
                selected_ids.add(row.pk)
                selected_rows.append(row)
                spent["tokens"] += cost
                added += 1
            return added

        audit = {"enabled": True, "drugs": [], "covered": covered_drugs, "aspects": objectives,
                 "added_rows": 0, "blocks": {}}
        for key in mentioned:
            name = " ".join(key)
            entries = names[key]
            mentioning = mentions.get(key, [])
            title_counts = {}
            for passage in mentioning:
                title_counts[passage.title] = title_counts.get(passage.title, 0) + 1
            title = max(title_counts, key=title_counts.get) if title_counts else ""
            mention_text = []
            for passage in mentioning[:3]:
                match = mention_pattern(key).search(passage.text or "")
                mention_text.append(sentence_with(passage.text or "", match.start(), match.end()) if match else "")
            context = " ".join([
                *base_context,
                *[f"{p.title} {' > '.join(p.heading_path) or p.section} {text}"
                  for p, text in zip(mentioning[:3], mention_text)],
            ])

            def edition_rank(item):
                _, heading = item
                lowered = heading.lower()
                if audience == "pediatric":
                    priority = 0 if "pediatric" in lowered else 1
                elif audience == "patient":
                    priority = 0 if "patient" in lowered else 1
                else:
                    priority = 1 if ("pediatric" in lowered or "patient" in lowered) else 0
                return (priority, 0 if lowered.endswith(": drug information") else 1, len(heading), item[0])

            monograph_id = min(entries, key=edition_rank)[0]
            before = len(selected_rows)
            # 1) A same-article subsection named after the drug (monograph-style
            #    drug article, e.g. "Labetalol" under "PARENTERAL DRUGS").
            named_sections = list(ReferenceSection.objects.filter(
                article__generation_id=self.generation.source_generation,
                article__source_id__in=article_ids, heading__icontains=name).order_by("ordinal")[:6])
            if named_sections:
                rows = list(usable(ReferenceParagraph.objects.filter(section__in=named_sections))
                    .select_related("article", "section").order_by("section__ordinal", "ordinal")[:per_drug * 2])
                matched_rows = [row for row in rows
                                if relevant(row, " > ".join(row.section.heading_path or [row.section.heading]))]
                add_rows(matched_rows or rows, per_drug)
            # 2) The drug's own monograph: select the indication block matching
            #    the citing article/question, not just the first dose rows.
            if len(selected_rows) - before < per_drug:
                sections = list(ReferenceSection.objects.filter(
                    article__generation_id=self.generation.source_generation,
                    article__source_id=monograph_id).order_by("ordinal"))
                allowed = []
                for section in sections:
                    path = " > ".join(section.heading_path or [section.heading])
                    lowered = path.lower()
                    if regimens.unrequested_population(path, "", requested_population):
                        continue
                    if audience != "pediatric" and re.search(
                            r"\b(?:pediatric|paediatric|children|infants?|neonat\w*)\b", lowered):
                        continue
                    if audience != "patient" and re.search(
                            r"\bpatient (?:drug )?information\b|\bpatient education\b", lowered):
                        continue
                    if dosing_requested:
                        if monograph_facts.DOSE_SECTION.search(path):
                            allowed.append(section)
                    elif re.search(aspect, path, re.I):
                        allowed.append(section)
                if allowed:
                    rows = list(usable(ReferenceParagraph.objects.filter(section__in=allowed))
                        .select_related("article", "section").order_by("section__ordinal", "ordinal")[:400])
                    if dosing_requested:
                        picked, meta = monograph_facts.select_rows(rows, context=context,
                            title=title or name, limit=per_drug)
                        add_rows(picked, per_drug)
                        audit["blocks"][name] = meta.get("label", "")
                    else:
                        add_rows(rows[:per_drug], per_drug)
            # 3) Same-article paragraphs that name the drug and carry a dose
            #    or sit under the asked heading (fallback only when neither the
            #    named subsection nor the monograph gave useful rows).
            if len(selected_rows) == before and article_ids:
                rows = list(usable(ReferenceParagraph.objects.filter(
                    article__generation_id=self.generation.source_generation,
                    article__source_id__in=article_ids, text__icontains=name))
                    .select_related("article", "section").order_by("article_id", "ordinal")[:80])
                matched_rows = [row for row in rows
                                if relevant(row, " > ".join(row.section.heading_path or [row.section.heading]))]
                add_rows(matched_rows, per_drug)
            if len(selected_rows) > before:
                audit["drugs"].append(name)
        audit["added_rows"] = len(selected_rows)
        if not selected_rows:
            return passages, audit
        existing = {passage.id: passage for passage in passages}
        additions = []
        for passage in self._passages_from_rows(selected_rows):
            if passage.id in existing:
                continue
            existing[passage.id] = passage
            additions.append(passage)
        audit["added_passages"] = len(additions)
        return [*passages, *additions], audit

    def consume_passages(self, passages):
        needed = {passage.article_id for passage in passages} - self.consumed
        if not needed:
            return
        articles = ReferenceArticle.objects.filter(generation_id=self.generation.source_generation, source_id__in=needed)
        for article in articles:
            require_feature(self.request, "uptodate", item=article.source_id, consume=True)
            if self.stamp.backend == "mysql":
                with reference_index.mysql_source_connection().cursor() as cursor:
                    cursor.execute("SELECT SHA2(gzip,256) AS blob_hash FROM content WHERE id=%s", [article.source_id])
                    current = cursor.fetchone()
                if not current or current["blob_hash"] != article.blob_hash:
                    raise ProviderError("REFERENCE_INDEX_STALE")
            self.consumed.add(article.source_id)
        if needed - self.consumed:
            raise ProviderError("REFERENCE_INDEX_STALE")

    def passages(self, chunks, *, consume=True, prefetched=None, allow_unretrievable=False):
        wanted = {identifier: chunk for chunk in chunks for identifier in chunk.block_ids}
        rows = ({row.pk:row for row in prefetched} if prefetched is not None else
            {row.pk: row for row in ReferenceParagraph.objects.filter(pk__in=list(wanted),
            article__generation_id=self.generation.source_generation).select_related("article", "section")})
        if len(rows) != len(wanted):
            raise ProviderError("REFERENCE_INDEX_STALE")
        missing = {r.section_id for r in rows.values()} - set(self._label_cache)
        for identifier in missing:
            self._label_cache[identifier] = []
        for label in ReferenceParagraph.objects.filter(section_id__in=missing,text__endswith=":") \
                .annotate(size=Length("text")).filter(size__lte=180).order_by("section_id","ordinal"):
            self._label_cache[label.section_id].append(label)
        labels=self._label_cache
        result, seen = [], set()
        for chunk in chunks:
            for identifier in chunk.block_ids:
                if identifier in seen:
                    continue
                row = rows[identifier]
                article = row.article
                if article.source_id != chunk.source_id or article.content_hash != chunk.content_hash \
                        or (row.retrieval_number is None and not allow_unretrievable):
                    raise ProviderError("REFERENCE_INDEX_STALE")
                result.append(Passage("P"+str(row.pk),article.source_id,article.title,row.section.heading,row.text,
                    {"screen":"uptodateArticle","params":{"id":article.source_id,"title":article.title,
                     "sectionId":row.section.source_id,"searchAnchor":row.source_anchor,"searchContentHash":article.content_hash}},
                    article.content_hash,heading_path=tuple(row.section.heading_path),context=tuple({
                        "quote":label.text,"source_anchor":label.source_anchor,"ordinal":label.ordinal}
                        for label in [label for label in labels.get(row.section_id,[]) if label.ordinal<row.ordinal][-4:]),
                    ordinal=row.ordinal))
                seen.add(identifier)
        if consume:
            self.consume_passages(result)
        return result
