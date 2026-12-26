"""Phase 4 fast chunk-level hybrid retrieval (flag-gated).

The fast path mirrors the proven small-context pattern: batch-embed all
queries in one provider call, run pgvector and FTS directly on chunks, fuse
with reciprocal rank fusion and keep a small top-k. Each winning chunk is
widened by at most a couple of adjacent chunks in the same source section.
It deliberately skips the hierarchy semantic gate, source-context graph and
LLM rerank; the legacy path remains the fallback on any failure or empty
result.
"""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import logging
import threading

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db import connections
from django.db.models import F, Q, TextField
from django.db.models.functions import Cast
from django.db.utils import OperationalError

from apps.ai_lab import telemetry
from apps.ai_lab.provider import ProviderError
from . import embeddings, vectors
from .chunking import BRAND_DB_PATTERN, token_count
from .models import SearchChunk
from .retrieval import reciprocal_rank_fusion, statement_timeout

logger = logging.getLogger(__name__)
FAST_ENGINE = "hybrid_fast"


def _owns_connection():
    """True when closing the DB connection would break the running test."""
    return settings.RUNNING_TESTS and threading.current_thread() is threading.main_thread()


COMPLEX_KINDS = frozenset({
    "clinical_scenario", "drug_disease", "drug_interaction", "comparison", "media_lookup",
})
COMPLEX_INTENTS = frozenset({
    "emergency_care", "diagnosis", "differential", "adverse_effects", "contraindications",
    "interaction", "pregnancy", "comparison", "prevention", "monitoring",
})
CONTEXT_WORDS = frozenset({
    "pregnancy", "renal", "hepatic", "dialysis", "pediatric", "lactation", "obesity", "postpartum",
})


def needs_legacy(question="", question_profile=None, *, intent="general", audience="general",
                 explicit_media=False, contexts=()):
    """Phase 6 conservative router: complex questions keep the legacy graph path."""
    if explicit_media:
        return True, "media"
    if audience == "pediatric":
        return True, "pediatric"
    if contexts:
        return True, "context"
    profile = question_profile or {}
    if profile.get("kind") in COMPLEX_KINDS:
        return True, "kind"
    objectives = set(profile.get("objectives") or ())
    if objectives & COMPLEX_INTENTS or intent in COMPLEX_INTENTS:
        return True, "intent"
    if profile.get("constraints"):
        return True, "constraints"
    conditions = [
        row for row in (profile.get("conditions") or ())
        if isinstance(row, dict) and row.get("status") != "excluded" and row.get("name")
    ]
    if len(conditions) > 1:
        return True, "multi_condition"
    try:
        from apps.ai_lab import lexical
        if lexical.context_words(question or "") & CONTEXT_WORDS:
            return True, "question_context"
    except Exception:
        pass
    return False, ""


