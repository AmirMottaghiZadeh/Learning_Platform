#!/usr/bin/env bash
# Container entrypoint for platforms that run the image directly (Runflare, plain
# `docker run`) with no separate release/pre-deploy hook. Applies migrations and
# the bundled ATC reference, then hands off to gunicorn.
#
# migrate / createcachetable / load_atc_reference are all idempotent, so running
# them on every boot is safe. Drug clinical data (import_openfda) is loaded
# out-of-band because it needs the multi-GB pipeline SQLite not shipped here.
#
# Every step is announced before it runs so a CrashLoopBackOff with a truncated
# log still shows exactly where it died.
set -uo pipefail

echo "[docker-start] $(date -Is) settings=${DJANGO_SETTINGS_MODULE:-unset} port=${PORT:-8000} cwd=$(pwd)"
python -c "import django, sys; print('[docker-start] django', django.get_version(), 'python', sys.version.split()[0])" || {
    echo "[docker-start] !!! python/django import failed — bad image"
    exit 1
}

validate_concurrency() {
    if ! [[ "$concurrency" =~ ^[1-9][0-9]?$ ]] || [ "$concurrency" -gt 32 ]; then
        echo "[docker-start] invalid AI_LAB_WORKER_CONCURRENCY"
        exit 1
    fi
}

# Runflare can deploy this same image as a separate queue consumer. A worker
# never races the web/release service by applying migrations on its own boot.
case "${SERVICE_ROLE:-web}" in
    web) ;;
    web-with-ai-worker)
        concurrency="${AI_LAB_WORKER_CONCURRENCY:-1}"
        validate_concurrency
        export AI_LAB_WORKER_CONCURRENCY="$concurrency"
        ;;
    ai-search-worker)
        concurrency="${AI_LAB_WORKER_CONCURRENCY:-2}"
        validate_concurrency
        # The shared connection pool belongs to the web tier; a prefork worker
        # would pool per child against Postgres' client limit.
        export DB_POOL_ENABLED=0
        echo "[docker-start] starting dedicated ai_search worker; concurrency=$concurrency"
        exec celery -A config worker -Q ai_search -c "$concurrency" \
            --prefetch-multiplier 1 --loglevel INFO
        ;;
    otp-worker)
        # Threads, not processes: every send is a blocking provider call, so
        # one process with many threads keeps a hundred codes in flight
        # without a hundred copies of Django in memory.
        concurrency="${OTP_WORKER_CONCURRENCY:-40}"
        # Forty threads must not hold forty idle Postgres sockets.
        export DB_CONN_MAX_AGE=0
        export DB_POOL_ENABLED=0
        echo "[docker-start] starting OTP sender; threads=$concurrency"
        exec celery -A config worker -Q otp --pool=threads -c "$concurrency" \
            --prefetch-multiplier 1 --hostname otp@%h --loglevel INFO
        ;;
    ops-bot)
        export DB_POOL_ENABLED=0
        echo "[docker-start] starting ops command bot"
        exec python manage.py ops_bot
        ;;
    db-watch)
        export DB_POOL_ENABLED=0
        interval="${DB_WATCH_INTERVAL_SECONDS:-300}"
        # A scheduler (Runflare cron) starts this container again on every
        # tick. Looping here would leave one immortal watcher -- and one
        # Postgres connection -- behind on every run, so the default is one
        # check and exit. Set DB_WATCH_LOOP=1 only for a dedicated service
        # that is meant to stay up.
        if [ "${DB_WATCH_LOOP:-0}" = "1" ]; then
            echo "[docker-start] watching the database every ${interval}s"
            exec python manage.py watch_database --loop "$interval" --notify-ok
        fi
        echo "[docker-start] checking the database once"
        exec python manage.py watch_database --notify-ok
        ;;
    *)
        echo "[docker-start] invalid SERVICE_ROLE"
        exit 1
        ;;
esac

run() {
    echo "[docker-start] >>> $*"
    # Capture the status directly: inside `if ! cmd; then`, $? is the negated
    # result (0), which made a failed step exit the container with success.
    "$@"
    rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "[docker-start] !!! FAILED (exit $rc): $*"
        exit "$rc"
    fi
}

run python manage.py migrate --no-input
if [ -n "${AI_LAB_FEEDBACK_DATABASE_URL:-}" ]; then
    run python manage.py migrate ai_feedback --database=ai_feedback --no-input
fi
if [ -n "${REFERENCE_SEARCH_DATABASE_URL:-}" ]; then
    run python manage.py migrate --database=reference_search --no-input
fi
# Existing MySQL mirrors need a title-only index before serving searches.
# No-op when UpToDate uses the read-only SQLite snapshot.
run python manage.py ensure_uptodate_search_index
# Creates the Postgres cache table(s) when CACHE_BACKEND is the DatabaseCache
# (the no-Redis deployment). No-op for a Redis cache.
run python manage.py createcachetable
run python manage.py load_atc_reference
# Starting content for the public site (menus, home blocks, pages); only fills what is empty.
run python manage.py seed_website
# Must run here, not at build time: production settings use WhiteNoise's
# ManifestStaticFilesStorage, so the staticfiles.json manifest has to be built
# under the production settings module (the image builds it under local, which
# has no manifest -> admin / browsable API / Swagger UI 500 without this).
run python manage.py collectstatic --no-input

# Build the UpToDate search caches in the background: the first search after a
# deploy otherwise pays to read the whole fts table from the remote mirror while
# every other UpToDate request waits behind it. Never blocks or fails the boot.
if [ -n "${UPTODATE_MYSQL_URL:-}" ] || [ -n "${UPTODATE_DB_DIR:-}" ]; then
    ( timeout 120 python manage.py warm_uptodate_search >/dev/null 2>&1 || true ) &
fi

# Build the Persian lexicon once, before any web worker starts. Without this
# every ASGI worker builds its own ~111MB copy on boot (~100s each, measured in
# production), and a search that arrives during that build waits on the lexicon
# lock. The pickle is written to AI_LAB_LEXICON_CACHE_DIR; later workers and
# restarts load it in seconds. A failure is non-fatal: the worker falls back to
# building on its first search.
if [ "${AI_LAB_ENABLED:-False}" = "True" ]; then
    echo "[docker-start] >>> warm_ai_lab_lexicon cache=${AI_LAB_LEXICON_CACHE_DIR:-default}"
    timeout "${AI_LAB_LEXICON_WARMUP_TIMEOUT_SECONDS:-240}" \
        python manage.py shell -c "from apps.ai_lab.warmup import warm_lexicon; print('[docker-start] lexicon warmed:', warm_lexicon())" \
        || echo "[docker-start] !!! lexicon warmup skipped or failed; workers will build on demand"
fi

if [ "${SERVICE_ROLE:-web}" = "web-with-ai-worker" ]; then
    exec python "$(dirname "$0")/container_runtime.py"
fi
exec bash "$(dirname "$0")/web-start.sh"
