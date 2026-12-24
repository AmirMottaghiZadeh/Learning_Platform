"""Measure the deployed smart-search path and verify each retrieval stage.

The planner turns the question into the English query the app really searches
with; pass ``--query`` to skip that one paid request.  The default run pays for
the planner and query embeddings only.  ``--full`` adds the answer and
verification calls under an explicit budget.  The report shows per-stage
milliseconds, the lexical and vector candidate lists, the HNSW-vs-exact recall,
and the article titles sent to the writer.
"""
import json
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings
from django.core.cache import caches
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from apps.ai_lab import hybrid_agent, persian, provider, reference_index, telemetry
from apps.ai_retrieval import embeddings, indexing, vectors
from apps.ai_retrieval.chunking import BRAND_DB_PATTERN, brand_section, token_count
from apps.ai_retrieval.models import RetrievalGeneration, RetrievalHead, SearchChunk
from apps.ai_retrieval.query_terms import query_text
from apps.ai_retrieval.retrieval import HybridRetriever


def _host(url):
    try:
        return urlsplit(url).hostname or "?"
    except ValueError:
        return "?"


def _ms(started):
    return round((time.perf_counter() - started) * 1000, 3)


class Command(BaseCommand):
    help = ("Time one real smart-search question on this server and verify lexical, vector and "
            "title-candidate retrieval. Pays for the planner and query embeddings; --full also "
            "pays for the answer.")

    def add_arguments(self, parser):
        parser.add_argument("--question", default="", help="The real question the app receives.")
        parser.add_argument("--check-config", action="store_true",
                            help="Verify the P2 environment settings without any paid request and exit.")
        parser.add_argument("--query", default="",
                            help="Use this search query instead of asking the planner (skips one paid request).")
        parser.add_argument("--generation", default="", help="Retrieval generation id; default is the active one.")
        parser.add_argument("--repeat", type=int, default=2, help="Retrieval-only runs (1-5).")
        parser.add_argument("--audience", default="general", choices=["general", "adult", "pediatric", "patient"])
        parser.add_argument("--intent", default="treatment")
        parser.add_argument("--expect", default="", help="Article-title substring that should be retrieved.")
        parser.add_argument("--full", action="store_true", help="Also run the paid end-to-end answer.")
        parser.add_argument("--max-requests", type=int, default=16, help="Paid request ceiling for this run.")
        parser.add_argument("--max-seconds", type=int, default=300, help="Wall-clock ceiling for paid work.")
        parser.add_argument("--json", action="store_true", help="Also print the full report as JSON.")
        parser.add_argument("--skip-exact-scan", action="store_true",
                            help="Skip the exact-scan recall check; it reads the whole vector table.")
        parser.add_argument("--include-brand", action="store_true",
                            help="Include brand-name tables in the vector comparison (off by default).")

    def handle(self, *args, **options):
        if options["check_config"]:
            report = {"question": "", "runtime": {}, "config": {}, "budget": {}}
            self._runtime(report)
            issues = self._config_issues()
            report["config"] = {"issues": issues, "ok": not issues}
            self._config_section(issues)
            self._finish(report, options)
            if issues:
                raise CommandError("CONFIG_MISMATCH")
            return
        question = options["question"].strip()
        if not 3 <= len(question) <= 1500:
            raise CommandError("INVALID_QUESTION")
        if not 1 <= options["repeat"] <= 5:
            raise CommandError("INVALID_REPEAT")
        if not 1 <= options["max_requests"] <= 40 or not 5 <= options["max_seconds"] <= 600:
            raise CommandError("INVALID_BUDGET")
        report = {"question": question, "runtime": {}, "generation": {}, "embedding": {},
                  "vector": {}, "searches": [], "answer": None, "budget": {}}
        request = SimpleNamespace(user=SimpleNamespace(pk=f"diagnostic-{uuid4()}",
                                                      is_staff=True, is_authenticated=True))
        self._runtime(report)
        try:
            retriever = HybridRetriever(request, generation=self._generation(options["generation"]))
        except Exception as exc:
            code = getattr(exc, "code", None) or type(exc).__name__
            self._section("GENERATION")
            self.stdout.write(f"  index not usable: {code}")
            if isinstance(exc, FileNotFoundError):
                self.stdout.write("  the reference source file is not readable on this host")
            self._finish(report, options)
            raise CommandError(code) from None
        generation = retriever.generation
        self._generation_report(report, generation)

        with provider.evaluation_budget(options["max_requests"], options["max_seconds"]) as budget:
            query, profile, arguments, retrieval_question = self._query(report, question, options)
            semantic_query = persian.clinical_query(query, persian.analyze(question), profile)
            value = self._embedding(report, question)
            self._vector(report, generation, value, options["audience"],
                         exact_scan=not options["skip_exact_scan"],
                         exclude_brand=not options["include_brand"])
            for number in range(1, options["repeat"] + 1):
                self._search(report, request, generation, question, number,
                             query, semantic_query, profile, arguments, retrieval_question)
            if options["full"]:
                self._answer(report, request, generation, question)
            report["budget"] = {"max_requests": budget["max_requests"], "used": budget["used"],
                                "max_seconds": options["max_seconds"], "exhausted": budget["exhausted"]}
        self._expect(report, options["expect"])
        self._summary(report)
        self._finish(report, options)

    # -- runtime -----------------------------------------------------------
    def _runtime(self, report):
        self._section("RUNTIME")
        cache_config = settings.CACHES["ai_lab"]
        cache = caches["ai_lab"]
        key = f"diagnostic-probe:{uuid4().hex}"
        try:
            started = time.perf_counter()
            cache.set(key, "1", 30)
            hit = cache.get(key)
            cache.delete(key)
            cache_ms = _ms(started)
            cache_ok = hit == "1"
        except Exception as exc:
            cache_ms, cache_ok = None, False
            report["runtime"]["cache_error"] = type(exc).__name__
        database_ms = {}
        for alias in dict.fromkeys([connections["default"].alias, indexing.alias()]):
            try:
                started = time.perf_counter()
                with connections[alias].cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
                database_ms[alias] = _ms(started)
            except Exception as exc:
                database_ms[alias] = type(exc).__name__
        values = {
            "environment": getattr(settings, "ENVIRONMENT", "?"),
            "search_engine": settings.AI_LAB_SEARCH_ENGINE,
            "tag_scoped_search": settings.AI_LAB_TAG_SCOPED_SEARCH,
            "local_lexical_pilot": settings.AI_LAB_LOCAL_LEXICAL_PILOT,
            "chat_model": settings.AI_LAB_MODEL,
            "chat_host": _host(settings.AI_LAB_BASE_URL),
            "chat_timeout_seconds": settings.AI_LAB_TIMEOUT_SECONDS,
            "reasoning_effort": settings.AI_LAB_REASONING_EFFORT if settings.AI_LAB_REASONING_EFFORT is not None
            else settings.AI_LAB_LUNA_REASONING_EFFORT,
            "embedding_backend": settings.AI_LAB_EMBEDDING_BACKEND,
            "embedding_model": settings.AI_LAB_EMBEDDING_MODEL,
            "embedding_dimensions": settings.AI_LAB_EMBEDDING_DIMENSIONS,
            "embedding_host": _host(settings.AI_LAB_EMBEDDING_BASE_URL),
            "embedding_remote_enabled": settings.AI_LAB_EMBEDDING_REMOTE_ENABLED,
            "embedding_timeout_seconds": settings.AI_LAB_EMBEDDING_TIMEOUT_SECONDS,
            "cache_backend": cache_config["BACKEND"].rsplit(".", 1)[-1],
            "cache_location_host": _host(str(cache_config.get("LOCATION", ""))),
            "cache_roundtrip_ms": cache_ms,
            "cache_ok": cache_ok,
            "database_ms": database_ms,
            "database_conn_max_age": settings.DATABASES["default"].get("CONN_MAX_AGE"),
            "top_k": settings.AI_LAB_HYBRID_TOP_K,
            "candidates": settings.AI_LAB_HYBRID_CANDIDATES,
            "min_similarity": settings.AI_LAB_HYBRID_MIN_SIMILARITY,
            "max_chunks_per_article": settings.AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE,
            "context_tokens": settings.AI_LAB_HYBRID_CONTEXT_TOKENS,
            "max_search_rounds": settings.AI_LAB_HYBRID_MAX_SEARCH_ROUNDS,
            "writer_max_tokens": settings.AI_LAB_WRITER_MAX_TOKENS,
            "shortlist_articles": settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES,
            "hierarchy_articles": getattr(settings, "AI_LAB_HIERARCHY_ARTICLES", 8),
            "hierarchy_min_title_score": getattr(settings, "AI_LAB_HIERARCHY_MIN_TITLE_SCORE", 50.0),
            "hierarchy_max_subtrees_per_article": getattr(settings, "AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE", 3),
            "hierarchy_max_total_subtrees": getattr(settings, "AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES", 24),
            "hierarchy_semantic_gate": getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_GATE", True),
            "hierarchy_min_semantic_score": getattr(settings, "AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE", 0.20),
            "hierarchy_semantic_ratio": getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_RATIO", 0.70),
            "hierarchy_semantic_candidates": getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_CANDIDATES", 64),
            "candidate_pool": getattr(settings, "AI_LAB_HYBRID_CANDIDATE_POOL", 80),
            "rerank_enabled": getattr(settings, "AI_LAB_RERANK_ENABLED", False),
            "rerank_candidates": getattr(settings, "AI_LAB_RERANK_CANDIDATES", 30),
            "rerank_top_k": getattr(settings, "AI_LAB_RERANK_TOP_K", 20),
            "verify_enabled": settings.AI_LAB_VERIFY_ENABLED,
            "verify_mode": settings.AI_LAB_VERIFY_MODE,
            "source_context_enabled": settings.AI_LAB_SOURCE_CONTEXT_ENABLED,
            "evidence_focus": settings.AI_LAB_HYBRID_EVIDENCE_FOCUS,
            "fast_path_enabled": getattr(settings, "AI_LAB_FAST_PATH_ENABLED", False),
            "fast_top_k": getattr(settings, "AI_LAB_FAST_TOP_K", 10),
            "fast_candidates": getattr(settings, "AI_LAB_FAST_CANDIDATES", 40),
            "fast_lexical_candidates": getattr(settings, "AI_LAB_FAST_LEXICAL_CANDIDATES", 50),
            "fast_lexical_timeout_ms": getattr(settings, "AI_LAB_FAST_LEXICAL_TIMEOUT_MS", 2500),
            "fast_widen_neighbors": getattr(settings, "AI_LAB_FAST_WIDEN_NEIGHBORS", 1),
            "fast_max_chunks": getattr(settings, "AI_LAB_FAST_MAX_CHUNKS", 24),
            "decompose_queries": getattr(settings, "AI_LAB_DECOMPOSE_QUERIES", False),
            "decompose_max_queries": getattr(settings, "AI_LAB_DECOMPOSE_MAX_QUERIES", 4),
            "quote_grounding": getattr(settings, "AI_LAB_QUOTE_GROUNDING", False),
            "rerank_mode": getattr(settings, "AI_LAB_RERANK_MODE", "off"),
            "rerank_conditional_min_score": getattr(settings, "AI_LAB_RERANK_CONDITIONAL_MIN_SCORE", 0.30),
            "dose_repair_enabled": getattr(settings, "AI_LAB_DOSE_REPAIR_ENABLED", False),
            "enrichment_mode": getattr(settings, "AI_LAB_ENRICHMENT_MODE", "legacy"),
        }
        if report["runtime"].get("cache_error"):
            values["cache_error"] = report["runtime"]["cache_error"]
        report["runtime"] = values
        for name, value in values.items():
            self.stdout.write(f"  {name} = {value}")
        if isinstance(cache_ms, float) and cache_ms > 50:
            self.stdout.write("  WARNING: cache round trip is slow; ranking/plan caches will not pay off.")
        if values["cache_backend"] not in {"RedisCache", "MemcachedCache"}:
            self.stdout.write("  WARNING: process-local cache; every worker and every command starts cold.")

    def _config_issues(self):
        """P2 expected environment values; nonzero legacy caps override the new path."""
        expected = [
            ("AI_LAB_HYBRID_TOP_K", settings.AI_LAB_HYBRID_TOP_K, 0,
             "legacy ordinal top-k cap must be disabled"),
            ("AI_LAB_HYBRID_CANDIDATES", settings.AI_LAB_HYBRID_CANDIDATES, 0,
             "legacy candidate cap must be disabled"),
            ("AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE", settings.AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE, 0,
             "artificial per-article chunk cap must be disabled"),
            ("AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES", settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES, 16,
             "article shortlist must be 16"),
            ("AI_LAB_HIERARCHY_ARTICLES", getattr(settings, "AI_LAB_HIERARCHY_ARTICLES", 8), 8,
             "Phase A: at most 8 condition-anchored articles enter the hierarchy"),
            ("AI_LAB_HIERARCHY_MIN_TITLE_SCORE",
             getattr(settings, "AI_LAB_HIERARCHY_MIN_TITLE_SCORE", 50.0), 50.0,
             "Phase A: article title score floor must be 50"),
            ("AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE",
             getattr(settings, "AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE", 3), 3,
             "Phase A: at most 3 sections per article"),
            ("AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES",
             getattr(settings, "AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES", 24), 24,
             "Phase A: at most 24 sections in total"),
            ("AI_LAB_HIERARCHY_SEMANTIC_GATE",
             getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_GATE", True), True,
             "semantic condition gate must be enabled"),
            ("AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE",
             getattr(settings, "AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE", 0.20), 0.20,
             "semantic floor must be 0.20"),
            ("AI_LAB_HIERARCHY_SEMANTIC_RATIO",
             getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_RATIO", 0.70), 0.70,
             "semantic relative ratio must be 0.70"),
            ("AI_LAB_HYBRID_MAX_SEARCH_ROUNDS", settings.AI_LAB_HYBRID_MAX_SEARCH_ROUNDS, 1,
             "search must end after one retrieval round by default"),
            ("AI_LAB_HYBRID_MIN_SIMILARITY", settings.AI_LAB_HYBRID_MIN_SIMILARITY, 0.25,
             "minimum cosine similarity must be 0.25"),
            ("AI_LAB_WRITER_MAX_TOKENS", settings.AI_LAB_WRITER_MAX_TOKENS, 4096,
             "writer answer budget must be 4096 tokens"),
        ]
        issues = []
        for name, value, wanted, reason in expected:
            if isinstance(wanted, float):
                ok = abs(float(value) - wanted) < 1e-9
            else:
                ok = int(value) == int(wanted)
            if not ok:
                issues.append({"name": name, "value": value, "expected": wanted, "reason": reason})
        return issues

    def _config_section(self, issues):
        self._section("P2 CONFIG CHECK")
        if not issues:
            self.stdout.write("  OK: all P2 environment settings match the expected values.")
            return
        for issue in issues:
            self.stdout.write(f"  MISMATCH {issue['name']}={issue['value']} (expected {issue['expected']}): "
                              f"{issue['reason']}")
        self.stdout.write("  Fix the server .env and redeploy/restart before measuring retrieval.")

    def _generation(self, identifier):
        if identifier:
            return RetrievalGeneration.objects.get(pk=identifier)
        stamp = reference_index.source_stamp()
        head = RetrievalHead.objects.filter(pk=stamp.identity).select_related("active").first()
        return head.active if head else None

    def _generation_report(self, report, generation):
        stamp = reference_index.source_stamp()
        active = reference_index.active_generation(stamp)
        profile_id = None
        try:
            profile_id = vectors._configuration(generation)["id"]
        except Exception:
            pass
        vector_rows = None
        if vectors.available():
            with connections[indexing.alias()].cursor() as cursor:
                cursor.execute(f"SELECT count(*) FROM {vectors.TABLE} WHERE generation_id=%s AND profile_id=%s",
                               [generation.pk, profile_id])
                vector_rows = cursor.fetchone()[0]
        values = {
            "generation": str(generation.pk),
            "status": generation.status,
            "scope": generation.scope,
            "catalog_ready": generation.catalog_ready,
            "embedding_ready": generation.embedding_ready,
            "embedding_profile": generation.embedding_profile.get("id") if generation.embedding_profile else None,
            "current_profile": profile_id,
            "source_revision_matches": generation.source_revision == stamp.revision,
            "active_generation_matches": str(active) == str(generation.pk),
            "chunks": SearchChunk.objects.filter(generation=generation).count(),
            "vectors": vector_rows,
            "pgvector_available": vectors.available(),
        }
        report["generation"] = values
        self._section("GENERATION")
        for name, value in values.items():
            self.stdout.write(f"  {name} = {value}")
        if values["embedding_profile"] and values["current_profile"] and values["embedding_profile"] != values["current_profile"]:
            self.stdout.write("  WARNING: stored vectors use a different profile id than the current embedding config.")

    # -- planned query -----------------------------------------------------
    def _query(self, report, question, options):
        """Return the query the app would really search with.

        The Persian question never reaches lexical search directly: the planner
        turns it into an English query and a profile.  Without that step a
        Persian question returns zero lexical chunks and a misleading report.
        """
        self._section("PLANNED QUERY")
        fallback = (question, None, {"lookup_kind": "topic", "audience": options["audience"],
                                     "intent": options["intent"], "keywords": []}, question)
        if options["query"]:
            self.stdout.write(f"  supplied query = {options['query']}")
            return options["query"], None, {**fallback[2], "keywords": []}, options["query"]
        if not settings.AI_LAB_TAG_SCOPED_SEARCH:
            self.stdout.write("  scoped planner is disabled; using the raw question")
            return fallback
        try:
            query, profile, arguments, retrieval_question = self._plan(question)
        except Exception as exc:
            code = getattr(exc, "code", None) or type(exc).__name__
            report["plan"] = {"error": code}
            self.stdout.write(f"  planning FAILED: {code}; falling back to the raw question")
            return fallback
        report["plan"] = {"query": query, "profile": profile, "arguments": arguments,
                          "retrieval_question": retrieval_question}
        self.stdout.write(f"  query = {query}")
        self.stdout.write(f"  retrieval_question = {retrieval_question}")
        self.stdout.write(f"  arguments = {arguments}")
        self.stdout.write(f"  profile kind={profile.get('kind')} objectives={profile.get('objectives')}")
        if not any(character.isascii() for character in query):
            self.stdout.write("  WARNING: the query has no ASCII terms; lexical search will be empty.")
        return query, profile, arguments, retrieval_question

    def _plan(self, question):
        """Mirror hybrid_agent.answer_hybrid's planning step, without caching."""
        from apps.ai_lab import lexical, monographs, persian, question_profile
        from apps.ai_lab.hybrid_agent import AGENT_PROMPT
        from apps.ai_lab.streaming import stream_chat

        history = []
        analysis = persian.analyze(question)
        tool = {**hybrid_agent.SEARCH_TOOL, "function": {**hybrid_agent.SEARCH_TOOL["function"], "parameters": {
            **hybrid_agent.SEARCH_TOOL["function"]["parameters"], "required": ["query", "question_profile"]}}}
        with telemetry.operation("planning"):
            plan, _ = stream_chat([{"role": "system", "content": AGENT_PROMPT},
                                   {"role": "user", "content": json.dumps({
                                       "question": question, "history": history,
                                       "recognized_entities": analysis.get("subjects", []),
                                       "lexicon_query": analysis.get("query", "")}, ensure_ascii=False)}],
                                  tools=[tool], tool_choice={"type": "function", "function": {"name": "search_references"}},
                                  max_tokens=1200)
        calls = plan.get("tool_calls") or []
        if len(calls) != 1:
            raise provider.ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
        arguments = hybrid_agent._arguments(calls[0])
        profile = arguments.pop("question_profile", None)
        if profile is None:
            raise provider.ProviderError("INVALID_SEARCH_TOOL_ARGUMENTS")
        profile = question_profile.for_question(profile, question)
        arguments.pop("retain_source_ids", None)
        query = persian.augment(query_text(arguments.pop("query")), analysis, question)
        name = monographs.bare_name(question)
        if name and not history:
            query, profile = name, monographs.general_profile(name)
            arguments.update(lookup_kind="drug", audience="general", keywords=[])
        elif name and profile["kind"] == "drug_question":
            query, profile = name, {**profile, "medications": [name]}
            arguments["lookup_kind"] = "drug"
        profile = persian.normalize_profile(profile)
        for qualifier in profile["constraints"]:
            phrase = query_text(qualifier)
            if (phrase and not lexical.scope_words(phrase) <= lexical.scope_words(query)
                    and len(query) + len(phrase) + 1 <= 240):
                query = f"{query} {phrase}"
        intent = arguments["intent"] = profile["objectives"][0]
        if (set(profile["objectives"]) & {"emergency_care", "diagnosis", "differential"}
                or profile["kind"] in {"drug_disease", "drug_interaction", "comparison"}
                or (intent in {"treatment", "drug_therapy"} and profile["kind"] == "disease_question")):
            arguments["lookup_kind"] = "topic"
        arguments["keywords"] = list(dict.fromkeys([
            *arguments.get("keywords", []), *persian.entity_terms(question, profile, analysis)]))[:8]
        retrieval_question = persian.retrieval_question(question, analysis)
        return query, profile, arguments, retrieval_question

    # -- embedding and vector ---------------------------------------------
    def _embedding(self, report, question):
        self._section("QUERY EMBEDDING (one paid request)")
        try:
            profile = embeddings.profile()
            started = time.perf_counter()
            rows, details = embeddings.embed_query(question)
            elapsed = _ms(started)
            value = embeddings.validate_vector(rows[0], profile["dimensions"])
            norm = sum(number * number for number in value) ** .5
            report["embedding"] = {"model": profile.get("model"), "dimensions": profile.get("dimensions"),
                                   "profile_id": profile.get("id"), "ms": elapsed,
                                   "provider_requests": details.get("provider_requests"),
                                   "usage": details.get("usage"), "l2_norm": round(norm, 6)}
            self.stdout.write(f"  ok in {elapsed} ms; model={profile.get('model')}; "
                              f"dimensions={profile.get('dimensions')}; l2_norm={norm:.6f}")
            if abs(norm - 1) > 1e-3:
                self.stdout.write("  WARNING: vector is not unit length after normalization.")
            return value
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            report["embedding"] = {"error": code}
            self.stdout.write(f"  FAILED: {code}")
            return None

    def _vector(self, report, generation, value, audience, *, exact_scan=True, exclude_brand=False):
        self._section("VECTOR SEARCH (HNSW vs exact scan)")
        if value is None:
            self.stdout.write("  skipped: query embedding failed")
            return
        if not generation.embedding_ready:
            self.stdout.write("  skipped: HYBRID_EMBEDDINGS_NOT_READY")
            report["vector"] = {"error": "HYBRID_EMBEDDINGS_NOT_READY"}
            return
        try:
            configuration = vectors._configuration(generation)
            raw_limit = int(settings.AI_LAB_HYBRID_CANDIDATES or 0)
            limit = min(20, raw_limit) if raw_limit > 0 else 20
            excluded = "adult" if audience == "pediatric" else "pediatric" if audience == "adult" else ""
            started = time.perf_counter()
            indexed = vectors.search(generation, value, limit * 5 if exclude_brand else limit, audience=audience)
            if exclude_brand:
                indexed = self._without_brand(indexed, limit)
            hnsw_ms = _ms(started)
            with connections[indexing.alias()].cursor() as cursor:
                cursor.execute(f"SELECT vector_dims(embedding) AS d, count(*) FROM {vectors.TABLE} "
                               "WHERE generation_id=%s AND profile_id=%s GROUP BY 1 ORDER BY 2 DESC",
                               [generation.pk, configuration["id"]])
                dimensions = [{"dimensions": row[0], "vectors": row[1]} for row in cursor.fetchall()]
                cursor.execute("SELECT c.relname, i.indisvalid FROM pg_class c JOIN pg_index i ON i.indexrelid=c.oid "
                               "JOIN pg_namespace n ON n.oid=c.relnamespace "
                               "WHERE c.relname LIKE 'hybrid_hnsw_%' AND n.nspname=current_schema()")
                indexes = [{"name": row[0], "valid": row[1]} for row in cursor.fetchall()]
            report["vector"] = {"hnsw_ms": hnsw_ms, "limit": limit, "hnsw_count": len(indexed),
                                "brand_excluded": exclude_brand,
                                "dimensions": dimensions, "indexes": indexes,
                                "hnsw_top": self._describe(indexed, 10)}
            self.stdout.write(f"  HNSW {hnsw_ms} ms -> {len(indexed)} ids")
            if exclude_brand:
                self.stdout.write("  brand-name tables excluded from both lists")
            for row in dimensions:
                self.stdout.write(f"  stored vectors: {row['vectors']} of {row['dimensions']} dimensions")
            self.stdout.write(f"  index: {indexes}")
            for position, item in enumerate(report["vector"]["hnsw_top"][:5], 1):
                self.stdout.write(f"    vector #{position}: {item['title']} :: {item['heading']}")
            if not exact_scan:
                self.stdout.write("  exact-scan recall check skipped")
                return
            self.stdout.write("  running exact scan for comparison (reads the whole vector table) ...")
            started = time.perf_counter()
            exact_rows = self._exact_scan(generation, configuration, value, limit, excluded, exclude_brand)
            exact_ms = _ms(started)
            exact = [row[0] for row in exact_rows]
            recall = len(set(indexed) & set(exact)) / max(1, len(exact))
            distances = self._distances(generation, configuration, value, indexed)
            hnsw_worst = max(distances.values()) if distances else None
            exact_worst = max(distance for _, distance in exact_rows) if exact_rows else None
            gap = (hnsw_worst - exact_worst) if None not in (hnsw_worst, exact_worst) else None
            best_kept = bool(exact) and exact[0] in set(indexed)
            report["vector"].update({
                "exact_ms": exact_ms, "exact_count": len(exact), "recall_at_limit": round(recall, 3),
                "exact_best_in_hnsw": best_kept, "hnsw_worst_distance": hnsw_worst,
                "exact_worst_distance": exact_worst, "distance_gap": gap,
                "exact_top": self._describe(exact, 10)})
            self.stdout.write(f"  exact scan {exact_ms} ms -> {len(exact)} ids; recall@{limit}={recall:.0%}; "
                              f"exact best present in HNSW={best_kept}")
            self.stdout.write(f"  distance: HNSW worst={hnsw_worst}; exact worst={exact_worst}; "
                              f"gap={gap}")
            self.stdout.write("  exact top:")
            for position, item in enumerate(report["vector"]["exact_top"][:5], 1):
                self.stdout.write(f"    exact #{position}: {item['title']} :: {item['heading']}")
            if recall < .9:
                self.stdout.write("  WARNING: HNSW recall is below 90%; vector candidates miss true neighbours. "
                                  "Check ef_search, the index build, and near-duplicate chunks.")
            elif not best_kept:
                self.stdout.write("  WARNING: the best exact neighbour is outside the HNSW result.")
        except Exception as exc:
            code = getattr(exc, "code", type(exc).__name__)
            report["vector"] = {"error": code}
            self.stdout.write(f"  FAILED: {code}")

    def _exact_scan(self, generation, configuration, value, limit, excluded, exclude_brand=False):
        dimensions = configuration["dimensions"]
        clause, parameters = "", [json.dumps(value), generation.pk, configuration["id"], excluded]
        if exclude_brand:
            clause = " AND c.heading !~* %s AND c.heading_path::text !~* %s"
            parameters.extend([BRAND_DB_PATTERN, BRAND_DB_PATTERN])
        parameters.append(limit)
        with transaction.atomic(using=indexing.alias()):
            with connections[indexing.alias()].cursor() as cursor:
                cursor.execute("SET LOCAL enable_indexscan = off")
                cursor.execute("SET LOCAL enable_bitmapscan = off")
                cursor.execute(
                    f"SELECT v.chunk_id, v.embedding::vector({dimensions}) <=> %s::vector({dimensions}) AS distance "
                    f"FROM {vectors.TABLE} v "
                    "JOIN ai_retrieval_searchchunk c ON c.id=v.chunk_id "
                    "WHERE v.generation_id=%s AND v.profile_id=%s AND c.audience<>%s"
                    f"{clause} ORDER BY distance LIMIT %s", parameters)
                return [(row[0], float(row[1])) for row in cursor.fetchall()]

    def _without_brand(self, identifiers, limit):
        rows = {row.pk: row for row in SearchChunk.objects.filter(pk__in=list(identifiers))}
        kept = []
        for identifier in identifiers:
            row = rows.get(identifier)
            if row is None:
                continue
            if brand_section(row.heading, row.heading_path):
                continue
            kept.append(identifier)
            if len(kept) >= limit:
                break
        return kept

    def _distances(self, generation, configuration, value, identifiers):
        dimensions = configuration["dimensions"]
        if not identifiers:
            return {}
        with connections[indexing.alias()].cursor() as cursor:
            cursor.execute(
                f"SELECT chunk_id, embedding::vector({dimensions}) <=> %s::vector({dimensions}) AS distance "
                f"FROM {vectors.TABLE} WHERE generation_id=%s AND profile_id=%s AND chunk_id = ANY(%s)",
                [json.dumps(value), generation.pk, configuration["id"], list(identifiers)])
            return {row[0]: float(row[1]) for row in cursor.fetchall()}

    # -- one real search ---------------------------------------------------
    def _search(self, report, request, generation, question, number,
                query, semantic_query, profile, arguments, retrieval_question):
        self._section(f"SEARCH RUN {number}")
        retriever = HybridRetriever(request, generation=generation)
        captured = {}
        lexical_ids = retriever.lexical_ids
        semantic_ids = retriever.semantic_ids

        def lexical(*args, **kwargs):
            ids, curated = lexical_ids(*args, **kwargs)
            captured["lexical"], captured["curated"] = list(ids), list(curated)
            return ids, curated

        def semantic(*args, **kwargs):
            ids, metadata = semantic_ids(*args, **kwargs)
            captured["semantic"], captured["semantic_meta"] = list(ids), metadata
            return ids, metadata

        retriever.lexical_ids, retriever.semantic_ids = lexical, semantic
        trace = telemetry.Trace()
        started = time.perf_counter()
        try:
            with trace.activate():
                passages, audit = retriever.search(
                    query, question=retrieval_question, question_profile=profile,
                    semantic_query=semantic_query, **arguments)
            wall = _ms(started)
        except Exception as exc:
            code = getattr(exc, "code", None) or type(exc).__name__
            trace.finish("failed")
            snapshot = trace.snapshot()
            report["searches"].append({"run": number, "error": code, "wall_ms": _ms(started),
                                       "detail": str(exc)[:300], "operations": snapshot["operations"],
                                       "lexical": self._describe(captured.get("lexical", []), 8),
                                       "semantic": self._describe(captured.get("semantic", []), 8)})
            self.stdout.write(f"  FAILED: {code} {str(exc)[:200]}")
            for name, stats in sorted(snapshot["operations"].items(), key=lambda item: -item[1]["elapsed_ms"]):
                self.stdout.write(f"    stage {name:<18} {stats['elapsed_ms']:>9.1f} ms  x{stats['count']}"
                                  f"{'  FAILED' if stats['failed'] else ''}")
            self.stdout.write(f"  lexical={len(captured.get('lexical', []))} "
                              f"vector={len(captured.get('semantic', []))} "
                              f"tagged={len(captured.get('curated', []))}")
            return
        trace.finish("complete")
        operations = trace.snapshot()["operations"]
        row = {"run": number, "wall_ms": wall, "audit": audit, "operations": operations,
               "lexical": self._describe(captured.get("lexical", []), 8),
               "semantic": self._describe(captured.get("semantic", []), 8),
               "curated": self._describe(captured.get("curated", []), 8),
               "semantic_meta": captured.get("semantic_meta"),
               "selected": [{"article_id": p.article_id, "title": p.title, "heading": p.section,
                             "path": list(p.heading_path), "tokens": token_count(p.text)} for p in passages],
               "titles": list(dict.fromkeys(p.title for p in passages))}
        report["searches"].append(row)
        self.stdout.write(f"  wall {wall} ms; engine={audit.get('engine')}; degraded={audit.get('degraded')}; "
                          f"lexical={audit.get('lexical_candidates')} vector={audit.get('semantic_candidates')} "
                          f"tagged={audit.get('tagging_candidates')} -> chunks={audit.get('selected_chunks')} "
                          f"passages={audit.get('selected_passages')} tokens={audit.get('context_tokens')}")
        self.stdout.write(f"  embedding={audit.get('embedding')}; spell={audit.get('spell_correction')!r}; "
                          f"score_mode={audit.get('score_mode')}")
        scope = audit.get("scope") or {}
        if scope:
            self.stdout.write(f"  scope roots={scope.get('roots')} fallback={scope.get('initial_fallback')} "
                              f"rebound={scope.get('rebound')} reason={scope.get('rebind_reason')!r}")
        hierarchy = audit.get("hierarchy") or {}
        selected_hierarchy = hierarchy.get("selected") or []
        self.stdout.write(f"  hierarchy enabled={hierarchy.get('enabled')} articles={hierarchy.get('articles')} "
                          f"subtrees={hierarchy.get('subtrees')} sections={hierarchy.get('subtree_sections')} "
                          f"paragraphs={hierarchy.get('paragraphs')}")
        for item in selected_hierarchy:
            self.stdout.write(f"    hierarchy: {item.get('article_id')} {item.get('title')} :: "
                              f"{' > '.join(item.get('path') or ([] if not item.get('section') else [item['section']]))} "
                              f"(sections={item.get('subtree_sections')}, score={item.get('score')})")
        focus = audit.get("evidence_focus") or {}
        self.stdout.write(f"  evidence focus enabled={focus.get('enabled')} mode={focus.get('mode')} "
                          f"per_article={focus.get('per_article_threshold')} "
                          f"threshold={focus.get('similarity_threshold')} "
                          f"passages={focus.get('selected_passages')}/{focus.get('input_passages')}")
        for name, stats in sorted(operations.items(), key=lambda item: -item[1]["elapsed_ms"]):
            self.stdout.write(f"    stage {name:<18} {stats['elapsed_ms']:>9.1f} ms  x{stats['count']}"
                              f"{'  FAILED' if stats['failed'] else ''}")
        self.stdout.write("  lexical top:")
        for item in row["lexical"]:
            self.stdout.write(f"    {item['title']} :: {item['heading']}")
        self.stdout.write("  vector top:")
        for item in row["semantic"]:
            self.stdout.write(f"    {item['title']} :: {item['heading']}")
        if not captured:
            self.stdout.write("  ranking cache hit: lexical and vector search were not called on this run")
        self.stdout.write("  titles sent to the writer:")
        for title in row["titles"]:
            self.stdout.write(f"    {title}")

    # -- end to end --------------------------------------------------------
    def _answer(self, report, request, generation, question):
        self._section("END-TO-END ANSWER (paid)")
        # A fresh user id keeps the ranking and plan caches cold, so the run
        # measures the latency a first-time question really has.
        request = SimpleNamespace(user=SimpleNamespace(pk=f"diagnostic-{uuid4()}",
                                                      is_staff=True, is_authenticated=True))
        retriever = HybridRetriever(request, generation=generation)
        trace = telemetry.Trace()
        titles, answer_chars = {}, 0

        def observe(event):
            if event.get("type") == "titles":
                for article in event.get("articles", []):
                    titles[article.get("id")] = article.get("title")

        def on_event(event):
            nonlocal answer_chars
            if event.get("type") == "answer_delta":
                answer_chars += len(event.get("text") or "")

        started = time.perf_counter()
        result, error = None, None
        with trace.activate():
            try:
                result = hybrid_agent.answer_hybrid(question, [], request, retriever=retriever,
                                                    observe=observe, on_event=on_event)
                complete = bool(result.get("parts")) and all(
                    part.get("status") == "answered" and part.get("items") for part in result["parts"])
                trace.finish("complete", answer_complete=complete)
            except Exception as exc:
                error = getattr(exc, "code", None) or type(exc).__name__
                trace.finish("failed")
        snapshot = trace.snapshot()
        report["answer"] = {"wall_ms": _ms(started), "error": error, "metrics": snapshot,
                            "titles": titles, "answer_chars": answer_chars, "parts": []}
        if result is not None:
            for part in result.get("parts", []):
                report["answer"]["parts"].append({
                    "status": part.get("status"), "coverage": part.get("coverage"),
                    "clarification_fa": part.get("clarification_fa"), "items": len(part.get("items") or []),
                    "overview_chars": len(part.get("overview_fa") or ""),
                    "answer_fa": part.get("overview_fa") or "",
                    "items_detail": [{"title": item.get("title"), "section": item.get("section"),
                                      "summary_fa": item.get("summary_fa"),
                                      "quote": (item.get("quote") or "")[:400]}
                                     for item in (part.get("items") or [])],
                    "queries": part.get("queries"),
                    "searches": [{key: audit.get(key) for key in
                                  ("engine", "lexical_candidates", "semantic_candidates", "tagging_candidates",
                                   "selected_chunks", "selected_passages", "context_tokens", "degraded",
                                   "embedding", "score_mode", "scope", "hierarchy", "evidence_focus",
                                   "source_context", "section_expansion", "regimen_supplement_chunks",
                                   "selected_media")}
                                 for audit in (part.get("retrieval") or {}).get("searches", [])]})
        self.stdout.write(f"  wall {report['answer']['wall_ms']} ms; outcome={snapshot['outcome']}; error={error}")
        self.stdout.write(f"  provider requests={snapshot['provider_requests']}; "
                          f"provider time={snapshot['provider_elapsed_ms']} ms; tokens={snapshot['known_usage']}")
        for name in ("first_titles_ms", "first_source_ms", "first_answer_delta_ms", "final_answer_ms"):
            self.stdout.write(f"  {name} = {snapshot.get(name)}")
        for name, stats in sorted(snapshot["operations"].items(), key=lambda item: -item[1]["elapsed_ms"]):
            self.stdout.write(f"    stage {name:<18} {stats['elapsed_ms']:>9.1f} ms  x{stats['count']}")
        for attempt in snapshot.get("attempts", []):
            self.stdout.write(f"    model call stage={attempt.get('stage')} status={attempt.get('status')} "
                              f"elapsed={attempt.get('elapsed_ms')} ms usage={attempt.get('usage')}")
        self.stdout.write(f"  titles announced: {list(titles.values())}")
        for part in report["answer"]["parts"]:
            self.stdout.write(f"  part status={part['status']} items={part['items']} coverage={part['coverage']}")
            self.stdout.write(f"    clarification: {part['clarification_fa']}")
            self.stdout.write(f"    queries: {part['queries']}")

    # -- checks and summary ------------------------------------------------
    def _expect(self, report, needle):
        if not needle:
            return
        self._section("EXPECTED ARTICLE")
        needle = needle.lower()
        for row in report["searches"]:
            lexical = any(needle in item["title"].lower() for item in row.get("lexical", []))
            vector = any(needle in item["title"].lower() for item in row.get("semantic", []))
            titles = any(needle in title.lower() for title in row.get("titles", []))
            vector_rank = next((position for position, item in enumerate(row.get("semantic", []), 1)
                                if needle in item["title"].lower()), None)
            row["expect"] = {"lexical": lexical, "vector": vector, "vector_rank": vector_rank, "writer": titles}
            self.stdout.write(f"  run {row['run']}: lexical={lexical} vector={vector} "
                              f"vector_rank={vector_rank} writer={titles}")
        if report.get("answer"):
            titles = list(report["answer"]["titles"].values())
            self.stdout.write(f"  answer announced: {any(needle in (title or '').lower() for title in titles)}")

    def _summary(self, report):
        self._section("BOTTLENECKS")
        for row in report["searches"]:
            if "operations" not in row:
                continue
            self.stdout.write(f"  run {row['run']} wall {row['wall_ms']} ms:")
            for name, stats in sorted(row["operations"].items(), key=lambda item: -item[1]["elapsed_ms"])[:6]:
                self.stdout.write(f"    {name:<18} {stats['elapsed_ms']:>9.1f} ms")
        if report.get("answer") and report["answer"].get("metrics"):
            metrics = report["answer"]["metrics"]
            self.stdout.write(f"  answer wall {report['answer']['wall_ms']} ms; "
                              f"provider {metrics['provider_elapsed_ms']} ms of "
                              f"{report['answer']['wall_ms']} ms")
        if report.get("budget"):
            self.stdout.write(f"  paid requests used: {report['budget']['used']}/{report['budget']['max_requests']}")

    def _finish(self, report, options):
        if options["json"]:
            self.stdout.write(json.dumps(report, ensure_ascii=False, default=str, indent=2))

    # -- helpers -----------------------------------------------------------
    def _describe(self, identifiers, limit):
        identifiers = list(identifiers)[:max(1, limit)]
        rows = {row.pk: row for row in SearchChunk.objects.filter(pk__in=identifiers)}
        described = []
        for identifier in identifiers:
            row = rows.get(identifier)
            if row is None:
                continue
            path = " > ".join(row.heading_path) if row.heading_path else row.heading
            described.append({"title": row.title, "heading": path, "source_id": row.source_id,
                              "audience": row.audience, "tokens": row.token_count})
        return described

    def _section(self, name):
        self.stdout.write("")
        self.stdout.write(f"== {name} ==")
