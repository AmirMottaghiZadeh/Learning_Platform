import os

from celery import Celery
from kombu import Exchange, Queue


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

app = Celery("pharmexa")
app.config_from_object("django.conf:settings", namespace="CELERY")


@app.on_after_configure.connect
def configure_runtime(sender, **kwargs):
    """Apply the parts of the runtime contract the namespace loader can't express.

    This runs when the Celery config is finalized, which is after Django
    settings are ready, so reading ``django.conf.settings`` here is safe even
    though ``config/__init__.py`` imports this module during settings import.
    """
    from django.conf import settings

    conf = sender.conf
    conf.result_backend = settings.CELERY_RESULT_BACKEND or None
    conf.broker_connection_retry_on_startup = True
    conf.broker_transport_options = {
        "visibility_timeout": settings.CELERY_BROKER_VISIBILITY_TIMEOUT,
        "max_retries": 3,
    }
    conf.task_default_queue = settings.CELERY_TASK_DEFAULT_QUEUE
    conf.task_queues = tuple(
        Queue(name, exchange=Exchange(name, type="direct"), routing_key=name)
        if name in {"ai_search", "ai_indexing"} else Queue(name)
        for name in settings.PLATFORM_TASK_QUEUES
    )
    conf.timezone = settings.TIME_ZONE
    conf.enable_utc = True

    conf.task_routes = {
        "accounts.send_password_reset_email": {"queue": "default"},
        # Codes go to their own queue: they are short-lived and latency
        # matters, so they must not wait behind password-reset mail or any
        # other platform task.
        "accounts.send_otp_sms": {"queue": "otp"},
        "accounts.send_otp_email": {"queue": "otp"},
        "ai_lab.run_search": {"queue": "ai_search"},
        "ai_retrieval.build_index": {"queue": "ai_indexing"},
    }
    # Nothing is scheduled: a search is never parked waiting for capacity, so
    # there is no queue for a periodic task to drain.
    conf.beat_schedule = {}


app.autodiscover_tasks()


# Each worker process (and each thread of the threaded OTP pool) keeps its own
# Django connection. Without these hooks an idle connection survives every task
# for DB_CONN_MAX_AGE and a busy queue can exhaust Postgres' client slots.
from celery.signals import task_postrun, task_prerun  # noqa: E402
from django.db import close_old_connections  # noqa: E402


def _release_worker_connection():
    # Eager tasks run inside the caller's own thread (a web request or a test),
    # which owns its connection and may be inside a transaction. Closing it
    # there breaks that caller instead of freeing anything.
    if app.conf.task_always_eager:
        return
    close_old_connections()


@task_prerun.connect
def _open_task_connection(**_):
    _release_worker_connection()


@task_postrun.connect
def _close_task_connection(**_):
    _release_worker_connection()


from celery.signals import worker_init  # noqa: E402

_PARENT_WARMED = False


@worker_init.connect
def _warm_search_worker(**kwargs):
    """Build the search caches once, in the parent, before the pool forks.

    Warming in each child multiplied a ~111MB lexicon by the worker's
    concurrency (12 in production) and killed the container.  This signal
    runs before the pool is created, so the children inherit the built
    lexicon and the title index through fork instead of rebuilding them.
    A high-concurrency worker skips the warm-up: copy-on-write degrades as
    every child touches the structure, and memory matters more than the
    one-time build its first task would pay.
    """
    try:
        import os

        from django.conf import settings

        if not getattr(settings, "AI_LAB_ENABLED", False):
            return
        if os.environ.get("AI_LAB_WORKER_WARMUP", "auto") == "0":
            return
        role = os.environ.get("SERVICE_ROLE", "")
        if role not in {"", "ai-search-worker", "web-with-ai-worker"}:
            return
        concurrency = int(getattr(kwargs.get("sender"), "concurrency", 0) or 1)
        ceiling = int(os.environ.get("AI_LAB_WORKER_WARMUP_MAX_CONCURRENCY", "4") or 4)
        if concurrency > ceiling:
            return
        from apps.ai_lab.warmup import warm_worker

        global _PARENT_WARMED
        if warm_worker():
            _PARENT_WARMED = True
    except Exception:
        # A cold worker still works; it just pays the build on its first task.
        pass


from celery.signals import worker_process_init  # noqa: E402


@worker_process_init.connect
def _warm_search_worker_child(**kwargs):
    """Warm each search-worker child in the background when the parent skipped.

    An operator may set ``AI_LAB_WORKER_WARMUP=0`` to keep the parent from
    blocking worker startup (or from copying caches into many children). In
    that case every child used to build the Persian lexicon and the UpToDate
    caches lazily on the first question, adding ~20s before the question was
    understood. The child now starts that work in a daemon thread immediately
    after fork, so the caches are ready by the time a search arrives; a
    question that still arrives early waits on the same lock as before.
    A high-concurrency pool is still skipped because each child gets its own
    copy of the caches once touched.
    """
    try:
        if _PARENT_WARMED:
            return
        from django.conf import settings

        if not getattr(settings, "AI_LAB_ENABLED", False):
            return
        if os.environ.get("AI_LAB_WORKER_CHILD_WARMUP", "auto") == "0":
            return
        role = os.environ.get("SERVICE_ROLE", "")
        if role not in {"", "ai-search-worker", "web-with-ai-worker"}:
            return
        concurrency = int(
            getattr(kwargs.get("sender"), "concurrency", 0)
            or os.environ.get("AI_LAB_WORKER_CONCURRENCY", "1") or 1)
        ceiling = int(os.environ.get("AI_LAB_WORKER_WARMUP_MAX_CONCURRENCY", "4") or 4)
        if concurrency > ceiling:
            return
        from apps.ai_lab.warmup import warm_worker_in_background

        warm_worker_in_background()
    except Exception:
        # A child without warmed caches still works and builds on demand.
        pass
