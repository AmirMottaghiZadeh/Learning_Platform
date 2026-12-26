"""The MedMCQA pharmacology questions as a portable reference-data file,
mcqa_pharm.db (see apps.core.reference_db).

Built on the laptop by `build_mcqa_pharm_db` from the source SQLite files and
the raw MedMCQA JSON, then loaded into a database by `import_mcqa_db`.

The answer key is NOT read from questions.db: that file stores it one option
too high. `build_mcqa_pharm_db` takes the key from the raw `cop` (one-based)
and stores it zero-based here.
"""

from django.core.management.base import CommandError

from apps.core.reference_db import dumps, expected_count, loads, record_counts, rows

from .models import McqaQuestion

DATASET = "mcqa_pharm"

SCHEMA = """
CREATE TABLE question (
    uid TEXT PRIMARY KEY,
    question_fa TEXT NOT NULL,
    options_fa TEXT NOT NULL,
    options_en TEXT NOT NULL,
    correct_index INTEGER NOT NULL,
    question_en TEXT NOT NULL,
    explanation_en TEXT NOT NULL,
    source_topic TEXT NOT NULL,
    atc_l2 TEXT NOT NULL,
    drug_names TEXT NOT NULL,
    match_kind TEXT NOT NULL
);
"""

COLUMNS = (
    "uid", "question_fa", "options_fa", "options_en", "correct_index",
    "question_en", "explanation_en", "source_topic", "atc_l2", "drug_names",
    "match_kind",
)


def export_rows(conn, question_rows):
    """Writes `question_rows` (dicts keyed by COLUMNS) into `conn` and returns
    the number written."""
    conn.executescript(SCHEMA)
    written = 0
    for row in question_rows:
        conn.execute(
            "INSERT INTO question VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                row["uid"], row["question_fa"], dumps(row["options_fa"]),
                dumps(row["options_en"]), row["correct_index"], row["question_en"],
                row["explanation_en"], row["source_topic"], row["atc_l2"],
                dumps(row["drug_names"]), row["match_kind"],
            ),
        )
        written += 1
    return written


def load(conn, meta, *, prune=False, log=print):
    """Upserts the file's questions by uid. With `prune`, deletes rows whose
    uid is not in the file. Everything runs in one transaction."""
    existing = {uid: pk for uid, pk in McqaQuestion.objects.values_list("uid", "pk")}
    created = updated = 0
    seen = set()
    for row in rows(conn, "SELECT * FROM question ORDER BY uid", batch=500):
        seen.add(row["uid"])
        fields = dict(
            question_fa=row["question_fa"],
            options_fa=loads(row["options_fa"], []),
            options_en=loads(row["options_en"], []),
            correct_index=row["correct_index"],
            question_en=row["question_en"],
            explanation_en=row["explanation_en"],
            source_topic=row["source_topic"],
            atc_l2=row["atc_l2"],
            drug_names=loads(row["drug_names"], []),
            match_kind=row["match_kind"],
        )
        pk = existing.get(row["uid"])
        if pk is None:
            McqaQuestion.objects.create(uid=row["uid"], **fields)
            created += 1
        else:
            McqaQuestion.objects.filter(pk=pk).update(**fields)
            updated += 1

    expected = expected_count(meta, "question")
    if expected is not None and len(seen) != expected:
        raise CommandError(
            f"Read {len(seen)} questions but the file says {expected}; it may be damaged."
        )

    summary = {"question": (created, updated)}
    if prune:
        gone = McqaQuestion.objects.exclude(uid__in=seen)
        summary["question pruned"] = gone.count()
        gone.delete()
    return summary
