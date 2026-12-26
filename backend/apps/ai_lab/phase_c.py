"""Phase C evaluation metrics, benchmark validation and regression gate.

Everything here is deterministic and provider-free: it measures what the
retrieval/evidence pipeline delivers to the writer against a fixed 100-case
benchmark (expected articles, facts and doses). No model is asked to grade
itself; a model-dependent full answer evaluation remains the job of
``evaluate_reference_search``.
"""
import json
import re
from pathlib import Path

DEFAULT_DATASET = Path(__file__).parent / "benchmark" / "phase_c_cases.json"
DEFAULT_GATES = Path(__file__).parent / "benchmark" / "phase_c_gates.json"
ANSWERABLE = "answerable"


def load_benchmark(path=None):
    data = json.loads(Path(path or DEFAULT_DATASET).read_text())
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("cases"), list):
        raise ValueError("INVALID_PHASE_C_DATASET")
    cases = data["cases"]
    if not 1 <= len(cases) <= 500:
        raise ValueError("INVALID_PHASE_C_DATASET")
    seen = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("INVALID_PHASE_C_DATASET")
        identifier = case.get("id")
        if (not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9_-]{1,80}", identifier)
                or identifier in seen):
            raise ValueError("INVALID_PHASE_C_DATASET")
        seen.add(identifier)
        if not isinstance(case.get("question"), str) or len(case["question"]) < 3:
            raise ValueError("INVALID_PHASE_C_DATASET")
        if case.get("expect") not in {"answerable", "abstain"}:
            raise ValueError("INVALID_PHASE_C_DATASET")
    return data


def load_gates(path=None):
    data = json.loads(Path(path or DEFAULT_GATES).read_text())
    if not isinstance(data, dict):
        raise ValueError("INVALID_PHASE_C_GATES")
    return data


