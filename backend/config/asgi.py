import os
from django.core.asgi import get_asgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
application = get_asgi_application()


def create_application():
    """Uvicorn factory runs inside each worker, after Django initialization."""
    from apps.ai_lab.warmup import warm_search
    from apps.uptodate.warmup import warm_in_background
    warm_search()
    # The UpToDate search caches are per process; without this every worker
    # built them on its first UpToDate search and the reader waited for it.
    warm_in_background()
    return application
