"""Calibrate the deterministic retrieval/evidence path against the clinical Q&A banks.

Reads the 500-row UpToDate benchmark CSV and/or the 212-row Persian clinical
bank XLSX (first worksheet), runs the same evidence pipeline the smart-search
writer receives (hybrid retrieval, ordering, admission), and reports article
recall, expected-section coverage, key-fact/dose coverage and latency without
calling a paid model.
"""
from collections import Counter
from datetime import datetime, timezone
import csv
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace
from xml.etree import ElementTree
from zipfile import ZipFile

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.core.management.base import BaseCommand, CommandError
from django.db.models import F

from apps.ai_lab import evaluation, hybrid_agent as agent, lexical, persian, question_profile as profiles, telemetry
from apps.ai_retrieval import fast_retrieval, regimens
from apps.ai_retrieval.models import RetrievalGeneration, RetrievalHead, SearchChunk
from apps.ai_retrieval.retrieval import HybridRetriever, title_condition_candidates

DOSE_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg/kg|mg/m2|mcg/kg|mg|mcg|µg|μg|g|units?|IU|mL|mEq)"
    r"(?:/(?:kg|m2|day|dose|hour|hr))?\b", re.I)
FA_DOSE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(میلی[\s\u200c]*گرم/کیلوگرم|میلی[\s\u200c]*گرم|میکروگرم|"
    r"میلی[\s\u200c]*لیتر|گرم|واحد)(?:\s*/\s*(?:روز|کیلوگرم|دوز))?")
FA_UNITS = {"میلی گرم": "mg", "میلی‌گرم": "mg", "میکروگرم": "mcg", "میلی لیتر": "mL",
            "میلی‌لیتر": "mL", "گرم": "g", "واحد": "units", "میلی گرم/کیلوگرم": "mg/kg",
            "میلی‌گرم/کیلوگرم": "mg/kg"}
STOP = set(
    "the and for with from that this are was were will can may not but any all use used using into during after "
    "before than then when what which who whom has have had does did more most less also only such other these those "
    "patient patients dose doses drug drugs therapy treatment".split())
GENERIC = set(
    "what whats s new practice changing update updates clinical medicine drug therapy disease diseases treatment "
    "management dosing diagnosis guideline guidelines trial trials study january february march april may june july "
    "august september october november december".split())
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def tokens(value):
    return {word for word in re.findall(r"[a-z0-9]+", norm(value)) if len(word) > 2}


def title_tokens(value):
    return {word for word in re.findall(r"[a-z0-9]+", norm(re.sub(r"<[^>]+>", " ", str(value or "")))) if len(word) > 2}


def extract_doses(*texts):
    found = []
    for text in texts:
        cleaned = str(text or "").translate(FA_DIGITS)
        for match in DOSE_RE.findall(cleaned):
            dose = norm(match)
            if dose not in found:
                found.append(dose)
        for number, unit in FA_DOSE_RE.findall(cleaned):
            cleaned_unit = re.sub(r"[\s\u200c]+", " ", unit)
            mapped = FA_UNITS.get(cleaned_unit, unit)
            dose = norm(f"{number} {mapped}")
            if dose not in found:
                found.append(dose)
    return found


def fact_terms(value, limit=6):
    return sorted((tokens(value) - STOP), key=lambda word: (-len(word), word))[:limit]


def read_xlsx_rows(path):
    """Read the first worksheet of an xlsx with the standard library only."""
    with ZipFile(path) as archive:
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        rels = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {item.get("Id"): item.get("Target") for item in rels}
        first = workbook.find("m:sheets", ns)[0]
        target = targets[first.get(rel_ns)].lstrip("/")
        if not target.startswith("xl/"):
            target = "xl/" + target
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.findall("m:si", ns):
                shared.append("".join(node.text or "" for node in item.iter()))
        root = ElementTree.fromstring(archive.read(target))

    def column_index(reference):
        index = 0
        for char in "".join(ch for ch in reference if ch.isalpha()):
            index = index * 26 + (ord(char.upper()) - 64)
        return index - 1

    rows = []
    for row in root.findall(".//m:sheetData/m:row", ns):
        values = {}
        for cell in row.findall("m:c", ns):
            index = column_index(cell.get("r", "A1"))
            kind = cell.get("t")
            text = ""
            if kind == "inlineStr":
                inline = cell.find("m:is", ns)
                text = "".join(node.text or "" for node in inline.iter()) if inline is not None else ""
            elif kind == "s":
                value = cell.find("m:v", ns)
                text = shared[int(value.text)] if value is not None else ""
            else:
                value = cell.find("m:v", ns)
                text = value.text if value is not None else ""
            values[index] = text
        if values:
            rows.append([values.get(i, "") for i in range(max(values) + 1)])
    if not rows:
        return []
    header = [str(value).strip() for value in rows[0]]
    return [dict(zip(header, row + [""] * (len(header) - len(row)))) for row in rows[1:] if any(row)]


