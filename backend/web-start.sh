#!/usr/bin/env bash
# Web process only: migrations belong to docker-start.sh.
set -uo pipefail

if [ "${APP_SERVER:-asgi}" = "asgi" ]; then
    # ASGI runs sync views on a thread pool, and every thread holds its own
    # Postgres connection. Cap concurrent requests so the pool cannot grow to
    # Postgres' client limit; the default scales with the worker count.
    limit=$(( ${WEB_CONCURRENCY:-2} * ${WEB_THREADS_PER_WORKER:-8} ))
    # A shared pool, not a connection per request thread: a thread that ends
    # leaves its socket behind otherwise, and idle sockets accumulate until
    # Postgres refuses clients. Workers keep plain short-lived connections
    # and release after each task.
    export DB_POOL_ENABLED=1
    # uvicorn SIGKILLs any worker that misses its health-check ping for 5s by
    # default, then respawns it. Under CPU load that window is far too tight:
    # every killed worker drops its in-flight requests, and the respawn storm
    # adds load of its own. Give a busy worker time to answer.
    healthcheck="${WEB_WORKER_HEALTHCHECK_SECONDS:-60}"
    echo "[docker-start] starting ASGI on 0.0.0.0:${PORT:-8000} limit=${limit} pool=${DB_POOL_MAX_SIZE:-10} worker_healthcheck=${healthcheck}s"
    exec uvicorn config.asgi:create_application --factory \
        --host 0.0.0.0 --port "${PORT:-8000}" \
        --workers "${WEB_CONCURRENCY:-2}" --limit-concurrency "$limit" \
        --timeout-worker-healthcheck "$healthcheck" \
        --no-access-log --timeout-keep-alive 5
fi
echo "[docker-start] starting gunicorn on 0.0.0.0:${PORT:-8000}"
exec gunicorn config.wsgi:application \
    --config gunicorn.conf.py \
    --bind "0.0.0.0:${PORT:-8000}"
