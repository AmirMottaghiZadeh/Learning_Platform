"""Build and embed the Medscape reference vectors, one corpus kind at a time.

The free half (chunks, full-text vectors, bookkeeping) is
``build_medscape_index``; the paid half (embeddings plus the HNSW index) is
``embed_hybrid_index``.  This module wires the two together for one kind so
an operator can run ``embed_medscape_diseases`` or
``embed_medscape_guidelines`` in a local terminal and then move the result
to the server with ``export_hybrid_vectors`` / ``import_hybrid_vectors``.

Nothing here is specific to a kind: the commands pass "disease" or
"guideline" and the same path runs.
"""
import json
from io import StringIO

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.ai_retrieval import indexing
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


class _Writer:
    """Line-oriented sink so this module and the commands it calls share stdout."""

    def __init__(self, write):
        self.write = write

    def flush(self):
        pass


def _build(kind, limit, stdout, dry_run=False):
    buffer = StringIO()
    args = ["--kind", kind]
    if limit:
        args += ["--limit", str(limit)]
    if dry_run:
        args.append("--dry-run")
    call_command("build_medscape_index", *args, stdout=buffer)
    text = buffer.getvalue()
    if not dry_run:
        # Progress lines are useful while a long build runs; the dry run has
        # only its single estimate line.
        stdout(text.rstrip("\n"))
    report = _last_report(text)
    if report is None:
        raise CommandError("MEDSCAPE_BUILD_NO_REPORT")
    return report


def plan(kind, limit, stdout):
    """Count chunks and tokens without writing a row or calling the provider."""
    report = _build(kind, limit, stdout, dry_run=True)
    stdout(json.dumps({
        "plan": True, "kind": kind, "corpus": KINDS[kind],
        "chunks": report["chunks"], "tokens": report["tokens"],
        "articles_without_text": report["articles_without_text"],
        "note": "Run again without --plan to build chunks, pay for the vectors and build the HNSW index.",
    }, ensure_ascii=False))
    return report


def embed(kind, *, limit=0, batch_size=16, max_tokens=0, max_inputs=0,
          chunks_only=False, retry_uncertain=False, export="", stdout=None):
    stdout = stdout or (lambda _: None)
    report = _build(kind, limit, stdout)
    generation = RetrievalGeneration.objects.get(pk=report["generation"])
    if report.get("already_built") and generation.embedding_ready:
        stdout(json.dumps({"kind": kind, "generation": str(generation.pk),
                           "chunks": generation.chunk_count, "index_ready": True,
                           "already_embedded": True}, ensure_ascii=False))
        return _export(generation, export, stdout, kind)
    manifest = indexing.manifest(generation)
    # The budget defaults are exact upper bounds measured from the chunks, not
    # guesses: no chunk costs more than its own token count, and there are
    # never more paid inputs than chunks.  --max-tokens / --max-inputs lower
    # them for a trial run.
    tokens = max_tokens or generation.embedding_tokens
    inputs = max_inputs or generation.chunk_count
    stdout(json.dumps({
        "kind": kind, "corpus": KINDS[kind], "generation": str(generation.pk),
        "articles": generation.built_articles, "chunks": generation.chunk_count,
        "unique_inputs": manifest["unique_inputs"],
        "tokens_with_repeats": generation.embedding_tokens,
        "tokens_paid": manifest["unique_tokens"],
        "estimated_embedding_cost": manifest.get("estimated_embedding_cost"),
        "rate_per_million": manifest.get("rate_per_million"),
        "max_inputs": inputs, "max_tokens": tokens,
    }, ensure_ascii=False))
    if chunks_only:
        stdout(json.dumps({"kind": kind, "chunks_only": True, "generation": str(generation.pk),
                           "chunks": generation.chunk_count}, ensure_ascii=False))
        return generation
    call_command("embed_hybrid_index", str(generation.pk), max_inputs=inputs,
                 max_tokens=tokens, batch_size=batch_size,
                 retry_uncertain=retry_uncertain, stdout=_Writer(stdout))
    generation.refresh_from_db()
    if not generation.embedding_ready:
        raise CommandError("MEDSCAPE_EMBEDDING_INCOMPLETE")
    return _export(generation, export, stdout, kind)


def _export(generation, path, stdout, kind=""):
    command = COMMANDS.get(kind, "embed_medscape_diseases")
    if not path:
        stdout(json.dumps({
            "ready": True, "generation": str(generation.pk),
            "chunks": generation.chunk_count, "index_ready": generation.embedding_ready,
            "next": f"manage.py export_hybrid_vectors {generation.pk} --output <archive.gz>",
        }, ensure_ascii=False))
        return generation
    from apps.ai_retrieval.portable_vectors import export_vectors
    result = export_vectors(generation, path, progress=stdout)
    stdout(json.dumps({
        "exported": True, "generation": str(generation.pk), **result,
        # The server builds its own chunks from its own database, so it has its
        # own generation id; the archive maps to it by article key and hash.
        "next": f"on the server: manage.py {command} --chunks-only, then "
                "manage.py import_hybrid_vectors <its generation> --input <archive.gz> --build-index",
    }, ensure_ascii=False))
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
        parser.add_argument("--batch-size", type=int, default=16, help="Inputs per paid request.")
        parser.add_argument("--max-tokens", type=int, default=0,
                            help="Paid token ceiling; 0 uses the measured total of this generation's chunks.")
        parser.add_argument("--max-inputs", type=int, default=0,
                            help="Paid input ceiling; 0 uses the chunk count.")
        parser.add_argument("--retry-uncertain", action="store_true",
                            help="Retry a batch whose response was lost; those tokens are charged twice.")
        parser.add_argument("--export", default="",
                            help="After a complete build, write the portable vector archive to this path.")

    def handle(self, *args, **options):
        if options["limit"] < 0 or not 1 <= options["batch_size"] <= 128:
            raise CommandError("INVALID_ARGUMENTS")
        write = self.stdout.write
        if options["plan"]:
            plan(self.kind, options["limit"], write)
            return
        embed(self.kind, limit=options["limit"], batch_size=options["batch_size"],
              max_tokens=options["max_tokens"], max_inputs=options["max_inputs"],
              chunks_only=options["chunks_only"], retry_uncertain=options["retry_uncertain"],
              export=options["export"], stdout=write)
