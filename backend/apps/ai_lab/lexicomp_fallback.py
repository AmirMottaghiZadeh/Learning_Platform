"""Second-source answer when the reference corpus has nothing on an interaction.

UpToDate covers interactions inside monographs; when the retrieval returns no
passage at all, saying "not found" is wrong if the question names two drugs and
the offline Lexicomp database can answer it.  The answer is built from Lexicomp
records only -- no writer call, no paraphrase -- so every sentence shown is
traceable to the source row it came from.
"""
import re

from apps.lexicomp import services as lexicomp

from . import persian

SEVERITY_FA = {"major": "شدید", "moderate": "متوسط", "minor": "خفیف",
               "contraindicated": "ممنوع", "unknown": "نامشخص"}
INTERACTION_WORDS = re.compile(
    r"تداخل|همزمان|هم.?زمان|با هم|مصرف هم|combination|interact|together", re.I)


def _drugs(analysis):
    return [row["en"] for row in (analysis or {}).get("subjects", ()) if row.get("kind") == "drug"]


def candidate(question, analysis=None):
    """Cheap check: an interaction question that names at least two drugs."""
    if not question or not lexicomp.is_available():
        return False
    analysis = analysis or persian.analyze(question)
    drugs = _drugs(analysis)
    if len(drugs) < 2:
        return False
    return bool(INTERACTION_WORDS.search(question) or "interaction" in (analysis.get("intents") or ()))


def _resolve(name):
    hits = lexicomp.search_drugs(name, limit=5)
    if not hits:
        return None
    exact = [row for row in hits if row["name"].casefold() == name.casefold()]
    row = (exact or hits)[0]
    return {"generic_id": row["generic_id"], "name": row["name"]}


def _item(record):
    severity = str(record.get("severity") or "").lower()
    label = SEVERITY_FA.get(severity, severity or "نامشخص")
    pair = f"{record['object_name']} + {record['precipitant_name']}"
    summary_fa = f"تداخل {label} میان {record['object_name']} و {record['precipitant_name']}."
    if record.get("management"):
        summary_fa += " نیاز به پایش یا تعدیل درمان دارد."
    return {"source_id": f"lexicomp-{record['monograph_id']}", "source": "lexicomp",
            "title": pair, "section": "تداخل دارویی", "quote": record.get("summary") or "",
            "summary_fa": summary_fa, "content_hash": "", "verification": "retrieved",
            "target": {"screen": "lexicomp", "params": {"query": record["object_name"],
                                                          "nextQuery": record["precipitant_name"]}},
            "context": [], "media": []}


def answer(question, analysis=None):
    """Return a part dict in the standard shape, or None when Lexicomp cannot help."""
    analysis = analysis or persian.analyze(question)
    resolved = [row for row in (_resolve(name) for name in _drugs(analysis)[:4]) if row]
    resolved = list({row["generic_id"]: row for row in resolved}.values())
    if len(resolved) < 2:
        return None
    records = lexicomp.check_interactions([row["generic_id"] for row in resolved])
    if not records:
        return None
    records = sorted(records, key=lambda row: {"major": 0, "contraindicated": 0, "moderate": 1}.get(
        str(row.get("severity") or "").lower(), 2))
    items = [_item(record) for record in records[:8]]
    names = "، ".join(row["name"] for row in resolved)
    overview = f"در پایگاه تداخلات لکسی‌کامپ برای {names} {len(items)} تداخل ثبت شده است."
    return {"question_fa": question, "queries": [row["name"] for row in resolved],
            "lookup_kind": "interaction", "audience": "general", "intent": "interaction",
            "requirements": [], "coverage": [], "overview_fa": overview, "items": items,
            "answer_blocks": [], "related_items": [], "status": "answered",
            "clarification_fa": "",
            "retrieval": {"engine": "lexicomp_fallback", "searches": len(resolved),
                          "selected_passages": len(items), "stop_reason": "lexicomp_interaction"}}