def decompose_queries(query, *, question="", question_profile=None, intent="general", audience="general"):
    """Build focused sub-queries for a question's distinct aspects.

    Deterministic fallback for the planner's optional ``queries`` list: a
    broad drug-therapy/regimen question always gets a dose-focused query, a
    multi-condition/comparison question gets one focused query per condition
    and stated population constraints get a management query. Returns at most
    ``AI_LAB_DECOMPOSE_MAX_QUERIES`` queries, primary first, deduplicated.
    """
    base = " ".join(str(query or "").split())
    if not base:
        return []
    max_queries = max(1, min(6, int(getattr(settings, "AI_LAB_DECOMPOSE_MAX_QUERIES", 4) or 4)))
    result = [base]
    if not question_profile:
        return result
    from apps.ai_lab import lexical, question_profile as profiles
    seen = {base.casefold()}

    def add(text):
        cleaned = " ".join(str(text or "").split())
        if (len(cleaned) >= 2 and len(result) < max_queries
                and cleaned.casefold() not in seen):
            seen.add(cleaned.casefold())
            result.append(cleaned)

    conditions = [
        row["name"] for row in (question_profile.get("conditions") or ())
        if isinstance(row, dict) and row.get("status") != "excluded" and row.get("name")
    ]
    medications = [
        str(name) for name in (question_profile.get("medications") or ()) if str(name).strip()
    ]
    constraints = [
        str(item) for item in (question_profile.get("constraints") or ()) if str(item).strip()
    ]
    try:
        broad = bool(profiles.broad_general_therapy(question, question_profile))
    except Exception:
        broad = False
    need_dose = bool(
        lexical.regimen_evidence(question_profile) or broad
        or intent in {"dose", "renal_dose"}
    )
    primary = conditions[0] if conditions else (medications[0] if medications else "")
    if need_dose and primary:
        if medications:
            add(" ".join([*medications[:3], primary, "dose dosing regimen"]))
        else:
            add(f"{primary} drug dose dosing regimen")
    if primary:
        for constraint in constraints[:2]:
            add(f"{primary} {constraint} treatment management dosing")
    for other in conditions[1:3]:
        if intent in {"diagnosis", "differential"}:
            add(f"{other} diagnosis differential clinical features")
        else:
            add(f"{other} treatment management")
    if len(conditions) > 1 and (
            question_profile.get("kind") == "comparison"
            or set(question_profile.get("objectives") or ()) & {"diagnosis", "differential", "comparison"}):
        for condition in conditions[:3]:
            add(f"{condition} diagnosis differential clinical features")
    return result[:max_queries]


def _limits():
    top_k = max(1, min(50, int(getattr(settings, "AI_LAB_FAST_TOP_K", 10) or 10)))
    candidates = max(top_k, min(200, int(getattr(settings, "AI_LAB_FAST_CANDIDATES", 40) or 40)))
    lexical_candidates = max(
        top_k, min(200, int(getattr(settings, "AI_LAB_FAST_LEXICAL_CANDIDATES", 50) or 50)))
    max_chunks = max(top_k, min(60, int(getattr(settings, "AI_LAB_FAST_MAX_CHUNKS", 24) or 24)))
    neighbors = max(0, min(3, int(getattr(settings, "AI_LAB_FAST_WIDEN_NEIGHBORS", 1) or 0)))
    timeout_ms = max(200, min(10000, int(getattr(settings, "AI_LAB_FAST_LEXICAL_TIMEOUT_MS", 2500) or 2500)))
    min_similarity = float(getattr(settings, "AI_LAB_HYBRID_MIN_SIMILARITY", 0.0) or 0.0)
    return top_k, candidates, lexical_candidates, max_chunks, neighbors, timeout_ms, min_similarity


def _vector_rankings(retriever, queries, vectors_by_query, limit, audience, min_similarity):
    rankings, scored = {}, {}
    try:
        for text in queries:
            hits = vectors.search_scored(
                retriever.generation, vectors_by_query[text], limit,
                audience=audience, min_similarity=min_similarity,
            )
            rankings[text] = [chunk_id for chunk_id, _similarity in hits]
            for chunk_id, similarity in hits:
                if chunk_id not in scored or similarity > scored[chunk_id]:
                    scored[chunk_id] = float(similarity)
    finally:
        if not _owns_connection():
            connections.close_all()
    return rankings, scored


def _lexical_rankings(generation, queries, audience, limit, timeout_ms, source_ids=None):
    base = (SearchChunk.objects.filter(generation=generation)
            .annotate(brand_path=Cast("heading_path", TextField()))
            .exclude(Q(heading__iregex=BRAND_DB_PATTERN) | Q(brand_path__iregex=BRAND_DB_PATTERN)))
    if audience == "pediatric":
        base = base.exclude(audience="adult")
    elif audience == "adult":
        base = base.exclude(audience="pediatric")
    if source_ids:
        # A scoped FTS query stays on the article shortlist instead of ranking
        # the whole generation (which timed out on the production database).
        base = base.filter(source_id__in=list(dict.fromkeys(
            str(identifier) for identifier in source_ids if identifier))[:60])
    rankings, timed_out = {}, False
    for text in queries:
        expression = SearchQuery(text, config="english", search_type="websearch")
        try:
            with statement_timeout(timeout_ms):
                identifiers = list(
                    base.filter(search_document=expression)
                    .annotate(score=SearchRank(F("search_document"), expression, normalization=32))
                    .order_by("-score", "pk")
                    .values_list("pk", flat=True)[:limit]
                )
        except OperationalError:
            timed_out = True
            identifiers = []
        rankings[text] = identifiers
    return rankings, timed_out


