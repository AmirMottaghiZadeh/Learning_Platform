"""Build and embed the Medscape reference vectors, one corpus kind at a time.

The free half (chunks, full-text vectors, bookkeeping) is
``build_medscape_index``; the paid half (embeddings plus the HNSW index) is
``embed_hybrid_index``.  This module wires the two together for one kind so
an operator can run ``embed_medscape_diseases`` or
``embed_medscape_guidelines`` in a local terminal and then move the result
to the server with ``export_hybrid_vectors`` / ``import_hybrid_vectors``.

Every stage writes one JSON line per unit of work and flushes it, so the
command shows where it is: articles while chunks are built, paid batches
while vectors are computed, then the index build.  Redirecting to a file or
piping through ``tee`` keeps the same live stream.

Nothing here is specific to a kind: the commands pass "disease" or
"guideline" and the same path runs.
"""
import json
from io import StringIO

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.ai_retrieval import indexing, vectors
from apps.ai_retrieval.models import RetrievalGeneration

KINDS = {"disease": "diseases and conditions", "guideline": "guidelines"}
COMMANDS = {"disease": "embed_medscape_diseases", "guideline": "embed_medscape_guidelines"}


def _last_report(text):
    report = None
    for line in text.strip().splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                report = json.loads(line)
            except ValueError:
                continue
    return report


def _report(stream, value):
    """One JSON line per event, flushed so a redirect or a pipe sees it at once."""
    stream.write(json.dumps(value, ensure_ascii=False))
    stream.flush()


class _Tee:
    """Writes through to the operator as each line arrives, and keeps a copy
    so the final report line can be parsed after the command returns."""

    def __init__(self, stream):
        self.stream = stream
        self.copy = StringIO()

    def write(self, text=""):
        self.stream.write(text)
        self.copy.write(text)

    def flush(self):
        self.stream.flush()

    def getvalue(self):
        return self.copy.getvalue()


def _build(kind, limit, stream, dry_run=False):
    sink = _Tee(stream)
    args = ["--kind", kind]
    if limit:
        args += ["--limit", str(limit)]
    if dry_run:
        args.append("--dry-run")
    call_command("build_medscape_index", *args, stdout=sink)
    report = _last_report(sink.getvalue())
    if report is None:
        raise CommandError("MEDSCAPE_BUILD_NO_REPORT")
    return report


def plan(kind, limit, stream):
    """Count chunks and tokens without writing a row or calling the provider."""
    report = _build(kind, limit, stream, dry_run=True)
    _report(stream, {
        "plan": True, "kind": kind, "corpus": KINDS[kind],
        "chunks": report["chunks"], "tokens": report["tokens"],
        "articles_without_text": report["articles_without_text"],
        "note": "Run again without --plan to build chunks, pay for the vectors and build the HNSW index.",
    })
    return report


def embed(kind, *, limit=0, batch_size=128, concurrency=4, max_tokens=0, max_inputs=0,
          chunks_only=False, retry_uncertain=False, export="", stream=None):
    stream = stream or StringIO()
    report = _build(kind, limit, stream)
    generation = RetrievalGeneration.objects.get(pk=report["generation"])
    if report.get("already_built") and generation.embedding_ready:
        _report(stream, {"kind": kind, "generation": str(generation.pk),
                         "chunks": generation.chunk_count, "index_ready": True,
                         "already_embedded": True})
        return _export(generation, export, stream, kind)
    manifest = indexing.manifest(generation)
    # The budget defaults are exact upper bounds measured from the chunks, not
    # guesses: no chunk costs more than its own token count, and there are
    # never more paid inputs than chunks.  --max-tokens / --max-inputs lower
    # them for a trial run.
    # A retried or interrupted run reserves its tokens again, so the ceiling
    # has to cover what is already reserved plus what is still missing; the
    # static corpus total would stop the last batches of a resumed run.
    profile = vectors._configuration(generation)
    remaining = vectors.remaining_tokens(generation, profile["id"])
    tokens = max_tokens or (generation.embedding_tokens_reserved + remaining)
    inputs = max_inputs or generation.chunk_count
    _report(stream, {
        "kind": kind, "corpus": KINDS[kind], "generation": str(generation.pk),
        "articles": generation.built_articles, "chunks": generation.chunk_count,
        "unique_inputs": manifest["unique_inputs"],
        "tokens_with_repeats": generation.embedding_tokens,
        "tokens_paid": manifest["unique_tokens"],
        "estimated_embedding_cost": manifest.get("estimated_embedding_cost"),
        "rate_per_million": manifest.get("rate_per_million"),
        "max_inputs": inputs, "max_tokens": tokens,
        "tokens_reserved": generation.embedding_tokens_reserved, "tokens_remaining": remaining,
    })
    if chunks_only:
        _report(stream, {"kind": kind, "chunks_only": True, "generation": str(generation.pk),
                         "chunks": generation.chunk_count})
        return generation
    try:
        call_command("embed_hybrid_index", str(generation.pk), max_inputs=inputs,
                     max_tokens=tokens, batch_size=batch_size, concurrency=concurrency,
                     retry_uncertain=retry_uncertain, stdout=stream)
    except CommandError as exc:
        if "EMBEDDING_PREVIOUS_REQUEST_UNCERTAIN" in str(exc):
            raise CommandError(f"{exc} - a previous run was interrupted while a request was in "
                               "flight. Add --retry-uncertain to send those inputs again.") from None
        raise
    generation.refresh_from_db()
    if not generation.embedding_ready:
        raise CommandError("MEDSCAPE_EMBEDDING_INCOMPLETE")
    return _export(generation, export, stream, kind)


