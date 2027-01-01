"""Deterministic regression audit for every default question in the app.

Runs Persian analysis -> profile -> tag/concept scope and reports the chosen
root articles for all default questions. No paid model/embedding call is made.
"""
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand
from django.test import override_settings

from apps.ai_lab import persian
from apps.ai_lab.models import ReferenceArticle
from apps.ai_lab.question_profile import for_question, validate
from apps.ai_retrieval.retrieval import HybridRetriever


class Command(BaseCommand):
    help = "Audit deterministic Persian analysis, tags and scope for all default clinical questions."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--output", default="")
        parser.add_argument("--question-file", default="")

    def handle(self, *args, **options):
        source = Path(options["question_file"]) if options["question_file"] else (
            Path(settings.BASE_DIR).parent / "frontend/src/data/clinicalSearchSuggestions.ts")
        pairs = re.findall(r'\["([^"]+)",\s*"([^"]+)"\]', source.read_text(encoding="utf-8"))
        if options["limit"] > 0:
            pairs = pairs[:options["limit"]]
        request = SimpleNamespace(user=SimpleNamespace(
            pk="default-audit", is_staff=True, is_authenticated=True))
        base = HybridRetriever(request)
        generation = base.generation
        rows, errors = [], 0
        for n, (fa, en) in enumerate(pairs, 1):
            started = time.perf_counter()
            try:
                analysis = persian.analyze(fa)
                raw = persian.analysis_profile(analysis)
                profile = validate(raw) if raw else None
                if profile:
                    profile = persian.enrich_profile(
                        persian.normalize_profile(for_question(profile, fa)), analysis)
                audience = "adult" if "adult" in (analysis.get("population") or []) else (
                    "pediatric" if "pediatric" in (analysis.get("population") or []) else "general")
                intent = (profile or {}).get("objectives", ["general"])[0] if profile else "general"
                lookup = persian.analysis_lookup_kind(profile, question=fa) if profile else "topic"
                tags = persian.tag_queries(analysis, fa, profile) if profile else []
                retriever = HybridRetriever(request, generation=generation)
                # Deterministic audit: never make paid title/embedding calls.
                retriever.generation.embedding_ready = False
                with override_settings(AI_LAB_TITLE_RERANK_MODE="off"):
                    retriever._bind_scope(analysis.get("query") or en, audience, intent, lookup,
                                          profile, preferred=(), tag_queries=tags)
                roots = list(retriever.scope.roots)
                titles = dict(ReferenceArticle.objects.filter(
                    generation_id=generation.source_generation, source_id__in=roots
                ).values_list("source_id", "title"))
                rows.append({
                    "n": n, "fa": fa, "en": en,
                    "conditions": [c.get("name") for c in (profile or {}).get("conditions", [])],
                    "audience": audience, "intent": intent, "lookup": lookup,
                    "tags": tags, "roots": roots,
                    "root_titles": [{"id": r, "title": titles.get(r, "?")} for r in roots],
                    "seconds": round(time.perf_counter() - started, 3),
                })
            except Exception as exc:
                errors += 1
                rows.append({"n": n, "fa": fa, "en": en, "error": repr(exc)})
        report = {"question_count": len(rows), "errors": errors, "rows": rows}
        rendered = json.dumps(report, ensure_ascii=False, indent=1)
        if options["output"]:
            Path(options["output"]).write_text(rendered, encoding="utf-8")
        else:
            self.stdout.write(rendered)
        self.stdout.write(f"Completed {len(rows)} questions; errors={errors}")
