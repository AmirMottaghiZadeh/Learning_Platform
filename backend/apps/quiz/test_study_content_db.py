"""--reset on the server-side import: the bank ends up holding exactly the
file's questions, and the shared study facts are left alone."""

import sqlite3
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from apps.core import reference_db
from apps.drugs.models import Ingredient
from apps.quiz import reference_db as study_db
from apps.quiz.models import BankQuestion, StudyFact


def _question(source_id, rxcui, prompt):
    return (
        source_id, rxcui, "indication", "medium", prompt, prompt,
        '["a","b","c","d"]', '["a","b","c","d"]', 0, "", "",
    )


class ResetImportTests(TestCase):
    def setUp(self):
        self.ingredient = Ingredient.objects.create(name="metformin", rxcui="6809", slug="metformin-6809")
        for source_id in (1, 2, 99):
            BankQuestion.objects.create(
                source_id=source_id, ingredient=self.ingredient, field="indication", difficulty="medium",
                prompt_fa=f"old {source_id}", prompt_en=f"old {source_id}",
                options_fa=["a", "b", "c", "d"], options_en=["a", "b", "c", "d"],
                correct_index=0, explanation_fa="", explanation_en="",
            )
        self.fact = StudyFact.objects.create(
            ingredient=self.ingredient, section="indication", lang="fa", order=0, text="metformin lowers HbA1c",
        )
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "study_content.db"
        with reference_db.writing(self.path, study_db.DATASET) as conn:
            conn.executescript(study_db.SCHEMA)
            conn.executemany("INSERT INTO question VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
                _question(1, "6809", "new 1"),
                _question(2, "6809", "new 2"),
            ])
            reference_db.record_counts(conn, {"question": 2, "flashcard_fact": 0})

    def tearDown(self):
        self.tmp.cleanup()

    def test_reset_leaves_exactly_the_files_questions_and_keeps_the_facts(self):
        call_command("import_study_content_db", source=str(self.path), reset=True, stdout=StringIO())
        prompts = sorted(BankQuestion.objects.values_list("prompt_en", flat=True))
        self.assertEqual(prompts, ["new 1", "new 2"])
        self.assertTrue(StudyFact.objects.filter(pk=self.fact.pk).exists())

    def test_without_reset_questions_from_another_build_survive(self):
        call_command("import_study_content_db", source=str(self.path), stdout=StringIO())
        self.assertEqual(BankQuestion.objects.count(), 3)
        self.assertEqual(BankQuestion.objects.get(source_id=99).prompt_en, "old 99")

    def test_reset_is_rolled_back_when_the_file_is_damaged(self):
        # The file says two questions but holds one, so the import must fail
        # before committing anything -- including the reset.
        damaged = Path(self.tmp.name) / "damaged.db"
        damaged.write_bytes(self.path.read_bytes())
        conn = sqlite3.connect(damaged)
        conn.execute("DELETE FROM question WHERE source_id = 2")
        conn.commit()
        conn.close()
        with self.assertRaises(RuntimeError):
            call_command("import_study_content_db", source=str(damaged), reset=True, stdout=StringIO())
        self.assertEqual(BankQuestion.objects.count(), 3)
