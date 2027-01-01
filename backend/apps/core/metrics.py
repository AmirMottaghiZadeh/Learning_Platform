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
# Per-route counts for the Prometheus endpoint. Bounded so an unmatched URL
# cannot grow the dict without limit; the overflow bucket is named "other".
ROUTE_LIMIT = 64
_route_counts = {}
_thread = None


def record(status_code, duration_ms, route="unmatched"):
    """Count one finished request. Pure Python, safe to call on every request."""
    global _thread

    bucket = len(BUCKET_EDGES_MS)
    for index, edge in enumerate(BUCKET_EDGES_MS):
        if duration_ms <= edge:
            bucket = index
            break

    with _lock:
        _bump(_counts, status_code, duration_ms, bucket)
        route = route or "unmatched"
        if route not in _route_counts and len(_route_counts) >= ROUTE_LIMIT:
            route = "other"
        _bump(_route_counts.setdefault(route, _empty()), status_code, duration_ms, bucket)
        if _thread is None:
            _thread = threading.Thread(target=_run, name="request-metrics", daemon=True)
            _thread.start()


def _bump(counter, status_code, duration_ms, bucket):
    counter["total"] += 1
    counter["us"] += int(duration_ms * 1000)
    counter["buckets"][bucket] += 1
    if status_code >= 500:
        counter["e5"] += 1
    elif status_code >= 400:
        counter["e4"] += 1


def _run():
    while True:
        time.sleep(WINDOW_SECONDS)
        try:
            flush()
        except Exception:  # noqa: BLE001 - metrics must never break the process
            logger.warning("metrics flush failed", exc_info=True)


def _take():
    global _counts, _route_counts
    with _lock:
        taken, _counts = _counts, _empty()
        routes, _route_counts = _route_counts, {}
    return taken, routes


def _peek():
    with _lock:
        return {key: (list(value) if isinstance(value, list) else value) for key, value in _counts.items()}


def _merge(target, source):
    target["total"] += source["total"]
    target["us"] += source["us"]
    target["e4"] += source["e4"]
    target["e5"] += source["e5"]
    for index, value in enumerate(source["buckets"]):
        target["buckets"][index] += value


def flush():
    data, routes = _take()
    if not data["total"] and not routes:
        return
    key = f"{KEY_PREFIX}:{int(time.time()) // WINDOW_SECONDS}"
    if data["total"]:
        for name, value in (("n", data["total"]), ("us", data["us"]), ("e4", data["e4"]), ("e5", data["e5"])):
            if value:
                _incr(f"{key}:{name}", value)
        for index, value in enumerate(data["buckets"]):
            if value:
                _incr(f"{key}:b{index}", value)
    if routes:
        # One small read-modify-write per minute per worker, not per request.
        # A lost update in this merge only shifts a dashboard number.
        merged = cache.get(f"{key}:routes") or {}
        for route, values in routes.items():
            _merge(merged.setdefault(route, _empty()), values)
        cache.set(f"{key}:routes", merged, KEY_TIMEOUT)


def route_snapshot(minutes=5):
    """Per-route totals over the last ``minutes`` windows, including this process."""
    now = int(time.time()) // WINDOW_SECONDS
    merged = {}
    for offset in range(minutes):
        for route, values in (cache.get(f"{KEY_PREFIX}:{now - offset}:routes") or {}).items():
            _merge(merged.setdefault(route, _empty()), values)
    with _lock:
        live = {route: {**values, "buckets": list(values["buckets"])} for route, values in _route_counts.items()}
    for route, values in live.items():
        _merge(merged.setdefault(route, _empty()), values)
    return merged


def _percentile(buckets, total, fraction):
    target = total * fraction
    running = 0
    for index, count in enumerate(buckets):
        running += count
        if running >= target:
            return BUCKET_EDGES_MS[index] if index < len(BUCKET_EDGES_MS) else None
    return None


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

    @staticmethod
    def _route(request):
        match = getattr(request, "resolver_match", None)
        name = getattr(match, "view_name", "") or "unmatched"
        return name[:120]

    def __call__(self, request):
        started = time.monotonic()
        try:
            response = self.get_response(request)
        except Exception:
            record(500, (time.monotonic() - started) * 1000, self._route(request))
            raise
        record(response.status_code, (time.monotonic() - started) * 1000, self._route(request))
        return response
