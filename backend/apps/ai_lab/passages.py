"""Shared reference passage model and canonical UpToDate catalog search."""
from dataclasses import dataclass

from apps.billing.enforcement import require_feature
from apps.uptodate import services as utd

SOURCES = {"uptodate": "UpToDate"}
PAGE_SIZE = 30  # UptodateScreen's normal search page size.
MAX_SECTIONS_PER_ARTICLE = 60


@dataclass
class Passage:
    id: str
    article_id: str
    title: str
    section: str
    text: str
    target: dict
    content_hash: str
    heading_path: tuple = ()
    context: tuple = ()
    ordinal: int | None = None
    media: tuple = ()
    relations: tuple = ()


def search_articles(queries, request, audit):
    """Canonical tagged UpToDate search used by resource discovery."""
    require_feature(request, "uptodate")
    if not utd.is_available():
        from .provider import ProviderError
        raise ProviderError("SOURCE_UNAVAILABLE")
    results, seen = [], set()
    searches = audit.setdefault("searches", [])
    for query in dict.fromkeys(queries):
        page = utd.search_page(query, limit=PAGE_SIZE, offset=0, section="")
        searches.append({"query": query, "total": page["total"], "terms": page.get("terms", []),
                         "corrected": page.get("corrected", "")})
        if page["total"] > len(page["results"]):
            audit["limited"] = True
        for hit in page["results"]:
            if hit["id"] not in seen:
                seen.add(hit["id"])
                results.append({k: hit[k] for k in ("id", "title", "sections") if k in hit})
    audit.update(search_engine="uptodate.search_page", searches=searches, candidate_articles=len(results))
    return results
