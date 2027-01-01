"""Portable reference-data files: one self-contained SQLite file per dataset
(calculators, guidelines, diseases), exported from a database that already
holds the data (`manage.py export_reference_db`) and loaded into another --
typically the production server -- with that dataset's own import command
(`import_calculators_db`, `import_guidelines_db`, `import_diseases_db`).

Every file carries a `meta` table naming its dataset, format version and row
counts, so an import refuses a file meant for another dataset or written in
a format it doesn't know, and can check that it read every row.
"""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.core.management.base import CommandError
from django.utils import timezone

FORMAT = "pharmenta-reference"
# Bump when a file's tables change shape; imports refuse other versions.
SCHEMA_VERSION = 1

DATASETS = ("calculators", "guidelines", "diseases")


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(text, default):
    if text is None or text == "":
        return default
    return json.loads(text)


@contextmanager
def writing(path: Path, dataset: str):
    """Opens a fresh SQLite file to write `dataset` into. The data goes into
    a temporary file renamed over `path` only once complete, so a failed or
    interrupted export never leaves a file that looks finished."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    conn.execute("PRAGMA journal_mode = OFF")
    conn.execute("PRAGMA synchronous = OFF")
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [
            ("format", FORMAT),
            ("schema_version", str(SCHEMA_VERSION)),
            ("dataset", dataset),
            ("exported_at", timezone.now().isoformat()),
        ],
    )
    try:
        yield conn
        conn.commit()
        conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
        conn.close()
        tmp.replace(path)
    except BaseException:
        conn.close()
        tmp.unlink(missing_ok=True)
        raise


def record_counts(conn, counts: dict):
    conn.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [(f"count.{table}", str(n)) for table, n in counts.items()],
    )


def open_for_import(path, dataset: str):
    """Opens an exported file read-only after checking it really is a
    `dataset` file of the format version this code reads. Returns the
    connection and the file's meta as a dict."""
    path = Path(path)
    if not path.is_file():
        raise CommandError(f"File not found: {path}")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    except sqlite3.DatabaseError as exc:
        raise CommandError(f"{path} is not a reference-data file ({exc}).") from exc
    if meta.get("format") != FORMAT:
        raise CommandError(f"{path} is not a reference-data file.")
    if meta.get("dataset") != dataset:
        raise CommandError(f"{path} holds '{meta.get('dataset')}', not '{dataset}'.")
    if meta.get("schema_version") != str(SCHEMA_VERSION):
        raise CommandError(
            f"{path} is format version {meta.get('schema_version')}; this code reads version {SCHEMA_VERSION}."
        )
    return conn, meta


def expected_count(meta: dict, table: str):
    value = meta.get(f"count.{table}")
    return int(value) if value is not None else None


def rows(conn, sql, params=(), batch=200):
    """Rows of a query as dicts, fetched a batch at a time."""
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    while True:
        chunk = cur.fetchmany(batch)
        if not chunk:
            return
        for row in chunk:
            yield dict(zip(cols, row))


# -- moving a file to the server through the Object Storage bucket -----------
#
# The backend container has no folder the laptop can copy into, so a reference
# file travels through the Runflare bucket the app already uses for offline
# packages (settings OFFLINE_S3_*): exported and uploaded on the laptop, then
# named as `s3://<bucket>/<key>` on the server and downloaded by the import.


def _s3_client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=getattr(settings, "OFFLINE_S3_ENDPOINT_URL", "") or None,
        aws_access_key_id=getattr(settings, "OFFLINE_S3_ACCESS_KEY_ID", "") or None,
        aws_secret_access_key=getattr(settings, "OFFLINE_S3_SECRET_ACCESS_KEY", "") or None,
        region_name=getattr(settings, "OFFLINE_S3_REGION", "") or None,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": getattr(settings, "OFFLINE_S3_ADDRESSING_STYLE", "path")},
        ),
    )


def upload_to_bucket(path, key: str) -> str:
    """Puts a local file under `key` in OFFLINE_S3_BUCKET (after OFFLINE_S3_PREFIX)
    and returns the `s3://bucket/key` URL the server's import takes."""
    bucket = getattr(settings, "OFFLINE_S3_BUCKET", "")
    if not bucket:
        raise CommandError("OFFLINE_S3_BUCKET is not set, so there is no bucket to upload to.")
    full_key = (getattr(settings, "OFFLINE_S3_PREFIX", "") or "") + key.lstrip("/")
    _s3_client().upload_file(str(path), bucket, full_key)
    return f"s3://{bucket}/{full_key}"


def download_from_bucket(url: str, dest: Path) -> Path:
    """Downloads an `s3://bucket/key` file to `dest` and returns it."""
    if not url.startswith("s3://"):
        raise CommandError(f"Not an s3:// URL: {url}")
    bucket, _, key = url[len("s3://"):].partition("/")
    if not bucket or not key:
        raise CommandError(f"s3:// URL needs a bucket and a key: {url}")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _s3_client().download_file(bucket, key, str(dest))
    return dest


def local_file(source, dest_dir: Path):
    """`source` as a local path, downloading it first when it is an s3:// URL."""
    if str(source).startswith("s3://"):
        return download_from_bucket(str(source), Path(dest_dir) / Path(str(source)).name)
    return Path(source)
