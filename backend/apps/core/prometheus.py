"""Prometheus scrape endpoint for the load-test and Grafana stack.

The numbers fall into two groups:

* request statistics, folded by ``apps.core.metrics`` into the cache once a
  minute so every web worker contributes and a worker restart does not reset
  the history;
* live container and dependency gauges read at scrape time (cgroup, Postgres,
  Redis, Celery queues, search runs).

Every section is isolated: a dependency that is down costs its own metric, not
the scrape. The endpoint is disabled and token-less by default, and answers
404 until an operator sets both METRICS_ENABLED and METRICS_TOKEN.
"""

from pathlib import Path

from django.conf import settings
from django.db import connections
from django.http import HttpResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from . import metrics

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
CGROUP = Path("/sys/fs/cgroup")
QUEUES = ("ai_search", "default", "events", "maintenance", "otp")


def _escape(value):
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _sample(lines, name, labels=None, value=1):
    labels = {key: _escape(val) for key, val in (labels or {}).items() if val is not None}
    suffix = "{" + ",".join(f'{key}="{val}"' for key, val in labels.items()) + "}" if labels else ""
    lines.append(f"{name}{suffix} {value}")


def _header(lines, name, kind, help_text):
    lines.append(f"# HELP {name} {help_text}")
    lines.append(f"# TYPE {name} {kind}")


def _read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def container_stats():
    """Container-wide memory, CPU and task counts from cgroups.

    cgroup v2 is the normal case; the v1 paths keep older hosts working.
    Missing values are simply omitted.
    """
    stats = {}
    current = _read(CGROUP / "memory.current") or _read(CGROUP / "memory" / "memory.usage_in_bytes")
    limit = _read(CGROUP / "memory.max") or _read(CGROUP / "memory" / "memory.limit_in_bytes")
    if current.isdigit():
        stats["memory_bytes"] = int(current)
    if limit.isdigit() and int(limit) < 1 << 60:
        stats["memory_limit_bytes"] = int(limit)
    cpu = _read(CGROUP / "cpu.stat")
    usage_us = next((line.split()[1] for line in cpu.splitlines() if line.startswith("usage_usec")), "")
    if usage_us.isdigit():
        stats["cpu_seconds"] = int(usage_us) / 1_000_000
    else:
        ns = _read(CGROUP / "cpuacct" / "cpuacct.usage")
        if ns.isdigit():
            stats["cpu_seconds"] = int(ns) / 1_000_000_000
    tasks = _read(CGROUP / "pids.current") or _read(CGROUP / "pids" / "pids.current")
    if tasks.isdigit():
        stats["tasks"] = int(tasks)
    return stats


def _database_connections(lines):
    for alias in ("default", "reference_search"):
        if alias not in connections:
            continue
        try:
            with connections[alias].cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = 2000")
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
                count = cursor.fetchone()[0]
        except Exception:  # noqa: BLE001 - a failed section must not fail the scrape
            continue
        _sample(lines, "pharmenta_db_connections", {"alias": alias}, count)


def _cache_gauges(lines):
    try:
        import redis
    except ImportError:
        return
    for alias, config in settings.CACHES.items():
        location = config.get("LOCATION")
        if not isinstance(location, str) or not location.startswith(("redis://", "rediss://", "unix://")):
            continue
        try:
            client = redis.Redis.from_url(location, socket_timeout=1, socket_connect_timeout=1)
            memory = client.info("memory").get("used_memory")
            keys = client.dbsize()
            clients = client.info("clients").get("connected_clients")
        except Exception:  # noqa: BLE001
            continue
        if memory is not None:
            _sample(lines, "pharmenta_cache_memory_bytes", {"alias": alias}, memory)
        _sample(lines, "pharmenta_cache_keys", {"alias": alias}, keys)
        if clients is not None:
            _sample(lines, "pharmenta_cache_clients", {"alias": alias}, clients)


def _queue_depths(lines):
    broker = getattr(settings, "CELERY_BROKER_URL", "")
    if not broker or not broker.startswith(("redis://", "rediss://")):
        return
    try:
        import redis
        client = redis.Redis.from_url(broker, socket_timeout=1, socket_connect_timeout=1)
        depths = {queue: client.llen(queue) for queue in QUEUES}
    except Exception:  # noqa: BLE001
        return
    for queue, depth in depths.items():
        _sample(lines, "pharmenta_celery_queue_length", {"queue": queue}, depth)


def _search_gauges(lines):
    try:
        from django.db.models import Count
        from apps.ai_lab.models import SearchRun
        rows = SearchRun.objects.values("status").annotate(count=Count("id"))
        active = SearchRun.objects.filter(status__in=["admitting", "queued", "running"]).count()
        slots = SearchRun.objects.filter(status="running").exclude(slot="").count()
        oldest = (SearchRun.objects.filter(status__in=["admitting", "queued"])
                  .order_by("created_at").values_list("created_at", flat=True).first())
    except Exception:  # noqa: BLE001
        return
    for row in rows:
        _sample(lines, "pharmenta_search_runs", {"status": row["status"]}, row["count"])
    _sample(lines, "pharmenta_search_active_jobs", value=active)
    _sample(lines, "pharmenta_search_active_slots", value=slots)
    if oldest is not None:
        _sample(lines, "pharmenta_search_oldest_queued_seconds",
                value=max(0, round((timezone.now() - oldest).total_seconds(), 1)))


