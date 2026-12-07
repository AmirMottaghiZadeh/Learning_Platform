"""Build a reference-search generation from Medscape articles.

This is the free half of the Medscape vector work: it writes the chunks,
their full-text vectors and the article bookkeeping, and never calls the
embedding provider.  ``embed_hybrid_index`` can then pay for vectors on a
generation that already exists.

The generation keeps its own source identity, so it never claims to be the
UpToDate generation that the live retriever activates.
"""
import json
import uuid

from django.contrib.postgres.search import SearchVector
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from django.db.models import Count, Max, TextField
from django.db.models.functions import Cast
from django.utils import timezone

from apps.ai_retrieval import indexing
from apps.ai_retrieval.models import IndexedArticle, RetrievalGeneration, SearchChunk
from apps.medscape import chunking
from apps.medscape.models import Article


class Command(BaseCommand):
    help = "Build Medscape chunks and full-text vectors for the reference search (no paid call)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0, help="Build only the first N articles (pilot).")
        parser.add_argument("--kind", choices=["disease", "guideline"], default="", help="Restrict to one kind.")
        parser.add_argument("--batch-size", type=int, default=200)
        parser.add_argument("--resume", default="", help="Continue an incomplete generation by id.")
        parser.add_argument("--dry-run", action="store_true", help="Count chunks and tokens without writing.")

    def handle(self, *args, **options):
        if options["limit"] < 0 or not 1 <= options["batch_size"] <= 1000:
            raise CommandError("INVALID_ARGUMENTS")
        alias = indexing.alias()
        if connections[alias].vendor != "postgresql":
            raise CommandError("HYBRID_REQUIRES_POSTGRESQL")
        articles = Article.objects.order_by("pk")
        if options["kind"]:
            articles = articles.filter(kind=options["kind"])
        totals = articles.aggregate(n=Count("id"), updated=Max("updated_at"), last=Max("id"))
        if not totals["n"]:
            raise CommandError("NO_MEDSCAPE_ARTICLES")
        if options["limit"]:
            articles = articles[:options["limit"]]
        identity = chunking.source_identity(connections["default"].settings_dict["NAME"])
        revision = chunking.source_fingerprint(totals["n"], totals["updated"], totals["last"])
        version = f"medscape-{totals['n']}-{totals['updated']:%Y%m%d}" if totals["updated"] else f"medscape-{totals['n']}"
        if options["dry_run"]:
            return self._dry_run(articles, revision)
        generation = self._generation(options["resume"], identity, revision, version, articles, options)
        self._build(generation, articles, options["batch_size"])
        self.stdout.write(json.dumps({
            "generation": str(generation.pk), "status": generation.status,
            "articles": generation.built_articles, "chunks": generation.chunk_count,
            "tokens": generation.embedding_tokens, "scope": generation.scope,
            "source_version": generation.source_version, "provider_requests": 0,
        }, ensure_ascii=False))

    def _generation(self, resume, identity, revision, version, articles, options):
        if resume:
            generation = RetrievalGeneration.objects.filter(pk=resume).first()
            if (not generation or generation.source_identity != identity or generation.source_revision != revision
                    or generation.chunker_version != chunking.CHUNKER_VERSION
                    or generation.status not in {"building", "failed"}):
                raise CommandError("MEDSCAPE_RESUME_MISMATCH")
            generation.status, generation.errors = "building", []
            generation.save(update_fields=["status", "errors"])
            return generation
        keys = [chunking.source_id(article) for article in articles.only("pk").iterator(chunk_size=1000)]
        return RetrievalGeneration.objects.create(
            source_identity=identity, source_revision=revision,
            source_generation=uuid.uuid5(uuid.NAMESPACE_URL, f"medscape:{revision}"),
            source_version=version, chunker_version=chunking.CHUNKER_VERSION,
            expected_articles=len(keys), article_ids=keys,
            scope="pilot" if options["limit"] else "full")

    def _build(self, generation, articles, batch_size):
        alias = indexing.alias()
        done = set(IndexedArticle.objects.filter(generation=generation).values_list("source_id", flat=True))
        try:
            for article in articles.iterator(chunk_size=20):
                key = chunking.source_id(article)
                if key in done:
                    continue
                rows = [SearchChunk(**data) for data in chunking.article_chunks(article, generation.pk)]
                if not rows:
                    # An article with no readable text still counts as built, so
                    # a resume never loops on it.
                    with transaction.atomic(using=alias):
                        IndexedArticle.objects.create(generation=generation, source_id=key,
                                                      content_hash=chunking.content_hash(article), chunk_count=0)
                        generation.built_articles += 1
                        generation.save(update_fields=["built_articles"])
                    continue
                with transaction.atomic(using=alias):
                    SearchChunk.objects.bulk_create(rows, batch_size=batch_size)
                    SearchChunk.objects.filter(generation=generation, source_id=key).update(search_document=(
                        SearchVector("title", config="english", weight="A")
                        + SearchVector(Cast("heading_path", TextField()), config="english", weight="B")
                        + SearchVector("text", config="english", weight="C")))
                    IndexedArticle.objects.create(generation=generation, source_id=key,
                        content_hash=rows[0].content_hash, chunk_count=len(rows))
                    generation.built_articles += 1
                    generation.chunk_count += len(rows)
                    generation.embedding_tokens += sum(row.token_count for row in rows)
                    generation.save(update_fields=["built_articles", "chunk_count", "embedding_tokens"])
                if generation.built_articles % 50 == 0:
                    self.stdout.write(json.dumps({"built": generation.built_articles,
                        "expected": generation.expected_articles, "chunks": generation.chunk_count}))
            generation.status, generation.finished_at = "ready", timezone.now()
            generation.save(update_fields=["status", "finished_at"])
        except Exception as exc:
            generation.status = "failed"
            generation.errors = [{"code": getattr(exc, "code", "MEDSCAPE_BUILD_FAILED"),
                                  "type": type(exc).__name__}]
            generation.save(update_fields=["status", "errors"])
            raise

    def _dry_run(self, articles, revision):
        chunks = tokens = articles_without_text = 0
        for article in articles.iterator(chunk_size=20):
            rows = list(chunking.article_chunks(article, uuid.UUID(int=0)))
            if not rows:
                articles_without_text += 1
            chunks += len(rows)
            tokens += sum(row["token_count"] for row in rows)
        self.stdout.write(json.dumps({"dry_run": True, "revision": revision, "chunks": chunks,
                                      "tokens": tokens, "articles_without_text": articles_without_text},
                                     ensure_ascii=False))
