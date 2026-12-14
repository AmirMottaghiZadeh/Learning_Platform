"""Which source a reference generation claims to be built from.

The UpToDate index is the original tenant of the reference database, so its
stamp comes from the UpToDate reader.  Other corpora (Medscape) keep their
own identity and revision; embedding, export and import must validate against
that generation's own source instead of assuming UpToDate.
"""
import time
import uuid

from django.db import connections
from django.db.models import Count, Max

from apps.ai_lab.provider import ProviderError

from . import indexing

# Re-reading the Medscape revision costs a table aggregate (tens of
# milliseconds), so a long embedding run re-reads it on this interval.  The
# UpToDate stamp is a file stat and is checked on every call.
MEDSCAPE_RECHECK_SECONDS = 30.0

# Last time each generation's source was verified in this process.
_RECHECK = {}


def medscape_totals():
    from apps.medscape.models import Article
    totals = Article.objects.aggregate(n=Count("id"), updated=Max("updated_at"), last=Max("id"))
    return int(totals["n"] or 0), totals["updated"], int(totals["last"] or 0)


def medscape_stamp():
    from apps.medscape import chunking
    count, updated, last = medscape_totals()
    identity = chunking.source_identity(connections["default"].settings_dict["NAME"])
    revision = chunking.source_fingerprint(count, updated, last)
    return identity, revision, uuid.uuid5(uuid.NAMESPACE_URL, f"medscape:{revision}")


def current_source(generation):
    """(identity, revision, source_generation) of the generation's own source."""
    from apps.medscape import chunking
    if generation.chunker_version == chunking.CHUNKER_VERSION:
        return medscape_stamp()
    stamp = indexing.reference_index.source_stamp()
    return stamp.identity, stamp.revision, indexing.reference_index.active_generation(stamp)


def matches(generation, stamp):
    return (generation.source_identity == stamp[0] and generation.source_revision == stamp[1]
            and generation.source_generation == stamp[2])


def check(generation):
    """Raise REFERENCE_INDEX_STALE once the generation's own source has moved."""
    from apps.medscape import chunking
    interval = MEDSCAPE_RECHECK_SECONDS if generation.chunker_version == chunking.CHUNKER_VERSION else 0.0
    now = time.monotonic()
    last = _RECHECK.get(str(generation.pk))
    if interval and last is not None and now - last < interval:
        return
    if not matches(generation, current_source(generation)):
        raise ProviderError("REFERENCE_INDEX_STALE")
    _RECHECK[str(generation.pk)] = now
