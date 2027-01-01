"""Keep original blocks intact and retain their citation IDs when grouping context."""
from functools import lru_cache
from hashlib import sha256, sha1
import os
import re
import tempfile
import uuid

CHUNKER_VERSION = "clinical-blocks-v2"
TARGET_TOKENS = 500
_CL100K_URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
_TOKENISH = re.compile(r"\w+|[^\w\s]", re.UNICODE)

# Brand-name tables are catalogue data, not clinical guidance.  They repeat in
# nearly every drug monograph, carry no dosing or safety statement, and crowd
# real sections out of the candidate list.  One rule excludes them everywhere:
# the chunker never emits them (so they are never indexed or embedded), and
# generations built before this rule filter them out of ranking.
BRAND_SECTION = re.compile(r"\bbrands?\s+names?\b", re.I)
BRAND_DB_PATTERN = r"brand\s+names?"


def brand_section(heading, path=()):
    return bool(BRAND_SECTION.search(heading or "") or any(BRAND_SECTION.search(value or "") for value in path))


def _tiktoken_cache_file():
    """The local cl100k_base file, or None. tiktoken's own cache lookup is
    reproduced here so a missing file is detected before get_encoding(), which
    would otherwise download it from the internet inside the request path."""
    if "TIKTOKEN_CACHE_DIR" in os.environ:
        cache_dir = os.environ["TIKTOKEN_CACHE_DIR"]
    elif "DATA_GYM_CACHE_DIR" in os.environ:
        cache_dir = os.environ["DATA_GYM_CACHE_DIR"]
    else:
        cache_dir = os.path.join(tempfile.gettempdir(), "data-gym-cache")
    if not cache_dir:
        return None
    path = os.path.join(cache_dir, sha1(_CL100K_URL.encode()).hexdigest())
    try:
        return path if os.path.isfile(path) and os.path.getsize(path) > 0 else None
    except OSError:
        return None


@lru_cache(maxsize=1)
def tokenizer():
    """cl100k_base only from a baked/cached file; never from the network.

    The Docker image pre-downloads the encoder into TIKTOKEN_CACHE_DIR at
    build time. Without that file, token_count falls back to a local estimate
    instead of blocking a worker on an outbound download.
    """
    if _tiktoken_cache_file() is None:
        return None
    try:
        import tiktoken
        return tiktoken.get_encoding("cl100k_base")
    except Exception:
        return None


def _estimate_token_count(text):
    """Conservative offline count: ~4 ASCII chars per token, up to one token
    per non-ASCII character (Persian/Arabic, CJK) and at least one per word or
    punctuation mark. Over-estimating keeps prompt budgets on the safe side."""
    if not text:
        return 0
    non_ascii = sum(1 for character in text if ord(character) > 127)
    ascii_chars = len(text) - non_ascii
    return max(1, (ascii_chars + 3) // 4 + non_ascii, len(_TOKENISH.findall(text)))


def token_count(text):
    text = text or ""
    encoder = tokenizer()
    if encoder is not None:
        return len(encoder.encode(text, disallowed_special=()))
    return _estimate_token_count(text)


def _audience(value):
    if re.search(r"\b(?:pediatric|paediatric|children|infants?|neonat|adolescen)", value, re.I):
        return "pediatric"
    if re.search(r"\badults?\b", value, re.I):
        return "adult"
    return ""


def source_metadata(title, path):
    """The article's own edition is the default; a heading may only narrow it.

    A pediatric monograph contains an "Adult dosing" heading.  Letting that
    heading relabel the chunk as adult made the general-answer filter admit
    pediatric-edition content (and vice versa).  The title decides the edition;
    a heading can mark a pediatric/neonatal subsection, never widen a
    pediatric article back to general/adult.
    """
    audience = _audience(title) or "general"
    article_audience = audience
    for value in path:
        found = _audience(value)
        if found == "pediatric":
            audience = "pediatric"
        elif found == "adult" and article_audience != "pediatric":
            audience = "adult"
    kind = "drug" if "drug information" in title.lower() else "patient" if re.search(r"patient (?:education|information)", title, re.I) else "topic"
    return audience, kind


def article_chunks(article, paragraphs, generation_id):
    """Streaming iterator, grouping only adjacent eligible blocks in one section.

    A long original block stays intact: truncation must never remove qualifiers
    or detach a dose from its population. Oversized inputs are reported by the
    embedding manifest before any paid call.
    """
    group, size, section, ordinal = [], 0, None, 0

    def make(rows, number):
        heading = rows[0].section
        path = list(heading.heading_path)
        text = "\n\n".join(p.text for p in rows)
        embedding_input = f"{article.title}\n{' > '.join(path) or heading.heading}\n{text}"
        audience, kind = source_metadata(article.title, path)
        return {"id": uuid.uuid5(generation_id, f"{article.source_id}:{number}"),
                "generation_id": generation_id, "source_id": article.source_id,
                "content_hash": article.content_hash, "ordinal": number,
                "title": article.title, "heading": heading.heading, "heading_path": path,
                "text": text, "audience": audience, "source_kind": kind,
                "block_ids": [p.pk for p in rows], "token_count": token_count(embedding_input),
                "input_hash": sha256(embedding_input.encode()).hexdigest()}

    for paragraph in paragraphs:
        section_row = paragraph.section
        if paragraph.retrieval_number is None or (
                section_row is not None and brand_section(section_row.heading, section_row.heading_path)):
            if group:
                yield make(group, ordinal); ordinal += 1; group, size = [], 0
            section = None
            continue
        tokens = token_count(paragraph.text)
        if group and (paragraph.section_id != section or size + tokens > TARGET_TOKENS):
            yield make(group, ordinal); ordinal += 1; group, size = [], 0
        group.append(paragraph); size += tokens
        section = paragraph.section_id
    if group:
        yield make(group, ordinal)
