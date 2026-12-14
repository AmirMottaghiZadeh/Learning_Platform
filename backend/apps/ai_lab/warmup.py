"""Prepare the canonical search inside the process that will serve requests."""
import logging
import threading
import time

from django.conf import settings

from apps.uptodate import services as utd

logger = logging.getLogger(__name__)


def warm_lexicon():
    """Build the pure-Python Persian lexicon once per worker, never per question."""
    if not settings.AI_LAB_ENABLED:
        return False
    started = time.monotonic()
    cache_dir, pickles = "", []
    try:
        from . import persian
        if persian.lexicon() is None:
            logger.warning("ai_lexicon_warmup_unavailable")
            return False
        cache_dir = persian._cache_directory()
        pickles = sorted(path.name for path in cache_dir.glob("persian-lexicon-*.pickle"))
    except Exception:
        # A missing catalog must not fail worker startup.
        logger.warning("ai_lexicon_warmup_failed")
        return False
    logger.info("ai_lexicon_warmup_complete elapsed_ms=%s cache_dir=%s pickles=%s",
                round((time.monotonic() - started) * 1000), cache_dir, pickles)
    return True


def warm_lexicon_in_background():
    threading.Thread(target=warm_lexicon, name="ai-lexicon-warmup", daemon=True).start()


def warm_worker():
    """Build the search caches once, in the worker parent, before the fork.

    Warming in every child multiplied a ~111MB lexicon by the worker's
    concurrency and killed the container.  The caller runs this from the
    Celery ``worker_init`` signal, which fires before the pool is created, so
    the children inherit one built copy instead of rebuilding it.
    """
    if not settings.AI_LAB_ENABLED:
        return False
    started = time.monotonic()
    warmed = False
    try:
        warmed = warm_lexicon()
        if utd.is_available():
            utd.warm_search_caches()
    except Exception:
        logger.warning("ai_lab_worker_search_warmup_failed")
    finally:
        # Never leave a Postgres or MySQL socket open in a parent whose
        # children would inherit it.
        try:
            utd.close_all()
        except Exception:
            pass
        try:
            from django.db import connections
            connections.close_all()
        except Exception:
            pass
    logger.info("ai_lab_worker_warmup_complete elapsed_ms=%s lexicon=%s",
                round((time.monotonic() - started) * 1000), warmed)
    return warmed


def warm_search(*, lexicon=True):
    if not settings.AI_LAB_ENABLED or not settings.AI_LAB_PREWARM_ENABLED:
        if lexicon:
            warm_lexicon()
        return False
    started = time.monotonic()
    try:
        if not utd.is_available():
            logger.warning("ai_lab_search_warmup_unavailable")
            if lexicon:
                warm_lexicon()
            return False
        # This loads the shared title/catalog/tagging caches, not an LLM answer.
        utd.search_page("nocturnal enuresis", limit=30, offset=0, section="")
        if lexicon:
            warm_lexicon()
    except Exception:
        # The reference may be temporarily unavailable. Never log connection secrets.
        logger.warning("ai_lab_search_warmup_failed")
        return False
    logger.info("ai_lab_search_warmup_complete elapsed_ms=%s", round((time.monotonic() - started) * 1000))
    return True