def normalize_text(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def passage_heading_text(passage):
    parts = [*(getattr(passage, "heading_path", None) or ()), getattr(passage, "section", "")]
    return normalize_text(" > ".join(str(part) for part in parts if part))


def evidence_article_ids(passages):
    return list(dict.fromkeys(
        str(getattr(passage, "article_id", "")) for passage in passages
        if getattr(passage, "article_id", None)
    ))


def recall_at(expected, ranking, k):
    expected_set = {str(item) for item in (expected or ()) if str(item)}
    if not expected_set:
        return None
    selected = {str(item) for item in list(ranking or ())[:max(1, int(k))]}
    return len(expected_set & selected) / len(expected_set)


def fact_is_covered(fact, passages):
    """An expected source/heading fact is covered by an admitted passage.

    A passage covers it when it belongs to the expected article and either
    sits under the expected heading path (exact path component) or contains
    every extracted heading term in its text/heading.
    """
    article_id = str(fact.get("article_id", ""))
    heading = normalize_text(fact.get("heading", ""))
    terms = [normalize_text(term) for term in (fact.get("terms") or ()) if normalize_text(term)]
    for passage in passages:
        if str(getattr(passage, "article_id", "")) != article_id:
            continue
        path = passage_heading_text(passage)
        text = normalize_text(getattr(passage, "text", ""))
        if heading:
            if heading in path:
                return True
            path_parts = [normalize_text(part) for part in (getattr(passage, "heading_path", None) or ())]
            path_parts.append(normalize_text(getattr(passage, "section", "")))
            if heading in path_parts:
                return True
        if terms and all(term in text or term in path for term in terms):
            return True
    return False


def passage_is_citable(passage):
    target = getattr(passage, "target", None)
    if not isinstance(target, dict) or target.get("screen") != "uptodateArticle":
        return False
    params = target.get("params")
    if not isinstance(params, dict):
        return False
    if not str(params.get("id") or "").strip():
        return False
    content_hash = str(getattr(passage, "content_hash", "") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", content_hash):
        return False
    if getattr(passage, "media", None):
        return bool(str(params.get("mediaKey") or "").strip()
                    and str(params.get("mediaContentHash") or "").strip())
    if not str(params.get("sectionId") or "").strip():
        return False
    if not str(params.get("searchAnchor") or "").strip():
        return False
    return bool(getattr(passage, "text", None))


def quote_is_valid(quote, passages):
    """A source quote is grounded when its normalized text occurs in one passage."""
    needle = normalize_text(quote)
    if not needle:
        return False
    return any(
        needle in normalize_text(getattr(passage, "text", ""))
        for passage in (passages or ())
    )


def evaluate_quote_grounding(blocks, passages):
    """Deterministic quote-grounding metrics for writer answer blocks.

    Each block may carry a ``quotes`` list. A quote is valid only when it is a
    substring of an admitted passage; blocks without quotes are not penalized
    here (coverage of doses/numbers is Phase C's separate report).
    """
    quotes_total = quotes_valid = blocks_with_quote = 0
    for block in blocks or ():
        if not isinstance(block, dict):
            continue
        quotes = block.get("quotes") or ()
        if not isinstance(quotes, (list, tuple)):
            quotes = (quotes,)
        quotes = [quote for quote in quotes if isinstance(quote, str) and normalize_text(quote)]
        if quotes:
            blocks_with_quote += 1
        for quote in quotes:
            quotes_total += 1
            if quote_is_valid(quote, passages):
                quotes_valid += 1
    return {
        "quotes_total": quotes_total,
        "quotes_valid": quotes_valid,
        "blocks_with_quote": blocks_with_quote,
        "quote_validity": (quotes_valid / quotes_total) if quotes_total else None,
    }


def evaluate_case(case, passages, *, ks=(1, 5, 10)):
    """Deterministic per-case metrics for what reached the writer."""
    passages = list(passages or ())
    expected_sources = case.get("expected_sources") or []
    expected_articles = list(dict.fromkeys(
        str(row.get("article_id")) for row in expected_sources if row.get("article_id")))
    row = {
        "id": case.get("id"),
        "category": case.get("category", "unspecified"),
        "expect": case.get("expect", ANSWERABLE),
        "expected_articles": expected_articles,
    }
    if row["expect"] != ANSWERABLE:
        row.update(abstained=not passages, passages=len(passages))
        return row

    evidence_articles = evidence_article_ids(passages)
    row["evidence_articles"] = evidence_articles
    for k in ks:
        row[f"recall_at_{int(k)}"] = recall_at(expected_articles, evidence_articles, k)

    facts = case.get("expected_facts") or []
    covered_facts = sum(1 for fact in facts if fact_is_covered(fact, passages))
    row["facts_total"] = len(facts)
    row["facts_covered"] = covered_facts
    row["fact_coverage"] = (covered_facts / len(facts)) if facts else None

    doses = [normalize_text(dose) for dose in (case.get("expected_doses") or ()) if normalize_text(dose)]
    evidence_text = normalize_text(" ".join(
        f"{getattr(p, 'title', '')} {passage_heading_text(p)} {getattr(p, 'text', '')}"
        for p in passages
    ))
    covered_doses = sum(1 for dose in doses if dose in evidence_text)
    row["doses_total"] = len(doses)
    row["doses_covered"] = covered_doses
    row["dose_coverage"] = (covered_doses / len(doses)) if doses else None

    valid_citations = sum(1 for passage in passages if passage_is_citable(passage))
    row["citations_total"] = len(passages)
    row["citations_valid"] = valid_citations
    row["citation_validity"] = (valid_citations / len(passages)) if passages else 0.0

    expected_set = set(expected_articles)
    row["complete"] = bool(
        expected_set <= set(evidence_articles)
        and (row["fact_coverage"] in (None, 1.0))
        and (row["dose_coverage"] in (None, 1.0))
        and row["citation_validity"] == 1.0
        and row["citations_total"] > 0
    )
    return row


def percentile(values, fraction):
    numbers = sorted(float(value) for value in values if value is not None)
    if not numbers:
        return None
    if len(numbers) == 1:
        return round(numbers[0], 2)
    position = (len(numbers) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(numbers) - 1)
    weight = position - low
    return round(numbers[low] * (1 - weight) + numbers[high] * weight, 2)


def _mean(values):
    numbers = [float(value) for value in values if value is not None]
    return round(sum(numbers) / len(numbers), 4) if numbers else None


def summarize(rows, *, ks=(1, 5, 10)):
    rows = list(rows)
    answerable = [row for row in rows if row.get("expect", ANSWERABLE) == ANSWERABLE]
    completed = [row for row in answerable if row.get("status") == "complete"]
    summary = {
        "cases": len(rows),
        "answerable": len(answerable),
        "abstain": len(rows) - len(answerable),
        "completed": len(completed),
        "skipped": sum(1 for row in rows if row.get("status") == "skipped"),
        "failed": sum(1 for row in rows if row.get("status") == "failed"),
    }
    for k in ks:
        summary[f"recall_at_{int(k)}"] = _mean(
            row.get(f"recall_at_{int(k)}") for row in completed)
    summary["fact_coverage"] = _mean(row.get("fact_coverage") for row in completed)
    summary["dose_coverage"] = _mean(row.get("dose_coverage") for row in completed)
    summary["citation_validity"] = _mean(row.get("citation_validity") for row in completed)
    if any(row.get("quote_validity") is not None for row in completed):
        summary["quote_validity"] = _mean(row.get("quote_validity") for row in completed)
    summary["completeness"] = (
        round(sum(1 for row in answerable if row.get("complete")) / len(answerable), 4)
        if answerable else None
    )
    summary["dose_cases"] = sum(1 for row in completed if row.get("doses_total"))
    summary["fact_cases"] = sum(1 for row in completed if row.get("facts_total"))
    wall = [row.get("wall_ms") for row in completed if row.get("wall_ms") is not None]
    summary["total_wall_p50_ms"] = percentile(wall, 0.5)
    summary["total_wall_p95_ms"] = percentile(wall, 0.95)
    stages = sorted({
        name for row in completed for name in (row.get("operations") or {})
    })
    summary["stage_p95_ms"] = {
        stage: percentile(
            [(row.get("operations") or {}).get(stage, 0.0) for row in completed], 0.95)
        for stage in stages
    }
    return summary


def evaluate_gate(summary, gates, baseline=None):
    """Return a list of gate violations (empty when the run passes)."""
    issues = []

    def rule_limit(rule, name):
        if isinstance(rule, dict):
            return rule.get(name)
        return rule if name == "min" else rule

    for metric, rule in (gates.get("metrics") or {}).items():
        minimum = rule.get("min") if isinstance(rule, dict) else rule
        value = summary.get(metric)
        if minimum is not None and value is not None and float(value) < float(minimum):
            issues.append({"type": "metric_below_minimum", "metric": metric,
                           "value": value, "limit": minimum})
    latency = gates.get("latency_ms") or {}
    for metric, rule in latency.items():
        if metric == "stage_p95_ms":
            continue
        maximum = rule.get("max") if isinstance(rule, dict) else rule
        value = summary.get(metric)
        if maximum is not None and value is not None and float(value) > float(maximum):
            issues.append({"type": "latency_above_budget", "metric": metric,
                           "value": value, "limit": maximum})
    for stage, rule in (latency.get("stage_p95_ms") or {}).items():
        maximum = rule.get("max") if isinstance(rule, dict) else rule
        value = (summary.get("stage_p95_ms") or {}).get(stage)
        if maximum is not None and value is not None and float(value) > float(maximum):
            issues.append({"type": "stage_latency_above_budget", "metric": f"stage_p95_ms.{stage}",
                           "value": value, "limit": maximum})
    if baseline is not None:
        tolerances = gates.get("baseline_tolerance") or {}
        for metric in ("recall_at_1", "recall_at_5", "recall_at_10", "fact_coverage",
                       "dose_coverage", "citation_validity", "quote_validity", "completeness"):
            if metric not in baseline or metric not in summary:
                continue
            before, current = baseline.get(metric), summary.get(metric)
            if before is None or current is None:
                continue
            tolerance = float(tolerances.get(metric, 0.0))
            if float(current) < float(before) - tolerance:
                issues.append({"type": "regression_vs_baseline", "metric": metric,
                               "value": current, "baseline": before,
                               "tolerance": tolerance})
    return issues
