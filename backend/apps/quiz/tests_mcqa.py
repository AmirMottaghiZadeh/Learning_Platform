from django.test import TestCase, override_settings

from .models import McqaQuestion, QuizQuestion, QuizSession


class McqaModelTests(TestCase):
    def test_question_keeps_options_and_zero_based_key(self):
        q = McqaQuestion.objects.create(
            uid="medmcqa:train:1", question_fa="کدام؟",
            options_fa=["الف", "ب", "ج", "د"], options_en=["a", "b", "c", "d"],
            correct_index=1, atc_l2="C01", match_kind="answer",
        )
        self.assertEqual(q.options_fa[1], "ب")
        self.assertEqual(q.options_en[1], "b")
        self.assertEqual(q.atc_l2, "C01")

    def test_session_source_defaults_to_bank(self):
        self.assertEqual(QuizSession._meta.get_field("source").default, "bank")

    def test_quiz_question_can_point_at_an_mcqa_row(self):
        field = QuizQuestion._meta.get_field("mcqa_question")
        self.assertTrue(field.null)
        self.assertEqual(field.remote_field.model, McqaQuestion)


class McqaMatchingTests(TestCase):
    def setUp(self):
        from .mcqa_matching import DrugMatcher

        self.matcher = DrugMatcher([
            ("phenytoin", {"N03"}), ("ethosuximide", {"N03"}),
            ("metoprolol", {"C07"}), ("propranolol", {"C07"}),
            ("indomethacin", {"M01", "M02", "M04", "C01", "A01", "B01"}),
            ("timolol", {"C07", "S01"}),
            ("lithium carbonate", {"N05"}),
        ])
        self.freq = {"N03": 2, "C07": 2, "M01": 1, "S01": 1, "N05": 1}

    def test_matches_word_boundaries_and_salt_alias(self):
        self.assertEqual(self.matcher.match("Lithium is used here"), {"lithium carbonate"})
        self.assertEqual(self.matcher.match("phenytoins"), {"phenytoin"})
        self.assertEqual(self.matcher.match("metoprololol"), set())

    def test_stem_drug_wins_over_options(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Metoprolol is preferred over propranolol because",
            options=["a", "b", "c", "d"], correct_index=0,
            matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual((r.atc_l2, r.match_kind), ("C07", "stem"))

    def test_correct_option_is_used_when_the_stem_has_no_drug(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="The drug used in petit mal is",
            options=["Phenytoin", "Ethosuximide", "x", "y"], correct_index=1,
            matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual((r.atc_l2, r.match_kind), ("N03", "answer"))
        self.assertEqual(r.drug_names, ("ethosuximide",))

    def test_majority_atc_section_picks_the_drug_class(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Which is uricosuric", options=["a", "b", "c", "Indomethacin"],
            correct_index=3, matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual(r.atc_l2, "M01")

    def test_ophthalmic_code_is_dropped_without_eye_context(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Timolol causes bronchospasm", options=["a", "b", "c", "d"],
            correct_index=0, matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual(r.atc_l2, "C07")

    def test_no_known_drug_gives_the_general_bucket(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Schizophrenia is treated by", options=["a", "b", "c", "d"],
            correct_index=0, matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual((r.atc_l2, r.match_kind, r.drug_names), ("", "none", ()))


class McqaBuildTests(TestCase):
    def setUp(self):
        import json
        import sqlite3
        import tempfile
        from pathlib import Path

        from apps.drugs.models import AtcCode, Ingredient

        ing = Ingredient.objects.create(name="phenytoin", rxcui="1001", slug="phenytoin-1001")
        ing.atc_codes.add(AtcCode.objects.create(code="N03AB02", name="phenytoin"))
        ing2 = Ingredient.objects.create(name="ethosuximide", rxcui="1002", slug="ethosuximide-1002")
        ing2.atc_codes.add(AtcCode.objects.create(code="N03AD01", name="ethosuximide"))

        self.tmp = Path(tempfile.mkdtemp())
        self.questions = self.tmp / "questions.db"
        self.translations = self.tmp / "translations.db"
        self.raw = self.tmp / "raw"
        self.out = self.tmp / "out"
        self.raw.mkdir()

        q = sqlite3.connect(self.questions)
        q.executescript("""
            CREATE TABLE questions (
              uid TEXT PRIMARY KEY, source TEXT, source_id TEXT, split TEXT,
              question TEXT, option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT,
              correct INTEGER, answer_text TEXT, explanation TEXT, subject TEXT, topic TEXT,
              choice_type TEXT, meta TEXT, is_pharmacology INTEGER, labelled INTEGER
            );
        """)
        rows = [
            ("medmcqa:train:1", "a", "The drug used in petit mal is", "Phenytoin", "Ethosuximide", "x", "y", 1),
            ("medmcqa:train:2", "b", "Untranslated question", "a", "b", "c", "d", 1),
            ("medmcqa:train:3", "c", "No raw key", "a", "b", "c", "d", 1),
            ("medmcqa:train:4", "d", "Surgery question", "a", "b", "c", "d", 0),
        ]
        for uid, source_id, question, a, b, c, d, pharm in rows:
            q.execute(
                "insert into questions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, "medmcqa", source_id, "train", question, a, b, c, d,
                 2, b, "", "Pharmacology", "", "single", None, pharm, 1),
            )
        q.commit()
        q.close()

        t = sqlite3.connect(self.translations)
        t.executescript("""
            CREATE TABLE translations (
              uid TEXT PRIMARY KEY, model TEXT, question_fa TEXT,
              option_a_fa TEXT, option_b_fa TEXT, option_c_fa TEXT, option_d_fa TEXT,
              tokens_in INTEGER, tokens_out INTEGER, translated_at TEXT
            );
        """)
        for uid in ("medmcqa:train:1", "medmcqa:train:3"):
            t.execute("insert into translations values (?,?,?,?,?,?,?,?,?,?)",
                      (uid, "m", "ترجمه", "الف", "ب", "ج", "د", 1, 1, "now"))
        t.commit()
        t.close()

        with (self.raw / "train.json").open("w") as f:
            f.write(json.dumps({"id": "a", "cop": 3, "exp": "Ethosuximide is first line."}) + "\n")
            f.write(json.dumps({"id": "b", "cop": 1, "exp": ""}) + "\n")
        (self.raw / "dev.json").write_text("")

    def test_build_uses_raw_cop_and_skips_untranslated_or_unkeyed(self):
        import sqlite3

        from django.core.management import call_command

        call_command(
            "build_mcqa_pharm_db", questions=str(self.questions),
            translations=str(self.translations), raw_dir=str(self.raw), out=str(self.out),
        )
        path = self.out / "mcqa_pharm.db"
        conn = sqlite3.connect(path)
        rows = conn.execute(
            "select uid, correct_index, atc_l2, question_fa, explanation_en from question"
        ).fetchall()
        self.assertEqual(len(rows), 1)
        uid, correct_index, atc_l2, question_fa, explanation = rows[0]
        self.assertEqual(uid, "medmcqa:train:1")
        self.assertEqual(correct_index, 2)  # cop=3 (one-based) -> index 2
        self.assertEqual(atc_l2, "N03")
        self.assertEqual(question_fa, "ترجمه")
        self.assertEqual(explanation, "Ethosuximide is first line.")
        self.assertEqual(conn.execute("select value from meta where key='count.question'").fetchone()[0], "1")


class McqaImportTests(TestCase):
    def _write_file(self, path, uids, count_override=None):
        from apps.core import reference_db
        from apps.quiz import mcqa_reference

        question_rows = [
            {
                "uid": uid, "question_fa": "سؤال", "options_fa": ["الف", "ب", "ج", "د"],
                "options_en": ["a", "b", "c", "d"], "correct_index": 1,
                "question_en": "question", "explanation_en": "because",
                "source_topic": "", "atc_l2": "C01", "drug_names": ["x"],
                "match_kind": "stem",
            }
            for uid in uids
        ]
        with reference_db.writing(path, mcqa_reference.DATASET) as conn:
            written = mcqa_reference.export_rows(conn, question_rows)
            reference_db.record_counts(
                conn, {"question": written if count_override is None else count_override}
            )

    def test_import_is_idempotent_and_prunes(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        from .models import McqaQuestion

        tmp = Path(tempfile.mkdtemp())
        two = tmp / "two.db"
        one = tmp / "one.db"
        self._write_file(two, ["medmcqa:train:1", "medmcqa:train:2"])
        self._write_file(one, ["medmcqa:train:1"])

        call_command("import_mcqa_db", source=str(two))
        call_command("import_mcqa_db", source=str(two))
        self.assertEqual(McqaQuestion.objects.count(), 2)
        row = McqaQuestion.objects.get(uid="medmcqa:train:1")
        self.assertEqual(row.correct_index, 1)
        self.assertEqual(row.drug_names, ["x"])

        call_command("import_mcqa_db", source=str(one), prune=True)
        self.assertEqual(
            list(McqaQuestion.objects.order_by("uid").values_list("uid", flat=True)),
            ["medmcqa:train:1"],
        )

    def test_bad_row_count_aborts_and_keeps_existing_rows(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        from django.core.management.base import CommandError

        from .models import McqaQuestion

        tmp = Path(tempfile.mkdtemp())
        good = tmp / "good.db"
        bad = tmp / "bad.db"
        self._write_file(good, ["medmcqa:train:1"])
        self._write_file(bad, ["medmcqa:train:1", "medmcqa:train:2"], count_override=5)

        call_command("import_mcqa_db", source=str(good))
        with self.assertRaises(CommandError):
            call_command("import_mcqa_db", source=str(bad))
        self.assertEqual(McqaQuestion.objects.count(), 1)


@override_settings(ROOT_URLCONF="apps.quiz.urls")
class McqaTreeTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        from apps.drugs.models import AtcCategory, AtcCode, Ingredient

        for code, name in {"C07": "Beta blockers", "C03": "Diuretics", "C09": "ACE inhibitors"}.items():
            AtcCategory.objects.get_or_create(
                code=code, defaults={"name_en": name, "name_fa": name, "level": 2}
            )
        beta = Ingredient.objects.create(name="metoprolol", rxcui="2001", slug="metoprolol-2001")
        beta.atc_codes.add(AtcCode.objects.create(code="C07AB02", name="metoprolol"))
        diuretic = Ingredient.objects.create(name="furosemide", rxcui="2002", slug="furosemide-2002")
        diuretic.atc_codes.add(AtcCode.objects.create(code="C03CA01", name="furosemide"))

        for index, atc in enumerate(("C07", "C07", "C03", "")):
            McqaQuestion.objects.create(
                uid=f"medmcqa:train:{index}", question_fa="سؤال",
                options_fa=["a", "b", "c", "d"], correct_index=0, atc_l2=atc,
            )

        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="u", email="u@e.com", password="x")
        self.client.force_authenticate(self.user)

    def _subgroups(self):
        res = self.client.get("/quiz/mcqa/tree/")
        self.assertEqual(res.status_code, 200, res.data)
        return {sub["code"]: sub for group in res.data["groups"] for sub in group["subgroups"]}

    def test_tree_lists_only_chapters_with_questions(self):
        groups = self.client.get("/quiz/mcqa/tree/").data["groups"]
        subgroups = {sub["code"]: sub for group in groups for sub in group["subgroups"]}
        self.assertEqual(subgroups["C07"]["question_count"], 2)
        self.assertEqual(subgroups["C03"]["question_count"], 1)
        self.assertNotIn("C09", subgroups)
        general = [group for group in groups if group["code"] == "general-pharmacology"]
        self.assertEqual(len(general), 1)
        self.assertEqual(general[0]["subgroups"][0]["question_count"], 1)

    def test_locked_chapter_is_flagged(self):
        from unittest.mock import patch

        with patch("apps.quiz.views.is_content_locked", side_effect=lambda user, scope, value: value == "C03"):
            subgroups = self._subgroups()
        self.assertTrue(subgroups["C03"]["locked"])
        self.assertFalse(subgroups["C07"]["locked"])


@override_settings(ROOT_URLCONF="apps.quiz.urls", BILLING_ENFORCEMENT_ENABLED=True)
class McqaStartTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        from apps.billing import config as billing_config
        from apps.drugs.models import AtcCategory, AtcCode, Ingredient

        billing_config.clear_cache()
        self.addCleanup(billing_config.clear_cache)

        for code, name in {"C07": "Beta blockers", "C03": "Diuretics"}.items():
            AtcCategory.objects.get_or_create(
                code=code, defaults={"name_en": name, "name_fa": name, "level": 2}
            )
        beta = Ingredient.objects.create(name="metoprolol", rxcui="3001", slug="metoprolol-3001")
        beta.atc_codes.add(AtcCode.objects.create(code="C07AB02", name="metoprolol"))
        diuretic = Ingredient.objects.create(name="furosemide", rxcui="3002", slug="furosemide-3002")
        diuretic.atc_codes.add(AtcCode.objects.create(code="C03CA01", name="furosemide"))

        for index in range(6):
            McqaQuestion.objects.create(
                uid=f"medmcqa:train:{index}", question_fa=f"سؤال {index}",
                options_fa=["الف", "ب", "ج", "د"], options_en=["a", "b", "c", "d"],
                correct_index=index % 4, atc_l2="C07",
                explanation_en=f"توضیح {index}",
            )
        for index in range(3):
            McqaQuestion.objects.create(
                uid=f"medmcqa:dev:{index}", question_fa=f"سؤال د {index}",
                options_fa=["الف", "ب", "ج", "د"], correct_index=0, atc_l2="C03",
            )

        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="u", email="u@e.com", password="x")
        self.client.force_authenticate(self.user)

    def _start(self, atc_code="C07", count=5):
        return self.client.post(
            "/quiz/start/",
            {"source": "mcqa", "category": "cardio", "atc_code": atc_code, "count": count},
            format="json",
        )

    def test_start_mcqa_uses_reference_questions_and_key(self):
        res = self._start()
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["source"], "mcqa")
        self.assertEqual(len(res.data["questions"]), 5)
        session = QuizSession.objects.get(pk=res.data["id"])
        for question in session.questions.select_related("mcqa_question"):
            self.assertIsNotNone(question.mcqa_question)
            self.assertEqual(question.correct_index, question.mcqa_question.correct_index)
            self.assertEqual(question.prompt_fa, question.mcqa_question.question_fa)

    def test_start_mcqa_does_not_repeat_questions(self):
        res = self._start()
        self.assertEqual(res.status_code, 201, res.data)
        session = QuizSession.objects.get(pk=res.data["id"])
        ids = list(session.questions.values_list("mcqa_question_id", flat=True))
        self.assertEqual(len(ids), len(set(ids)))

    def test_start_mcqa_returns_422_when_the_pool_is_too_small(self):
        res = self._start(atc_code="C03", count=5)
        self.assertEqual(res.status_code, 422, res.data)
        self.assertEqual(res.data["code"], "INSUFFICIENT_QUESTIONS")

    def test_locked_chapter_is_refused(self):
        from apps.billing.catalog import SCOPE_ATC_PREFIX
        from apps.billing.models import Feature

        Feature.objects.create(
            key="cardio-pack", name_fa="بستهٔ قلب", kind=Feature.KIND_CONTENT,
            scope_type=SCOPE_ATC_PREFIX, scope_value="C07",
        )
        res = self._start()
        self.assertEqual(res.status_code, 402, res.data)
        self.assertEqual(res.data["code"], "PREMIUM_REQUIRED")
        self.assertFalse(QuizSession.objects.exists())

    def test_answer_returns_the_source_explanation(self):
        res = self._start()
        session = QuizSession.objects.get(pk=res.data["id"])
        question = session.questions.select_related("mcqa_question").first()
        answer = self.client.post(
            f"/quiz/{session.pk}/answer/",
            {"question_id": question.pk, "selected_index": question.correct_index},
            format="json",
        )
        self.assertEqual(answer.status_code, 200, answer.data)
        self.assertTrue(answer.data["correct"])
        self.assertEqual(answer.data["explanation"], question.mcqa_question.explanation_en)

    def test_finish_mcqa_has_no_field_breakdown(self):
        res = self._start()
        session = QuizSession.objects.get(pk=res.data["id"])
        for question in session.questions.all():
            self.client.post(
                f"/quiz/{session.pk}/answer/",
                {"question_id": question.pk, "selected_index": question.correct_index},
                format="json",
            )
        finish = self.client.post(f"/quiz/{session.pk}/finish/")
        self.assertEqual(finish.status_code, 200, finish.data)
        self.assertEqual(finish.data["score"], 5)
        self.assertEqual(finish.data["by_field"], [])

    def test_review_mistakes_keeps_the_mcqa_source(self):
        res = self._start()
        session = QuizSession.objects.get(pk=res.data["id"])
        for question in session.questions.all():
            wrong = (question.correct_index + 1) % 4
            self.client.post(
                f"/quiz/{session.pk}/answer/",
                {"question_id": question.pk, "selected_index": wrong},
                format="json",
            )
        self.client.post(f"/quiz/{session.pk}/finish/")
        review = self.client.post(f"/quiz/{session.pk}/review-mistakes/")
        self.assertEqual(review.status_code, 201, review.data)
        self.assertEqual(review.data["source"], "mcqa")
