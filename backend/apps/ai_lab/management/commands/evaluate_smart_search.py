"""Phase C deterministic 100-case smart-search benchmark and regression gate.

Runs the real hybrid retrieval + Phase A/B gating + ordered_evidence/admission
pipeline without calling the planner or writer LLM, then scores each case
against the fixed dataset's expected articles, facts/doses and citations.
Runs whose metrics or per-stage latency cross the gate thresholds exit with
CommandError("REGRESSION_GATE_FAILED").
"""
from datetime import datetime, timezone
import json
import logging
import re
import time
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.ai_lab import evaluation, hybrid_agent as agent, lexical, persian, phase_c
from apps.ai_lab import question_profile as profiles, telemetry
from apps.ai_retrieval import fast_retrieval, regimens, reranker
from apps.ai_retrieval.models import RetrievalGeneration, RetrievalHead
from apps.ai_retrieval.retrieval import HybridRetriever

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = ("Score the deterministic smart-search pipeline on the Phase C 100-case "
            "benchmark (facts, doses, citations, completeness, p50/p95 stage latency) "
            "and fail when the regression gate is violated.")

    def add_arguments(self, parser):
        parser.add_argument("--dataset", default=str(phase_c.DEFAULT_DATASET))
        parser.add_argument("--gates", default=str(phase_c.DEFAULT_GATES))
        parser.add_argument("--limit", type=int, default=0, help="Only the first N cases.")
        parser.add_argument("--case", action="append", dest="case_ids", help="Repeat to select case IDs.")
        parser.add_argument("--generation", default="", help="Retrieval generation id; default is the active one.")
        parser.add_argument("--baseline", default="", help="Previous --json report or summary JSON for comparison.")
        parser.add_argument("--json", default="", help="Write the full report to this new file.")
        parser.add_argument("--no-gate", action="store_true", help="Report without failing on gate violations.")
        parser.add_argument("--mode", choices=["legacy", "fast", "both"], default="legacy",
                            help="Retrieval path to evaluate; fast/both arrive in Phase 4.")
        parser.add_argument("--ks", nargs="+", type=int, default=[1, 5, 10])

    def handle(self, *args, **options):
        try:
            self._run(options)
        except CommandError:
            raise
        except Exception:
            logger.exception("phase c evaluation failed")
            raise CommandError("PHASE_C_EVALUATION_FAILED") from None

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

    def _run(self, options):
        mode = options.get("mode") or "legacy"
        ks = sorted({k for k in options["ks"] if 1 <= k <= 50}) or [1, 5, 10]
        dataset_path = Path(options["dataset"])
        dataset = phase_c.load_benchmark(dataset_path)
        cases = dataset["cases"]
        if options["case_ids"]:
            selected = set(options["case_ids"])
            if selected - {case["id"] for case in cases}:
                raise CommandError("UNKNOWN_CASE_ID")
            by_id = {case["id"]: case for case in cases}
            cases = [by_id[identifier] for identifier in dict.fromkeys(options["case_ids"])]
        if options["limit"]:
            cases = cases[:max(1, int(options["limit"]))]
        generation = self._generation(options["generation"])
        request = SimpleNamespace(
            user=SimpleNamespace(pk="phase-c-eval", is_authenticated=True, is_staff=True))
        modes = ["legacy", "fast"] if mode == "both" else [mode]
        rows_by_mode, summaries = {}, {}
        for current in modes:
            rows = [self._run_case(case, request, generation, ks, mode=current)
                    for case in cases]
            if current == "fast":
                rows = [{**row, "mode": "fast"} for row in rows]
            else:
                rows = [{**row, "mode": "legacy"} for row in rows]
            rows_by_mode[current] = rows
            summaries[current] = phase_c.summarize(rows, ks=ks)
        issues = []
        if not options["no_gate"]:
            gates = phase_c.load_gates(options["gates"])
            baseline = None
            if options["baseline"]:
                previous = json.loads(Path(options["baseline"]).read_text())
                baseline = previous.get("summary", previous)
            for current in modes:
                found = phase_c.evaluate_gate(summaries[current], gates, baseline=baseline)
                if mode == "both":
                    issues.extend({**issue, "mode": current} for issue in found)
                else:
                    issues.extend(found)
        report = {
            "schema": 1,
            "kind": "smart_search_phase_c_evaluation",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "dataset": str(dataset_path),
            "dataset_version": dataset.get("version"),
            "mode": mode,
            "generation": str(generation.pk),
            "ks": ks,
            "summary": summaries["fast"] if mode == "fast" else summaries["legacy"],
            "gate": {"ok": not issues, "issues": issues},
            "runs": rows_by_mode["fast"] if mode == "fast" else rows_by_mode["legacy"],
        }
        if mode == "both":
            report["summaries"] = summaries
            report["runs_legacy"] = rows_by_mode["legacy"]
            report["runs_fast"] = rows_by_mode["fast"]
        self._print(report)
        if options["json"]:
            evaluation.write_private_json(options["json"], report)
            self.stdout.write(f"json: {options['json']}")
        if issues:
            raise CommandError("REGRESSION_GATE_FAILED")

    def _run_case(self, case, request, generation, ks, mode="legacy"):
        row = {"id": case["id"], "category": case.get("category", "unspecified"),
               "expect": case.get("expect", "answerable")}
        started = time.perf_counter()
        trace = telemetry.Trace()
        try:
            question = case["question"]
            analysis = persian.analyze(question)
            query = analysis.get("query", "")
            if not query:
                row.update(status="skipped", error_code="NO_LEXICON_QUERY")
                return row
            raw_profile = persian.analysis_profile(analysis)
            profile = None
            if raw_profile:
                try:
                    profile = profiles.validate(raw_profile)
                    profile = profiles.for_question(profile, question)
                    profile = persian.enrich_profile(
                        persian.normalize_profile(profile), analysis)
                except Exception:
                    profile = None
            audience = persian.analysis_audience(analysis) or "general"
            intent = (profile or {}).get("objectives", ["general"])[0]
            lookup_kind = persian.analysis_lookup_kind(profile, analysis, question)
            semantic_queries = persian.clinical_queries(query, analysis, profile)
            retriever = HybridRetriever(request, generation=generation)
            with trace.activate():
                search_question = persian.retrieval_question(question, analysis)

                def legacy_search():
                    return retriever.search(
                        query, question=search_question,
                        semantic_query=semantic_queries[0] if semantic_queries else query,
                        semantic_queries=semantic_queries,
                        question_profile=profile, intent=intent, lookup_kind=lookup_kind,
                        audience=audience, keywords=[],
                    )

                if mode == "fast":
                    fast_queries = [query]
                    if getattr(settings, "AI_LAB_DECOMPOSE_QUERIES", False):
                        fast_queries = fast_retrieval.decompose_queries(
                            query, question=question, question_profile=profile,
                            intent=intent, audience=audience)
                    try:
                        with telemetry.operation("retrieval"):
                            passages, audit = fast_retrieval.search_fast(
                                retriever, fast_queries, question=search_question,
                                audience=audience, intent=intent, lookup_kind=lookup_kind,
                                question_profile=profile,
                            )
                        if not passages:
                            with telemetry.operation("retrieval"):
                                passages, audit = legacy_search()
                    except Exception:
                        logger.warning("phase_c_fast_path_fallback", exc_info=True)
                        with telemetry.operation("retrieval"):
                            passages, audit = legacy_search()
                else:
                    with telemetry.operation("retrieval"):
                        passages, audit = legacy_search()
                vector_scores = audit.get("vector_scores") or {}
                regimen_drugs = list(dict.fromkeys(
                    (audit.get("source_context") or {}).get("regimen_drugs", ())
                    or (profile or {}).get("medications", ())
                ))
                roles = (
                    regimens.regimen_roles(passages, regimen_drugs, profile, query, audience)
                    if profile and (lexical.regimen_evidence(profile) or profile.get("medications")) else {}
                )
                subtree_scope_ids = (
                    set(audit.get("subtree_passage_ids") or ())
                    | set(audit.get("subtree_table_ids") or ())
                ) or None
                paragraph_scores = ((audit.get("hierarchy") or {}).get("paragraph_scores") or None)
                requirements = (
                    agent._requirements(question, intent, profile) if profile else []
                )
                ordered = agent.ordered_evidence(
                    passages, query, requirements, question,
                    question_profile=profile, intent=intent, lookup_kind=lookup_kind,
                    audience=audience, keywords=[],
                    regimen_roles=roles or None,
                    vector_scores=vector_scores,
                    subtree_ids=subtree_scope_ids,
                    paragraph_scores=paragraph_scores,
                    regimen_drugs=regimen_drugs,
                )
                should_rerank, rerank_decision = reranker.should_rerank(audit, ordered, profile)
                if should_rerank:
                    pinned_ids = agent._rerank_pinned_ids(
                        ordered, roles, regimen_drugs, requirements)
                    ordered, rerank_audit = reranker.rerank_passages(
                        question, ordered, profile=profile, requirements=requirements,
                        intent=intent, pinned_ids=pinned_ids,
                    )
                    rerank_audit["decision"] = rerank_decision
                    audit["rerank"] = rerank_audit
                else:
                    audit["rerank"] = {"enabled": False, **rerank_decision}
                overhead = (
                    agent.fixed_prompt_tokens()
                    + agent.token_count(json.dumps({"question": question, "history": []}, ensure_ascii=False))
                    + agent.token_count(json.dumps({
                        "question_profile": profile, "requirements": requirements,
                    }, ensure_ascii=False))
                    + 160
                )
                evidence_budget = max(1200, settings.AI_LAB_HYBRID_CONTEXT_TOKENS - overhead)
                admitted, short_ids = {}, {}
                agent._admit_evidence(
                    admitted, short_ids, ordered, token_budget=evidence_budget,
                    protected_ids=subtree_scope_ids or (),
                )
                selected = list(admitted.values())
                metrics = phase_c.evaluate_case(case, selected, ks=ks)
            snapshot = trace.snapshot()
            operations = {
                name: round(float(stats.get("elapsed_ms") or 0.0), 2)
                for name, stats in (snapshot.get("operations") or {}).items()
            }
            row.update(
                status="complete", **metrics,
                wall_ms=round((time.perf_counter() - started) * 1000, 1),
                operations=operations,
                selected_passages=len(admitted),
                audit={
                    "engine": audit.get("engine"),
                    "fast_path": bool(audit.get("fast_path")),
                    "queries": (audit.get("fast") or {}).get("queries"),
                    "score_mode": audit.get("score_mode"),
                    "degraded": audit.get("degraded"),
                    "hierarchy_articles": (audit.get("hierarchy") or {}).get("articles"),
                    "hierarchy_subtrees": (audit.get("hierarchy") or {}).get("subtrees"),
                    "evidence_considered": len(ordered),
                    "rerank": audit.get("rerank"),
                },
            )
            return row
        except Exception as exc:
            code = getattr(exc, "code", "PHASE_C_CASE_FAILED")
            if not isinstance(code, str) or not re.fullmatch(r"[A-Z_]{1,64}", code):
                code = "PHASE_C_CASE_FAILED"
            row.update(status="failed", error_code=code,
                       wall_ms=round((time.perf_counter() - started) * 1000, 1))
            return row

    def _print(self, report):
        summaries = report.get("summaries")
        if summaries:
            for name in ("legacy", "fast"):
                self.stdout.write(f"mode={name}")
                self._print_summary(summaries[name])
        else:
            self._print_summary(report["summary"])
        if report["gate"]["issues"]:
            self.stdout.write("GATE FAILED:")
            for issue in report["gate"]["issues"]:
                self.stdout.write(f"  {issue}")
        else:
            self.stdout.write("GATE OK")
        for row in report["runs"]:
            if row.get("status") != "complete":
                self.stdout.write(
                    f"  {row['id']}: {row.get('status')} {row.get('error_code', '')}")

    def _print_summary(self, summary):
        self.stdout.write(
            f"cases={summary['cases']} completed={summary['completed']} "
            f"skipped={summary['skipped']} failed={summary['failed']}")
        metrics = [
            f"{key}={summary.get(key)}"
            for key in ("recall_at_1", "recall_at_5", "recall_at_10", "fact_coverage",
                        "dose_coverage", "citation_validity", "quote_validity", "completeness")
            if key in summary
        ]
        self.stdout.write("metrics: " + ", ".join(metrics))
        self.stdout.write(
            f"latency_ms: p50={summary.get('total_wall_p50_ms')} "
            f"p95={summary.get('total_wall_p95_ms')}")
        for stage, value in (summary.get("stage_p95_ms") or {}).items():
            self.stdout.write(f"  stage_p95 {stage}: {value} ms")
