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
    try:
        from . import persian
        if persian.lexicon() is None:
            logger.warning("ai_lexicon_warmup_unavailable")
            return False
    except Exception:
        # A missing catalog must not fail worker startup.
        logger.warning("ai_lexicon_warmup_failed")
        return False
    logger.info("ai_lexicon_warmup_complete elapsed_ms=%s", round((time.monotonic() - started) * 1000))
    return True


def warm_lexicon_in_background():
    threading.Thread(target=warm_lexicon, name="ai-lexicon-warmup", daemon=True).start()


def warm_worker():
    """Build every per-process cache a Celery search child needs.

    The web workers warm at startup, so a search measured in a shell that
    already loaded them looked 10-20s faster than the same search from the
    app: the search worker built the UpToDate title index and the Persian
    lexicon inside the first task of every child.  Do it before the child
    takes work, then release the connections this used.
    """
    if not settings.AI_LAB_ENABLED:
        return False
    started = time.monotonic()
    warmed = warm_lexicon()
    try:
        if utd.is_available():
            utd.warm_search_caches()
    except Exception:
        logger.warning("ai_lab_worker_search_warmup_failed")
    finally:
        # A warm-up must not leave a Postgres or MySQL socket pinned in a
        # child that is about to serve tasks.
        from django.db import connections
        connections.close_all()
    logger.info("ai_lab_worker_warmup_complete elapsed_ms=%s lexicon=%s",
                round((time.monotonic() - started) * 1000), warmed)
    return warmed


def warm_search():
    if not settings.AI_LAB_ENABLED or not settings.AI_LAB_PREWARM_ENABLED:
        warm_lexicon()
        return False
    started = time.monotonic()
    try:
        if not utd.is_available():
            logger.warning("ai_lab_search_warmup_unavailable")
            warm_lexicon()
            return False
        # This loads the shared title/catalog/tagging caches, not an LLM answer.
        utd.search_page("nocturnal enuresis", limit=30, offset=0, section="")
        warm_lexicon()
    except Exception:
        # The reference may be temporarily unavailable. Never log connection secrets.
        logger.warning("ai_lab_search_warmup_failed")
        return False
    logger.info("ai_lab_search_warmup_complete elapsed_ms=%s", round((time.monotonic() - started) * 1000))
    return True
