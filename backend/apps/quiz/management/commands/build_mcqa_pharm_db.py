"""Builds mcqa_pharm.db from the MedMCQA source files (laptop only).

    python manage.py build_mcqa_pharm_db
    python manage.py build_mcqa_pharm_db --out ~/pharmenta-reference-data
    python manage.py build_mcqa_pharm_db --upload

The answer key is read from the raw `cop` field, never from
questions.db.correct (that column is shifted by one option -- see
docs/54-mcqa-pharmacology-exam.fa.md).
"""

import json
import sqlite3
import time
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core import reference_db
from apps.drugs.models import Ingredient

from ... import mcqa_reference
from ...mcqa_matching import DrugMatcher, classify_question, primary_l2_codes

DEFAULT_QUESTIONS = "/home/amir/Documents/mcqa/questions.db"
DEFAULT_TRANSLATIONS = "/home/amir/Documents/mcqa/translations.db"
DEFAULT_RAW_DIR = "/home/amir/Documents/mcqa/medmcqa/raw"
DEFAULT_OUT = "/home/amir/Documents/pharmenta-reference-data"


def _read_raw(raw_dir: Path) -> dict[str, dict]:
    """{source id: raw record} from train.json and dev.json (test.json has no
    answer key at all)."""
    records: dict[str, dict] = {}
    for name in ("train.json", "dev.json"):
        path = raw_dir / name
        if not path.is_file():
            raise CommandError(f"Missing raw file: {path}")
        with path.open() as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                records[record["id"]] = record
    return records


def _read_translations(path: Path) -> dict[str, sqlite3.Row]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        return {
            row["uid"]: row
            for row in conn.execute(
                "SELECT uid, question_fa, option_a_fa, option_b_fa, option_c_fa, option_d_fa "
                "FROM translations"
            )
        }
    finally:
        conn.close()


class Command(BaseCommand):
    help = "Build the MedMCQA pharmacology reference file (mcqa_pharm.db)."

    def add_arguments(self, parser):
        parser.add_argument("--questions", default=DEFAULT_QUESTIONS)
        parser.add_argument("--translations", default=DEFAULT_TRANSLATIONS)
        parser.add_argument("--raw-dir", default=DEFAULT_RAW_DIR)
        parser.add_argument("--out", default=DEFAULT_OUT)
        parser.add_argument("--upload", action="store_true")

    def handle(self, *args, **options):
        started = time.monotonic()
        questions_path = Path(options["questions"]).expanduser()
        if not questions_path.is_file():
            raise CommandError(f"File not found: {questions_path}")
        translations = _read_translations(Path(options["translations"]).expanduser())
        raw = _read_raw(Path(options["raw_dir"]).expanduser())

        ingredients = [
            (ingredient.name, {code.code[:3] for code in ingredient.atc_codes.all()})
            for ingredient in Ingredient.objects.prefetch_related("atc_codes")
        ]
        matcher = DrugMatcher(ingredients)
        frequency = Counter()
        for _name, codes in ingredients:
            for code in primary_l2_codes(codes):
                frequency[code] += 1

        conn = sqlite3.connect(f"file:{questions_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        source_rows = conn.execute(
            "SELECT uid, source_id, question, option_a, option_b, option_c, option_d, topic "
            "FROM questions WHERE source='medmcqa' AND is_pharmacology=1"
        ).fetchall()
        conn.close()

        built = []
        skipped = Counter()
        for row in source_rows:
            translation = translations.get(row["uid"])
            if translation is None:
                skipped["no translation"] += 1
                continue
            record = raw.get(row["source_id"])
            if record is None or "cop" not in record:
                skipped["no answer key in raw data"] += 1
                continue
            try:
                cop = int(record["cop"])
            except (TypeError, ValueError):
                skipped["bad cop"] += 1
                continue
            if not 1 <= cop <= 4:
                skipped["bad cop"] += 1
                continue

            options_en = [row["option_a"], row["option_b"], row["option_c"], row["option_d"]]
            options_fa = [
                translation["option_a_fa"], translation["option_b_fa"],
                translation["option_c_fa"], translation["option_d_fa"],
            ]
            if any(not text for text in options_fa) or not translation["question_fa"]:
                skipped["empty translation"] += 1
                continue

            result = classify_question(
                question=row["question"] or "", options=options_en,
                correct_index=cop - 1, matcher=matcher, l2_frequency=frequency,
            )
            built.append({
                "uid": row["uid"],
                "question_fa": translation["question_fa"],
                "options_fa": options_fa,
                "options_en": options_en,
                "correct_index": cop - 1,
                "question_en": row["question"] or "",
                "explanation_en": record.get("exp") or "",
                "source_topic": row["topic"] or "",
                "atc_l2": result.atc_l2,
                "drug_names": list(result.drug_names),
                "match_kind": result.match_kind,
            })

        out_dir = Path(options["out"]).expanduser()
        path = out_dir / f"{mcqa_reference.DATASET}.db"
        with reference_db.writing(path, mcqa_reference.DATASET) as file_conn:
            written = mcqa_reference.export_rows(file_conn, built)
            reference_db.record_counts(file_conn, {"question": written})

        kinds = Counter(row["match_kind"] for row in built)
        chapters = Counter(row["atc_l2"] for row in built if row["atc_l2"])
        self.stdout.write(f"{mcqa_reference.DATASET} -> {path}")
        self.stdout.write(
            f"  {written} questions · " + ", ".join(f"{k}: {v}" for k, v in kinds.most_common())
        )
        self.stdout.write(
            f"  {len(chapters)} ATC chapters · top: "
            + ", ".join(f"{code} {n}" for code, n in chapters.most_common(10))
        )
        if skipped:
            self.stdout.write("  skipped: " + ", ".join(f"{reason}: {n}" for reason, n in skipped.most_common()))
        self.stdout.write(self.style.SUCCESS(f"done in {time.monotonic() - started:.0f}s"))

        if options["upload"]:
            url = reference_db.upload_to_bucket(path, f"reference/{mcqa_reference.DATASET}.db")
            self.stdout.write(self.style.SUCCESS(f"uploaded: {url}"))