class Command(BaseCommand):
    help = ("Measure deterministic retrieval/evidence coverage on the clinical Q&A banks "
            "(500-row CSV and/or 212-row XLSX); no model call.")

    def add_arguments(self, parser):
        parser.add_argument("--csv", default="", help="UpToDate 500-row benchmark CSV.")
        parser.add_argument("--xlsx", default="", help="Persian clinical Q&A XLSX (first sheet).")
        parser.add_argument("--mode", choices=["legacy", "fast", "both"], default="both")
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--case", action="append", dest="case_ids")
        parser.add_argument("--generation", default="")
        parser.add_argument("--json", default="")

    def handle(self, *args, **options):
        if not options["csv"] and not options["xlsx"]:
            raise CommandError("DATASET_REQUIRED")
        try:
            generation = self._generation(options["generation"])
            report = {"schema": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                      "generation": str(generation.pk), "datasets": {}, "summaries": {}}
            for source in ("csv", "xlsx"):
                path = options.get(source)
                if not path:
                    continue
                if not Path(path).is_file():
                    raise CommandError("DATASET_NOT_FOUND")
                cases = self._load(source, Path(path), generation)
                if options["case_ids"]:
                    wanted = set(options["case_ids"])
                    cases = [case for case in cases if case["id"] in wanted]
                if options["limit"]:
                    cases = cases[:options["limit"]]
                if not cases:
                    raise CommandError("NO_CASES")
                report["datasets"][source] = {"path": str(path), "cases": len(cases)}
                modes = ["legacy", "fast"] if options["mode"] == "both" else [options["mode"]]
                for mode in modes:
                    rows = [self._run_case(case, generation, mode) for case in cases]
                    summary = self._summary(rows, source, mode)
                    report["summaries"][f"{source}:{mode}"] = summary
                    if mode == options["mode"] or options["mode"] == "both":
                        report.setdefault("runs", {})[f"{source}:{mode}"] = rows
                    self._print(summary)
            if options["json"]:
                evaluation.write_private_json(options["json"], report)
                self.stdout.write(f"json: {options['json']}")
        except CommandError:
            raise
        except Exception:
            raise CommandError("CLINICAL_BANK_EVALUATION_FAILED") from None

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

    def _headings(self, generation, identifiers):
        headings = {}
        for source_id, heading, path in SearchChunk.objects.filter(
                generation=generation, source_id__in=identifiers).values_list("source_id", "heading", "heading_path"):
            bucket = headings.setdefault(source_id, set())
            if heading:
                bucket.add(heading)
            for item in path or ():
                if item:
                    bucket.add(item)
        return headings

    def _match_heading(self, section, headings):
        target = norm(section)
        if not target:
            return None
        values = list(headings or ())
        for candidate in [target, *[part.strip() for part in re.split(r"\s+-\s+|;", target) if part.strip()]]:
            exact = next((heading for heading in values if norm(heading) == candidate), None)
            if exact:
                return exact
        wanted = tokens(target)
        best = None
        for heading in values:
            found = tokens(heading)
            if wanted and len(wanted & found) / len(wanted) >= 0.75:
                if best is None or len(found) < len(tokens(best)):
                    best = heading
        return best

    def _load(self, source, path, generation):
        if source == "csv":
            raw = list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")))
            topic_ids = sorted({str(row.get("reference_topic_id") or "").strip() for row in raw if row.get("reference_topic_id")})
            headings = self._headings(generation, topic_ids)
            cases = []
            for number, row in enumerate(raw, 1):
                question = (row.get("question_fa") or "").strip()
                article_id = str(row.get("reference_topic_id") or "").strip()
                if not question or not article_id:
                    continue
                raw_section = (row.get("reference_section") or "").strip()
                matched = self._match_heading(raw_section, headings.get(article_id, ()))
                facts = [fact_terms(fact) for fact in (row.get("key_facts") or "").split("|") if fact.strip()]
                facts = [terms for terms in facts if terms]
                cases.append({
                    "id": (row.get("id") or f"case-{number}").strip(),
                    "question": question,
                    "category": (row.get("sub_type") or row.get("category") or "unspecified").strip(),
                    "expected_article": article_id,
                    "expected_heading": matched,
                    "expected_heading_raw": raw_section,
                    "expected_facts": facts,
                    "expected_doses": extract_doses(row.get("expected_answer_en"), row.get("key_facts")),
                    "expected_keywords": [],
                    "gold_latin": sorted({token for token in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", row.get("expected_answer_en") or "")
                                          if token.lower() not in STOP}),
                })
            return cases
        rows = read_xlsx_rows(path)
        # Resolve the Persian source description to an indexed article by title.
        articles = list(evaluation_articles(generation))
        by_title = {" ".join(title_tokens(title)): source_id for source_id, title in articles}
        article_tokens = [(source_id, title_tokens(title)) for source_id, title in articles]
        cases, heading_cache = [], {}
        for number, row in enumerate(rows, 1):
            question = (row.get("سؤال بالینی") or row.get("question_fa") or "").strip()
            if not question:
                continue
            gold = (row.get("پاسخ معیار (Gold)") or row.get("expected_answer_fa") or "").strip()
            keywords = (row.get("کلیدواژه‌های جست‌وجو") or "").strip()
            reference = (row.get("منبع مرجع") or "").strip()
            article_id, section = self._resolve_source(
                generation, reference, article_tokens, by_title)
            if article_id and section:
                if article_id not in heading_cache:
                    heading_cache[article_id] = self._headings(generation, [article_id]).get(article_id, ())
                section = self._match_heading(section, heading_cache[article_id])
            facts = []
            for keyword in [item.strip() for item in keywords.split("،") if item.strip()]:
                labels = persian.english_terms(keyword) or [keyword]
                terms = fact_terms(" ".join(labels), limit=4)
                if terms:
                    facts.append(terms)
            cases.append({
                "id": (row.get("شناسه") or f"case-{number}").strip(),
                "question": question,
                "category": (row.get("دسته") or "unspecified").strip(),
                "expected_article": article_id,
                "expected_heading": section,
                "expected_heading_raw": reference,
                "expected_facts": facts,
                "expected_doses": extract_doses(gold),
                "expected_keywords": [item.strip() for item in keywords.split("،") if item.strip()],
                "gold_latin": sorted({token for token in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", gold)
                                      if token.lower() not in STOP}),
            })
        return cases

    def _resolve_source(self, generation, reference, article_tokens, by_title):
        match = re.match(r"^\s*uptodate\s*-\s*(.+?)\s*(?::\s*(.*))?$", reference or "", re.I)
        if not match:
            return None, None
        title, section = match.group(1).strip(), (match.group(2) or "").strip()
        key = " ".join(title_tokens(title))
        source_id = by_title.get(key)
        if source_id is not None:
            return source_id, section
        wanted = title_tokens(title)
        section_tokens = title_tokens(section)
        best = None
        for candidate_id, found in article_tokens:
            if not wanted or not found:
                continue
            shared = len(wanted & found)
            if not shared:
                continue
            recall = shared / len(wanted)
            precision = shared / len(found)
            score = 0.7 * recall + 0.3 * precision
            if section_tokens and section_tokens & found:
                score += 0.15
            # Do not let a sibling article ("Complications of ...", patient
            # handout, calculator) win solely on shared condition words.
            lowered = " ".join(found)
            if any(flag in lowered for flag in ("complication", "patient education", "calculator", "guideline links")) \
                    and not any(flag in wanted for flag in ("complication", "education", "calculator", "guideline")):
                score -= 0.15
            if best is None or score > best[0]:
                best = (score, candidate_id)
        source_id = best[1] if best and best[0] >= 0.45 else None
        return source_id, section

    def _run_case(self, case, generation, mode):
        request = SimpleNamespace(user=SimpleNamespace(pk="clinical-bank-eval", is_authenticated=True, is_staff=True))
        trace = telemetry.Trace()
        started = time.perf_counter()
        row = {"id": case["id"], "category": case["category"], "mode": mode,
               "expected_article": case.get("expected_article"), "status": "failed"}
        try:
            question = case["question"]
            analysis = persian.analyze(question)
            query = analysis.get("query", "")
            if not query:
                row.update(status="skipped", error_code="NO_LEXICON_QUERY")
                return row
            profile = None
            raw_profile = persian.analysis_profile(analysis)
            if raw_profile:
                try:
                    profile = profiles.validate(raw_profile)
                    profile = profiles.for_question(profile, question)
                    profile = persian.enrich_profile(persian.normalize_profile(profile), analysis)
                except Exception:
                    profile = None
            audience = persian.analysis_audience(analysis) or "general"
            intent = (profile or {}).get("objectives", ["general"])[0]
            lookup_kind = persian.analysis_lookup_kind(profile, analysis, question)
            semantic_queries = persian.clinical_queries(query, analysis, profile)
            retriever = HybridRetriever(request, generation=generation)
            search_question = persian.retrieval_question(question, analysis)
            with trace.activate():
                with telemetry.operation("retrieval"):
                    if mode == "fast":
                        fast_queries = [query]
                        if getattr(settings, "AI_LAB_DECOMPOSE_QUERIES", False):
                            fast_queries = fast_retrieval.decompose_queries(
                                query, question=question, question_profile=profile,
                                intent=intent, audience=audience)
                        passages, audit = fast_retrieval.search_fast(
                            retriever, fast_queries, question=search_question, audience=audience,
                            intent=intent, lookup_kind=lookup_kind, question_profile=profile)
                        if not passages:
                            passages, audit = retriever.search(
                                query, question=search_question,
                                semantic_query=semantic_queries[0] if semantic_queries else query,
                                semantic_queries=semantic_queries, question_profile=profile,
                                intent=intent, lookup_kind=lookup_kind, audience=audience, keywords=[])
                    else:
                        passages, audit = retriever.search(
                            query, question=search_question,
                            semantic_query=semantic_queries[0] if semantic_queries else query,
                            semantic_queries=semantic_queries, question_profile=profile,
                            intent=intent, lookup_kind=lookup_kind, audience=audience, keywords=[])
                vector_scores = audit.get("vector_scores") or {}
                regimen_drugs = list(dict.fromkeys(
                    (audit.get("source_context") or {}).get("regimen_drugs", ())
                    or (profile or {}).get("medications", ())))
                roles = (regimens.regimen_roles(passages, regimen_drugs, profile, query, audience)
                         if profile and (lexical.regimen_evidence(profile) or profile.get("medications")) else {})
                subtree = (set(audit.get("subtree_passage_ids") or ())
                           | set(audit.get("subtree_table_ids") or ()))
                paragraph_scores = (audit.get("hierarchy") or {}).get("paragraph_scores") or None
                requirements = agent._requirements(question, intent, profile) if profile else []
                ordered = agent.ordered_evidence(
                    passages, query, requirements, question, question_profile=profile,
                    intent=intent, lookup_kind=lookup_kind, audience=audience, keywords=[],
                    regimen_roles=roles or None, vector_scores=vector_scores,
                    subtree_ids=subtree or None, paragraph_scores=paragraph_scores,
                    regimen_drugs=regimen_drugs)
                overhead = (
                    agent.fixed_prompt_tokens()
                    + agent.token_count(json.dumps({"question": question, "history": []}, ensure_ascii=False))
                    + agent.token_count(json.dumps({"question_profile": profile, "requirements": requirements},
                                                   ensure_ascii=False)) + 160)
                budget = max(1200, settings.AI_LAB_HYBRID_CONTEXT_TOKENS - overhead)
                admitted, short_ids = {}, {}
                agent._admit_evidence(admitted, short_ids, ordered, token_budget=budget,
                                      protected_ids=subtree or ())
            selected = list(admitted.values())
            row.update(status="complete", selected=len(selected),
                       evidence_articles=list(dict.fromkeys(p.article_id for p in selected)),
                       audit={"engine": audit.get("engine"), "fast_path": bool(audit.get("fast_path")),
                              "queries": (audit.get("fast") or {}).get("queries")})
            self._score(row, case, selected)
        except Exception as exc:
            row.update(status="failed", error_code=getattr(exc, "code", "CLINICAL_BANK_CASE_FAILED"))
        row["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return row

    def _score(self, row, case, selected):
        expected_article = case.get("expected_article")
        articles = row["evidence_articles"]
        row["article_recall@1"] = 1.0 if expected_article and expected_article in articles[:1] else 0.0
        row["article_recall@5"] = 1.0 if expected_article and expected_article in articles[:5] else 0.0
        row["article_recall@10"] = 1.0 if expected_article and expected_article in articles[:10] else 0.0
        heading = case.get("expected_heading")
        if expected_article and heading:
            def matches(passage):
                path = norm(" > ".join(passage.heading_path or ()))
                head = norm(passage.section or "")
                wanted = norm(heading)
                return wanted and (wanted in path or path in wanted or wanted in head or (head and head in wanted))
            row["section_hit"] = 1.0 if any(str(p.article_id) == expected_article and matches(p)
                                            for p in selected) else 0.0
        else:
            row["section_hit"] = None
        scoped = [p for p in selected if str(p.article_id) == expected_article] if expected_article else selected
        text = norm(" ".join(f"{p.title} {p.section} {p.text}" for p in (scoped or selected)))
        facts = case.get("expected_facts") or []
        if facts:
            covered = sum(1 for terms in facts
                          if sum(1 for term in terms if norm(term) in text) / len(terms) >= 0.6)
            row["fact_coverage"] = covered / len(facts)
        else:
            row["fact_coverage"] = None
        doses = [norm(item) for item in case.get("expected_doses") or []]
        if doses:
            row["dose_coverage"] = sum(1 for dose in doses if dose in text) / len(doses)
            row["doses_total"] = len(doses)
        else:
            row["dose_coverage"] = None
        latin = [item.lower() for item in case.get("gold_latin") or []]
        if latin:
            row["gold_name_coverage"] = sum(1 for item in latin if item in text) / len(latin)
        else:
            row["gold_name_coverage"] = None
        labels = []
        for item in case.get("expected_keywords") or []:
            translated = persian.english_terms(item) or [item]
            terms = [term for label in translated for term in norm(label).split() if len(term) > 2]
            if terms:
                labels.append(terms)
        if labels:
            row["keyword_coverage"] = sum(1 for terms in labels if any(term in text for term in terms)) / len(labels)
        else:
            row["keyword_coverage"] = None
        first_line = case.get("category") in {"first_line_therapy", "treatment_selection"}
        row["recommendation_present"] = (bool(re.search(
            r"we (?:recommend|suggest|prefer)|first[- ]line|preferred|treatment of choice",
            text, re.I)) if first_line else None)

    def _summary(self, rows, source, mode):
        complete = [row for row in rows if row.get("status") == "complete"]

        def mean(key):
            values = [row[key] for row in complete if row.get(key) is not None]
            return round(sum(values) / len(values), 4) if values else None

        elapsed = sorted(row["elapsed_ms"] for row in complete)
        return {
            "dataset": source, "mode": mode, "cases": len(rows), "completed": len(complete),
            "skipped": sum(row.get("status") == "skipped" for row in rows),
            "failed": len(rows) - len(complete) - sum(row.get("status") == "skipped" for row in rows),
            "failures": dict(Counter(row.get("error_code", "UNKNOWN") for row in rows if row.get("status") == "failed")),
            "article_recall@1": mean("article_recall@1"), "article_recall@5": mean("article_recall@5"),
            "article_recall@10": mean("article_recall@10"), "section_hit": mean("section_hit"),
            "fact_coverage": mean("fact_coverage"), "dose_coverage": mean("dose_coverage"),
            "gold_name_coverage": mean("gold_name_coverage"), "keyword_coverage": mean("keyword_coverage"),
            "recommendation_present": mean("recommendation_present"),
            "elapsed_p50_ms": elapsed[len(elapsed) // 2] if elapsed else None,
            "elapsed_p95_ms": elapsed[min(len(elapsed) - 1, int(len(elapsed) * .95))] if elapsed else None,
        }

    def _print(self, summary):
        self.stdout.write(
            f"{summary['dataset']}:{summary['mode']} cases={summary['cases']} completed={summary['completed']} "
            f"failed={summary['failed']} recall@5={summary['article_recall@5']} "
            f"section={summary['section_hit']} facts={summary['fact_coverage']} doses={summary['dose_coverage']} "
            f"gold_names={summary['gold_name_coverage']} keywords={summary['keyword_coverage']} "
            f"p50={summary['elapsed_p50_ms']}ms p95={summary['elapsed_p95_ms']}ms")


def evaluation_articles(generation):
    from apps.ai_lab.models import ReferenceArticle
    return list(ReferenceArticle.objects.filter(
        generation_id=generation.source_generation, is_directory=False
    ).values_list("source_id", "title"))
