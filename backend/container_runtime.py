"""Supervise web and Celery processes after the single migration phase.

Tini in the image reaps orphaned descendants. A failed service stops the
container, so the platform can restart the entire group instead of leaving a
working HTTP endpoint with a dead search worker.
"""
import os
from pathlib import Path
import re
import signal
import subprocess
import time


def search_worker_warmup(environ):
    """An explicit operator switch wins; otherwise warm only the Celery worker."""
    explicit = environ.get("AI_LAB_WORKER_WARMUP")
    if explicit is not None and explicit != "auto":
        return explicit
    return "0" if environ.get("AI_LAB_EXECUTOR") == "thread" else "1"


def commands(environ):
    concurrency = environ.get("AI_LAB_WORKER_CONCURRENCY", "1")
    if not re.fullmatch(r"[1-9][0-9]?", concurrency) or int(concurrency) > 32:
        raise ValueError("invalid AI_LAB_WORKER_CONCURRENCY")
    otp_concurrency = environ.get("OTP_WORKER_CONCURRENCY", "40")
    if not re.fullmatch(r"[1-9][0-9]?", otp_concurrency) or int(otp_concurrency) > 64:
        raise ValueError("invalid OTP_WORKER_CONCURRENCY")
    return [
        ("web", ["bash", str(Path(__file__).with_name("web-start.sh"))]),
        ("search-worker", ["celery", "-A", "config", "worker", "-Q", "ai_search",
                           "-c", concurrency, "--prefetch-multiplier", "1",
                           "--hostname", "search@%h", "--loglevel", "INFO"],
         # With the thread executor searches run in the web process; this worker
         # only builds indexes, so loading a ~111MB lexicon in it (and copying
         # it into eight children) is pure memory cost. A global
         # DB_POOL_ENABLED=True belongs to the web tier only: a prefork worker
         # would create one pool per child against Postgres' client limit.
         {"AI_LAB_WORKER_WARMUP": search_worker_warmup(environ),
          "DB_POOL_ENABLED": "0"}),
        # Keep password-reset email and support deliveries off the long search
        # queue when switching the platform from eager to real Celery execution.
        ("platform-worker", ["celery", "-A", "config", "worker", "-Q", "default,events,maintenance",
                             "-c", "1", "--prefetch-multiplier", "1",
                             "--hostname", "platform@%h", "--loglevel", "INFO"],
         # This queue never runs a search: loading the search caches in its
         # child would only cost memory and startup time.
         {"AI_LAB_WORKER_WARMUP": "0", "DB_POOL_ENABLED": "0"}),
        # Codes are short-lived and every send blocks on the provider, so this
        # one runs threads instead of processes: many sends in flight, one
        # copy of Django. Without it a deployment would queue codes and never
        # deliver them.
        ("otp-worker", ["celery", "-A", "config", "worker", "-Q", "otp",
                        "--pool=threads", "-c", otp_concurrency,
                        "--prefetch-multiplier", "1",
                        "--hostname", "otp@%h", "--loglevel", "INFO"],
         # Forty threads must not hold forty idle Postgres sockets: a send is a
         # provider call, and the few short queries around it can connect and
         # release each time.
         {"DB_CONN_MAX_AGE": "0", "DB_POOL_ENABLED": "0"}),
        # ai_lab.promote_queue is the safety net for a slot freed by a crashed
        # worker or an expired lease. Without a beat process the schedule in
        # config/celery.py never runs and a queued search waits for the next
        # request instead of the next five seconds.
        ("beat", ["celery", "-A", "config", "beat", "--loglevel", "INFO",
                  "--schedule", environ.get("CELERY_BEAT_SCHEDULE_FILE", "/tmp/celerybeat-schedule")],
         {"AI_LAB_WORKER_WARMUP": "0", "DB_POOL_ENABLED": "0"}),
    ]


def stop_processes(children, timeout):
    # TERM the worker parent first: Celery performs a warm shutdown and waits
    # for its task children. Signalling the entire group here would kill them.
    for _, child in children:
        if child.poll() is None:
            try:
                child.terminate()
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + timeout
    try:
        for _, child in children:
            try:
                child.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
    finally:
        # Clean up descendants too, including those of a parent that crashed.
        for _, child in children:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for _, child in children:
            child.wait()


def supervise(process_commands, *, shutdown_seconds=60):
    children = []
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        for entry in process_commands:
            if stopping:
                return 0
            name, command = entry[0], entry[1]
            # A third item is an optional environment override for that process.
            extra = entry[2] if len(entry) > 2 else None
            child = subprocess.Popen(command, start_new_session=True,
                                     env={**os.environ, **extra} if extra else None)
            children.append((name, child))
            print(f"[container-runtime] started {name} pid={child.pid}", flush=True)
        while not stopping:
            for name, child in children:
                code = child.poll()
                if code is not None:
                    print(f"[container-runtime] {name} exited code={code}; stopping container", flush=True)
                    return code if code > 0 else 1
            time.sleep(0.05)
        print("[container-runtime] shutdown requested", flush=True)
        return 0
    except OSError as exc:
        print(f"[container-runtime] process start failed: {type(exc).__name__}", flush=True)
        return 1
    finally:
        try:
            stop_processes(children, shutdown_seconds)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)


def main():
    try:
        timeout = int(os.environ.get("AI_LAB_WORKER_SHUTDOWN_SECONDS", "60"))
        if not 1 <= timeout <= 300:
            raise ValueError("invalid AI_LAB_WORKER_SHUTDOWN_SECONDS")
        process_commands = commands(os.environ)
    except ValueError:
        print("[container-runtime] invalid worker runtime configuration", flush=True)
        return 1
    return supervise(process_commands, shutdown_seconds=timeout)


if __name__ == "__main__":
    raise SystemExit(main())
