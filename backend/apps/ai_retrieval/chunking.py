"""Keep original blocks intact and retain their citation IDs when grouping context."""
from functools import lru_cache
from hashlib import sha256
import re
import uuid

CHUNKER_VERSION = "clinical-blocks-v2"
TARGET_TOKENS = 500

# Brand-name tables are catalogue data, not clinical guidance.  They repeat in
# nearly every drug monograph, carry no dosing or safety statement, and crowd
# real sections out of the candidate list.  One rule excludes them everywhere:
# the chunker never emits them (so they are never indexed or embedded), and
# generations built before this rule filter them out of ranking.
BRAND_SECTION = re.compile(r"\bbrands?\s+names?\b", re.I)
BRAND_DB_PATTERN = r"brand\s+names?"


def brand_section(heading, path=()):
    return bool(BRAND_SECTION.search(heading or "") or any(BRAND_SECTION.search(value or "") for value in path))


@lru_cache(maxsize=1)
def tokenizer():
    import tiktoken
    return tiktoken.get_encoding("cl100k_base")


def token_count(text):
    return len(tokenizer().encode(text, disallowed_special=()))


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
