"""Offline transfer of reference-media vectors between environments.

Media row ids differ between a local copy and the server, so vectors travel
with a stable identity: (source_id, media_key, content_hash, input_hash).
The destination resolves its own rows in that order and keeps its ids.
No embedding API is called on either side.
"""
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path

from django.db import connections, transaction
from django.db.models import Q

from apps.ai_lab.provider import ProviderError

from . import embeddings, indexing, media_vectors
from .models import ReferenceMedia, RetrievalHead

FORMAT = "pharmenta-media-vectors-v1"
MAX_LINE = 262144


def _source(generation):
    if generation.status != "ready" or not RetrievalHead.objects.filter(active=generation).exists():
        raise ProviderError("REFERENCE_INDEX_STALE")
    try:
        stamp = indexing.reference_index.source_stamp()
    except (FileNotFoundError, OSError):
        # A transfer export may run after the snapshot files were removed from
        # this machine. The active-head check above still pins the generation;
        # the destination repeats this check against its own snapshot.
        return
    if (generation.source_identity != stamp.identity or generation.source_revision != stamp.revision
            or generation.source_generation != indexing.reference_index.active_generation(stamp)):
        raise ProviderError("REFERENCE_INDEX_STALE")


def _media(generation, batch_size):
    after = None
    while True:
        rows = ReferenceMedia.objects.filter(generation=generation)
        if after is not None:
            source, key = after
            rows = rows.filter(Q(source_id__gt=source) | Q(source_id=source, media_key__gt=key))
        batch = list(rows.only("id", "source_id", "media_key", "content_hash")
                     .order_by("source_id", "media_key")[:batch_size])
        if not batch:
            return
        yield batch
        after = batch[-1].source_id, batch[-1].media_key