def _export(generation, path, stream, kind=""):
    command = COMMANDS.get(kind, "embed_medscape_diseases")
    if not path:
        _report(stream, {
            "ready": True, "generation": str(generation.pk),
            "chunks": generation.chunk_count, "index_ready": generation.embedding_ready,
            "next": f"manage.py export_hybrid_vectors {generation.pk} --output <archive.gz>",
        })
        return generation
    from apps.ai_retrieval.portable_vectors import export_vectors
    result = export_vectors(generation, path, progress=lambda value: _report(stream, value))
    _report(stream, {
        "exported": True, "generation": str(generation.pk), **result,
        # The server builds its own chunks from its own database, so it has its
        # own generation id; the archive maps to it by article key and hash.
        "next": f"on the server: manage.py {command} --chunks-only, then "
                "manage.py import_hybrid_vectors <its generation> --input <archive.gz> --build-index",
    })
    return generation


class MedscapeEmbedCommand(BaseCommand):
    """Shared CLI for the per-kind Medscape embedding commands."""

    kind = ""

    def add_arguments(self, parser):
        parser.add_argument("--plan", action="store_true",
                            help="Only count chunks and tokens; write nothing, spend nothing.")
        parser.add_argument("--chunks-only", action="store_true",
                            help="Build chunks and full-text vectors without paying for embeddings.")
        parser.add_argument("--limit", type=int, default=0, help="Only the first N articles (pilot).")
        parser.add_argument("--batch-size", type=int, default=128,
                            help="Inputs per paid request (max 256). The provider charges per request.")
        parser.add_argument("--concurrency", type=int, default=4,
                            help="Paid requests in flight at once (max 16).")
        parser.add_argument("--max-tokens", type=int, default=0,
                            help="Paid token ceiling; 0 uses the measured total of this generation's chunks.")
        parser.add_argument("--max-inputs", type=int, default=0,
                            help="Paid input ceiling; 0 uses the chunk count.")
        parser.add_argument("--retry-uncertain", action="store_true",
                            help="Retry a batch whose response was lost; those tokens are charged twice.")
        parser.add_argument("--export", default="",
                            help="After a complete build, write the portable vector archive to this path.")

    def handle(self, *args, **options):
        if (options["limit"] < 0 or not 1 <= options["batch_size"] <= 256
                or not 1 <= options["concurrency"] <= 16):
            raise CommandError("INVALID_ARGUMENTS")
        if options["plan"]:
            plan(self.kind, options["limit"], self.stdout)
            return
        embed(self.kind, limit=options["limit"], batch_size=options["batch_size"],
              concurrency=options["concurrency"],
              max_tokens=options["max_tokens"], max_inputs=options["max_inputs"],
              chunks_only=options["chunks_only"], retry_uncertain=options["retry_uncertain"],
              export=options["export"], stream=self.stdout)
