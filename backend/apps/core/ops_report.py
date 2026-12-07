"""Collect the signals the ops heartbeat reports.

One call gathers the database, the cache, the broker, the task queues, the
reference database, the last five minutes of requests and the backup age, then
renders them as a short Persian message. Everything here is read-only.
"""

import time
from datetime import timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.db import connection, connections

from . import metrics
from .health import check_broker, check_cache, check_database, database_uptime_seconds


OK, WARN, BAD, UNKNOWN = "ok", "warn", "bad", "unknown"
ICONS = {OK: "✅", WARN: "⚠️", BAD: "🔴", UNKNOWN: "➖"}
LABELS = {
    "database": "دیتابیس",
    "cache": "کش",
    "broker": "broker",
    "queues": "صف‌ها",
    "reference": "دیتابیس مرجع",
    "app": "اپ",
    "backup": "بکاپ",
}


def collect(state=None):
    state = state or {}
    report = {
        "database": _database(state),
        "cache": _probe(check_cache),
        "broker": _probe(check_broker),
        "queues": _queues(),
        "reference": _reference(),
        "app": _app(),
        "backup": _backup(),
    }
    report["status"] = _overall(report)
    return report


def problems(report):
    """Names of the sections that are not healthy, for the alert fingerprint."""
    return sorted(name for name, section in report.items()
                  if isinstance(section, dict) and section.get("status") in {WARN, BAD})


def _overall(report):
    statuses = {section.get("status") for section in report.values() if isinstance(section, dict)}
    if BAD in statuses:
        return BAD
    if WARN in statuses:
        return WARN
    return OK


def _probe(probe):
    status, latency = probe()
    mapped = OK if status == "ok" else UNKNOWN if status == "not_configured" else BAD
    return {"status": mapped, "latency_ms": latency, "raw": status}


def _database(state):
    status, latency = check_database()
    if status != "ok":
        return {"status": BAD, "latency_ms": latency, "raw": status}

    out = {"status": OK, "latency_ms": latency, "raw": status, "uptime_seconds": database_uptime_seconds()}
    if connection.vendor != "postgresql":
        return out

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "select count(*), "
                "count(*) filter (where state = 'active' and query_start is not null "
                "and now() - query_start > make_interval(secs => %s)), "
                "count(*) filter (where wait_event_type = 'Lock') "
                "from pg_stat_activity",
                [settings.OPS_LONG_QUERY_SECONDS],
            )
            out["connections"], out["long_queries"], out["blocked"] = cursor.fetchone()
            cursor.execute("select current_setting('max_connections')::int")
            out["max_connections"] = cursor.fetchone()[0]
            cursor.execute("select pg_database_size(current_database())")
            out["size_bytes"] = cursor.fetchone()[0]
    except Exception as exc:  # noqa: BLE001 - a missing statistic is a warning, not an outage
        out["status"] = WARN
        out["error"] = str(exc)[:160]
        return out

    # Optional statistics: pg_ls_dir needs superuser or pg_monitor, and the
    # checkpoint view moved in PostgreSQL 17. A refusal here must not turn a
    # healthy database into a warning.
    out["wal_segments"] = _optional_scalar(
        "select count(*) from pg_ls_dir('pg_wal') where pg_ls_dir ~ '^[0-9A-F]{24}$'"
    )
    out["checkpoint_write_ms"], out["checkpoint_raw"] = _checkpoint_write_ms(state)

    if out["connections"] >= out["max_connections"] * settings.OPS_CONNECTION_WARN_RATIO:
        out["status"] = WARN
    if out["long_queries"] or out["blocked"]:
        out["status"] = WARN
    if out["checkpoint_write_ms"] and out["checkpoint_write_ms"] > settings.OPS_CHECKPOINT_WRITE_WARN_MS:
        out["status"] = WARN

    growth = _growth_per_day(out["size_bytes"], state)
    if growth is not None:
        out["growth_mb_per_day"] = round(growth / 1024 / 1024, 1)
        if growth > settings.OPS_DB_GROWTH_WARN_MB * 1024 * 1024:
            out["status"] = WARN
    return out


def _optional_scalar(sql):
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql)
            row = cursor.fetchone()
    except Exception:  # noqa: BLE001 - optional statistic
        return None
    return row[0] if row else None


def _growth_per_day(size_bytes, state):
    previous = state.get("db_size_bytes")
    previous_at = state.get("db_size_at")
    if not isinstance(previous, (int, float)) or not isinstance(previous_at, (int, float)):
        return None
    hours = (time.time() - previous_at) / 3600
    if hours < 0.5 or size_bytes <= previous:
        return None
    return (size_bytes - previous) / hours * 24


def _checkpoint_write_ms(state):
    """Return (average milliseconds per checkpoint since the last run, raw counters)."""
    try:
        with connection.cursor() as cursor:
            try:
                cursor.execute("select checkpoint_write_time, num_timed + num_requested from pg_stat_checkpointer")
            except Exception:  # noqa: BLE001 - PostgreSQL 16 and older
                cursor.execute("select checkpoint_write_time, checkpoints_timed + checkpoints_req from pg_stat_bgwriter")
            write_time, count = cursor.fetchone()
    except Exception:  # noqa: BLE001
        return None, None

    raw = {"write_time": write_time, "count": count}
    previous = state.get("checkpoint") or {}
    if isinstance(previous.get("count"), int) and count > previous["count"] and write_time >= previous.get("write_time", 0):
        return round((write_time - previous["write_time"]) / (count - previous["count"]), 1), raw
    return None, raw


