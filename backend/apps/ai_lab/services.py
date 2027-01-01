"""Selected model -> normal UpToDate tagged search -> original paragraph citations."""
import time

from django.conf import settings

from .provider import MODEL_ALIASES, ProviderError, check_deadline, deadline, request_budget
from . import telemetry
from . import response_cache
from . import loadtest
from .reference_index import request_snapshot
def provider_request_limit():
    """The per-search provider-call ceiling."""
    return settings.AI_LAB_MAX_PROVIDER_REQUESTS


def search_deadline():
    """Wall-clock ceiling for one search; zero keeps the old unlimited behavior.

    An outer deadline (a benchmark or an enclosing job) is never extended.
    """
    seconds = settings.AI_LAB_TOTAL_TIMEOUT_SECONDS
    current = deadline.get()
    configured = time.monotonic() + seconds if seconds > 0 else None
    if current is None:
        return configured
    return current if configured is None else min(current, configured)


def answer(question, model, selected_sources, history, request, progress=lambda _: None, publish=lambda _: None, observe=lambda _: None, *, trace=None, on_event=lambda _:None, check_cancelled=lambda:None, scope_article_id=None):
    if model not in MODEL_ALIASES:
        raise ProviderError("MODEL_NOT_SUPPORTED")
    if selected_sources != ["uptodate"]:
        raise ProviderError("SOURCE_NOT_SUPPORTED")
    trace = trace or telemetry.current_trace() or telemetry.Trace()
    def traced_observe(event):
        if event.get("type") == "titles" and event.get("articles"):
            telemetry.mark("first_titles_ms")
        if event.get("type") == "sections" and event.get("sections"):
            telemetry.mark("first_sections_ms")
        observe(event)
    def traced_publish(event):
        publish(event)
        if any(c.get("verification")!="retrieved" for c in event.get("citations",[])):
            telemetry.mark("first_citation_ms")
        elif event.get("citations"):
            telemetry.mark("first_source_ms")
    from . import resource_lookup
    from apps.ai_retrieval import media

    with loadtest.fake_for(request), trace.activate(), request_snapshot(), request_budget(limit=provider_request_limit()):
        token = deadline.set(search_deadline())
        try:
            check_cancelled()
            check_deadline()
            resource_part = None
            resource_stages = []
            clinical_question = question
            # Article-scoped search answers only from the article's topic set:
            # no global guideline/calculator discovery is started for it.
            resource_candidate = None if scope_article_id else resource_lookup.candidate(question)
            if resource_candidate:
                from apps.billing.enforcement import require_feature
                require_feature(request, "uptodate")
                progress("planning")
                specs, clinical = resource_lookup.plan(question, history, model, resource_stages)
                if specs:
                    progress("retrieving")
                    resource_part = resource_lookup.find(question, specs, request, model, resource_stages, check_cancelled)
                    clinical_question = clinical
                    check_cancelled()
                    for item in resource_part["items"] if not clinical else ():
                        traced_publish({"part_index": 0, "question_fa": question, "article_id": item["target"]["params"]["id"],
                                        "citations": [item]})

            if resource_part and not clinical_question:
                result = {"model": model, "pipeline": "reference-discovery", "parts": [resource_part], "warnings": [], "stages": []}
            else:
                fake = loadtest.active()
                if fake:
                    # A canned answer must never be stored for replay; the
                    # cache is per account, but the test account would then
                    # skip the work the test is measuring.
                    lookup = result = None
                else:
                    with telemetry.operation("cache_lookup"):
                        lookup = response_cache.prepare(clinical_question, model, selected_sources, history, request,
                                                        scope_article_id=scope_article_id)
                        result = response_cache.load(lookup, request)
                if result is not None:
                    response_cache.replay(result, progress, traced_publish, traced_observe)
                else:
                    with media.original_lookup(not resource_candidate or media.reading_requested(clinical_question)):
                        if settings.AI_LAB_SEARCH_ENGINE != "hybrid":
                            raise ProviderError("INVALID_SEARCH_ENGINE")
                        from .hybrid_agent import answer_hybrid
                        result = answer_hybrid(clinical_question, history, request, progress=progress, publish=traced_publish,
                            observe=traced_observe, on_event=on_event, check_cancelled=check_cancelled,
                            scope_article_id=scope_article_id)
                    check_deadline()
                    if not any(part.get("items") for part in result.get("parts", [])) and not scope_article_id:
                        from . import lexicomp_fallback
                        try:
                            fallback = lexicomp_fallback.answer(clinical_question)
                        except Exception:
                            fallback = None
                        if fallback:
                            result["parts"].insert(0, fallback)
                            result.setdefault("warnings", []).append("lexicomp_fallback")
                    if not fake:
                        with telemetry.operation("cache_write"):
                            response_cache.store(lookup, result)
                if resource_part:
                    result["parts"].append(resource_part)
            result["stages"] = resource_stages + result["stages"]
            check_cancelled()
            check_deadline()
            result["elapsed_ms"] = round(trace.elapsed())
            complete = bool(result["parts"]) and all(part["status"] == "answered" and part["items"] for part in result["parts"])
            trace.finish("complete", answer_complete=complete)
            result["metrics"] = trace.snapshot()
            return result
        except Exception as exc:
            trace.finish("failed")
            exc.metrics = trace.snapshot()
            raise
        finally:
            deadline.reset(token)
