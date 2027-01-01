import sys
from pathlib import Path
from corsheaders.defaults import default_headers
from decouple import config
import dj_database_url

RUNNING_TESTS = "test" in sys.argv

BASE_DIR = Path(__file__).resolve().parents[2]
SECRET_KEY = config("SECRET_KEY", default="dev-secret")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")
ENVIRONMENT = config("ENVIRONMENT", default="local")
APP_VERSION = config("APP_VERSION", default="0.1.0")
RELEASE_SHA = config("RELEASE_SHA", default="local")

# Operator alerts (Telegram and Bale share the Bot API). Empty values disable
# a channel, so an unconfigured deployment simply stays silent.
ALERT_TELEGRAM_BOT_TOKEN = config("ALERT_TELEGRAM_BOT_TOKEN", default="")
ALERT_TELEGRAM_CHAT_ID = config("ALERT_TELEGRAM_CHAT_ID", default="")
ALERT_BALE_BOT_TOKEN = config("ALERT_BALE_BOT_TOKEN", default="")
ALERT_BALE_CHAT_ID = config("ALERT_BALE_CHAT_ID", default="")
# `manage.py watch_database`: an uptime below this counts as a fresh restart,
# and the same alert is not repeated within the cooldown window.
DB_WATCH_MIN_UPTIME_SECONDS = config("DB_WATCH_MIN_UPTIME_SECONDS", default=900, cast=int)
DB_WATCH_COOLDOWN_SECONDS = config("DB_WATCH_COOLDOWN_SECONDS", default=3600, cast=int)

# Thresholds for the ops heartbeat (`manage.py watch_database`).
OPS_CONNECTION_WARN_RATIO = config("OPS_CONNECTION_WARN_RATIO", default=0.8, cast=float)
OPS_LONG_QUERY_SECONDS = config("OPS_LONG_QUERY_SECONDS", default=60, cast=int)
OPS_DB_GROWTH_WARN_MB = config("OPS_DB_GROWTH_WARN_MB", default=1024, cast=int)
OPS_CHECKPOINT_WRITE_WARN_MS = config("OPS_CHECKPOINT_WRITE_WARN_MS", default=2000, cast=int)
OPS_QUEUE_WARN_DEPTH = config("OPS_QUEUE_WARN_DEPTH", default=50, cast=int)
OPS_ERROR_RATE_WARN = config("OPS_ERROR_RATE_WARN", default=0.02, cast=float)
OPS_P95_WARN_MS = config("OPS_P95_WARN_MS", default=2000, cast=int)
OPS_BACKUP_MAX_AGE_HOURS = config("OPS_BACKUP_MAX_AGE_HOURS", default=48, cast=int)
OPS_BACKUP_DIR = config("OPS_BACKUP_DIR", default=str(BASE_DIR / "backups"))

# Read-only SQLite snapshot behind the supplement and herbal stores. The
# content pipeline writes it; the API only reads it.
SUPPLEMENTS_DB_PATH = config("SUPPLEMENTS_DB_PATH", default=str(BASE_DIR / "data" / "supplements_herbal.db"))

INSTALLED_APPS = [
    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",

    # Local apps
    "apps.core",
    "apps.accounts",
    "apps.drugs",
    "apps.lessons",
    "apps.supplements",
    "apps.progress",
    # Installed so their models/migrations exist; the API is gated by
    # QUIZ_API_ENABLED / FLASHCARDS_API_ENABLED (default off -> maintenance router).
    "apps.flashcards",  # Historical migrations only; no active models or API.
    "apps.quiz",
    # Internal ops tool; its URLs mount only when DATA_QUALITY_CENTER_ENABLED.
    "apps.data_quality_center",
    # Read-only access to the bundled UpToDate SQLite snapshot (no models).
    "apps.uptodate",
    # Same, for the Lexicomp drug-interactions snapshot.
    "apps.lexicomp",
    "apps.ai_lab",
    "apps.ai_retrieval",
    "apps.ai_wallet",
    "apps.ai_feedback",
    # Encrypted UpToDate/Lexicomp packages the app downloads for offline use.
    "apps.offline",
    # Interactive clinical calculators (Medscape/QxMD snapshot).
    "apps.calculators",
    # Medscape Diseases & Conditions / Guidelines reference articles.
    "apps.medscape",
    # Plans, products, payments and the superuser console at /ops/.
    "apps.billing",
    # The public site and blog (pharmenta.ir) and its panel (/panel/).
    "apps.website",
    "apps.manage",
    "apps.announcements",
    "apps.customer_club",
    "apps.activity",
    "apps.support",
]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Sends the site's domains (SITE_HOSTS) to the website urlconf; the API
    # host keeps the default one.
    "apps.website.middleware.SiteHostMiddleware",
    "apps.core.logging.RequestIdMiddleware",
    # Counts requests for the ops heartbeat. In-process only; a thread folds
    # the numbers into the cache once a minute.
    "apps.core.metrics.RequestMetricsMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # Compress API responses (JSON compresses 4-5x; nothing in front of the
    # app does it -- Runflare's proxy passes responses through as-is). Below
    # WhiteNoise so static files, which it serves pre-compressed, never reach
    # it. Django 5.x's GZipMiddleware pads responses against BREACH.
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.accounts.middleware.BrowserSessionMiddleware",
    "apps.activity.middleware.SiteActivityMiddleware",
    "apps.website.middleware.SiteMaintenanceMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True, "OPTIONS": {"context_processors": ["django.template.context_processors.debug", "django.template.context_processors.request", "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages", "apps.website.context.site", "apps.manage.context.shell"]}}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
DATABASE_URL = config("DATABASE_URL", default="postgresql://postgres:postgres@127.0.0.1:5432/pharmexa")
# Persistent connections in production; always 0 under the test runner, where a
# reused connection left mid-transaction by a TestCase can deadlock the TRUNCATE
# a following TransactionTestCase issues (Postgres has no lock timeout by default).
# Django in ASGI runs every sync request in a fresh thread and keeps the
# connection in that thread, so a positive age leaves an orphan socket behind
# when the thread ends: measured 70 idle connections in one night at almost no
# traffic. The web tier therefore uses a shared pool; workers release after
# each task. A nonzero age is only useful for a single long-lived process.
DB_CONN_MAX_AGE = config("DB_CONN_MAX_AGE", default=0, cast=int)
DB_POOL_ENABLED = config("DB_POOL_ENABLED", default=False, cast=bool)
DB_POOL_MIN_SIZE = config("DB_POOL_MIN_SIZE", default=1, cast=int)
DB_POOL_MAX_SIZE = config("DB_POOL_MAX_SIZE", default=10, cast=int)
DB_POOL_TIMEOUT = config("DB_POOL_TIMEOUT", default=10, cast=int)
# Fail a stuck query (or a blocked lock) instead of holding a pooled
# connection forever. Set either to 0 to disable that timeout.
DB_STATEMENT_TIMEOUT_MS = config("DB_STATEMENT_TIMEOUT_MS", default=120000, cast=int)
DB_LOCK_TIMEOUT_MS = config("DB_LOCK_TIMEOUT_MS", default=15000, cast=int)
DATABASES = {
    "default": dj_database_url.config(
        default=DATABASE_URL, conn_max_age=0 if RUNNING_TESTS else DB_CONN_MAX_AGE
    )
}
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True


def _apply_pool(database):
    """Give an alias one pool shared by every request thread.

    Django requires conn_max_age=0 with a pool: the pool, not the thread,
    owns the socket, so a request returning its connection to the pool never
    leaves it behind. Tests keep plain connections so a TransactionTestCase
    still sees an empty database.
    """
    if not DB_POOL_ENABLED or RUNNING_TESTS:
        return
    database["CONN_MAX_AGE"] = 0
    # The pool checks connections itself; the per-request health check would
    # run a SELECT 1 on every request instead.
    database["CONN_HEALTH_CHECKS"] = False
    database.setdefault("OPTIONS", {})["pool"] = {
        "min_size": DB_POOL_MIN_SIZE,
        "max_size": DB_POOL_MAX_SIZE,
        "timeout": DB_POOL_TIMEOUT,
    }