def _queues():
    broker_url = getattr(settings, "CELERY_BROKER_URL", "") or ""
    if not broker_url or broker_url.startswith("memory://"):
        return {"status": UNKNOWN, "depths": {}}

    try:
        from config.celery import app as celery_app

        depths = {}
        with celery_app.connection() as conn:
            channel = conn.default_channel
            for name in settings.PLATFORM_TASK_QUEUES:
                try:
                    depths[name] = channel.queue_declare(queue=name, passive=True).message_count
                except Exception:  # noqa: BLE001 - an undeclared queue is simply empty
                    depths[name] = None
    except Exception as exc:  # noqa: BLE001
        return {"status": UNKNOWN, "depths": {}, "error": str(exc)[:120]}

    total = sum(value for value in depths.values() if isinstance(value, int))
    return {
        "status": WARN if total > settings.OPS_QUEUE_WARN_DEPTH else OK,
        "depths": depths,
        "total": total,
    }


def _reference():
    alias = "reference_search"
    if alias not in connections.databases:
        return {"status": UNKNOWN}
    started = time.monotonic()
    try:
        with connections[alias].cursor() as cursor:
            cursor.execute("select 1")
            cursor.fetchone()
    except Exception as exc:  # noqa: BLE001
        return {"status": BAD, "error": str(exc)[:120]}
    return {"status": OK, "latency_ms": round((time.monotonic() - started) * 1000, 1)}


def _app(minutes=5):
    data = metrics.snapshot(minutes)
    data["status"] = OK
    if data["requests"]:
        if data["error_rate"] > settings.OPS_ERROR_RATE_WARN:
            data["status"] = WARN
        if data["p95_ms"] is None or data["p95_ms"] > settings.OPS_P95_WARN_MS:
            data["status"] = WARN
    return data


def _backup():
    directory = Path(getattr(settings, "OPS_BACKUP_DIR", settings.BASE_DIR / "backups"))
    try:
        files = sorted(directory.glob("*.dump"), key=lambda path: path.stat().st_mtime, reverse=True)
    except OSError:
        files = []
    if not files:
        return {"status": WARN, "age_hours": None}
    age_hours = round((time.time() - files[0].stat().st_mtime) / 3600, 1)
    return {
        "status": WARN if age_hours > settings.OPS_BACKUP_MAX_AGE_HOURS else OK,
        "age_hours": age_hours,
        "name": files[0].name,
    }


def format_report(report, now):
    """Render the collected report as a short Persian message."""
    stamp = now.astimezone(dt_timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    icon = ICONS[report["status"]]
    lines = [f"{icon} وضعیت فارمنتا — {stamp}"]

    db = report["database"]
    if db["status"] != BAD:
        age = _age(db.get("uptime_seconds"))
        lines.append(f"دیتابیس: {ICONS[db['status']]} {db.get('latency_ms')} ms | عمر {age}")
        if "connections" in db:
            lines.append(
                f"اتصال‌ها: {db['connections']}/{db['max_connections']} | "
                f"کند: {db['long_queries']} | قفل: {db['blocked']}"
            )
            size = _size(db.get("size_bytes"))
            extra = []
            if db.get("wal_segments") is not None:
                extra.append(f"WAL {db['wal_segments']}")
            if db.get("checkpoint_write_ms") is not None:
                extra.append(f"checkpoint {db['checkpoint_write_ms']} ms")
            if db.get("growth_mb_per_day") is not None:
                extra.append(f"رشد {db['growth_mb_per_day']} MB/روز")
            lines.append(f"حجم: {size}" + (f" | {' | '.join(extra)}" if extra else ""))
    else:
        lines.append(f"دیتابیس: 🔴 در دسترس نیست ({db.get('raw')})")

    cache = report["cache"]
    lines.append(f"کش: {ICONS[cache['status']]} {_latency(cache)}")
    broker = report["broker"]
    lines.append(f"broker: {ICONS[broker['status']]} {_latency(broker)}")

    queues = report["queues"]
    if queues["status"] != UNKNOWN:
        detail = ", ".join(f"{name} {count}" for name, count in queues["depths"].items() if count)
        lines.append(f"صف‌ها: {ICONS[queues['status']]} {queues.get('total', 0)} در صف" + (f" ({detail})" if detail else ""))

    reference = report["reference"]
    if reference["status"] != UNKNOWN:
        lines.append(f"دیتابیس مرجع: {ICONS[reference['status']]} {_latency(reference)}")

    app = report["app"]
    if app["requests"]:
        p95 = ">5000" if app["p95_ms"] is None else app["p95_ms"]
        lines.append(
            f"اپ (۵ دقیقه): {ICONS[app['status']]} {app['requests']} درخواست | "
            f"خطا {app['error_rate'] * 100:.1f}% | p95 {p95} ms"
        )
    else:
        lines.append(f"اپ (۵ دقیقه): ➖ درخواستی ثبت نشده")

    backup = report["backup"]
    if backup["age_hours"] is None:
        lines.append(f"بکاپ: {ICONS[backup['status']]} هیچ فایلی نیست")
    else:
        lines.append(f"بکاپ: {ICONS[backup['status']]} {_age(backup['age_hours'] * 3600)} پیش")

    return "\n".join(lines)


def _latency(section):
    return f"{section.get('latency_ms')} ms" if section.get("latency_ms") is not None else section.get("raw", "")


def _age(seconds):
    if seconds is None:
        return "نامشخص"
    seconds = int(seconds)
    if seconds < 120:
        return f"{seconds} ثانیه"
    if seconds < 7200:
        return f"{seconds // 60} دقیقه"
    if seconds < 172800:
        return f"{seconds // 3600} ساعت"
    return f"{seconds // 86400} روز"


def _size(size_bytes):
    if not size_bytes:
        return "نامشخص"
    return f"{size_bytes / 1024 / 1024 / 1024:.2f} GB"
