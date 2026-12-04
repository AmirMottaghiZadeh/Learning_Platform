"""Cheap request metrics.

Every request touches an in-process dict; a daemon thread folds those counts
into the cache once a minute. A cache round-trip per request would cost more
than the measurement is worth on this deployment, and the numbers only need to
be good enough to notice an outage.
"""

import logging
import threading
import time

from django.core.cache import cache


logger = logging.getLogger(__name__)

WINDOW_SECONDS = 60
BUCKET_EDGES_MS = (100, 250, 500, 1000, 2500, 5000)
KEY_TIMEOUT = 1800
KEY_PREFIX = "opsmetrics"


def _empty():
    return {"total": 0, "e4": 0, "e5": 0, "us": 0, "buckets": [0] * (len(BUCKET_EDGES_MS) + 1)}


_lock = threading.Lock()
_counts = _empty()
_thread = None


def record(status_code, duration_ms):
    """Count one finished request. Pure Python, safe to call on every request."""
    global _thread

    bucket = len(BUCKET_EDGES_MS)
    for index, edge in enumerate(BUCKET_EDGES_MS):
        if duration_ms <= edge:
            bucket = index
            break

    with _lock:
        _counts["total"] += 1
        _counts["us"] += int(duration_ms * 1000)
        _counts["buckets"][bucket] += 1
        if status_code >= 500:
            _counts["e5"] += 1
        elif status_code >= 400:
            _counts["e4"] += 1
        if _thread is None:
            _thread = threading.Thread(target=_run, name="request-metrics", daemon=True)
            _thread.start()


def _run():
    while True:
        time.sleep(WINDOW_SECONDS)
        try:
            flush()
        except Exception:  # noqa: BLE001 - metrics must never break the process
            logger.warning("metrics flush failed", exc_info=True)


def _take():
    global _counts
    with _lock:
        taken, _counts = _counts, _empty()
    return taken


def _peek():
    with _lock:
        return {key: (list(value) if isinstance(value, list) else value) for key, value in _counts.items()}


def flush():
    data = _take()
    if not data["total"]:
        return
    key = f"{KEY_PREFIX}:{int(time.time()) // WINDOW_SECONDS}"
    for name, value in (("n", data["total"]), ("us", data["us"]), ("e4", data["e4"]), ("e5", data["e5"])):
        if value:
            _incr(f"{key}:{name}", value)
    for index, value in enumerate(data["buckets"]):
        if value:
            _incr(f"{key}:b{index}", value)


def _incr(key, delta):
    try:
        cache.incr(key, delta)
    except ValueError:
        cache.set(key, delta, KEY_TIMEOUT)


def snapshot(minutes=5):
    """Summarise the last ``minutes`` minutes, including this process's buffer."""
    current = _peek()
    now = int(time.time()) // WINDOW_SECONDS
    total = current["total"]
    e4 = current["e4"]
    e5 = current["e5"]
    micros = current["us"]
    buckets = list(current["buckets"])

    for offset in range(minutes):
        key = f"{KEY_PREFIX}:{now - offset}"
        total += cache.get(f"{key}:n", 0) or 0
        micros += cache.get(f"{key}:us", 0) or 0
        e4 += cache.get(f"{key}:e4", 0) or 0
        e5 += cache.get(f"{key}:e5", 0) or 0
        for index in range(len(buckets)):
            buckets[index] += cache.get(f"{key}:b{index}", 0) or 0

    if not total:
        return {"requests": 0, "errors_4xx": 0, "errors_5xx": 0, "error_rate": 0.0,
                "avg_ms": None, "p95_ms": None}

    target = total * 0.95
    running = 0
    p95 = BUCKET_EDGES_MS[-1]
    for index, count in enumerate(buckets):
        running += count
        if running >= target:
            p95 = BUCKET_EDGES_MS[index] if index < len(BUCKET_EDGES_MS) else None
            break

    return {
        "requests": total,
        "errors_4xx": e4,
        "errors_5xx": e5,
        "error_rate": round(e5 / total, 4),
        "avg_ms": round(micros / total / 1000, 1),
        "p95_ms": p95,
    }


class RequestMetricsMiddleware:
    """Feeds ``record`` from the normal request path; never alters the response."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.monotonic()
        try:
            response = self.get_response(request)
        except Exception:
            record(500, (time.monotonic() - started) * 1000)
            raise
        record(response.status_code, (time.monotonic() - started) * 1000)
        return response
