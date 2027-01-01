import os
from django.core.asgi import get_asgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
application = get_asgi_application()


def create_application():
    """Uvicorn factory runs inside each worker, after Django initialization."""
    from django.conf import settings
    from apps.ai_lab.warmup import warm_search, warm_lexicon_in_background
    from apps.uptodate.warmup import warm_in_background
    # With the Celery executor the web only admits and streams a search; the
    # work happens in the search worker. Loading the ~111MB Persian lexicon
    # in every web worker bought nothing and cost memory the container needed.
    local_search = settings.AI_LAB_EXECUTOR != "celery"
    warm_search(lexicon=local_search)
    # The Persian lexicon and the UpToDate search caches are per process.
    # Building either on the first reader's request made that request wait.
    if local_search:
        warm_lexicon_in_background()
    warm_in_background()
    return application