def _encoded(value):
    return (json.dumps(value, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n").encode()


def _read_line(stream):
    line = stream.readline(MAX_LINE + 1)
    if not line or len(line) > MAX_LINE or not line.endswith(b"\n"):
        raise ProviderError("MEDIA_ARCHIVE_INVALID")
    return line


def _decode(line):
    try:
        return json.loads(line)
    except (ValueError, UnicodeError):
        raise ProviderError("MEDIA_ARCHIVE_INVALID") from None


def _read(stream):
    line = _read_line(stream)
    return line, _decode(line)


def _expected(generation):
    return ReferenceMedia.objects.filter(generation=generation).count()


def export_media(generation, output, *, batch_size=256, progress=lambda _: None):
    _source(generation)
    profile = embeddings.profile()
    expected = _expected(generation)
    if not expected or not media_vectors.available():
        raise ProviderError("MEDIA_EMBEDDINGS_INCOMPLETE")
    if media_vectors.count(generation, profile["id"]) != expected:
        raise ProviderError("MEDIA_EMBEDDINGS_INCOMPLETE")
    output = Path(output)
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    lock = None
    try:
        lock = indexing.reference_index.acquire_build_lock("hybrid-embed:" + str(generation.pk))
        header = {"format": FORMAT, "profile": profile, "media": expected}
        digest, count = sha256(), 0
        with os.fdopen(fd, "wb") as target:
            fd = None
            with gzip.GzipFile(filename="", fileobj=target, mode="wb", compresslevel=1, mtime=0) as stream:
                raw = _encoded(header)
                stream.write(raw); digest.update(raw)
                for batch in _media(generation, batch_size):
                    _source(generation)
                    ids = [row.pk for row in batch]
                    with connections[indexing.alias()].cursor() as cursor:
                        cursor.execute(f"SELECT media_id,input_hash,embedding::text,vector_dims(embedding) "
                                       f"FROM {media_vectors.TABLE} WHERE generation_id=%s AND profile_id=%s "
                                       "AND media_id=ANY(%s)", [generation.pk, profile["id"], ids])
                        stored = {row[0]: row[1:] for row in cursor.fetchall()}
                    for row in batch:
                        vector = stored.get(row.pk)
                        if not vector or vector[0] != media_vectors.input_hash(row) \
                                or vector[2] != profile["dimensions"]:
                            raise ProviderError("MEDIA_EMBEDDINGS_INCOMPLETE")
                        prefix = _encoded([row.source_id, row.media_key, row.content_hash, vector[0]])[:-2]
                        raw = prefix + b"," + vector[1].encode() + b"]\n"
                        if len(raw) > MAX_LINE:
                            raise ProviderError("MEDIA_ARCHIVE_INVALID")
                        stream.write(raw); digest.update(raw); count += 1
                    progress({"stage": "export", "written": count, "expected": expected,
                              "percent": round(count * 100 / expected, 2)})
                _source(generation)
                if count != expected:
                    raise ProviderError("MEDIA_EMBEDDINGS_INCOMPLETE")
                checksum = digest.hexdigest()
                stream.write(_encoded({"end": count, "sha256": checksum}))
            target.flush(); os.fsync(target.fileno())
        return {"exported": count, "payload_sha256": checksum, "bytes": output.stat().st_size}
    except BaseException:
        if fd is not None:
            os.close(fd)
        output.unlink(missing_ok=True)
        raise
    finally:
        indexing.reference_index.release_build_lock(lock)


def _compatible(header_profile, target_profile, allow_alias):
    if header_profile == target_profile:
        return True
    if not allow_alias or not isinstance(header_profile, dict):
        return False
    # A different endpoint alias or revision is harmless when the same model
    # produced the vectors with the same dimensions and normalization.
    return all(header_profile.get(key) == target_profile.get(key)
               for key in ("model", "dimensions", "normalization"))


def _scan(generation, path, profile, batch_size, consume, progress, prepare=lambda rows: (),
          allow_profile_alias=False):
    count, digest = 0, sha256()
    expected = _expected(generation)
    with gzip.open(path, "rb") as stream:
        raw, header = _read(stream)
        if not isinstance(header, dict) or header.get("format") != FORMAT:
            raise ProviderError("MEDIA_ARCHIVE_INVALID")
        if not _compatible(header.get("profile"), profile, allow_profile_alias):
            raise ProviderError("MEDIA_ARCHIVE_PROFILE_MISMATCH")
        if header.get("media") != expected:
            raise ProviderError("MEDIA_ARCHIVE_CORPUS_MISMATCH")
        digest.update(raw)
        for batch in _media(generation, batch_size):
            _source(generation)
            reused = prepare(batch)
            values = []
            for row in batch:
                raw = _read_line(stream)
                identity = [row.source_id, row.media_key, row.content_hash, media_vectors.input_hash(row)]
                if row.pk in reused:
                    prefix = _encoded(identity)[:-2]
                    if not raw.startswith(prefix + b",[") or not raw.endswith(b"]]\n"):
                        raise ProviderError("MEDIA_ARCHIVE_INPUT_MISMATCH")
                    values.append(None)
                else:
                    record = _decode(raw)
                    if not isinstance(record, list) or len(record) != 5 or record[:4] != identity:
                        raise ProviderError("MEDIA_ARCHIVE_INPUT_MISMATCH")
                    values.append(embeddings.validate_vector(record[4], profile["dimensions"]))
                digest.update(raw); count += 1
            consume(batch, values)
            event = {"stage": "verify" if consume is _discard else "import", "checked": count,
                     "expected": expected, "percent": round(count * 100 / expected, 2)}
            if reused:
                event["reused_batch"] = len(reused)
            progress(event)
        _, footer = _read(stream)
        if (count != expected or not isinstance(footer, dict)
                or footer != {"end": count, "sha256": digest.hexdigest()} or stream.read(1)):
            raise ProviderError("MEDIA_ARCHIVE_CHECKSUM_MISMATCH")
    _source(generation)
    return digest.hexdigest()


def _discard(rows, values):
    pass


def import_media(generation, path, *, batch_size=256, verify_only=False, build_index=False,
                 skip_verify=False, allow_profile_alias=False, progress=lambda _: None):
    if skip_verify and verify_only:
        raise ValueError("skip_verify and verify_only are mutually exclusive")
    _source(generation)
    profile = embeddings.profile()
    lock = indexing.reference_index.acquire_build_lock("hybrid-embed:" + str(generation.pk))
    try:
        digest = None if skip_verify else _scan(
            generation, path, profile, batch_size, _discard, progress,
            allow_profile_alias=allow_profile_alias)
        if verify_only:
            return {"verified": _expected(generation), "payload_sha256": digest, "provider_requests": 0}
        media_vectors.ensure_schema()
        media_vectors.save_state(profile["id"], ready=False)
        imported, reused, existing = 0, 0, {}

        def prepare(rows):
            nonlocal existing
            ids = [row.pk for row in rows]
            with connections[indexing.alias()].cursor() as cursor:
                value_column = "" if skip_verify else ",embedding::text"
                cursor.execute(f"SELECT media_id,input_hash,vector_dims(embedding){value_column} "
                               f"FROM {media_vectors.TABLE} WHERE generation_id=%s AND profile_id=%s "
                               "AND media_id=ANY(%s)", [generation.pk, profile["id"], ids])
                existing = {row[0]: row[1:] for row in cursor.fetchall()}
            if skip_verify:
                for row in rows:
                    if row.pk in existing and existing[row.pk][:2] != (
                            media_vectors.input_hash(row), profile["dimensions"]):
                        raise ProviderError("MEDIA_IMPORT_EXISTING_MISMATCH")
                return existing
            return ()

        def store(rows, values):
            nonlocal imported, reused
            fresh, fresh_values = [], []
            for row, value in zip(rows, values):
                if row.pk in existing:
                    previous = existing[row.pk]
                    if (previous[:2] != (media_vectors.input_hash(row), profile["dimensions"])
                            or not skip_verify and any(abs(a - b) > 1e-6
                                                       for a, b in zip(json.loads(previous[2]), value))):
                        raise ProviderError("MEDIA_IMPORT_EXISTING_MISMATCH")
                    reused += 1
                else:
                    fresh.append(row); fresh_values.append(value)
            if fresh:
                with transaction.atomic(using=indexing.alias()):
                    media_vectors.store(generation, profile, fresh, fresh_values)
            imported += len(fresh)

        def import_progress(event):
            progress({**event, "imported": imported, "reused": reused})

        second = _scan(generation, path, profile, batch_size, store, import_progress, prepare,
                       allow_profile_alias=allow_profile_alias)
        if (digest is not None and second != digest
                or media_vectors.count(generation, profile["id"]) != _expected(generation)):
            raise ProviderError("MEDIA_ARCHIVE_CHECKSUM_MISMATCH")
        digest = second
        if build_index:
            progress({"stage": "hnsw", "vectors": _expected(generation)})
            media_vectors.create_index(generation, profile)
            # The ready flag is shared per profile: only enable it when the
            # imported vectors belong to the generation queries actually use.
            active = RetrievalHead.objects.filter(active=generation).exists()
            media_vectors.save_state(profile["id"], ready=active)
        return {"imported": imported, "reused": reused, "index_ready": media_vectors.ready(profile["id"]),
                "active": RetrievalHead.objects.filter(active=generation).exists(),
                "payload_sha256": digest, "provider_requests": 0}
    finally:
        indexing.reference_index.release_build_lock(lock)
