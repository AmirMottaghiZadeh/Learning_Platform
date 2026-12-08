"""Turn Medscape articles into reference-search chunks.

Medscape stores a whole article as one JSON tree (``Article.sections``), while
the vector index works on paragraph-sized chunks with a stable input hash.
This module is the pure half of the importer: it walks the tree, groups the
blocks of each section up to the same token target the UpToDate chunker uses,
and returns rows shaped exactly like ``ai_retrieval.SearchChunk``.

No database access and no paid call happens here, so the shape can be tested
without a reference generation.
"""
from hashlib import sha256
import json
import uuid

from apps.ai_retrieval.chunking import TARGET_TOKENS, token_count

CHUNKER_VERSION = "medscape-sections-v1"
# The chunk table keys an article by 32 characters, while Medscape slugs run
# up to 73.  The key is derived from the unique slug rather than the row id so
# that the same article gets the same key in the local and the production
# database: an embedding archive built locally then imports by key.
SOURCE_PREFIX = "md"
SOURCE_KEY_HEX = 24


def source_id(article):
    return f"{SOURCE_PREFIX}{sha256(str(article.slug).encode()).hexdigest()[:SOURCE_KEY_HEX]}"


def _block_text(block):
    """The readable text of one block; tables stay row-major, figures keep alt text."""
    if not isinstance(block, dict):
        return ""
    kind = block.get("type")
    if kind == "paragraph":
        return (block.get("text") or "").strip()
    if kind == "list":
        return "\n".join(str(item).strip() for item in block.get("items") or () if str(item).strip())
    if kind == "table":
        rows = []
        headers = [str(cell).strip() for cell in block.get("headers") or () if str(cell).strip()]
        if headers:
            rows.append(" | ".join(headers))
        for row in block.get("rows") or ():
            cells = [str(cell).strip() for cell in row if str(cell).strip()]
            if cells:
                rows.append(" | ".join(cells))
        return "\n".join(rows)
    if kind == "image":
        return " ".join(str(block.get(key)).strip() for key in ("alt", "caption")
                        if block.get(key) and str(block.get(key)).strip())
    return ""


def _sections(nodes, path=()):
    """Yield (heading path, heading, blocks) for every section, depth first."""
    for node in nodes or ():
        if not isinstance(node, dict):
            continue
        heading = str(node.get("heading") or "").strip()
        here = (*path, heading) if heading else path
        yield here, heading, node.get("blocks") or ()
        children = node.get("children") or node.get("subsections") or ()
        yield from _sections(children, here)


def content_hash(article):
    """A stable digest of the article's own text, independent of its row id."""
    body = json.dumps({"title": article.title, "meta": article.meta, "sections": article.sections},
                      ensure_ascii=False, sort_keys=True)
    return sha256(body.encode()).hexdigest()


def embedding_input(title, heading_path, heading, text):
    # Same shape as SearchChunk.embedding_input: title, then the section path.
    return f"{title}\n{' > '.join(heading_path) or heading}\n{text}"


def article_chunks(article, generation_id):
    """Yield chunk dictionaries for one article, ordered by ordinal."""
    digest = content_hash(article)
    kind = "guideline" if article.kind == "guideline" else "topic"
    key = source_id(article)
    ordinal = 0

    def make(group, path, heading):
        nonlocal ordinal
        text = "\n\n".join(group)
        payload = embedding_input(article.title, path, heading, text)
        row = {
            "id": uuid.uuid5(generation_id, f"{key}:{ordinal}"),
            "generation_id": generation_id,
            "source_id": key,
            "content_hash": digest,
            "ordinal": ordinal,
            "title": article.title,
            "heading": heading,
            "heading_path": list(path),
            "audience": "general",
            "source_kind": kind,
            "text": text,
            # Medscape has no ReferenceParagraph rows; the passage builder for
            # this source resolves the article itself from source_id.
            "block_ids": [],
            "input_hash": sha256(payload.encode()).hexdigest(),
            "token_count": token_count(payload),
        }
        ordinal += 1
        return row

    for path, heading, blocks in _sections(article.sections):
        group, size = [], 0
        for block in blocks:
            text = _block_text(block)
            if not text:
                continue
            tokens = token_count(text)
            if group and size + tokens > TARGET_TOKENS:
                yield make(group, path, heading)
                group, size = [], 0
            group.append(text)
            size += tokens
        if group:
            yield make(group, path, heading)


def source_fingerprint(count, max_updated, max_id):
    """The Medscape revision: a re-import or an edit changes it."""
    stamp = [int(count), max_updated.isoformat() if max_updated else "", int(max_id or 0)]
    return sha256(json.dumps(stamp).encode()).hexdigest()


def source_identity(database_name):
    return sha256(json.dumps(["medscape", str(database_name)]).encode()).hexdigest()
