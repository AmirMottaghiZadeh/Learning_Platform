from .base import *
from decouple import config
from django.core.exceptions import ImproperlyConfigured
from config.security import (
    validate_production_broker,
    validate_production_cache,
    validate_production_secret_key,
)

DEBUG = False
if AI_LAB_LOCAL_LEXICAL_PILOT:
    raise ImproperlyConfigured("Lexical pilot mode cannot run with production settings.")

# The tag-scoped hybrid pipeline is the only production search path. The
# legacy outline engine and the free agent loop stay in the tree for local
# work, evaluation and a deliberate rollback, but a deploy must opt in to
# them explicitly instead of falling back through a missing variable.
if AI_LAB_ENABLED and (AI_LAB_SEARCH_ENGINE != "hybrid" or not AI_LAB_TAG_SCOPED_SEARCH) \
        and not config("AI_LAB_ALLOW_LEGACY_PIPELINE", default=False, cast=bool):
    raise ImproperlyConfigured(
        "Production search requires the hybrid tag-scoped pipeline; "
        "set AI_LAB_ALLOW_LEGACY_PIPELINE=True only for a deliberate rollback.")

# Plan features and quotas must be enforced in the deployed application. The
# console can still override this value explicitly through BillingSettings.
BILLING_ENFORCEMENT_ENABLED = config("BILLING_ENFORCEMENT_ENABLED", default=True, cast=bool)

SECRET_KEY = validate_production_secret_key(SECRET_KEY)
CACHES = validate_production_cache(CACHES)

# Deliberate opt-out for single-container deployments with no message broker
# available (e.g. a PaaS that only allows one app + one database). The operator
# accepts that background jobs run synchronously inside the web request. A
# Postgres-backed shared cache (CACHE_BACKEND=django.core.cache.backends.db.
# DatabaseCache) still satisfies validate_production_cache, so throttling and
# caching keep working across Gunicorn workers.
CELERY_RUN_TASKS_IN_REQUEST = config("CELERY_RUN_TASKS_IN_REQUEST", default=False, cast=bool)
if CELERY_RUN_TASKS_IN_REQUEST:
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
else:
    CELERY_BROKER_URL = validate_production_broker(
        CELERY_BROKER_URL,
        task_always_eager=CELERY_TASK_ALWAYS_EAGER,
    )

READINESS_REQUIRE_CACHE = config("READINESS_REQUIRE_CACHE", default=True, cast=bool)
READINESS_REQUIRE_BROKER = config(
    "READINESS_REQUIRE_BROKER",
    default=not CELERY_RUN_TASKS_IN_REQUEST,
    cast=bool,
)
QUIZ_API_ENABLED = config("QUIZ_API_ENABLED", default=False, cast=bool)
FLASHCARDS_API_ENABLED = config("FLASHCARDS_API_ENABLED", default=False, cast=bool)
SUPPLEMENTS_API_ENABLED = config("SUPPLEMENTS_API_ENABLED", default=True, cast=bool)
DATA_QUALITY_CENTER_ENABLED = config("DATA_QUALITY_CENTER_ENABLED", default=True, cast=bool)
if BILLING_GATEWAY == "fake":
    raise ImproperlyConfigured("BILLING_GATEWAY=fake approves every payment; it is for development only.")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)
SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=31536000, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = config("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True, cast=bool)
SECURE_HSTS_PRELOAD = config("SECURE_HSTS_PRELOAD", default=True, cast=bool)
SECURE_CONTENT_TYPE_NOSNIFF = True
# Zibal requires the registered site origin in the Referer header when the
# browser follows its payment redirect. Sending only the origin avoids leaking
# checkout paths while keeping that validation possible.
SECURE_REFERRER_POLICY = "origin"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = "DENY"

LOGGING["handlers"]["console"]["formatter"] = "json"

STORAGES["staticfiles"]["BACKEND"] = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# DRF's default renderers include BrowsableAPIRenderer, which content
# negotiation picks whenever a client's Accept header prefers HTML over JSON
# -- i.e. every time a browser is pointed at an endpoint directly, as opposed
# to a real client (the app, curl, an uptime-checker) that asks for JSON.
# That HTML page pulls in DRF's own static assets (bootstrap.min.css, ...),
# which CompressedManifestStaticFilesStorage above requires to already be in
# its hashed manifest -- collectstatic doesn't reliably put them there, so
# rendering the page 500s with "Missing staticfiles manifest entry". This is
# a pure JSON API with no use for the browsable HTML view in production
# anyway, so the simplest fix is to never offer it there; local dev (using
# base.py's defaults) keeps it for convenience.
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = ["rest_framework.renderers.JSONRenderer"]

if AI_LAB_ENABLED and AI_LAB_SEARCH_ENGINE == "hybrid":
    if not REFERENCE_SEARCH_DATABASE_URL:
        raise ImproperlyConfigured("Hybrid search requires REFERENCE_SEARCH_DATABASE_URL.")
    if CELERY_TASK_ALWAYS_EAGER:
        raise ImproperlyConfigured("Search never runs inside the request; eager execution is unsupported.")
    # "thread" runs searches in the web process's own thread pool: one lexicon
    # per process shared by every concurrent search, instead of one process
    # per search. "celery" keeps the separate worker, whose concurrency is the
    # real capacity ceiling.
    if AI_LAB_EXECUTOR not in {"celery", "thread"}:
        raise ImproperlyConfigured("AI_LAB_EXECUTOR must be celery or thread.")
    if not AI_LAB_EVENT_REDIS_URL or any("redis" not in CACHES[name]["BACKEND"].lower() for name in ["throttle", "ai_lab"]):
        raise ImproperlyConfigured("Hybrid search requires shared Redis for event delivery, leases and cache.")