def _apply_query_timeouts(database):
    """Bound every query's runtime in production, local and tests alike.

    Tests previously got these only under RUNNING_TESTS; production had no
    statement timeout, so one stuck query could hold a pool connection until
    the pool (max 10) stalled every request.
    """
    parts = []
    options = (database.get("OPTIONS") or {}).get("options", "")
    if options:
        parts.append(options)
    if DB_STATEMENT_TIMEOUT_MS > 0:
        parts.append(f"-c statement_timeout={DB_STATEMENT_TIMEOUT_MS}")
    if DB_LOCK_TIMEOUT_MS > 0:
        parts.append(f"-c lock_timeout={DB_LOCK_TIMEOUT_MS}")
    if parts:
        database.setdefault("OPTIONS", {})["options"] = " ".join(parts)


_apply_pool(DATABASES["default"])
_apply_query_timeouts(DATABASES["default"])
REDIS_URL = config("REDIS_URL", default="")
CACHE_URL = config("CACHE_URL", default=REDIS_URL)
BROKER_URL = config("CELERY_BROKER_URL", default=REDIS_URL)

if CACHE_URL:
    CACHE_BACKEND = config(
        "CACHE_BACKEND",
        default="django.core.cache.backends.redis.RedisCache",
    )
    CACHE_LOCATION = config("CACHE_LOCATION", default=CACHE_URL)
else:
    CACHE_BACKEND = config(
        "CACHE_BACKEND",
        default="django.core.cache.backends.locmem.LocMemCache",
    )
    CACHE_LOCATION = config("CACHE_LOCATION", default="pharmexa-default-cache")

CACHE_KEY_PREFIX = config("CACHE_KEY_PREFIX", default=f"pharmexa:{ENVIRONMENT}")
CACHE_VERSION = config("CACHE_VERSION", default=1, cast=int)
CACHE_DEFAULT_TIMEOUT = config("CACHE_DEFAULT_TIMEOUT", default=300, cast=int)
THROTTLE_CACHE_URL = config("THROTTLE_CACHE_URL", default=CACHE_URL)

if THROTTLE_CACHE_URL:
    _throttle_cache = {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": THROTTLE_CACHE_URL,
        "KEY_PREFIX": f"{CACHE_KEY_PREFIX}:throttle",
        "VERSION": CACHE_VERSION,
    }
else:
    _throttle_cache = {
        "BACKEND": CACHE_BACKEND,
        "LOCATION": f"{CACHE_LOCATION}-throttle",
        "KEY_PREFIX": f"{CACHE_KEY_PREFIX}:throttle",
        "VERSION": CACHE_VERSION,
    }

CACHES = {
    "default": {
        "BACKEND": CACHE_BACKEND,
        "LOCATION": CACHE_LOCATION,
        "KEY_PREFIX": CACHE_KEY_PREFIX,
        "VERSION": CACHE_VERSION,
        "TIMEOUT": CACHE_DEFAULT_TIMEOUT,
    },
    "throttle": _throttle_cache,
}
# The answer cache may live on its own Redis instance. A different database
# number on the same instance does NOT isolate eviction: maxmemory and its
# policy apply to the whole instance. Point this at a separate instance (or
# run the lease instance with noeviction) when answer caching must never
# evict a job lease. Losing a lease is recoverable: _acquire_slot falls back
# to the persisted SearchRun.slot column.
AI_LAB_CACHE_URL = config("AI_LAB_CACHE_URL", default=THROTTLE_CACHE_URL)
_ai_lab_cache = {**_throttle_cache, "KEY_PREFIX": f"{CACHE_KEY_PREFIX}:ai-lab"}
if _ai_lab_cache["BACKEND"] == "django.core.cache.backends.redis.RedisCache":
    if AI_LAB_CACHE_URL:
        _ai_lab_cache["LOCATION"] = AI_LAB_CACHE_URL
    _ai_lab_cache["OPTIONS"] = {"socket_connect_timeout": 0.3, "socket_timeout": 0.3, "retry_on_timeout": False}
else:
    _ai_lab_cache["LOCATION"] = f"{CACHE_LOCATION}-ai-lab"
CACHES["ai_lab"] = _ai_lab_cache

# Background processing (Celery + Redis). Broker stays optional for local
# development, but production settings enforce a real broker.
CELERY_BROKER_URL = BROKER_URL or "memory://"
CELERY_RESULT_BACKEND = config("CELERY_RESULT_BACKEND", default="")
CELERY_TASK_ALWAYS_EAGER = config(
    "CELERY_TASK_ALWAYS_EAGER",
    default=not bool(BROKER_URL),
    cast=bool,
)
CELERY_TASK_EAGER_PROPAGATES = config(
    "CELERY_TASK_EAGER_PROPAGATES",
    default=False,
    cast=bool,
)
CELERY_TASK_DEFAULT_QUEUE = "default"
# Declared outside the CELERY_ namespace: Celery expects ``task_queues`` to hold
# kombu Queue objects, which config/celery.py builds from these names.
PLATFORM_TASK_QUEUES = ("default", "events", "maintenance", "otp", "ai_search", "ai_indexing")
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = config(
    "CELERY_WORKER_PREFETCH_MULTIPLIER",
    default=1,
    cast=int,
)
CELERY_WORKER_MAX_TASKS_PER_CHILD = config(
    "CELERY_WORKER_MAX_TASKS_PER_CHILD",
    default=500,
    cast=int,
)
CELERY_TASK_SOFT_TIME_LIMIT = config("CELERY_TASK_SOFT_TIME_LIMIT", default=120, cast=int)
CELERY_TASK_TIME_LIMIT = config("CELERY_TASK_TIME_LIMIT", default=180, cast=int)
CELERY_BROKER_VISIBILITY_TIMEOUT = config(
    "CELERY_BROKER_VISIBILITY_TIMEOUT",
    default=CELERY_TASK_TIME_LIMIT * 4,
    cast=int,
)
CELERY_TASK_MAX_RETRIES = config("CELERY_TASK_MAX_RETRIES", default=5, cast=int)
CELERY_TASK_RETRY_BACKOFF_SECONDS = config(
    "CELERY_TASK_RETRY_BACKOFF_SECONDS",
    default=5,
    cast=int,
)
CELERY_TASK_RETRY_BACKOFF_MAX_SECONDS = config(
    "CELERY_TASK_RETRY_BACKOFF_MAX_SECONDS",
    default=600,
    cast=int,
)

READINESS_REQUIRE_CACHE = config("READINESS_REQUIRE_CACHE", default=bool(CACHE_URL), cast=bool)
READINESS_REQUIRE_BROKER = config("READINESS_REQUIRE_BROKER", default=False, cast=bool)

ASYNC_EMAIL_ENABLED = config("ASYNC_EMAIL_ENABLED", default=True, cast=bool)

