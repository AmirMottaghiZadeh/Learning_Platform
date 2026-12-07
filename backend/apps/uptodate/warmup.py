"""Build the UpToDate search caches inside each process that serves requests.

Both cache sets are per-process; the `warm_uptodate_search` command in the
container entrypoint only warms its own short-lived process. Every web worker
therefore had to build them on the first UpToDate search it served, and with
several workers a reader kept landing on a cold one. Called from the ASGI
factory and the gunicorn worker hook, in a daemon thread so a slow disk can
never fail or block the worker's startup.
"""
import logging
import threading

from . import services

logger = logging.getLogger(__name__)


def warm():
    try:
        if services.warm_search_caches():
            logger.info("uptodate_search_warmup_complete")
    except Exception:
        # The snapshot may be temporarily unavailable; never log its secrets.
        logger.warning("uptodate_search_warmup_failed")


def warm_in_background():
    threading.Thread(target=warm, name="uptodate-search-warmup", daemon=True).start()
