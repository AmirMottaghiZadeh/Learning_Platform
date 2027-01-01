"""Topic set for smart search started inside a clinical article.

The article itself, every article linked from its body (disease and drug
topics alike), and its related topics become the bound retrieval scope.
Boilerplate Lexidrug abbreviation tables are excluded, and directory topics
expand to their children so their articles and media are searchable without a
global corpus search.
"""
from apps.ai_lab.models import ReferenceArticle
from apps.ai_lab.provider import ProviderError
from . import media, source_links

MAX_SCOPE_ARTICLES = 400
MAX_DIRECTORY_DEPTH = 3


def _identifiers(values):
    return [str(value) for value in values if str(value or "").strip().isdigit()]


def _candidate_links(article):
    """Article ids linked from the body plus the outline's related topics."""
    try:
        links = source_links.load(article)
    except ProviderError:
        raise
    related = []
    linked = []
    for owner, items in links.items():
        if not isinstance(items, list):
            continue
        for link in items:
            if not isinstance(link, dict) or link.get("kind") != "article":
                continue
            target_id = link.get("target_id")
            if not str(target_id or "").strip().isdigit():
                continue
            if owner == source_links.RELATED:
                related.append(str(target_id))
            else:
                linked.append(str(target_id))
    return related, linked


def build_article_scope(article_id, source_generation):
    """Ordered, de-duplicated topic ids for an article-scoped search."""
    article_id = str(article_id or "").strip()
    if not article_id.isdigit():
        raise ProviderError("ARTICLE_SCOPE_NOT_FOUND")
    root = ReferenceArticle.objects.filter(
        generation_id=source_generation, source_id=article_id).first()
    if root is None:
        raise ProviderError("ARTICLE_SCOPE_NOT_FOUND")

    related, linked = _candidate_links(root)
    directory_children = _identifiers(
        child.get("id") for child in (root.related_topics or []) if isinstance(child, dict))
    ordered = list(dict.fromkeys([article_id, *related, *linked, *directory_children]))[:MAX_SCOPE_ARTICLES * 2]
    rows = {}

    # A directory topic (a table of contents for a chapter) contributes its
    # child articles; expand one level at a time, bounded, until none remain.
    for _ in range(MAX_DIRECTORY_DEPTH):
        missing = [identifier for identifier in ordered if identifier not in rows]
        if missing:
            rows.update({row.source_id: row for row in ReferenceArticle.objects.filter(
                generation_id=source_generation, source_id__in=missing[:MAX_SCOPE_ARTICLES * 2])})
        grown = []
        for identifier in ordered:
            row = rows.get(identifier)
            if row is None or not row.is_directory:
                continue
            for child in row.related_topics or []:
                if not isinstance(child, dict):
                    continue
                child_id = str(child.get("id") or "").strip()
                if child_id.isdigit() and child_id not in ordered and child_id not in grown:
                    grown.append(child_id)
        if not grown:
            break
        ordered.extend(grown[:MAX_SCOPE_ARTICLES * 2])
        if len(ordered) >= MAX_SCOPE_ARTICLES * 2:
            break

    scope = []
    for identifier in ordered:
        row = rows.get(identifier)
        if row is None or row.is_directory:
            continue
        if media.excluded(row.title):
            # The two Lexidrug boilerplate tables are never clinical topics.
            continue
        if identifier not in scope:
            scope.append(identifier)
        if len(scope) >= MAX_SCOPE_ARTICLES:
            break
    if not scope:
        raise ProviderError("ARTICLE_SCOPE_EMPTY")
    return scope


def cache_key(article_id, source_generation):
    """Scope identity for response-cache separation."""
    scope = build_article_scope(article_id, source_generation)
    return {"article": str(article_id), "ids": scope}


def bind_article_scope(retriever, article_id):
    """Pin the retriever to the article's topic set before any search runs."""
    scope = build_article_scope(article_id, retriever.generation.source_generation)
    retriever.scope.bind(scope, fallback=False, pinned=True)
    retriever.scope_article = str(article_id)
    return scope