def _request_gauges(lines, minutes=5):
    for route, values in sorted(metrics.route_snapshot(minutes).items()):
        total = values["total"]
        if not total:
            continue
        _sample(lines, "pharmenta_http_requests_window",
                {"route": route, "status": "ok"}, total - values["e4"] - values["e5"])
        _sample(lines, "pharmenta_http_requests_window", {"route": route, "status": "4xx"}, values["e4"])
        _sample(lines, "pharmenta_http_requests_window", {"route": route, "status": "5xx"}, values["e5"])
        _sample(lines, "pharmenta_http_avg_ms", {"route": route}, round(values["us"] / total / 1000, 1))
        for fraction, label in ((0.5, "p50"), (0.95, "p95")):
            percentile = metrics._percentile(values["buckets"], total, fraction)
            if percentile is not None:
                _sample(lines, "pharmenta_http_duration_ms", {"route": route, "quantile": label}, percentile)


def render(minutes=5):
    lines = []
    _header(lines, "pharmenta_up", "gauge", "1 when the backend answers a scrape.")
    _sample(lines, "pharmenta_up", value=1)
    _header(lines, "pharmenta_info", "gauge", "Build and runtime profile.")
    _sample(lines, "pharmenta_info", {
        "environment": getattr(settings, "ENVIRONMENT", ""),
        "version": getattr(settings, "APP_VERSION", ""),
        "engine": getattr(settings, "AI_LAB_SEARCH_ENGINE", ""),
        "loadtest": int(bool(getattr(settings, "LOADTEST_FAKE_PROVIDER", False))),
    }, 1)

    stats = container_stats()
    if "memory_bytes" in stats:
        _header(lines, "pharmenta_container_memory_bytes", "gauge", "Container memory from cgroup.")
        _sample(lines, "pharmenta_container_memory_bytes", {"state": "used"}, stats["memory_bytes"])
        if "memory_limit_bytes" in stats:
            _sample(lines, "pharmenta_container_memory_bytes", {"state": "limit"}, stats["memory_limit_bytes"])
    if "cpu_seconds" in stats:
        _header(lines, "pharmenta_container_cpu_seconds_total", "counter", "Container CPU time from cgroup.")
        _sample(lines, "pharmenta_container_cpu_seconds_total", value=round(stats["cpu_seconds"], 3))
    if "tasks" in stats:
        _header(lines, "pharmenta_container_tasks", "gauge", "Processes and threads in the container.")
        _sample(lines, "pharmenta_container_tasks", value=stats["tasks"])

    _header(lines, "pharmenta_http_requests_window", "gauge",
            f"Finished requests per route in the last {minutes} minutes.")
    _header(lines, "pharmenta_http_avg_ms", "gauge", "Average request duration in the window.")
    _header(lines, "pharmenta_http_duration_ms", "gauge", "Request duration quantile in the window.")
    _request_gauges(lines, minutes)

    _header(lines, "pharmenta_db_connections", "gauge", "Open connections in the current database.")
    _database_connections(lines)
    _header(lines, "pharmenta_cache_memory_bytes", "gauge", "Redis memory per cache alias.")
    _header(lines, "pharmenta_cache_keys", "gauge", "Keys per cache alias.")
    _header(lines, "pharmenta_cache_clients", "gauge", "Connected Redis clients per cache alias.")
    _cache_gauges(lines)
    _header(lines, "pharmenta_celery_queue_length", "gauge", "Pending messages per Celery queue.")
    _queue_depths(lines)
    _header(lines, "pharmenta_search_runs", "gauge", "Search runs by status.")
    _header(lines, "pharmenta_search_active_jobs", "gauge", "Admitting, queued and running searches.")
    _header(lines, "pharmenta_search_active_slots", "gauge", "Search slots currently held.")
    _header(lines, "pharmenta_search_oldest_queued_seconds", "gauge", "Age of the oldest waiting search.")
    _search_gauges(lines)
    return "\n".join(lines) + "\n"


@csrf_exempt
@require_GET
def metrics_view(request):
    token = getattr(settings, "METRICS_TOKEN", "")
    if not getattr(settings, "METRICS_ENABLED", False) or not token:
        # Same answer as a missing route: an unconfigured endpoint is invisible.
        return HttpResponse("Not Found", status=404, content_type="text/plain; charset=utf-8")
    header = request.headers.get("Authorization", "")
    supplied = header[7:] if header.startswith("Bearer ") else ""
    if not constant_time_compare(supplied, token):
        response = HttpResponse("Unauthorized", status=401, content_type="text/plain; charset=utf-8")
        response["WWW-Authenticate"] = "Bearer"
        return response
    try:
        body = render()
    except Exception:  # noqa: BLE001 - never leak internals through the scrape
        body = "pharmenta_up 0\n"
    return HttpResponse(body, content_type=CONTENT_TYPE)