# Throttle scopes that must never silently open when the shared counter store
# is unavailable. Abuse protection for these scopes fails closed.
THROTTLE_FAIL_CLOSED_SCOPES = [
    scope
    for scope in config(
        "THROTTLE_FAIL_CLOSED_SCOPES",
        default=(
            "auth_login,"
            "auth_register,"
            "auth_password_reset_request,"
            "auth_password_reset_confirm,"
            "auth_otp_request,"
            "auth_otp_verify,"
            "auth_password_set"
        ),
    ).split(",")
    if scope.strip()
]
LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Europe/Berlin"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
CORS_ALLOWED_ORIGINS = [o for o in config("CORS_ALLOWED_ORIGINS", default="").split(",") if o]
CORS_ALLOW_HEADERS = (*default_headers, "idempotency-key", "x-device-id", "x-client-platform", "x-device-os-version", "x-device-model")
CORS_ALLOW_CREDENTIALS = config("CORS_ALLOW_CREDENTIALS", default=False, cast=bool)
CSRF_TRUSTED_ORIGINS = [o for o in config("CSRF_TRUSTED_ORIGINS", default="").split(",") if o]
AUTH_ACCESS_TOKEN_TTL_MINUTES = config(
    "AUTH_ACCESS_TOKEN_TTL_MINUTES",
    default=15,
    cast=int,
)
AUTH_REFRESH_TOKEN_TTL_DAYS = config(
    "AUTH_REFRESH_TOKEN_TTL_DAYS",
    default=30,
    cast=int,
)
AUTH_MAX_ACTIVE_SESSIONS = config(
    "AUTH_MAX_ACTIVE_SESSIONS",
    default=2,
    cast=int,
)
SUPPORT_PUSH_NOTIFICATIONS_ENABLED = config("SUPPORT_PUSH_NOTIFICATIONS_ENABLED", default=False, cast=bool)
SUPPORT_WEB_PUSH_PUBLIC_KEY = config("SUPPORT_WEB_PUSH_PUBLIC_KEY", default="")
SUPPORT_WEB_PUSH_PRIVATE_KEY = config("SUPPORT_WEB_PUSH_PRIVATE_KEY", default="")
SUPPORT_WEB_PUSH_SUBJECT = config("SUPPORT_WEB_PUSH_SUBJECT", default="mailto:support@pharmenta.ir")
SUPPORT_EXPO_ACCESS_TOKEN = config("SUPPORT_EXPO_ACCESS_TOKEN", default="")
CLIENT_IP_TRUSTED_PROXIES = config(
    "CLIENT_IP_TRUSTED_PROXIES",
    default="127.0.0.1/32,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16",
)
AUTH_STEP_UP_TTL_MINUTES = config(
    "AUTH_STEP_UP_TTL_MINUTES",
    default=10,
    cast=int,
)
PASSWORD_RESET_TIMEOUT = config("PASSWORD_RESET_TIMEOUT", default=86400, cast=int)

# Sign-up and password reset by SMS code (apps.accounts.otp / .sms). The
# key and template come from the sms.ir panel and only ever from the
# environment. Without a key the codes are written to the log instead of
# sent -- right for development and tests, and refused by `check --deploy`.
SMSIR_API_KEY = config("SMSIR_API_KEY", default="")
SMSIR_VERIFY_URL = config("SMSIR_VERIFY_URL", default="https://api.sms.ir/v1/send/verify")
# The approved verify template, e.g. "کد ورود شما به فارمنتا: #CODE#".
SMSIR_OTP_TEMPLATE_ID = config("SMSIR_OTP_TEMPLATE_ID", default=0, cast=int)
SMSIR_OTP_PARAMETER = config("SMSIR_OTP_PARAMETER", default="CODE")
SMSIR_TIMEOUT_SECONDS = config("SMSIR_TIMEOUT_SECONDS", default=10, cast=int)
# Promotional SMS for the customer club (apps.customer_club). The panel can
# override the key and line; these environment values are the fallback.
SMSIR_LINE_NUMBER = config("SMSIR_LINE_NUMBER", default="")
SMSIR_BULK_URL = config("SMSIR_BULK_URL", default="https://api.sms.ir/v1/send/bulk")
SMSIR_CREDIT_URL = config("SMSIR_CREDIT_URL", default="https://api.sms.ir/v1/credit")
SMS_BACKEND = config("SMS_BACKEND", default="smsir" if SMSIR_API_KEY else "console")
OTP_CODE_LENGTH = config("OTP_CODE_LENGTH", default=5, cast=int)
OTP_TTL_SECONDS = config("OTP_TTL_SECONDS", default=120, cast=int)
OTP_MAX_ATTEMPTS = config("OTP_MAX_ATTEMPTS", default=5, cast=int)
OTP_RESEND_SECONDS = config("OTP_RESEND_SECONDS", default=60, cast=int)
OTP_MAX_PER_PHONE_PER_DAY = config("OTP_MAX_PER_PHONE_PER_DAY", default=8, cast=int)
# At most this many codes to one number in any OTP_WINDOW_SECONDS (3 in 10
# minutes), and a looser cap per address: a carrier puts many phones behind
# one address (CGNAT), so it only stops one source cycling through numbers.
# The address cap is set for a launch-sized burst -- a hundred people signing
# up together can share a handful of carrier addresses -- while the per-number
# limits above keep one source from burning SMS credit.
OTP_WINDOW_SECONDS = config("OTP_WINDOW_SECONDS", default=600, cast=int)
OTP_MAX_PER_PHONE_PER_WINDOW = config("OTP_MAX_PER_PHONE_PER_WINDOW", default=3, cast=int)
OTP_MAX_PER_IP_PER_WINDOW = config("OTP_MAX_PER_IP_PER_WINDOW", default=100, cast=int)
# Delivery retries for a queued code. A code lives OTP_TTL_SECONDS (120), so
# the budget is seconds: 2s, 4s, 8s and then the row is dropped.
OTP_SEND_MAX_RETRIES = config("OTP_SEND_MAX_RETRIES", default=3, cast=int)
# Threads in the dedicated OTP sender. Each send is a blocking provider call,
# so this is also how many codes can be in flight at once.
OTP_WORKER_CONCURRENCY = config("OTP_WORKER_CONCURRENCY", default=40, cast=int)
# New accounts sign up with a mobile number; the old email sign-up endpoint
# stays off unless switched back on.
AUTH_EMAIL_REGISTRATION_ENABLED = config("AUTH_EMAIL_REGISTRATION_ENABLED", default=False, cast=bool)
PASSWORD_RESET_FRONTEND_URL = config("PASSWORD_RESET_FRONTEND_URL", default="http://localhost:8081")
AUTH_EMAIL_OTP_ENABLED = config("AUTH_EMAIL_OTP_ENABLED", default=True, cast=bool)
EMAIL_OTP_CODE_LENGTH = config("EMAIL_OTP_CODE_LENGTH", default=6, cast=int)
EMAIL_OTP_TTL_SECONDS = config("EMAIL_OTP_TTL_SECONDS", default=300, cast=int)
EMAIL_CREDENTIALS_FILE = config("EMAIL_CREDENTIALS_FILE", default="")
from config.email_config import LOCAL_FROM_EMAIL, SMTP_BACKEND, private_email_settings
_private_mail = private_email_settings(EMAIL_CREDENTIALS_FILE)
EMAIL_HOST = config("EMAIL_HOST", default="") or _private_mail.get("EMAIL_HOST", "")
_default_email_backend = SMTP_BACKEND if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend"
EMAIL_BACKEND = config("EMAIL_BACKEND", default=_private_mail.get("EMAIL_BACKEND", _default_email_backend))
EMAIL_PORT = config("EMAIL_PORT", default=_private_mail.get("EMAIL_PORT", 587), cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="") or _private_mail.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="") or _private_mail.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=_private_mail.get("EMAIL_USE_SSL", False), cast=bool)
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=_private_mail.get("EMAIL_USE_TLS", not EMAIL_USE_SSL), cast=bool)
EMAIL_TIMEOUT = config("EMAIL_TIMEOUT", default=10, cast=int)
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default=_private_mail.get("DEFAULT_FROM_EMAIL", LOCAL_FROM_EMAIL))
if RUNNING_TESTS:
    EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
# Data Quality Center governance
DATA_QUALITY_MIN_REASON_LENGTH = config(
    "DATA_QUALITY_MIN_REASON_LENGTH",
    default=12,
    cast=int,
)

# Quiz routes return a 503 envelope until explicitly enabled.
QUIZ_API_ENABLED = config("QUIZ_API_ENABLED", default=False, cast=bool)
# Supplement and herbal monograph routes: set SUPPLEMENTS_API_ENABLED=False to
# switch both stores off (503 FEATURE_NOT_AVAILABLE + coming-soon tiles).
SUPPLEMENTS_API_ENABLED = config("SUPPLEMENTS_API_ENABLED", default=True, cast=bool)
# The staff console at /ops/data-quality/ -- on unless switched off; every
# page needs a staff login, and applying a change needs a superuser.
DATA_QUALITY_CENTER_ENABLED = config("DATA_QUALITY_CENTER_ENABLED", default=True, cast=bool)

