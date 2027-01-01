"""Measure article recall of the deterministic retrieval stack, without a writer.

The benchmark answers one question: does the article the clinician expects reach
the planner's candidate list, the scope, and the evidence? It pays for no model
call, so it can run on every change and compare before/after numbers. Answer
quality itself stays in ``evaluate_reference_search`` (writer + verifier +
clinical review).

Dataset formats:
- ``cases.json`` (schema 1, as in apps/ai_lab/benchmark/cases.json)
- CSV with ``id,question,article_ids`` where ids are separated by ``|`` or ``,``
"""
from collections import Counter
from pathlib import Path
import csv
import re
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.ai_lab import evaluation, persian
from apps.ai_retrieval.models import RetrievalGeneration, RetrievalHead
from apps.ai_retrieval.retrieval import HybridRetriever


def recall_at(expected, ranking):
    if not expected:
        return None
    return len(set(expected) & set(ranking)) / len(set(expected))


def reciprocal_rank(expected, ranking):
    for position, identifier in enumerate(ranking, 1):
        if identifier in expected:
            return 1 / position
    return 0.0


PEDIATRIC = re.compile(r"کودک|کودکان|اطفال|شیرخوار|نوزاد|نوجوان|pediatric|paediatric|children|infant|adolescent", re.I)
ADULT = re.compile(r"بزرگسال|بالغ|adult", re.I)


def audience_for(question):
    """The same population the planner sets from the question, derived without a model."""
    if PEDIATRIC.search(question or ""):
        return "pediatric"
    if ADULT.search(question or ""):
        return "adult"
    return "general"


def load_cases(path):
    path = Path(path)
    if path.suffix.lower() == ".csv":
        cases = []
        with path.open(encoding="utf-8", newline="") as handle:
            for number, row in enumerate(csv.DictReader(handle), 1):
                question = (row.get("question") or "").strip()
                identifiers = [value.strip() for value in re.split(r"[|;,]", row.get("article_ids") or "") if value.strip()]
                if not question or not identifiers:
                    continue
                cases.append({"id": (row.get("id") or f"case-{number}").strip(), "question": question,
                              "expected": identifiers})
        return cases
    data = evaluation.load_dataset(path)
    cases = []
    for case in data["cases"]:
        if case["expect"] != "answerable":
            continue
        identifiers = [str(source["article_id"]) for source in case.get("expected", [])]
        cases.append({"id": case["id"], "question": case["question"], "expected": identifiers})
    return cases


