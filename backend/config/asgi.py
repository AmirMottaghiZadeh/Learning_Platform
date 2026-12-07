import os
from django.core.asgi import get_asgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
application = get_asgi_application()


def create_application():
    """Uvicorn factory runs inside each worker, after Django initialization."""
    from apps.ai_lab.warmup import warm_search, warm_lexicon_in_background
    from apps.uptodate.warmup import warm_in_background
    warm_search()
    # The Persian lexicon and the UpToDate search caches are per process.
    # Building either on the first reader's request made that request wait.
    warm_lexicon_in_background()
    warm_in_background()
    return application
