"""Optional pgvector storage for reference media (figures, tables, algorithms).

Chunk vectors live in ``ai_retrieval_chunk_vector``; media are a separate
corpus with their own row ids, so they get their own table and index.  The
table is created by the build command, never by a web request.
"""
import json
import re
import uuid
from hashlib import sha256

from django.db import connections

from apps.ai_lab.provider import ProviderError

from . import embeddings, indexing

TABLE = "ai_retrieval_media_vector"
STATE = "ai_retrieval_media_embed_state"
INPUT_LIMIT = 1200


def embedding_input(row):
    text = "\n".join(part.strip() for part in (row.title, row.caption, row.search_text[:INPUT_LIMIT])
                     if part and part.strip())
    return text or row.article_title.strip() or row.media_key


def input_hash(row):
    return sha256(embedding_input(row).encode()).hexdigest()


def available():
    connection = connections[indexing.alias()]
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname='vector'), to_regclass(%s)", [TABLE])
        extension, table = cursor.fetchone()
    return bool(extension and table)


def ensure_schema():
    connection = connections[indexing.alias()]
    if connection.vendor != "postgresql":
        raise ProviderError("VECTOR_REQUIRES_POSTGRESQL")
    with connection.cursor() as cursor:
        cursor.execute("SELECT installed_version FROM pg_available_extensions WHERE name='vector'")
        row = cursor.fetchone()
        if row is None:
            raise ProviderError("VECTOR_EXTENSION_UNAVAILABLE")
        if not row[0]:
            try:
                cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
            except Exception:
                raise ProviderError("VECTOR_EXTENSION_ADMIN_REQUIRED") from None
        cursor.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            media_id bigint NOT NULL REFERENCES ai_retrieval_referencemedia(id) ON DELETE CASCADE,
            generation_id uuid NOT NULL REFERENCES ai_retrieval_retrievalgeneration(id) ON DELETE CASCADE,
            profile_id varchar(64) NOT NULL,
            input_hash varchar(64) NOT NULL,
            embedding vector NOT NULL,
            PRIMARY KEY (media_id, profile_id)
        )""")
        cursor.execute(f"CREATE INDEX IF NOT EXISTS hybrid_media_vector_input_idx ON {TABLE}(profile_id,input_hash)")
        cursor.execute(f"CREATE INDEX IF NOT EXISTS hybrid_media_vector_gen_idx ON {TABLE}(generation_id,profile_id)")
        cursor.execute(f"""CREATE TABLE IF NOT EXISTS {STATE} (
            profile_id varchar(64) PRIMARY KEY,
            tokens_reserved bigint NOT NULL DEFAULT 0,
            requests integer NOT NULL DEFAULT 0,
            pending jsonb NOT NULL DEFAULT '[]'::jsonb,
            ready boolean NOT NULL DEFAULT false
        )""")


def state(profile_id):
    if not available():
        return {"tokens_reserved": 0, "requests": 0, "pending": [], "ready": False}
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT tokens_reserved,requests,pending,ready FROM {STATE} WHERE profile_id=%s", [profile_id])
        row = cursor.fetchone()
    if row is None:
        return {"tokens_reserved": 0, "requests": 0, "pending": [], "ready": False}
    pending = row[2]
    if isinstance(pending, str):
        try:
            pending = json.loads(pending)
        except ValueError:
            pending = []
    return {"tokens_reserved": row[0], "requests": row[1], "pending": list(pending or []), "ready": row[3]}


def save_state(profile_id, **changes):
    current = state(profile_id)
    current.update(changes)
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"""INSERT INTO {STATE}(profile_id,tokens_reserved,requests,pending,ready)
            VALUES (%s,%s,%s,%s::jsonb,%s) ON CONFLICT (profile_id) DO UPDATE SET
            tokens_reserved=EXCLUDED.tokens_reserved, requests=EXCLUDED.requests,
            pending=EXCLUDED.pending, ready=EXCLUDED.ready""",
            [profile_id, current["tokens_reserved"], current["requests"],
             json.dumps(current["pending"]), current["ready"]])
    return current


def ready(profile_id):
    return available() and state(profile_id)["ready"]


def count(generation, profile_id):
    if not available():
        return 0
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM {TABLE} WHERE generation_id=%s AND profile_id=%s",
                       [generation.pk, profile_id])
        return cursor.fetchone()[0]


def missing(generation, profile_id, limit, *, after_id=None):
    from .models import ReferenceMedia
    parameters = [generation.pk, profile_id]
    cursor_filter = ""
    if after_id is not None:
        cursor_filter = " AND m.id>%s"
        parameters.append(int(after_id))
    parameters.append(limit)
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT m.id FROM ai_retrieval_referencemedia m WHERE m.generation_id=%s AND NOT EXISTS "
                       f"(SELECT 1 FROM {TABLE} v WHERE v.media_id=m.id AND v.profile_id=%s){cursor_filter} "
                       "ORDER BY m.id LIMIT %s", parameters)
        ids = [row[0] for row in cursor.fetchall()]
    return list(ReferenceMedia.objects.filter(pk__in=ids).order_by("pk"))


def reuse(profile_id, hashes):
    if not hashes:
        return {}
    placeholders = ",".join(["%s"] * len(hashes))
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT DISTINCT ON (input_hash) input_hash,embedding::text FROM {TABLE} "
                       f"WHERE profile_id=%s AND input_hash IN ({placeholders})", [profile_id, *hashes])
        return {key: json.loads(vector) for key, vector in cursor.fetchall()}


def store(generation, profile, rows, values):
    if len(rows) != len(values):
        raise ProviderError("INVALID_EMBEDDING_RESPONSE")
    parameters = [(row.pk, generation.pk, profile["id"], input_hash(row),
                   json.dumps(embeddings.validate_vector(value, profile["dimensions"])))
                  for row, value in zip(rows, values)]
    with connections[indexing.alias()].cursor() as cursor:
        cursor.executemany(f"INSERT INTO {TABLE}(media_id,generation_id,profile_id,input_hash,embedding) "
                           "VALUES (%s,%s,%s,%s,%s::vector) ON CONFLICT (media_id,profile_id) DO NOTHING",
                           parameters)


def create_index(generation, profile):
    identifier = uuid.UUID(str(generation.pk)).hex
    digest = profile["id"]
    dimensions = profile["dimensions"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or type(dimensions) is not int or not 1 <= dimensions <= 2000:
        raise ProviderError("INVALID_EMBEDDING_CONFIGURATION")
    name = "hybrid_media_hnsw_" + identifier[:20] + "_" + digest[:12]
    connection = connections[indexing.alias()]
    if connection.in_atomic_block:
        raise ProviderError("VECTOR_INDEX_REQUIRES_AUTOCOMMIT")
    with connection.cursor() as cursor:
        cursor.execute("SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid "
                       "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relname=%s AND n.nspname=current_schema()",
                       [name])
        row = cursor.fetchone()
        if row and row[0]:
            return
        if row:
            cursor.execute(f'DROP INDEX CONCURRENTLY "{name}"')
        cursor.execute(f'CREATE INDEX CONCURRENTLY "{name}" ON {TABLE} USING hnsw '
                       f'((embedding::vector({dimensions})) vector_cosine_ops) '
                       f"WHERE generation_id='{generation.pk}'::uuid AND profile_id='{digest}'")


def search(generation, vector, limit, *, audience="general", source_ids=None, kinds=None):
    if source_ids is not None and not source_ids:
        return []
    from . import vectors
    profile = vectors._configuration(generation)
    if not ready(profile["id"]):
        return []
    value = json.dumps(embeddings.validate_vector(vector, profile["dimensions"]))
    excluded = "adult" if audience == "pediatric" else "pediatric" if audience == "adult" else ""
    parameters = [generation.pk, profile["id"], excluded]
    filters = ""
    if kinds:
        filters += " AND m.kind=ANY(%s)"
        parameters.append(list(kinds))
    if source_ids is not None:
        filters += " AND m.source_id=ANY(%s)"
        parameters.append(list(source_ids))
    parameters += [value, limit]
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute("SET LOCAL hnsw.ef_search = 120")
        cursor.execute(f"SELECT v.media_id FROM {TABLE} v JOIN ai_retrieval_referencemedia m ON m.id=v.media_id "
                       "WHERE v.generation_id=%s AND v.profile_id=%s AND m.audience<>%s"
                       f"{filters} ORDER BY v.embedding::vector({profile['dimensions']}) <=> "
                       f"%s::vector({profile['dimensions']}) LIMIT %s", parameters)
        return [row[0] for row in cursor.fetchall()]