# Billing. With enforcement off (the default) every learner keeps full
# access whatever the plans say -- turn it on once the free plan and the
# paid plans are set up in the console. The console itself (/ops/, superusers
# only) is on unless switched off.
BILLING_ENFORCEMENT_ENABLED = config("BILLING_ENFORCEMENT_ENABLED", default=False, cast=bool)
BILLING_CONSOLE_ENABLED = config("BILLING_CONSOLE_ENABLED", default=True, cast=bool)
# "zarinpal" or, for local development and tests only, "fake".
BILLING_GATEWAY = config("BILLING_GATEWAY", default="zarinpal")
BILLING_GATEWAY_TIMEOUT_SECONDS = config("BILLING_GATEWAY_TIMEOUT_SECONDS", default=15, cast=int)
ZARINPAL_MERCHANT_ID = config("ZARINPAL_MERCHANT_ID", default="")
ZARINPAL_SANDBOX = config("ZARINPAL_SANDBOX", default=False, cast=bool)
ZIBAL_MERCHANT = config("ZIBAL_MERCHANT", default="")
ZIBAL_MERCHANT_ID = config("ZIBAL_MERCHANT_ID", default=ZIBAL_MERCHANT)
ZIBAL_SANDBOX = config("ZIBAL_SANDBOX", default=False, cast=bool)
# Where the "back to the app" button on the payment result page leads.
BILLING_RETURN_URL = config("BILLING_RETURN_URL", default="http://localhost:8081")

# Directory holding the UpToDate snapshot (fts.db, content.db, toc.db, info.json).
# The /uptodate/ endpoints answer 503 when the files are not present.
UPTODATE_DB_DIR = config(
    "UPTODATE_DB_DIR",
    default="/home/amir/Documents/UpToDate",
)

# Remote mirror of the same snapshot, for hosts (Render) with no local disk
# for a multi-GB dataset. When set, apps.uptodate.services reads from this
# MySQL database instead of the local SQLite files above -- see
# apps.uptodate.migrate_to_mysql for how it's populated.
UPTODATE_MYSQL_URL = config("UPTODATE_MYSQL_URL", default="")
# Socket timeouts for that mirror. Without them a stalled query blocks the
# worker until the OS gives up (minutes); with them it fails fast and retries.
UPTODATE_MYSQL_TIMEOUT_SECONDS = config("UPTODATE_MYSQL_TIMEOUT_SECONDS", default=15, cast=int)
# Connections one web worker may hold at once. Searches used to serialise on a
# single connection behind a process-wide lock; a small pool removes that.
UPTODATE_MYSQL_POOL_SIZE = config("UPTODATE_MYSQL_POOL_SIZE", default=4, cast=int)

# Directory holding the Lexicomp drug-interactions snapshot (interact.db,
# info.json). The /lexicomp/ endpoints answer 503 when it is not present.
LEXICOMP_DB_DIR = config(
    "LEXICOMP_DB_DIR",
    default="/home/amir/Documents/Lexicomp_Drug_Interactions",
)

# Offline packages (apps.offline): encrypted UpToDate/Lexicomp downloads.
# OFFLINE_PACKAGE_SECRET derives every build's key -- the same value must be
# set where packages are built (manage.py build_offline_package) and on the
# API server, and never change while built packages are in use.
OFFLINE_PACKAGE_SECRET = config("OFFLINE_PACKAGE_SECRET", default="")
# The private S3-compatible bucket (Runflare Object Storage) holding the
# uploaded packages; the app downloads from it with presigned links.
OFFLINE_S3_ENDPOINT_URL = config("OFFLINE_S3_ENDPOINT_URL", default="")
OFFLINE_S3_BUCKET = config("OFFLINE_S3_BUCKET", default="")
OFFLINE_S3_ACCESS_KEY_ID = config("OFFLINE_S3_ACCESS_KEY_ID", default="")
OFFLINE_S3_SECRET_ACCESS_KEY = config("OFFLINE_S3_SECRET_ACCESS_KEY", default="")
OFFLINE_S3_REGION = config("OFFLINE_S3_REGION", default="")
# "path" suits most S3-compatible services; "virtual" for bucket subdomains.
OFFLINE_S3_ADDRESSING_STYLE = config("OFFLINE_S3_ADDRESSING_STYLE", default="path")
# Optional: the host the app downloads from, e.g. a custom domain in front of
# the bucket. Links are still signed for OFFLINE_S3_ENDPOINT_URL and only their
# scheme and host are swapped, which works when that domain's proxy forwards
# with the endpoint's own Host header -- Runflare's custom domains do. Setting
# the custom domain as the endpoint instead breaks every signature.
OFFLINE_S3_DOWNLOAD_URL = config("OFFLINE_S3_DOWNLOAD_URL", default="")
# Folder inside the bucket the package tree was uploaded under ("" = root).
OFFLINE_S3_PREFIX = config("OFFLINE_S3_PREFIX", default="")
# Development only: serve a locally built package tree instead of a bucket.
OFFLINE_PACKAGES_DIR = config("OFFLINE_PACKAGES_DIR", default="")
OFFLINE_LICENSE_DAYS = config("OFFLINE_LICENSE_DAYS", default=30, cast=int)
OFFLINE_URL_TTL_SECONDS = config("OFFLINE_URL_TTL_SECONDS", default=24 * 3600, cast=int)

# EmailOrUsernameBackend first: the product only shows/asks for "email" (see
# apps.accounts.backends for why the derived `username` field alone isn't
# enough), but ModelBackend stays listed so anything that genuinely
# authenticates by the real username (e.g. the Django admin) keeps working.
AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.EmailOrUsernameBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Shortest password accepted anywhere (sign-up, reset, choosing one after an
# SMS sign-up) -- and the only rule: any password of this length is fine.
# The common-password, all-digits and looks-like-your-name checks were
# dropped on purpose; the sign-in throttles and the SMS limits are what
# protect an account, not a strict password policy.
AUTH_PASSWORD_MIN_LENGTH = config("AUTH_PASSWORD_MIN_LENGTH", default=6, cast=int)
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": AUTH_PASSWORD_MIN_LENGTH},
    },
]
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.SessionTokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.DefaultPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "apps.core.exceptions.platform_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Each rate can be changed, or every limit switched off, in /manage/
    # (App -> request limits: apps.core.ratelimit); these are the defaults.
    "DEFAULT_THROTTLE_CLASSES": [
        "apps.core.throttling.DistributedAnonRateThrottle",
        "apps.core.throttling.DistributedUserRateThrottle",
        "apps.core.throttling.DistributedScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": config("DRF_ANON_THROTTLE_RATE", default="1000/hour"),
        # every request of one signed-in user; none by default
        "user": config("DRF_USER_THROTTLE_RATE", default="") or None,
        "burst": config("DRF_BURST_THROTTLE_RATE", default="120/min"),
        "sustained": config("DRF_SUSTAINED_THROTTLE_RATE", default="5000/day"),
        "auth_login": config("DRF_AUTH_LOGIN_THROTTLE_RATE", default="5/min"),
        "guest_session": config("DRF_GUEST_SESSION_THROTTLE_RATE", default="20/hour"),
        "auth_register": config("DRF_AUTH_REGISTER_THROTTLE_RATE", default="5/hour"),
        "auth_password_reset_request": config(
            "DRF_AUTH_PASSWORD_RESET_REQUEST_THROTTLE_RATE",
            default="3/hour",
        ),
        "auth_password_reset_confirm": config(
            "DRF_AUTH_PASSWORD_RESET_CONFIRM_THROTTLE_RATE",
            default="5/hour",
        ),
        # Per client address. Each number also has its own resend gap and
        # daily cap (OTP_*), which is what really protects the SMS credit --
        # these stay loose enough for many phones behind one carrier NAT, and
        # for a launch-sized burst: a hundred people can sign up from a
        # handful of addresses inside one minute.
        "auth_otp_request": config("DRF_AUTH_OTP_REQUEST_THROTTLE_RATE", default="300/hour"),
        "auth_otp_verify": config("DRF_AUTH_OTP_VERIFY_THROTTLE_RATE", default="300/hour"),
        "auth_password_set": config("DRF_AUTH_PASSWORD_SET_THROTTLE_RATE", default="300/hour"),
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Learning Platform API",
    "DESCRIPTION": "Versioned API contract for the reusable Learning Platform and Pharmenta reference implementation.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "PREPROCESSING_HOOKS": [
        "apps.core.schema.filter_versioned_api_paths",
    ],
    # Choice sets that share a field name across apps would otherwise get
    # hashed enum names like "KindA76Enum": "kind" (Medscape article vs
    # Lexicomp drug) and "field" (drug-profile clinical fields vs the quiz
    # bank's subset).
    "ENUM_NAME_OVERRIDES": {
        "MedscapeArticleKindEnum": "apps.medscape.models.Article.KIND_CHOICES",
        "ClinicalFieldEnum": "apps.drugs.models.CLINICAL_FIELDS",
        "QuizBankFieldEnum": "apps.quiz.models.BANK_FIELD_CHOICES",
    },
}

