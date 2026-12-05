"""Embed reference media (figures, tables, algorithms) into pgvector.

Mirrors ``embed_hybrid_index``: reservation is committed before each paid
POST, existing vectors are reused, and the run stops cleanly at a token or
input budget so it can be resumed with the same command.
"""
import json
import math
from pathlib import Path
import shutil
import time
from collections import OrderedDict

from django.core.management.base import BaseCommand, CommandError

from apps.ai_lab.provider import ProviderError
from apps.ai_lab.transport_pool import pooled
from apps.ai_retrieval import embeddings, media_vectors
from apps.ai_retrieval.chunking import token_count
from apps.ai_retrieval.models import ReferenceMedia, RetrievalGeneration, RetrievalHead


class Command(BaseCommand):
    help = "Embed reference media with a per-run input limit and cumulative reserved-token ceiling."

    def add_arguments(self, parser):
        parser.add_argument("generation", nargs="?", default="",
            help="Generation id; defaults to the active retrieval head.")
        parser.add_argument("--max-inputs", type=int, required=True)
        parser.add_argument("--max-tokens", type=int, required=True)
        parser.add_argument("--batch-size", type=int, default=64)
        parser.add_argument("--limit", type=int, default=0, help="Stop after this many media in total (0 = all).")
        parser.add_argument("--retry-uncertain", action="store_true")
        parser.add_argument("--no-index", action="store_true", help="Skip HNSW index creation at the end.")
        parser.add_argument("--min-free-disk-gb", type=float, default=0)
        parser.add_argument("--disk-check-path", default=".")
        parser.add_argument("--stop-file", default="")

    @pooled
    def handle(self, *args, **options):
        stage = "preflight"
        try:
            if (options["max_inputs"] < 1 or options["max_tokens"] < 1 or not 1 <= options["batch_size"] <= 128
                    or options["limit"] < 0 or not math.isfinite(options["min_free_disk_gb"])
                    or options["min_free_disk_gb"] < 0):
                raise ProviderError("INVALID_EMBEDDING_BUDGET")
            disk_path = Path(options["disk_check_path"]).resolve()
            def disk_guard():
                if options["min_free_disk_gb"] and shutil.disk_usage(disk_path).free < options["min_free_disk_gb"] * 2**30:
                    raise ProviderError("EMBEDDING_DISK_RESERVE_REACHED")
            disk_guard()
            if options["generation"]:
                generation = RetrievalGeneration.objects.get(pk=options["generation"])
            else:
                head = RetrievalHead.objects.filter(active__isnull=False).first()
                if head is None:
                    raise ProviderError("NO_ACTIVE_GENERATION")
                generation = head.active
            expected = ReferenceMedia.objects.filter(generation=generation).count()
            if not expected:
                raise ProviderError("NO_MEDIA_FOR_GENERATION")
            profile = embeddings.profile()
            media_vectors.ensure_schema()
            current = media_vectors.state(profile["id"])
            if current["pending"] and not options["retry_uncertain"]:
                raise ProviderError("EMBEDDING_PREVIOUS_REQUEST_UNCERTAIN")
            if current["pending"]:
                media_vectors.save_state(profile["id"], pending=[])
            paid_inputs, reused_inputs, after_id = 0, 0, None
            started = time.monotonic()
            stored = media_vectors.count(generation, profile["id"])
            self.stdout.write(json.dumps({"stage": "embedding", "generation": str(generation.pk),
                "model": profile["model"], "dimensions": profile["dimensions"],
                "stored_vectors": stored, "expected_vectors": expected,
                "max_inputs": options["max_inputs"], "max_tokens": options["max_tokens"]}))
            while True:
                if options["stop_file"] and Path(options["stop_file"]).exists():
                    self.stdout.write(json.dumps({"paused": True, "generation": str(generation.pk),
                        "stored_vectors": stored, "expected_vectors": expected,
                        "cumulative_tokens_reserved": media_vectors.state(profile["id"])["tokens_reserved"]}))
                    return
                disk_guard()
                rows = media_vectors.missing(generation, profile["id"], options["batch_size"], after_id=after_id)
                if options["limit"]:
                    remaining_total = options["limit"] - stored
                    if remaining_total <= 0:
                        self.stdout.write(json.dumps({"limit_reached": True, "stored_vectors": stored,
                            "expected_vectors": expected}))
                        return
                    rows = rows[:remaining_total]
                batch_tokens = 0
                for position, row in enumerate(rows):
                    size = token_count(media_vectors.embedding_input(row))
                    if batch_tokens + size > 180000:
                        rows = rows[:position]
                        break
                    batch_tokens += size
                if not rows:
                    break
                cached = media_vectors.reuse(profile["id"], [media_vectors.input_hash(row) for row in rows])
                cached_rows = [row for row in rows if media_vectors.input_hash(row) in cached]
                if cached_rows:
                    media_vectors.store(generation, profile, cached_rows,
                                        [cached[media_vectors.input_hash(row)] for row in cached_rows])
                    reused_inputs += len(cached_rows)
                    stored += len(cached_rows)
                remaining = [row for row in rows if media_vectors.input_hash(row) not in cached]
                if not remaining:
                    after_id = rows[-1].pk
                    continue
                unique = list(OrderedDict((media_vectors.input_hash(row), row) for row in remaining).values())
                reserved = sum(token_count(media_vectors.embedding_input(row)) for row in unique)
                state = media_vectors.state(profile["id"])
                if (paid_inputs + len(unique) > options["max_inputs"]
                        or state["tokens_reserved"] + reserved > options["max_tokens"]):
                    self.stdout.write(json.dumps({"budget_reached": True, "generation": str(generation.pk),
                        "paid_inputs": paid_inputs, "reused_inputs": reused_inputs,
                        "cumulative_tokens_reserved": state["tokens_reserved"],
                        "vectors": media_vectors.count(generation, profile["id"]), "expected": expected}))
                    return
                media_vectors.save_state(profile["id"], tokens_reserved=state["tokens_reserved"] + reserved,
                    requests=state["requests"] + 1,
                    pending=[media_vectors.input_hash(row) for row in unique])
                stage = "embedding"
                values, metadata = embeddings.embed([media_vectors.embedding_input(row) for row in unique])
                by_hash = dict(zip((media_vectors.input_hash(row) for row in unique), values))
                media_vectors.store(generation, profile, remaining,
                                    [by_hash[media_vectors.input_hash(row)] for row in remaining])
                media_vectors.save_state(profile["id"], pending=[])
                paid_inputs += len(unique)
                stored += len(remaining)
                after_id = rows[-1].pk
                self.stdout.write(json.dumps({"paid_inputs": paid_inputs, "reused_inputs": reused_inputs,
                    "cumulative_tokens_reserved": media_vectors.state(profile["id"])["tokens_reserved"],
                    "generation": str(generation.pk), "stored_vectors": stored,
                    "expected_vectors": expected, "percent": round(stored * 100 / expected, 2),
                    "elapsed_seconds": round(time.monotonic() - started, 1),
                    **metadata}))
            stage = "index"
            disk_guard()
            if media_vectors.count(generation, profile["id"]) != expected:
                raise ProviderError("MEDIA_EMBEDDINGS_INCOMPLETE")
            if not options["no_index"]:
                self.stdout.write(json.dumps({"stage": "hnsw", "generation": str(generation.pk),
                    "stored_vectors": expected, "elapsed_seconds": round(time.monotonic() - started, 1)}))
                media_vectors.create_index(generation, profile)
            media_vectors.save_state(profile["id"], ready=not options["no_index"])
            self.stdout.write(json.dumps({"ready": not options["no_index"], "generation": str(generation.pk),
                "media": expected, "paid_inputs": paid_inputs, "reused_inputs": reused_inputs,
                "cumulative_tokens_reserved": media_vectors.state(profile["id"])["tokens_reserved"]}))
        except Exception as exc:
            status = getattr(exc, "status", 0)
            status_text = f" provider_status={status}" if type(status) is int and 100 <= status <= 599 else ""
            raise CommandError(f"MEDIA_EMBED_FAILED stage={stage} code={getattr(exc, 'code', 'INTERNAL_ERROR')} "
                               f"type={type(exc).__name__}{status_text}") from None
