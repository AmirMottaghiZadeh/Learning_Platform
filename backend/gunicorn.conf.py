import multiprocessing
import os


bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8000")
workers = int(os.getenv("WEB_CONCURRENCY", max(2, multiprocessing.cpu_count() * 2 + 1)))
threads = int(os.getenv("GUNICORN_THREADS", "2"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "60"))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", "5"))
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
access_log_format = (
    '{"timestamp":"%(t)s","level":"INFO","event":"http_request",'
    '"request_id":"%({x-request-id}i)s","method":"%(m)s","path":"%(U)s",'
    '"status":%(s)s,"duration_us":%(D)s,"remote_addr":"%(h)s"}'
)


def post_worker_init(worker):
    # Run after fork and Django initialization, before this worker accepts traffic.
    from django.conf import settings
    from apps.ai_lab.warmup import warm_search

    # With the Celery executor the web only admits and streams searches; the
    # ~111MB Persian lexicon belongs in the search worker, not every web worker.
    warm_search(lexicon=settings.AI_LAB_EXECUTOR != "celery")