class Command(BaseCommand):
    help = ("Measure Article Recall@k and MRR for the deterministic retrieval path. "
            "No model call; safe to run before/after every retrieval change.")

    def add_arguments(self, parser):
        parser.add_argument("--dataset", default=str(evaluation.DEFAULT_DATASET),
                            help="cases.json (schema 1) or a CSV with id,question,article_ids.")
        parser.add_argument("--k", nargs="+", type=int, default=[3, 5, 10])
        parser.add_argument("--limit", type=int, default=0, help="Only the first N cases.")
        parser.add_argument("--generation", default="", help="Retrieval generation id; default is the active one.")
        parser.add_argument("--json", default="", help="Write the full report to this new file.")

    def handle(self, *args, **options):
        ks = sorted({k for k in options["k"] if 1 <= k <= 50})
        if not ks:
            raise CommandError("INVALID_K")
        cases = load_cases(options["dataset"])
        if options["limit"]:
            cases = cases[:max(1, options["limit"])]
        if not cases:
            raise CommandError("NO_CASES")
        request = SimpleNamespace(user=SimpleNamespace(pk="recall-eval", is_authenticated=True, is_staff=True))
        generation = self._generation(options["generation"])
        rows = []
        for case in cases:
            rows.append(self._case(case, request, generation, ks))
        report = self._summary(rows, ks, dataset=str(options["dataset"]), generation=str(generation.pk))
        self._print(report)
        if options["json"]:
            evaluation.write_private_json(options["json"], report)
            self.stdout.write(f"json: {options['json']}")

    def _generation(self, identifier):
        if identifier:
            try:
                return RetrievalGeneration.objects.get(pk=identifier)
            except (RetrievalGeneration.DoesNotExist, ValueError):
                raise CommandError("HYBRID_INDEX_NOT_READY") from None
        head = RetrievalHead.objects.select_related("active").first()
        if head is None or head.active is None:
            raise CommandError("HYBRID_INDEX_NOT_READY")
        return head.active

    def _case(self, case, request, generation, ks):
        row = {"id": case["id"], "question": case["question"], "expected": case["expected"]}
        try:
            retriever = HybridRetriever(request, generation=generation)
            analysis = persian.analyze(case["question"])
            lexicon_query = analysis.get("query", "")
            if not lexicon_query:
                # The production planner writes this English query; without the
                # lexicon reading the deterministic harness has nothing to
                # search. Counting it as a miss would understate recall.
                row.update(status="skipped", error_code="NO_LEXICON_QUERY")
                return row
            query = persian.augment(lexicon_query, analysis, case["question"])
            audience = audience_for(case["question"])
            candidates = retriever.article_candidates(query, audience=audience,
                limit=settings.AI_LAB_PLAN_CANDIDATE_ARTICLES)
            passages, audit = retriever.search(query, question=case["question"], audience=audience,
                                               intent="general")
            candidate_ids = [item["id"] for item in candidates]
            scope_ids = list((audit.get("scope") or {}).get("roots") or [])
            evidence_ids = list(dict.fromkeys(passage.article_id for passage in passages))
        except Exception as exc:
            row.update(status="failed", error_code=getattr(exc, "code", type(exc).__name__))
            return row
        row.update(status="complete", query=query, audience=audience, candidate_ids=candidate_ids,
                   scope_ids=scope_ids, evidence_ids=evidence_ids, candidates=len(candidate_ids),
                   scope=len(scope_ids), evidence=len(evidence_ids),
                   mrr=round(reciprocal_rank(set(case["expected"]), scope_ids), 3))
        for k in ks:
            row[f"candidate_recall@{k}"] = recall_at(case["expected"], candidate_ids[:k])
            row[f"scope_recall@{k}"] = recall_at(case["expected"], scope_ids[:k])
            row[f"evidence_recall@{k}"] = recall_at(case["expected"], evidence_ids[:k])
        return row

    def _summary(self, rows, ks, *, dataset, generation):
        complete = [row for row in rows if row["status"] == "complete"]
        skipped = [row for row in rows if row["status"] == "skipped"]
        summary = {"dataset": dataset, "generation": generation, "cases": len(rows),
                   "complete": len(complete), "skipped": len(skipped),
                   "failed": len(rows) - len(complete) - len(skipped),
                   "failures": dict(Counter(row.get("error_code", "UNKNOWN") for row in rows if row["status"] == "failed")),
                   "mrr": round(sum(row["mrr"] for row in complete) / len(complete), 3) if complete else None}
        for k in ks:
            for channel in ("candidate", "scope", "evidence"):
                key = f"{channel}_recall@{k}"
                values = [row[key] for row in complete if row.get(key) is not None]
                summary[key] = round(sum(values) / len(values), 3) if values else None
        summary["runs"] = rows
        return summary

    def _print(self, report):
        self.stdout.write(f"dataset={report['dataset']} cases={report['cases']} complete={report['complete']} "
                          f"skipped={report['skipped']} failed={report['failed']} mrr={report['mrr']}")
        for key, value in report.items():
            if key == "mrr" or "recall@" in key:
                self.stdout.write(f"  {key}: {value}")
        for row in report["runs"]:
            if row["status"] != "complete":
                self.stdout.write(f"  {row['id']}: {row['status']} {row.get('error_code')}")
                continue
            missing = [identifier for identifier in row["expected"] if identifier not in row["scope_ids"]]
            if missing:
                self.stdout.write(f"  {row['id']}: scope missing {missing} (mrr={row['mrr']})")