def _widen_rows(generation, rows, neighbors, max_chunks):
    """Add at most ``neighbors`` adjacent chunks from the same section."""
    result = list(rows)
    if not result or neighbors <= 0 or len(result) >= max_chunks:
        return result
    seen = {row.pk for row in result}
    by_source = {}
    for row in rows:
        by_source.setdefault(row.source_id, []).append(row)
    for source_id, group in by_source.items():
        wanted = set()
        for row in group:
            for delta in range(-neighbors, neighbors + 1):
                if row.ordinal + delta > 0:
                    wanted.add(row.ordinal + delta)
        if not wanted:
            continue
        paths = [(row.ordinal, tuple(row.heading_path or ())) for row in group]
        extras = SearchChunk.objects.filter(
            generation=generation, source_id=source_id, ordinal__in=sorted(wanted))
        for candidate in extras:
            if candidate.pk in seen:
                continue
            path = tuple(candidate.heading_path or ())
            if not any(path == expected_path and abs(candidate.ordinal - ordinal) <= neighbors
                       for ordinal, expected_path in paths):
                continue
            result.append(candidate)
            seen.add(candidate.pk)
            if len(result) >= max_chunks:
                return result
    return result


def _regimen_drug_names(generation, passages, question_profile):
    """Name the drugs the selected passages mention, for the dose ordering."""
    if not question_profile:
        return []
    from apps.ai_lab import lexical
    if not (lexical.regimen_evidence(question_profile) or question_profile.get("medications")):
        return []
    try:
        from . import regimens
        from .retrieval import drug_name_catalog
        from .source_context import CLASS_FOLLOW
        from apps.uptodate.search_catalog import normalize
        catalog = drug_name_catalog(generation.source_generation)
        names = []

        def add(name):
            cleaned = " ".join(str(name or "").split()).lower()
            if cleaned and cleaned not in names:
                names.append(cleaned)

        for passage in passages:
            title = str(getattr(passage, "title", "") or "")
            if passage.media:
                continue
            if "drug information" in title.lower():
                root = normalize(title.split(":", 1)[0].split("(", 1)[0])
                add(root)
                if len(names) >= 40:
                    return names
                continue
            for key in regimens.treatment_drugs(passage, catalog, CLASS_FOLLOW):
                add(" ".join(key))
                if len(names) >= 40:
                    return names
        return names
    except Exception:
        logger.warning("fast_path_regimen_names_failed", exc_info=True)
        return []


