"""Optional native pgvector storage. Web requests never install extensions or DDL."""
import json
import re
import uuid
from django.db import connections, transaction
from apps.ai_lab.provider import ProviderError
from . import embeddings, indexing
from .chunking import BRAND_DB_PATTERN

TABLE = "ai_retrieval_chunk_vector"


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
            chunk_id uuid NOT NULL REFERENCES ai_retrieval_searchchunk(id) ON DELETE CASCADE,
            generation_id uuid NOT NULL REFERENCES ai_retrieval_retrievalgeneration(id) ON DELETE CASCADE,
            profile_id varchar(64) NOT NULL,
            input_hash varchar(64) NOT NULL,
            embedding vector NOT NULL,
            PRIMARY KEY (chunk_id, profile_id)
        )""")
        cursor.execute(f"CREATE INDEX IF NOT EXISTS hybrid_vector_input_idx ON {TABLE}(profile_id,input_hash)")
        cursor.execute(f"CREATE INDEX IF NOT EXISTS hybrid_vector_gen_idx ON {TABLE}(generation_id,profile_id)")


def _configuration(generation):
    current = embeddings.profile()
    stored = generation.embedding_profile
    if stored and stored != current:
        if embeddings.vector_space(stored) != embeddings.vector_space(current):
            raise ProviderError("EMBEDDING_PROFILE_CHANGED")
        # Same model and dimensions behind a different endpoint: the stored
        # vectors are keyed by the profile they were built with, so keep its
        # id for every lookup instead of re-hashing the new hostname.
        return stored
    return current


def count(generation, profile_id):
    if not available():
        return 0
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM {TABLE} WHERE generation_id=%s AND profile_id=%s", [generation.pk, profile_id])
        return cursor.fetchone()[0]


def remaining_tokens(generation, profile_id):
    """Tokens still to pay for: chunks with no vector in this profile.

    A run that is interrupted and retried reserves its tokens again, so the
    cumulative reservation can pass the exact total of the corpus while work
    is still missing.  A budget ceiling must cover that, not the static total.
    """
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT coalesce(sum(c.token_count),0) FROM ai_retrieval_searchchunk c "
                       f"WHERE c.generation_id=%s AND NOT EXISTS "
                       f"(SELECT 1 FROM {TABLE} v WHERE v.chunk_id=c.id AND v.profile_id=%s)",
                       [generation.pk, profile_id])
        return int(cursor.fetchone()[0] or 0)


def missing(generation, profile_id, limit, *, after_id=None):
    from .models import SearchChunk
    parameters = [generation.pk, profile_id]
    cursor_filter = ""
    if after_id is not None:
        cursor_filter = " AND c.id>%s"
        parameters.append(uuid.UUID(str(after_id)))
    parameters.append(limit)
    with connections[indexing.alias()].cursor() as cursor:
        cursor.execute(f"SELECT c.id FROM ai_retrieval_searchchunk c WHERE c.generation_id=%s AND NOT EXISTS "
                       f"(SELECT 1 FROM {TABLE} v WHERE v.chunk_id=c.id AND v.profile_id=%s){cursor_filter} ORDER BY c.id LIMIT %s",
                       parameters)
        ids = [row[0] for row in cursor.fetchall()]
    return list(SearchChunk.objects.filter(pk__in=ids).order_by("pk"))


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
    parameters = [(row.pk, generation.pk, profile["id"], row.input_hash,
                   json.dumps(embeddings.validate_vector(value, profile["dimensions"]))) for row, value in zip(rows, values)]
    with connections[indexing.alias()].cursor() as cursor:
        cursor.executemany(f"INSERT INTO {TABLE}(chunk_id,generation_id,profile_id,input_hash,embedding) "
                           "VALUES (%s,%s,%s,%s,%s::vector) ON CONFLICT (chunk_id,profile_id) DO NOTHING", parameters)


def create_index(generation, profile):
    # UUID/hex/dimension validation makes the internal DDL literals bounded and
    # independent of provider strings, source text or user questions.
    identifier = uuid.UUID(str(generation.pk)).hex
    digest = profile["id"]
    dimensions = profile["dimensions"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or type(dimensions) is not int or not 1 <= dimensions <= 2000:
        raise ProviderError("INVALID_EMBEDDING_CONFIGURATION")
    name = "hybrid_hnsw_" + identifier[:20] + "_" + digest[:12]
    connection = connections[indexing.alias()]
    if connection.in_atomic_block:
        raise ProviderError("VECTOR_INDEX_REQUIRES_AUTOCOMMIT")
    with connection.cursor() as cursor:
        cursor.execute("SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid "
                       "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relname=%s AND n.nspname=current_schema()", [name])
        row = cursor.fetchone()
        if row and row[0]:
            return
        if row:
            cursor.execute(f'DROP INDEX CONCURRENTLY "{name}"')
        cursor.execute(f'CREATE INDEX CONCURRENTLY "{name}" ON {TABLE} USING hnsw '
                       f'((embedding::vector({dimensions})) vector_cosine_ops) '
                       f"WHERE generation_id='{generation.pk}'::uuid AND profile_id='{digest}'")


def search(generation, vector, limit, *, audience="general", source_ids=None):
    if source_ids is not None and not source_ids:
        return []
    configuration = _configuration(generation)
    if not generation.embedding_ready or not available():
        raise ProviderError("HYBRID_EMBEDDINGS_NOT_READY")
    value = json.dumps(embeddings.validate_vector(vector, configuration["dimensions"]))
    # Fetch candidates from the active generation's partial HNSW index. Filter
    # explicit populations before the final LIMIT; overfetch guards the join.
    excluded = "adult" if audience == "pediatric" else "pediatric" if audience == "adult" else ""
    with transaction.atomic(using=indexing.alias()):
        with connections[indexing.alias()].cursor() as cursor:
            if source_ids is not None:
                # Rank the small, indexed article set exactly. Filtering a global
                # HNSW scan down to a few articles can otherwise visit thousands
                # of unrelated vectors (or return too few scoped matches).
                cursor.execute(f"WITH scoped AS MATERIALIZED (SELECT v.chunk_id,v.embedding FROM {TABLE} v "
                    "JOIN ai_retrieval_searchchunk c ON c.id=v.chunk_id "
                    "WHERE v.generation_id=%s AND v.profile_id=%s AND c.generation_id=%s "
                    "AND c.audience<>%s AND c.source_id=ANY(%s) "
                    "AND c.heading !~* %s AND c.heading_path::text !~* %s) SELECT chunk_id FROM scoped "
                    f"ORDER BY embedding::vector({configuration['dimensions']}) <=> %s::vector({configuration['dimensions']}) LIMIT %s",
                    [generation.pk,configuration["id"],generation.pk,excluded,list(source_ids),
                     BRAND_DB_PATTERN,BRAND_DB_PATTERN,value,limit])
            else:
                cursor.execute("SET LOCAL hnsw.ef_search = 120")
                cursor.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
                version = tuple(int(v) for v in cursor.fetchone()[0].split(".")[:2])
                if version >= (0, 8):
                    cursor.execute("SET LOCAL hnsw.iterative_scan = 'strict_order'")
                cursor.execute(f"SELECT v.chunk_id FROM {TABLE} v JOIN ai_retrieval_searchchunk c ON c.id=v.chunk_id "
                           "WHERE v.generation_id=%s AND v.profile_id=%s AND c.audience<>%s "
                           "AND c.heading !~* %s AND c.heading_path::text !~* %s "
                           f"ORDER BY v.embedding::vector({configuration['dimensions']}) <=> %s::vector({configuration['dimensions']}) LIMIT %s",
                           [generation.pk, configuration["id"], excluded, BRAND_DB_PATTERN, BRAND_DB_PATTERN, value, limit])
            return [row[0] for row in cursor.fetchall()]