LOG_LEVEL = config("LOG_LEVEL", default="INFO")
LOG_FORMAT = config("LOG_FORMAT", default="plain")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_context": {
            "()": "apps.core.logging.RequestContextFilter",
        },
    },
    "formatters": {
        "structured": {
            "format": "%(asctime)s %(levelname)s request_id=%(request_id)s %(name)s %(message)s",
        },
        "json": {
            "()": "apps.core.logging.JsonFormatter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if LOG_FORMAT == "json" else "structured",
            "filters": ["request_context"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "apps": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}

# The public website (apps.website). Requests whose Host is one of SITE_HOSTS
# get the site and its panel; any other host (api.pharmenta.ir) the API.
# `site.localhost` resolves to 127.0.0.1 in browsers, so the site can be tried
# locally next to the API.
SITE_HOSTS = [h.strip().lower() for h in config("SITE_HOSTS", default="pharmenta.ir,site.localhost").split(",") if h.strip()]
# Where "web app" buttons on the site lead.
SITE_APP_URL = config("SITE_APP_URL", default="https://app.pharmenta.ir")
# The site's own public origin, for canonical links, the sitemap and the feed.
SITE_PUBLIC_URL = config("SITE_PUBLIC_URL", default="https://pharmenta.ir")
# Where the admin lives (apps.manage): the site's old /panel/ and /ops/
# addresses send here.
MANAGE_PUBLIC_URL = config(
    "MANAGE_PUBLIC_URL",
    default="http://127.0.0.1:8000/manage" if ENVIRONMENT == "local" else "https://api.pharmenta.ir/manage",
)
# The public drug pages on the site (/drugs/): only drugs with an ATC code
# under one of these prefixes get a page. Opened one category at a time, so
# each can be reviewed before Google sees it; everything else stays in the app.
SITE_DRUG_ATC_PREFIXES = [
    p.strip().upper() for p in config("SITE_DRUG_ATC_PREFIXES", default="J01").split(",") if p.strip()
]
# Who the site names as the author of its drug pages and of articles that
# have no named author.
SITE_EDITORIAL_NAME = config("SITE_EDITORIAL_NAME", default="تیم علمی فارمنتا")

# Reference-only smart search. Credentials are never sent to the app.
AI_LAB_ENABLED = config("AI_LAB_ENABLED", default=False, cast=bool)
# Explicit public access for registered accounts; independent of pilot cohorts.
AI_LAB_PUBLIC_ENABLED = config("AI_LAB_PUBLIC_ENABLED", default=False, cast=bool)
AI_LAB_PREWARM_ENABLED = config("AI_LAB_PREWARM_ENABLED", default=False, cast=bool)
# The built Persian lexicon is cached here so a worker restart loads it
# instead of reading the whole alias catalog again. Empty means BASE_DIR/.cache;
# point it at a persistent volume in production.
AI_LAB_LEXICON_CACHE_DIR = config("AI_LAB_LEXICON_CACHE_DIR", default="").strip()
# Prepared sources are read when a compatible, complete generation is active.
AI_LAB_PREPROCESSED_MODE = config("AI_LAB_PREPROCESSED_MODE", default="prefer").strip().lower()
AI_LAB_USER_IDS = {s.strip() for s in config("AI_LAB_USER_IDS", default="").split(",") if s.strip()}
AI_LAB_CREDENTIALS_FILE = config("AI_LAB_CREDENTIALS_FILE", default="")
# Generic server configuration; the Luna-named variables remain legacy fallbacks.
AI_LAB_MODEL = config("AI_LAB_MODEL", default="gpt-6-luna").strip()
# Explicit response IDs for gateways whose request and response model names differ.
# Empty keeps strict matching against AI_LAB_MODEL (and its dated snapshots).
AI_LAB_RESPONSE_MODEL_ALIASES = tuple(
    value.strip() for value in config("AI_LAB_RESPONSE_MODEL_ALIASES", default="").split(",") if value.strip()
)
AI_LAB_API_KEY = config("AI_LAB_API_KEY", default="")
AI_LAB_REASONING_EFFORT = config("AI_LAB_REASONING_EFFORT", default=None)
# Live question analysis (first planning call) uses reasoning_effort=low even
# when the writer uses no reasoning; the source tag queries benefit from it.
AI_LAB_PLANNER_REASONING_EFFORT = config("AI_LAB_PLANNER_REASONING_EFFORT", default="low").strip().lower()
AI_LAB_LUNA_API_KEY = config("AI_LAB_LUNA_API_KEY", default="")
AI_LAB_LUNA_REASONING_EFFORT = config("AI_LAB_LUNA_REASONING_EFFORT", default="low").strip().lower()
AI_LAB_BASE_URL = config("AI_LAB_BASE_URL", default="https://api.gapgpt.app/v1").strip()
# Active smart-search chat provider: "gapgpt" or "tars". The manage dashboard
# can override this at runtime; this environment value is the startup default.
AI_LAB_PROVIDER = config("AI_LAB_PROVIDER", default="gapgpt").strip().lower()
# One re-ask when the provider cuts a stream off before its terminator (0 disables).
AI_LAB_STREAM_RETRY_ATTEMPTS = config("AI_LAB_STREAM_RETRY_ATTEMPTS", default=1, cast=int)
AI_LAB_TARS_BASE_URL = config("AI_LAB_TARS_BASE_URL", default="https://api.tars.chat/v1").strip()
AI_LAB_TARS_MODEL = config("AI_LAB_TARS_MODEL", default="qwen3.8-flash").strip()
AI_LAB_TARS_API_KEY = config("AI_LAB_TARS_API_KEY", default="")
AI_LAB_TARS_REASONING_EFFORT = config("AI_LAB_TARS_REASONING_EFFORT", default="").strip().lower()
AI_LAB_TARS_PLANNER_REASONING_EFFORT = config("AI_LAB_TARS_PLANNER_REASONING_EFFORT", default="").strip().lower()
AI_LAB_TIMEOUT_SECONDS = config("AI_LAB_TIMEOUT_SECONDS", default=90, cast=int)
# Wall-clock ceiling for one search. It is a safety net, not a target: a
# normal hybrid search takes ~45s. Zero disables the ceiling.
AI_LAB_TOTAL_TIMEOUT_SECONDS = config("AI_LAB_TOTAL_TIMEOUT_SECONDS", default=120, cast=float)
AI_LAB_MIN_CALL_BUDGET_SECONDS = config("AI_LAB_MIN_CALL_BUDGET_SECONDS", default=1, cast=float)
AI_LAB_MAX_PROVIDER_REQUESTS = config("AI_LAB_MAX_PROVIDER_REQUESTS", default=12, cast=int)
AI_LAB_HTTP_POOL_ENABLED = config("AI_LAB_HTTP_POOL_ENABLED", default=True, cast=bool)
AI_LAB_HTTP_KEEPALIVE_SECONDS = config("AI_LAB_HTTP_KEEPALIVE_SECONDS", default=30, cast=float)
AI_LAB_HTTP_DRAIN_SECONDS = config("AI_LAB_HTTP_DRAIN_SECONDS", default=1, cast=float)
AI_LAB_STREAM_FLUSH_SECONDS = config("AI_LAB_STREAM_FLUSH_SECONDS", default=0.1, cast=float)
AI_LAB_CANCEL_POLL_SECONDS = config("AI_LAB_CANCEL_POLL_SECONDS", default=0.25, cast=float)
AI_LAB_RESPONSE_CACHE_ENABLED = config("AI_LAB_RESPONSE_CACHE_ENABLED", default=True, cast=bool)
AI_LAB_RESPONSE_CACHE_TTL_SECONDS = config("AI_LAB_RESPONSE_CACHE_TTL_SECONDS", default=300, cast=int)
AI_LAB_MAX_CONCURRENT_JOBS = config("AI_LAB_MAX_CONCURRENT_JOBS", default=2, cast=int)
# Hard ceiling on the number of slot names. It used to be the literal 16 in
# code; a deployment that sizes its workers and provider quota for more can
# raise it without touching code.
AI_LAB_MAX_CONCURRENT_SLOTS = config("AI_LAB_MAX_CONCURRENT_SLOTS", default=64, cast=int)
# In-process execution: one thread per concurrent search, sharing the
# process's lexicon instead of forking a process per search. Zero keeps the
# old pool size (slots capped by AI_LAB_MAX_CONCURRENT_JOBS).
AI_LAB_EXECUTOR_THREADS = config("AI_LAB_EXECUTOR_THREADS", default=0, cast=int)
# Accepted searches per account per clock hour; past it the API answers 429
# AI_LAB_LIMIT. It counts admissions, so a queued search uses one unit of the cap.
AI_LAB_HOURLY_LIMIT = config("AI_LAB_HOURLY_LIMIT", default=20, cast=int)
AI_LAB_ROLLOUT_PERCENT = config("AI_LAB_ROLLOUT_PERCENT", default=0, cast=int)
AI_LAB_RELEASE_APPROVAL_FILE = config("AI_LAB_RELEASE_APPROVAL_FILE", default="")
AI_LAB_FRONTEND_BUNDLE_SHA256 = config("AI_LAB_FRONTEND_BUNDLE_SHA256", default="").strip()
# The site's own hosts (and www.<host>, which redirects to it) are always valid
# hosts and trusted origins for its forms.
_site_extra = [f"www.{h}" for h in SITE_HOSTS if not h.endswith("localhost")]
ALLOWED_HOSTS = list(dict.fromkeys([*ALLOWED_HOSTS, *SITE_HOSTS, *_site_extra]))
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([
    *CSRF_TRUSTED_ORIGINS, *[f"https://{h}" for h in SITE_HOSTS if not h.endswith("localhost")],
]))

# A separate physical database: never place feedback tables in the application DB.
from copy import deepcopy
from django.core.exceptions import ImproperlyConfigured
AI_LAB_FEEDBACK_DATABASE_URL = config("AI_LAB_FEEDBACK_DATABASE_URL", default="")
AI_LAB_FEEDBACK_ENABLED = config("AI_LAB_FEEDBACK_ENABLED", default=bool(AI_LAB_FEEDBACK_DATABASE_URL) or ENVIRONMENT == "local", cast=bool)
if AI_LAB_FEEDBACK_DATABASE_URL:
    _feedback_db = dj_database_url.parse(AI_LAB_FEEDBACK_DATABASE_URL, conn_max_age=0)
else:
    _feedback_db = deepcopy(DATABASES["default"])
    if _feedback_db["ENGINE"].endswith("postgresql"):
        _feedback_db["NAME"] = str(_feedback_db["NAME"]) + "_ai_feedback"
    else:
        _feedback_db["NAME"] = str(BASE_DIR / "ai_feedback.sqlite3")
if AI_LAB_FEEDBACK_DATABASE_URL and not _feedback_db["ENGINE"].endswith("postgresql"):
    raise ImproperlyConfigured("AI feedback server storage must use PostgreSQL.")
def _feedback_identity(db):
    if db["ENGINE"].endswith("sqlite3"):
        return (db["ENGINE"], str(Path(db["NAME"]).resolve()))
    host = str(db.get("HOST") or "localhost").lower()
    host = "localhost" if host in {"127.0.0.1", "::1"} else host
    return (db["ENGINE"], host, str(db.get("PORT") or 5432), str(db["NAME"]))
if _feedback_identity(_feedback_db) == _feedback_identity(DATABASES["default"]):
    raise ImproperlyConfigured("AI feedback requires a separate database.")
_feedback_db["CONN_HEALTH_CHECKS"] = True
DATABASES["ai_feedback"] = _feedback_db
DATABASE_ROUTERS = ["apps.ai_retrieval.router.RetrievalRouter", "apps.ai_feedback.router.FeedbackRouter"]

if _feedback_db["ENGINE"].endswith("postgresql"):
    _feedback_db.setdefault("OPTIONS", {})["connect_timeout"] = 3
    _feedback_db["OPTIONS"]["options"] = _feedback_db["OPTIONS"].get("options", "") + " -c statement_timeout=5000 -c lock_timeout=3000"
_apply_pool(_feedback_db)

# Hybrid retrieval remains isolated from the ordinary app search and its snapshots.
REFERENCE_SEARCH_DATABASE_URL = config("REFERENCE_SEARCH_DATABASE_URL", default="")
AI_RETRIEVAL_DATABASE_ALIAS = "reference_search" if REFERENCE_SEARCH_DATABASE_URL else "default"
if REFERENCE_SEARCH_DATABASE_URL:
    DATABASES["reference_search"] = dj_database_url.parse(REFERENCE_SEARCH_DATABASE_URL, conn_max_age=0)
    if not DATABASES["reference_search"]["ENGINE"].endswith("postgresql"):
        raise ImproperlyConfigured("Reference search storage must use PostgreSQL.")
    if any(_feedback_identity(DATABASES["reference_search"]) == _feedback_identity(DATABASES[name])
           for name in ["default", "ai_feedback"]):
        raise ImproperlyConfigured("Reference search requires its own database, separate from application and feedback data.")
    DATABASES["reference_search"].setdefault("OPTIONS", {})["connect_timeout"] = 5
    _apply_pool(DATABASES["reference_search"])
AI_LAB_SEARCH_ENGINE = config("AI_LAB_SEARCH_ENGINE", default="hybrid").strip()
AI_LAB_LOCAL_LEXICAL_PILOT = config("AI_LAB_LOCAL_LEXICAL_PILOT", default=False, cast=bool)
if AI_LAB_LOCAL_LEXICAL_PILOT and ENVIRONMENT != "local":
    raise ImproperlyConfigured("Lexical pilot mode is restricted to the local environment.")
AI_LAB_EMBEDDING_BACKEND = config("AI_LAB_EMBEDDING_BACKEND", default="openai").strip()
AI_LAB_EMBEDDING_REMOTE_ENABLED = config("AI_LAB_EMBEDDING_REMOTE_ENABLED", default=False, cast=bool)
AI_LAB_LOCAL_EMBEDDING_DIR = config("AI_LAB_LOCAL_EMBEDDING_DIR", default="")
AI_LAB_LOCAL_EMBEDDING_THREADS = config("AI_LAB_LOCAL_EMBEDDING_THREADS", default=3, cast=int)
AI_LAB_LOCAL_EMBEDDING_BATCH_SIZE = config("AI_LAB_LOCAL_EMBEDDING_BATCH_SIZE", default=4, cast=int)
AI_LAB_EMBEDDING_BASE_URL = config("AI_LAB_EMBEDDING_BASE_URL", default=AI_LAB_BASE_URL).strip()
AI_LAB_EMBEDDING_MODEL = config("AI_LAB_EMBEDDING_MODEL", default="text-embedding-3-small").strip()
AI_LAB_EMBEDDING_API_KEY = config("AI_LAB_EMBEDDING_API_KEY", default="")
# Explicit media requests may use the media vector index; implicit figure
# attachment stays lexical so ordinary answers add no embedding call.
AI_LAB_MEDIA_VECTORS_ENABLED = config("AI_LAB_MEDIA_VECTORS_ENABLED", default=True, cast=bool)
AI_LAB_EMBEDDING_USE_CHAT_KEY = config("AI_LAB_EMBEDDING_USE_CHAT_KEY", default=False, cast=bool)
AI_LAB_EMBEDDING_DIMENSIONS = config("AI_LAB_EMBEDDING_DIMENSIONS", default=768, cast=int)
AI_LAB_EMBEDDING_REVISION = config("AI_LAB_EMBEDDING_REVISION", default="1")
# A search embeds its question twice (one per retrieval round) and a retry
# embeds it again; each remote call costs seconds. Zero disables the cache.
AI_LAB_EMBEDDING_CACHE_TTL_SECONDS = config("AI_LAB_EMBEDDING_CACHE_TTL_SECONDS", default=3600, cast=int)
AI_LAB_EMBEDDING_TIMEOUT_SECONDS = config("AI_LAB_EMBEDDING_TIMEOUT_SECONDS", default=30, cast=int)
# How long one retrieval round waits for its semantic (embedding) ranking.
# Keyword evidence inside the bound scope is already available; a slow or
# unavailable embedding degrades the round to lexical instead of stalling it.
AI_LAB_EMBEDDING_WAIT_SECONDS = config("AI_LAB_EMBEDDING_WAIT_SECONDS", default=6, cast=float)
# Article-scoped search has a fixed, small scope: wait even shorter.
AI_LAB_SCOPED_EMBEDDING_WAIT_SECONDS = config("AI_LAB_SCOPED_EMBEDDING_WAIT_SECONDS", default=4, cast=float)
# Bound the scoped pgvector similarity query so it cannot eat the deadline.
AI_LAB_VECTOR_STATEMENT_TIMEOUT_MS = config("AI_LAB_VECTOR_STATEMENT_TIMEOUT_MS", default=8000, cast=int)
AI_LAB_EMBEDDING_PRICE_PER_MILLION = config("AI_LAB_EMBEDDING_PRICE_PER_MILLION", default="")
AI_LAB_HYBRID_TOP_K = config("AI_LAB_HYBRID_TOP_K", default=0, cast=int)
AI_LAB_HYBRID_CANDIDATES = config("AI_LAB_HYBRID_CANDIDATES", default=0, cast=int)
AI_LAB_HYBRID_MIN_SIMILARITY = config("AI_LAB_HYBRID_MIN_SIMILARITY", default=0.25, cast=float)
# Score-driven selection replaces artificial per-article chunk caps (0 = disabled).
AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE = config("AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE", default=0, cast=int)
# Phase B: keep only the top fused candidates (semantic + lexical + curated)
# for downstream work; 0 disables the cap (legacy behaviour).
AI_LAB_HYBRID_CANDIDATE_POOL = config("AI_LAB_HYBRID_CANDIDATE_POOL", default=80, cast=int)
# A single FTS rank must never consume the search deadline. On timeout the
# lexical channel keeps its exact matches and semantic/curated fill the rest.
AI_LAB_LEXICAL_STATEMENT_TIMEOUT_MS = config("AI_LAB_LEXICAL_STATEMENT_TIMEOUT_MS", default=8000, cast=int)
# Existing article titles shown to the planner in its single call. The model may
# select article_ids from this list; no extra provider request is made.
AI_LAB_PLAN_CANDIDATE_ARTICLES = config("AI_LAB_PLAN_CANDIDATE_ARTICLES", default=32, cast=int)
AI_LAB_HYBRID_CONTEXT_TOKENS = config("AI_LAB_HYBRID_CONTEXT_TOKENS", default=16000, cast=int)
# The writer needs enough room for a complete multi-condition or multi-aspect
# answer; the evidence budget is separate and still bounded above.
AI_LAB_WRITER_MAX_TOKENS = config("AI_LAB_WRITER_MAX_TOKENS", default=4096, cast=int)
# When False, uncited writer paragraphs/headings/tails stay visible with empty
# source_ids instead of being cut after streaming; unknown [P#] chips are still stripped.
AI_LAB_DROP_UNCITED_TEXT = config("AI_LAB_DROP_UNCITED_TEXT", default=False, cast=bool)
AI_LAB_HYBRID_MAX_SEARCH_ROUNDS = config("AI_LAB_HYBRID_MAX_SEARCH_ROUNDS", default=1, cast=int)
# Semantic recall is not a first-query luxury: a follow-up can be the only
# place the right article is reachable when tag/alias matching is weak.
AI_LAB_HYBRID_SEMANTIC_FOLLOWUP = config("AI_LAB_HYBRID_SEMANTIC_FOLLOWUP", default=False, cast=bool)
# Roots are selected once from tagging; only an initial miss may use corpus search.
AI_LAB_TAG_SCOPED_SEARCH = config("AI_LAB_TAG_SCOPED_SEARCH", default=True, cast=bool)
# Explicit fallback when a tag-derived scope has insufficient evidence. Tier 1
# widens the curated tag roots; Tier 2 discovers new roots globally and reruns
# the retrieval scoped inside them (never injecting global chunks directly).
AI_LAB_SCOPE_FALLBACK_ENABLED = config("AI_LAB_SCOPE_FALLBACK_ENABLED", default=True, cast=bool)
AI_LAB_SCOPE_FALLBACK_GLOBAL = config("AI_LAB_SCOPE_FALLBACK_GLOBAL", default=True, cast=bool)
AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL = config("AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL", default=False, cast=bool)
AI_LAB_SCOPE_FALLBACK_MAX_ROOTS = config("AI_LAB_SCOPE_FALLBACK_MAX_ROOTS", default=5, cast=int)
AI_LAB_INITIAL_SEARCH_FALLBACK = config("AI_LAB_INITIAL_SEARCH_FALLBACK", default=True, cast=bool)
AI_LAB_HYBRID_EVIDENCE_FOCUS = config("AI_LAB_HYBRID_EVIDENCE_FOCUS", default=True, cast=bool)
AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES = config("AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES", default=32, cast=int)
AI_LAB_HYBRID_EVIDENCE_LINKED_PASSAGES = config("AI_LAB_HYBRID_EVIDENCE_LINKED_PASSAGES", default=24, cast=int)
AI_LAB_HYBRID_REGIMEN_ENRICHMENT = config("AI_LAB_HYBRID_REGIMEN_ENRICHMENT", default=True, cast=bool)
# Expand only source-owned relationships after ordinary broad retrieval.
AI_LAB_SOURCE_CONTEXT_ENABLED = config("AI_LAB_SOURCE_CONTEXT_ENABLED", default=True, cast=bool)
AI_LAB_SOURCE_CONTEXT_START_ARTICLES = config("AI_LAB_SOURCE_CONTEXT_START_ARTICLES", default=3, cast=int)
# The question's article shortlist: the union of alias tags, global lexical
# hits and title matches. Scope is a ranking prior and the expansion start
# point, never a hard filter on the first search.
AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES = config("AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES", default=16, cast=int)
# Phase A: only the top title-ranked articles enter the hierarchical selector.
# An article must be anchored to the asked condition (title match or the
# condition's curated alias/topic catalog); among anchored articles, those at
# or above AI_LAB_HIERARCHY_MIN_TITLE_SCORE are accepted and the list is capped
# at AI_LAB_HIERARCHY_ARTICLES. Section selection is capped per article/total.
AI_LAB_HIERARCHY_ARTICLES = config("AI_LAB_HIERARCHY_ARTICLES", default=8, cast=int)
AI_LAB_HIERARCHY_MIN_TITLE_SCORE = config("AI_LAB_HIERARCHY_MIN_TITLE_SCORE", default=50.0, cast=float)
AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE = config("AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE", default=3, cast=int)
AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES = config("AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES", default=24, cast=int)
# Semantic condition gate: article head-title embedding cosine to both the
# condition and the query; candidates below max(floor, best*ratio) are dropped.
AI_LAB_HIERARCHY_SEMANTIC_GATE = config("AI_LAB_HIERARCHY_SEMANTIC_GATE", default=True, cast=bool)
AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE = config("AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE", default=0.20, cast=float)
AI_LAB_HIERARCHY_SEMANTIC_RATIO = config("AI_LAB_HIERARCHY_SEMANTIC_RATIO", default=0.70, cast=float)
AI_LAB_HIERARCHY_SEMANTIC_CANDIDATES = config("AI_LAB_HIERARCHY_SEMANTIC_CANDIDATES", default=64, cast=int)
# Phase B: one bounded LLM rerank over the top candidate passages. Disabled in
# the local test environment by default; production opts in (or sets the .env
# value explicitly). Any failure falls back to the deterministic order.
AI_LAB_RERANK_ENABLED = config("AI_LAB_RERANK_ENABLED", default=ENVIRONMENT != "local", cast=bool)
AI_LAB_TITLE_RERANK_MODE = config("AI_LAB_TITLE_RERANK_MODE", default="conditional").strip().lower()
if AI_LAB_TITLE_RERANK_MODE not in {"off", "conditional", "on"}:
    AI_LAB_TITLE_RERANK_MODE = "conditional"
AI_LAB_TITLE_RERANK_CACHE_TTL_SECONDS = config("AI_LAB_TITLE_RERANK_CACHE_TTL_SECONDS", default=3600, cast=int)
AI_LAB_RERANK_CANDIDATES = config("AI_LAB_RERANK_CANDIDATES", default=30, cast=int)
AI_LAB_RERANK_TOP_K = config("AI_LAB_RERANK_TOP_K", default=20, cast=int)
AI_LAB_RERANK_SNIPPET_CHARS = config("AI_LAB_RERANK_SNIPPET_CHARS", default=700, cast=int)
AI_LAB_RERANK_CACHE_TTL_SECONDS = config("AI_LAB_RERANK_CACHE_TTL_SECONDS", default=3600, cast=int)
# Smart search has one retrieval path only: the hierarchical, source-context
# enriched search. The former chunk-level fast path was removed so an identical
# question can never be routed to a lighter pipeline on one run and the full
# pipeline on another.
AI_LAB_QUOTE_GROUNDING = config("AI_LAB_QUOTE_GROUNDING", default=False, cast=bool)
# Dosing/repair and reproducibility knobs. AI_LAB_TEMPERATURE is opt-in: the
# luna provider rejects an explicit temperature, so the default omits it; set
# a numeric value only for a provider/model that accepts it.
AI_LAB_TEMPERATURE = config("AI_LAB_TEMPERATURE", default="").strip()
AI_LAB_DOSE_REPAIR_ENABLED = config("AI_LAB_DOSE_REPAIR_ENABLED", default=False, cast=bool)
AI_LAB_RERANK_MODE = config(
    "AI_LAB_RERANK_MODE",
    default=("on" if AI_LAB_RERANK_ENABLED else "off"),
).strip().lower()
if AI_LAB_RERANK_MODE not in {"off", "conditional", "on"}:
    AI_LAB_RERANK_MODE = "off"
# How many of the best-ranked articles get neighbour and link expansion. It is
# larger than the old three roots so a correct article ranked fourth still has
# its own dose paragraph read.
AI_LAB_SOURCE_CONTEXT_LEAD_ARTICLES = config("AI_LAB_SOURCE_CONTEXT_LEAD_ARTICLES", default=6, cast=int)
AI_LAB_SOURCE_CONTEXT_NEIGHBORS = config("AI_LAB_SOURCE_CONTEXT_NEIGHBORS", default=6, cast=int)
AI_LAB_SOURCE_CONTEXT_LINKED_ARTICLES = config("AI_LAB_SOURCE_CONTEXT_LINKED_ARTICLES", default=6, cast=int)
AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES = config("AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES", default=96, cast=int)
AI_LAB_SOURCE_CONTEXT_SECTION_PASSAGES = config("AI_LAB_SOURCE_CONTEXT_SECTION_PASSAGES", default=20, cast=int)
AI_LAB_SOURCE_CONTEXT_LINKED_SECTION_PASSAGES = config("AI_LAB_SOURCE_CONTEXT_LINKED_SECTION_PASSAGES", default=6, cast=int)
AI_LAB_SOURCE_CONTEXT_SELECTED_LINKS = config("AI_LAB_SOURCE_CONTEXT_SELECTED_LINKS", default=16, cast=int)
# How many drug monographs a therapy question may open for the drugs its own
# evidence names. Each one adds indication-scoped dose rows; no model call.
AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS = config("AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS", default=10, cast=int)
# Neighbouring paragraphs of a matched answer and the whole requested list
# section are read from the source store, not left to their retrieval rank.
AI_LAB_SECTION_EXPANSION_ENABLED = config("AI_LAB_SECTION_EXPANSION_ENABLED", default=True, cast=bool)
AI_LAB_SECTION_NEIGHBOR_WINDOW = config("AI_LAB_SECTION_NEIGHBOR_WINDOW", default=3, cast=int)
AI_LAB_SECTION_MAX_PARAGRAPHS = config("AI_LAB_SECTION_MAX_PARAGRAPHS", default=24, cast=int)
AI_LAB_SECTION_MAX_TOKENS = config("AI_LAB_SECTION_MAX_TOKENS", default=2000, cast=int)
# Any drug named in the selected evidence gets the asked facts (dosing,
# indications, adverse effects, ...) from the same article or its own monograph.
AI_LAB_DRUG_FACT_COMPLETION_ENABLED = config("AI_LAB_DRUG_FACT_COMPLETION_ENABLED", default=True, cast=bool)
AI_LAB_DRUG_FACT_MAX_DRUGS = config("AI_LAB_DRUG_FACT_MAX_DRUGS", default=10, cast=int)
AI_LAB_DRUG_FACT_MAX_ROWS_PER_DRUG = config("AI_LAB_DRUG_FACT_MAX_ROWS_PER_DRUG", default=6, cast=int)
AI_LAB_DRUG_FACT_MAX_TOKENS = config("AI_LAB_DRUG_FACT_MAX_TOKENS", default=3200, cast=int)
AI_LAB_DRUG_FACT_MAX_PARAGRAPHS = config("AI_LAB_DRUG_FACT_MAX_PARAGRAPHS", default=32, cast=int)
# How many recommended drugs the answer's dose audit checks for a documented
# dose. A broad therapy question often recommends several agents; checking only
# the first two let a missing dose for the third/fourth agent pass silently.
AI_LAB_DOSE_AUDIT_MAX_DRUGS = config("AI_LAB_DOSE_AUDIT_MAX_DRUGS", default=6, cast=int)
AI_LAB_SOURCE_LINK_CACHE_TTL_SECONDS = config("AI_LAB_SOURCE_LINK_CACHE_TTL_SECONDS", default=86400, cast=int)
AI_LAB_EVENT_REDIS_URL = config("AI_LAB_EVENT_REDIS_URL", default=REDIS_URL)
AI_LAB_EXECUTOR = config("AI_LAB_EXECUTOR", default="thread" if ENVIRONMENT == "local" else "celery")
# Stream the Persian draft while it is written, then replace it with the
# verified answer (answer_reset). The writes are coalesced by DraftBuffer; the
# reader for whom a search takes tens of seconds sees the answer grow instead
# of an empty skeleton.
AI_LAB_STREAM_ANSWER_DRAFTS = config("AI_LAB_STREAM_ANSWER_DRAFTS", default=True, cast=bool)
AI_LAB_RETRIEVAL_CACHE_TTL_SECONDS = config("AI_LAB_RETRIEVAL_CACHE_TTL_SECONDS", default=120, cast=int)
AI_LAB_PLAN_CACHE_TTL_SECONDS = config("AI_LAB_PLAN_CACHE_TTL_SECONDS", default=3600, cast=int)
# Prometheus scrape endpoint for the load-test stack. Both values are required;
# without them /metrics answers 404.
METRICS_ENABLED = config("METRICS_ENABLED", default=False, cast=bool)
METRICS_TOKEN = config("METRICS_TOKEN", default="")
# Load tests: fake model/embedding responses and suppressed SMS apply only to
# accounts and phone numbers carrying these reserved prefixes. Every other
# account keeps the real provider. The simulated latency, when non-zero, makes
# each fake call sleep so worker occupancy resembles a real provider call.
LOADTEST_FAKE_PROVIDER = config("LOADTEST_FAKE_PROVIDER", default=False, cast=bool)
LOADTEST_USER_PREFIX = config("LOADTEST_USER_PREFIX", default="loadtest_")
LOADTEST_PHONE_PREFIX = config("LOADTEST_PHONE_PREFIX", default="090000000")
LOADTEST_SIMULATED_LATENCY_MS = config("LOADTEST_SIMULATED_LATENCY_MS", default=0, cast=int)