def search_fast(retriever, queries, *, question="", audience="general", intent="general",
                lookup_kind="topic", question_profile=None, source_ids=(), tag_queries=()):
    """Chunk-level hybrid search for the Phase 4 fast path.

    Returns ``(passages, audit)``; an empty passage list means the caller
    should fall back to the legacy retriever. Provider errors propagate so the
    caller can decide to fall back as well.
    """
    if isinstance(queries, str):
        queries = [queries]
    queries = [text.strip() for text in (queries or ()) if isinstance(text, str) and text.strip()]
    queries = list(dict.fromkeys(queries))
    if not queries:
        return [], {"engine": FAST_ENGINE, "fast_path": True, "error": "NO_QUERY"}
    (top_k, candidates, lexical_candidates, max_chunks,
     neighbors, timeout_ms, min_similarity) = _limits()

    configuration = embeddings.profile()
    stored = retriever.generation.embedding_profile
    if stored and stored != configuration:
        if embeddings.vector_space(stored) != embeddings.vector_space(configuration):
            raise ProviderError("EMBEDDING_PROFILE_CHANGED")
        configuration = stored
    with telemetry.operation("fast_embed"):
        vectors_by_query, total_requests, cache_hits = retriever._embed_queries_batched(
            queries, configuration)

    scoped_sources = [str(identifier) for identifier in (source_ids or ()) if identifier]
    if not scoped_sources:
        try:
            candidate_kwargs = {
                "audience": audience, "intent": intent, "lookup_kind": lookup_kind,
                "profile": question_profile,
                "limit": int(getattr(settings, "AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES", 16) or 16),
            }
            if tag_queries:
                candidate_kwargs["tag_queries"] = tag_queries
            try:
                rows = retriever.article_candidates(queries[0], **candidate_kwargs)
            except TypeError:
                candidate_kwargs.pop("tag_queries", None)
                rows = retriever.article_candidates(queries[0], **candidate_kwargs)
            scoped_sources = [
                str(row["id"]) for row in rows
                if isinstance(row, dict) and row.get("id")
            ]
        except Exception:
            scoped_sources = []
    vector_rankings, vector_scores = {}, {}
    lexical_rankings, lexical_timeout = {}, False
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="fast-vector") as pool:
        future = pool.submit(
            copy_context().run, _vector_rankings, retriever, queries, vectors_by_query,
            candidates, audience, min_similarity,
        )
        with telemetry.operation("fast_keyword"):
            lexical_rankings, lexical_timeout = _lexical_rankings(
                retriever.generation, queries, audience, lexical_candidates, timeout_ms,
                scoped_sources or None)
        with telemetry.operation("fast_vector"):
            vector_rankings, vector_scores = future.result()

    combined, per_query = {}, {}
    for text in queries:
        fused = reciprocal_rank_fusion([
            vector_rankings.get(text, []), lexical_rankings.get(text, []),
        ])
        per_query[text] = sorted(fused, key=lambda identifier: (-fused[identifier], str(identifier)))
        for identifier, score in fused.items():
            combined[identifier] = combined.get(identifier, 0.0) + score
    chosen_ids = []
    for text in queries:
        for identifier in per_query[text][:top_k]:
            if identifier not in chosen_ids and len(chosen_ids) < max_chunks:
                chosen_ids.append(identifier)
    for identifier in sorted(combined, key=lambda item: (-combined[item], str(item))):
        if identifier not in chosen_ids and len(chosen_ids) < max_chunks:
            chosen_ids.append(identifier)
    chosen_ids = chosen_ids[:max_chunks]

    rows = list(SearchChunk.objects.filter(
        generation=retriever.generation, pk__in=chosen_ids))
    by_id = {row.pk: row for row in rows}
    rows = [by_id[identifier] for identifier in chosen_ids if identifier in by_id]
    selected_rows = list(rows)
    with telemetry.operation("fast_widen"):
        rows = _widen_rows(retriever.generation, rows, neighbors, max_chunks)
        allowed = {}
        kept = []
        for row in rows:
            if row.source_id not in allowed:
                allowed[row.source_id] = retriever.permitted(row.source_id)
            if allowed[row.source_id]:
                kept.append(row)
        rows = kept
        passages = []
        if rows:
            passages = retriever.passages(rows)
    retriever.validate()
    if not passages:
        return [], {
            "engine": FAST_ENGINE, "fast_path": True, "selected_chunks": 0,
            "selected_passages": 0, "selected_media": 0, "context_tokens": 0,
            "degraded": None,
        }

    max_combined = max(combined.values(), default=1.0) or 1.0
    chunk_paragraph_scores = {row.pk: combined.get(row.pk, 0.0) for row in selected_rows}
    # A widened neighbour inherits the score of the closest selected chunk in
    # the same section so it stays behind the winning top-k.
    for row in rows:
        if row.pk in chunk_paragraph_scores:
            continue
        inherited = 0.0
        for selected in selected_rows:
            if selected.source_id == row.source_id and tuple(selected.heading_path or ()) == tuple(row.heading_path or ()):
                inherited = max(inherited, combined.get(selected.pk, 0.0))
        chunk_paragraph_scores[row.pk] = inherited
    paragraph_scores, passage_vector_scores = {}, {}
    for row in rows:
        normalized = chunk_paragraph_scores.get(row.pk, 0.0) / max_combined
        for block_id in row.block_ids or ():
            identifier = "P" + str(block_id)
            paragraph_scores[identifier] = max(paragraph_scores.get(identifier, 0.0), round(normalized, 6))
            vector_scores_value = vector_scores.get(row.pk, 0.0)
            passage_vector_scores[identifier] = max(
                passage_vector_scores.get(identifier, 0.0), vector_scores_value)

    # Fast path must not lose the monograph's requested dosing/safety section
    # or a guideline's Summary and Recommendations simply because chunk-level
    # cosine top-k missed it. These rules are deterministic and bounded.
    primary_query = queries[0]
    named = []
    if question_profile and question_profile.get("medications"):
        try:
            named = retriever._named_monographs(
                f"{primary_query} {question}", question_profile, audience, limit=4)
        except Exception:
            named = []
    base_paragraph = max(paragraph_scores.values(), default=1.0) or 1.0
    extra_ids = []
    def add_rows(extra_rows, priority=0.0):
        nonlocal passages, extra_ids
        if not extra_rows:
            return []
        existing = {passage.id: passage for passage in passages}
        made = list(retriever.passages(extra_rows, consume=False))
        added = []
        for passage in made:
            # A chunk already retrieved by cosine still needs the guarantee:
            # its top-k score must not keep a requested dosing/summary block
            # below the evidence ceiling.
            if passage.id in existing:
                paragraph_scores[passage.id] = max(paragraph_scores.get(passage.id, 0.0), priority)
                passage_vector_scores.setdefault(passage.id, 0.0)
                continue
            paragraph_scores[passage.id] = max(paragraph_scores.get(passage.id, 0.0), priority)
            passage_vector_scores.setdefault(passage.id, 0.0)
            extra_ids.append(passage.id)
            added.append(passage)
            existing[passage.id] = passage
        passages.extend(added)
        return added
    # A named drug's requested monograph section is the answer; a drug named
    # only inside a guideline has no such priority (its dose rows are pulled
    # through the normal regimen guarantee below).
    diagnostic_kind = lookup_kind == "drug"
    monograph_sections = getattr(retriever, "_monograph_chunks", None)
    if monograph_sections is not None:
        try:
            add_rows(monograph_sections(
                named, primary_query, question_profile, audience, intent,
                question=question or primary_query, limit=8),
                priority=(base_paragraph + 1.0) if diagnostic_kind else 0.0)
        except Exception:
            logger.warning("fast_monograph_sections_failed", exc_info=True)
    try:
        # A drug named only in a guideline recommendation needs its monograph
        # dose rows, exactly as the legacy source-context dose sweep does. Keep
        # the added set small so it cannot crowd out the recommendation chunk.
        complete_drugs = getattr(retriever, "complete_mentioned_drugs", None)
        if complete_drugs is None:
            completed, drug_audit = list(passages), {"enabled": False}
        else:
            completed, drug_audit = complete_drugs(
                passages, question=question or primary_query, query=primary_query,
                intent=intent, question_profile=question_profile, audience=audience,
                vector_scores=passage_vector_scores or None)
        original_ids = {passage.id for passage in passages}
        cap = max(1, int(getattr(settings, "AI_LAB_FAST_DRUG_COMPLETION_MAX", 4) or 4))
        additions = [passage for passage in completed if passage.id not in original_ids][:cap]
        if additions:
            for passage in additions:
                paragraph_scores[passage.id] = max(paragraph_scores.get(passage.id, 0.0), 0.0)
                passage_vector_scores.setdefault(passage.id, 0.0)
                extra_ids.append(passage.id)
            passages.extend(additions)
    except Exception:
        drug_audit = {"enabled": False}
        logger.warning("fast_drug_completion_failed", exc_info=True)
    try:
        topics = [row.source_id for row in rows if getattr(row, "source_kind", "") != "drug"]
        article_best = {}
        for passage in passages:
            if passage.media:
                continue
            score = max(float(paragraph_scores.get(passage.id, 0.0) or 0.0),
                        float(passage_vector_scores.get(passage.id, 0.0) or 0.0))
            article_best[passage.article_id] = max(article_best.get(passage.article_id, 0.0), score)
        ranked_articles = sorted(article_best, key=lambda aid: (-article_best[aid], aid))
        topic_ids = list(dict.fromkeys([
            *ranked_articles[:4],
            *[str(item) for item in (scoped_sources or ())],
            *topics,
        ]))
        recommendation = getattr(retriever, "_recommendation_chunks", None)
        if recommendation is not None:
            add_rows(recommendation(
                topic_ids[:6], primary_query, question or primary_query,
                question_profile, audience, intent, limit=6),
                priority=base_paragraph + 1.0)
    except Exception:
        logger.warning("fast_recommendation_sections_failed", exc_info=True)
    update_sections = []
    try:
        update_method = getattr(retriever, "_update_chunks", None)
        if update_method is not None:
            update_rows = update_method(primary_query, question or primary_query, audience, limit=4)
            added = add_rows(update_rows, priority=base_paragraph + 1.5)
            update_sections = [passage.id for passage in added]
    except Exception:
        logger.warning("fast_update_sections_failed", exc_info=True)
    selected_media = 0
    try:
        from . import media
        media_articles = list(dict.fromkeys(passage.article_id for passage in passages if not passage.media))
        if media_articles:
            found_media = media.search(
                retriever.generation, primary_query, article_ids=media_articles,
                audience=audience, kinds=media.requested_kinds(question or primary_query),
                scoped=True, implicit=True)
            permitted = [passage for passage in found_media if retriever.permitted(passage.article_id)]
            existing = {passage.id for passage in passages}
            added_media = [passage for passage in permitted if passage.id not in existing][:2]
            if added_media:
                selected_media = len(added_media)
                add_rows([], 0.0)
                for passage in added_media:
                    paragraph_scores[passage.id] = max(paragraph_scores.get(passage.id, 0.0), base_paragraph * 0.5)
                    passage_vector_scores.setdefault(passage.id, 0.0)
                    extra_ids.append(passage.id)
                passages.extend(added_media)
    except Exception:
        logger.warning("fast_media_search_failed", exc_info=True)
    passage_ids = [passage.id for passage in passages]
    audit = {
        "tag_queries": list(tag_queries or ()),
        "engine": FAST_ENGINE,
        "fast_path": True,
        "score_mode": "rrf_fast",
        "degraded": None,
        "selected_chunks": len(rows),
        "selected_passages": len(passages),
        "selected_media": selected_media,
        "context_tokens": sum(token_count(passage.text or "") for passage in passages),
        "chunk_context_tokens": sum(token_count(row.text or "") for row in rows),
        "embedding": {
            "requests": total_requests, "cache_hit": cache_hits == len(queries),
            "cache_hits": cache_hits, "queries": len(queries),
        },
        "lexical_timeout": lexical_timeout,
        "fused_candidates": len(combined),
        "vector_scores": passage_vector_scores,
        "hierarchy": {
            "enabled": False, "articles": len({passage.article_id for passage in passages}),
            "subtrees": 0, "paragraphs": len(passages),
            "paragraph_scores": paragraph_scores,
        },
        "subtree_passage_ids": passage_ids,
        "subtree_table_ids": [],
        "monograph_sections": extra_ids[:8],
        "update_sections": update_sections,
        "drug_fact_completion": drug_audit if isinstance(drug_audit, dict) else {"enabled": False},
        "source_context": {
            "enabled": False,
            "regimen_drugs": _regimen_drug_names(
                retriever.generation, passages, question_profile),
        },
        "fast": {
            "queries": queries, "top_k": top_k, "max_chunks": max_chunks,
            "widen_neighbors": neighbors, "lexical_scoped": len(scoped_sources),
            "vector_hits": {text: len(ranking) for text, ranking in vector_rankings.items()},
            "lexical_hits": {text: len(ranking) for text, ranking in lexical_rankings.items()},
            "selected_chunk_ids": [str(identifier) for identifier in chosen_ids],
        },
    }
    return passages, audit
